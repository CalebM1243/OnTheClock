"""Simulated auctions with the live auction advice in one seat (or every seat).

The advice seat bids as a person following the panel would: up to the advice's most
to bid on the player up for sale, if he is among the options the panel is sent, and
nothing on anyone else. It nominates the advice's first player to nominate (one the
room will pay more for than he is worth to the team), else the player worth most to it.

The other seats bid as a room does: each values the player at the room's price
(:func:`room_prices`, the same price model the advice uses) times a random factor of
its own, and only bids on a player its roster has a use for (the auto-draft guard rails
of the backtest's :class:`AdpDrafter`: kickers and defenses only for the last spots).
They nominate the best player by draft position that fits their roster.

A sale goes to the highest bid at $1 over the second highest (an open auction stops
there), never more than the winner would pay; the nominator opens at $1, so every
nominated player is sold. Ties go to the nominator, then to the next seat in order.
"""

from __future__ import annotations

import math
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np

from ontheclock.backtest.replay import player_key
from ontheclock.backtest.strategies import position_caps
from ontheclock.domain.enums import Platform, Position
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DraftContext, DraftPick, PlayerRef, RosterRequirements
from ontheclock.engine import DraftEngine
from ontheclock.engine.lineup import fill_lineup
from ontheclock.engine.state import MIN_AUCTION_BID, TeamState
from ontheclock.recommend.auction import AuctionAdvice, money_shares, per_spot, price_decay
from ontheclock.recommend.live import advise_draft
from ontheclock.recommend.team import Asset
from ontheclock.sanity.leagues import manager_id
from ontheclock.sanity.simulate import DraftResult, SeatResult, World

SHOWN = 30
"""The options the panel is sent: the channel's default ``advice_top``. A player past
them has no worth on the person's screen, so the advice seat does not bid on him."""
VALUE_SPREAD = 0.25
"""How far an opponent's value of a player strays from the room's price: the sd of a
log-normal factor (about a quarter either way)."""
LATE_ONLY = (Position.K, Position.DEF)
_SEEN = datetime(2000, 1, 1, tzinfo=UTC)


@dataclass
class _Sale:
    """One player up for sale: who nominated him and what each seat would pay."""

    player: PlayerRef
    nominator: str
    bids: dict[str, int]


def room_prices(
    available: Sequence[PlayerRef],
    teams: Sequence[TeamState],
    adp: Mapping[str, float],
    pool: int,
    roster: RosterRequirements | None = None,
) -> dict[str, float]:
    """What the room pays for each unsold player, by platform id: $1 plus his share of
    every team's spare money (:func:`~ontheclock.recommend.auction.money_shares`, at the
    decay for the league's ``roster``). A player on no ADP list goes for $1."""
    assets = [
        Asset(player_id=p.player_key, name=p.name, position=p.position, points=0.0)
        for p in available
    ]
    shares = money_shares(assets, adp, pool, price_decay(roster))
    money = per_spot(teams) * sum(team.roster_spots_left for team in teams)
    return {
        p.platform_id: MIN_AUCTION_BID + money * shares.get(p.player_key, 0.0) for p in available
    }


def fits(context: DraftContext, team: TeamState, position: Position | None) -> bool:
    """Whether a room's seat has a use for a player of ``position``: the backtest's
    auto-draft guard rails (position caps; only open starting slots once the spots left
    are needed for them; kickers and defenses only for the last spots)."""
    if position is None or team.roster_spots_left == 0:
        return False
    held = [entry.player.position for entry in team.entries]
    counts = Counter(held)
    roster = context.roster
    if counts[position] >= position_caps(roster).get(position, roster.size):
        return False
    fill = fill_lineup(roster, held)
    if team.roster_spots_left <= fill.open_starters:
        return fill.open_starting_slots_for(position) > 0
    if position in LATE_ONLY:
        late_open = sum(fill.open_dedicated_slots_for(p) for p in LATE_ONLY)
        return team.roster_spots_left <= late_open
    return True


def run_auction(
    world: World,
    *,
    seed: int,
    advice_seats: Sequence[int],
    deadline: float | None = None,
) -> DraftResult:
    """One whole auction. ``advice_seats``: the board columns the advice bids for
    (1-based). ``deadline``: a ``time.monotonic()`` past which it stops with an error."""
    league = world.league
    if not league.auction:
        raise ValueError("the league is not an auction")
    if not advice_seats or any(not 1 <= s <= league.teams for s in advice_seats):
        raise ValueError("advice seats must be board columns")
    started = time.monotonic()
    rng = np.random.default_rng(seed)
    context = league.context(f"sanity-{league.name}-{seed}")
    engine = DraftEngine(context, player_pool=world.players.values())
    adp = {player_key(e.player_id): e.adp for e in world.adp.entries}
    by_adp = sorted(
        world.players.values(), key=lambda p: (adp.get(p.player_key, math.inf), p.platform_id)
    )
    seats = {seat: SeatResult(seat=seat) for seat in advice_seats}
    order = [manager_id(slot) for slot in range(1, league.teams + 1)]
    advised = {manager_id(seat): seat for seat in advice_seats}
    pool = league.teams * context.roster.size
    turn = 0
    while True:
        teams = {team.manager_id: team for team in engine.snapshot().teams}
        if not any(team.roster_spots_left for team in teams.values()):
            break
        if deadline is not None and time.monotonic() > deadline:
            for result in seats.values():
                result.error = result.error or "timed out"
            break
        nominator, turn = _next_nominator(order, teams, turn)
        taken = engine.taken_player_keys()
        available = [p for p in by_adp if p.player_key not in taken]
        if not available:
            for result in seats.values():
                result.error = result.error or "the players ran out before the rosters filled"
            break
        sheets = {
            manager: _advice(world, engine, manager, adp, seats[seat])
            for manager, seat in advised.items()
            if teams[manager].roster_spots_left
        }
        sale = _sale(context, teams, available, nominator, sheets, adp, pool, rng)
        winner, price = hammer(sale, order)
        sold = len(engine.picks) + 1
        engine.apply(sale_event(context, sold, winner, sale.player, price))
        if winner in advised:
            result = seats[advised[winner]]
            result.picks.append((math.ceil(sold / league.teams), sale.player))
            result.paid[sale.player.platform_id] = price
    for seat in seats.values():
        seat.money_left = engine.team(manager_id(seat.seat)).budget_left
    return DraftResult(
        league=league,
        seed=seed,
        seats=seats,
        seconds=time.monotonic() - started,
        odds_used=False,
    )


