"""Practice auctions: the person against a room of computer bidders.

**The room** bids the way the simulated auctions of the sanity check do
(:mod:`ontheclock.sanity.auction`): each seat values the player up for sale at the
room's price (the price model the live auction advice uses, over this room's own
shifted board, :mod:`ontheclock.practice.market`) times a heat the whole room shares
this draft and a factor of its own, and bids only on a player its roster has a use for.
A seat puts up the best player on the room's board that fits its roster.

The three numbers below were fitted so the prices paid stray from the price model as
far as real Sleeper auction prices do: paid over what the model said (on the public
board, at the moment of sale, players it priced at $10 or more) is 0.62 / 1.04 / 1.77 at
the 5th / 50th / 95th percentiles over 25 practice auctions of 12 teams, against 0.63
and 1.79 at the 5th and 95th in 2,724 real rooms, where a room on the whole pays a
little over the model (median room heat 1.15; see docs/PRACTICE.md).

**The person** is asked at every sale: when it is their turn to put someone up, whom
(and the most they will pay; they open at $1), and when a computer seat puts someone
up, the most they will pay (0 passes). Every bid is a most-to-pay: the player goes to
the highest, at $1 over the next highest (as an open auction stops there), ties to the
nominator and then in seat order after him. The other seats' bids are never shown.

While the person is choosing, the player is on the block as in a live auction
(:class:`~ontheclock.domain.events.AuctionBlockChanged` on the draft's source), so the
panel's auction card shows what he is worth to them and the most to bid.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

import numpy as np

from ontheclock.domain.events import AuctionBlock, AuctionBlockChanged, PickMade
from ontheclock.domain.models import DraftContext, Manager, PlayerRef
from ontheclock.engine import DraftEngine
from ontheclock.engine.state import MIN_AUCTION_BID, TeamState
from ontheclock.sanity.auction import fits, hammer, room_prices, sale_event

VALUE_SPREAD = 0.45
"""How far one seat's most for a player strays from the room's price: the sd of a
log-normal factor."""
HEAT_SPREAD = 0.25
"""How far a whole room's prices stray from the price model this draft (sd of a
log-normal factor, drawn once a draft)."""
VALUE_SHIFT = -0.30
"""The seats' values are centred this far (in log) under the room's price: a sale goes
at the second-highest of a dozen values, well over their middle."""

Phase = Literal["nominate", "bid"]


class AuctionTurnError(Exception):
    """Not what the auction is waiting for from the person."""


@dataclass(frozen=True)
class Sale:
    player: PlayerRef
    nominator: str
    bids: dict[str, int]
    """The room's most-to-pay per seat (never shown)."""


@dataclass(frozen=True)
class LastSale:
    name: str
    team: str
    price: int
    your_bid: int | None
    """What the person bid (``None``: they were not asked)."""


@dataclass(frozen=True)
class AuctionView:
    budget: int
    budget_left: int
    max_bid: int
    spots_left: int
    phase: Phase | None
    """What the auction waits for from the person: ``None`` while it is done."""
    block: PlayerRef | None
    nominator: str | None
    """The team that put the player on the block up."""
    last_sale: LastSale | None