def _next_nominator(
    order: Sequence[str], teams: Mapping[str, TeamState], turn: int
) -> tuple[str, int]:
    """The next seat in order, from ``turn``, with a spot left; and the turn after it."""
    for step in range(len(order)):
        manager = order[(turn + step) % len(order)]
        if teams[manager].roster_spots_left:
            return manager, (turn + step + 1) % len(order)
    raise LookupError("every roster is full")


def _advice(
    world: World, engine: DraftEngine, manager: str, adp: Mapping[str, float], result: SeatResult
) -> AuctionAdvice | None:
    """The auction advice the seat's panel shows (its first :data:`SHOWN` options), or
    ``None`` if the advice failed (recorded on the seat's result)."""
    try:
        advice = advise_draft(engine, manager, world.baselines, settings=world.settings, adp=adp)
    except Exception as error:
        result.error = (
            result.error or f"sale {len(engine.picks) + 1}: {type(error).__name__}: {error}"
        )
        return None
    sheet = advice.auction
    if sheet is None:
        result.error = result.error or f"sale {len(engine.picks) + 1}: no auction advice"
        return None
    return sheet.model_copy(update={"options": sheet.options[:SHOWN]})


def _sale(
    context: DraftContext,
    teams: Mapping[str, TeamState],
    available: Sequence[PlayerRef],
    nominator: str,
    sheets: Mapping[str, AuctionAdvice | None],
    adp: Mapping[str, float],
    pool: int,
    rng: np.random.Generator,
) -> _Sale:
    """Who is put up, and every seat's most for him."""
    player = _nominate(
        context, teams[nominator], available, sheets.get(nominator), nominator in sheets
    )
    price = room_prices(available, list(teams.values()), adp, pool, context.roster)[
        player.platform_id
    ]
    bids: dict[str, int] = {}
    for manager, team in teams.items():
        if not team.roster_spots_left or not team.max_bid:
            continue
        if manager in sheets:
            most = _advice_bid(sheets[manager], player)
        elif fits(context, team, player.position):
            most = round(price * math.exp(rng.normal(0.0, VALUE_SPREAD)))
        else:
            most = 0
        if manager == nominator:
            most = max(most, MIN_AUCTION_BID)  # the opening bid
        most = min(most, team.max_bid)
        if most >= MIN_AUCTION_BID:
            bids[manager] = most
    return _Sale(player=player, nominator=nominator, bids=bids)


def _nominate(
    context: DraftContext,
    team: TeamState,
    available: Sequence[PlayerRef],
    sheet: AuctionAdvice | None,
    advised: bool,
) -> PlayerRef:
    """The advice seat puts up the advice's first player to nominate, else the one worth
    most to it; a room seat the best by draft position that fits its roster."""
    left = {p.player_key: p for p in available}
    if advised and sheet is not None:
        for option in (*sheet.nominate, *sheet.options):
            if option.player_id in left:
                return left[option.player_id]
    for player in available:
        if fits(context, team, player.position):
            return player
    return available[0]


def _advice_bid(sheet: AuctionAdvice | None, player: PlayerRef) -> int:
    """The most the panel says to bid on ``player``: 0 if he is not on it."""
    if sheet is None:
        return 0
    for option in sheet.options:
        if option.player_id == player.player_key:
            return option.bid_up_to
    return 0


def hammer(sale: _Sale, order: Sequence[str]) -> tuple[str, int]:
    """Who buys the player and for how much: the highest bid, at $1 over the second
    (never over the winner's own most). Ties go to the nominator, then in seat order
    after him."""
    start = order.index(sale.nominator)
    seat_rank = {manager: (i - start) % len(order) for i, manager in enumerate(order)}
    ranked = sorted(sale.bids.items(), key=lambda bid: (-bid[1], seat_rank[bid[0]]))
    if not ranked:
        raise LookupError("nobody bid, not even the nominator")
    winner, most = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0
    return winner, max(MIN_AUCTION_BID, min(most, second + 1))


def sale_event(
    context: DraftContext, sold: int, winner: str, player: PlayerRef, price: int
) -> PickMade:
    """The event of ``winner`` buying ``player`` for ``price`` as the ``sold``-th sale."""
    teams = context.settings.teams
    slot = next(s for s, m in context.slot_to_manager_id.items() if m == winner)
    return PickMade(
        pick=DraftPick(
            platform=Platform.SLEEPER,
            draft_id=context.draft_id,
            pick_no=sold,
            round=(sold - 1) // teams + 1,
            round_pick=(sold - 1) % teams + 1,
            draft_slot=slot,
            manager=context.manager(winner),
            player=player,
            auction_amount=price,
            observed_at=_SEEN,
        )
    )