class AuctionRoom:
    """The sales of one practice auction. Not thread-safe: the draft that holds it calls
    it under its own lock, and passes :attr:`out` on to its source."""

    def __init__(
        self,
        *,
        context: DraftContext,
        me: Manager,
        engine: DraftEngine,
        players: Sequence[PlayerRef],
        room_adp: Mapping[str, float],
        rng: np.random.Generator,
        heat: float | None = None,
        names: Callable[[str], str] = lambda manager_id: manager_id,
        extra: Sequence[PlayerRef] = (),
    ) -> None:
        """``players``: everyone the room may put up, best on the room's board first.
        ``room_adp``: the room's own 12-team ADP by player key. ``extra``: players the
        advice can name that the board lacks: only the person can put them up (the
        computer seats never do, so the room plays as it would without them) unless
        the board runs out."""
        self.context = context
        self.me = me
        self.engine = engine
        self.out: list[PickMade | AuctionBlockChanged] = []
        """What happened since the holder last took it, for the draft's source (made on
        a worker thread; the source is told on the event loop)."""
        self._players = list(players)
        known = {p.player_key for p in self._players}
        self._extra = [p for p in extra if p.player_key not in known]
        late = max(room_adp.values(), default=0.0) + 1.0
        self._room_adp = dict(room_adp)
        for rank, player in enumerate(self._extra):
            self._room_adp.setdefault(player.player_key, late + rank / 1000)
        self._rng = rng
        self.heat = heat if heat is not None else math.exp(rng.normal(0.0, HEAT_SPREAD))
        self._names = names
        self._order = [
            context.slot_to_manager_id[slot] for slot in sorted(context.slot_to_manager_id)
        ]
        self._turn = 0
        self._pool = context.settings.teams * context.roster.size
        self.phase: Phase | None = None
        self.sale: Sale | None = None
        self.last_sale: LastSale | None = None

    # ------------------------------------------------------------------ reading

    def view(self) -> AuctionView:
        mine = self.engine.team(self.me.platform_id)
        return AuctionView(
            budget=self.context.settings.auction_budget or 0,
            budget_left=mine.budget_left or 0,
            max_bid=mine.max_bid or 0,
            spots_left=mine.roster_spots_left,
            phase=self.phase,
            block=None if self.sale is None else self.sale.player,
            nominator=None if self.sale is None else self._names(self.sale.nominator),
            last_sale=self.last_sale,
        )

    def _teams(self) -> dict[str, TeamState]:
        return {team.manager_id: team for team in self.engine.snapshot().teams}

    def _left(self, *, extra: bool = False) -> list[PlayerRef]:
        """The players left the room may put up; with ``extra``, the ones only the person
        can name too."""
        taken = self.engine.taken_player_keys()
        pool = [*self._players, *self._extra] if extra else self._players
        return [p for p in pool if p.player_key not in taken]

    # ------------------------------------------------------------------ running

    def run(self) -> None:
        """Sell players until the person has to say something or every roster is full."""
        while not self.engine.is_complete():
            teams = self._teams()
            nominator = self._next_nominator(teams)
            if nominator == self.me.platform_id:
                self.phase, self.sale = "nominate", None
                self._show(None, choosing=self._my_slot())
                return
            left = self._left() or self._left(extra=True)
            if not left:
                raise LookupError("the players ran out before the rosters filled")
            player = self._nominate(teams[nominator], left)
            self.sale = Sale(player, nominator, self._room_bids(teams, left, player, nominator))
            if self._can_bid(teams):
                self.phase = "bid"
                self._show(self.sale)
                return
            self._sell(None)
        self.phase, self.sale = None, None
        self._show(None)

    def nominate(self, player_id: str, most: int) -> None:
        """The person puts ``player_id`` up, willing to pay up to ``most``."""
        if self.phase != "nominate":
            raise AuctionTurnError("it is not your turn to put a player up")
        left = {p.platform_id: p for p in self._left(extra=True)}
        player = left.get(player_id)
        if player is None:
            raise AuctionTurnError("that player is not available")
        teams = self._teams()
        self._check_bid(teams, most, opening=True)
        # The room's prices are worked out from the board's own players (plus him, if he
        # is one only the person can name), so naming a player the board lacks moves nothing.
        base = self._left()
        priced = base if any(p.platform_id == player_id for p in base) else [*base, player]
        self.sale = Sale(
            player,
            self.me.platform_id,
            self._room_bids(teams, priced, player, self.me.platform_id),
        )
        self._sell(most)
        self.run()

    def bid(self, most: int) -> None:
        """The person's most for the player on the block (0: pass)."""
        if self.phase != "bid" or self.sale is None:
            raise AuctionTurnError("nobody is up for bids")
        self._check_bid(self._teams(), most, opening=False)
        self._sell(most)
        self.run()

    def _check_bid(self, teams: Mapping[str, TeamState], most: int, *, opening: bool) -> None:
        ceiling = teams[self.me.platform_id].max_bid or 0
        floor = MIN_AUCTION_BID if opening else 0
        if not floor <= most <= ceiling:
            raise AuctionTurnError(f"bid between ${floor} and ${ceiling}")

    def _can_bid(self, teams: Mapping[str, TeamState]) -> bool:
        mine = teams[self.me.platform_id]
        return mine.roster_spots_left > 0 and (mine.max_bid or 0) >= MIN_AUCTION_BID

    def _next_nominator(self, teams: Mapping[str, TeamState]) -> str:
        for step in range(len(self._order)):
            manager = self._order[(self._turn + step) % len(self._order)]
            if teams[manager].roster_spots_left:
                self._turn = (self._turn + step) % len(self._order)
                return manager
        raise LookupError("every roster is full")

    def _advance_turn(self) -> None:
        self._turn = (self._turn + 1) % len(self._order)

    def _nominate(self, team: TeamState, left: Sequence[PlayerRef]) -> PlayerRef:
        """A seat puts up the best player on the room's board its roster has a use for."""
        for player in left:
            if fits(self.context, team, player.position):
                return player
        return left[0]

    def _room_bids(
        self,
        teams: Mapping[str, TeamState],
        left: Sequence[PlayerRef],
        player: PlayerRef,
        nominator: str,
    ) -> dict[str, int]:
        price = room_prices(
            left, list(teams.values()), self._room_adp, self._pool, self.context.roster
        )[player.platform_id]
        bids: dict[str, int] = {}
        for manager, team in teams.items():
            if manager == self.me.platform_id or not team.roster_spots_left or not team.max_bid:
                continue
            most = 0
            if fits(self.context, team, player.position):
                factor = self.heat * math.exp(self._rng.normal(VALUE_SHIFT, VALUE_SPREAD))
                most = round(MIN_AUCTION_BID + (price - MIN_AUCTION_BID) * factor)
            if manager == nominator:
                most = max(most, MIN_AUCTION_BID)  # the opening bid
            most = min(most, team.max_bid)
            if most >= MIN_AUCTION_BID:
                bids[manager] = most
        return bids

    def _sell(self, yours: int | None) -> None:
        sale = self.sale
        if sale is None:  # pragma: no cover - callers set it
            raise AuctionTurnError("nobody is up for bids")
        bids = dict(sale.bids)
        if yours is not None and yours >= MIN_AUCTION_BID:
            bids[self.me.platform_id] = yours
        winner, price = hammer(Sale(sale.player, sale.nominator, bids), self._order)  # type: ignore[arg-type]
        sold = len(self.engine.picks) + 1
        event = sale_event(self.context, sold, winner, sale.player, price)
        pick = event.pick.model_copy(update={"observed_at": datetime.now(UTC)})
        self.engine.apply(event.model_copy(update={"pick": pick}))
        self.last_sale = LastSale(
            name=sale.player.name,
            team=self._names(winner),
            price=price,
            your_bid=yours,
        )
        self.sale, self.phase = None, None
        self._advance_turn()  # the next seat puts a player up, as in a real room
        self.out.append(PickMade(pick=pick))

    def _my_slot(self) -> int:
        return next(
            s for s, m in self.context.slot_to_manager_id.items() if m == self.me.platform_id
        )

    def _show(self, sale: Sale | None, *, choosing: int | None = None) -> None:
        """Tell the panel who is on the block (nobody: ``None``, and with it, the slot
        of the seat whose turn it is to put a player up, when it is the person's)."""
        at = datetime.now(UTC)
        if sale is None:
            self.out.append(AuctionBlockChanged(block=None, at=at, nominating_slot=choosing))
            return
        slot = next(s for s, m in self.context.slot_to_manager_id.items() if m == sale.nominator)
        block = AuctionBlockChanged(
            at=at,
            block=AuctionBlock(
                platform_id=sale.player.platform_id,
                player_key=sale.player.player_key,
                bid=MIN_AUCTION_BID,
                bidder_slot=slot,
                nominator_slot=slot,
            ),
        )
        self.out.append(block)


__all__ = ["AuctionRoom", "AuctionTurnError", "AuctionView", "LastSale"]
