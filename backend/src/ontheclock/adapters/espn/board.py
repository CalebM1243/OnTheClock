"""ESPN draft-room frames as the board's picks, numbered.

ESPN's ``SELECTED`` line names the team and the player but not the pick number, so the
number comes from the order the lines arrive in and the board's own order (who owns
which pick). :class:`PickTracker` is a plain object: frames go in, domain events come
out, and it does no I/O. The rules:

* **A player is drafted once.** ESPN replays the draft to a browser that reconnects,
  so the same ``SELECTED`` line can arrive again; a player already on the board is
  ignored, and the first arrival fixes his pick number.
* **The next pick is the board's next empty pick after the last one heard.** If that
  pick belongs to another team, a line was missed (the socket dropped): the pick goes
  to this team's next pick within a round, and the picks skipped are reported as
  missing (``SourceDegraded``) until a replay or an ``INIT`` fills them.
* **A missing pick is filled first.** After a reconnect the replay arrives from pick
  1: the line for a missing pick fills it, before anything is placed further on.
* **INIT is the room's own record.** Its picks fill missing ones and correct ones we
  placed differently (``PicksInvalidated`` from the first difference, then the picks
  again). Picks after the end of an INIT are never removed on its word alone: a
  table we failed to read to the end looks the same as a short one.
* **INIT's whole board is the room's order.** A real room's INIT lists every pick of
  the board, made or not, with the team that owns it. When it reads cleanly and covers
  the whole board, it replaces the order worked out from the league's settings (a new
  ``ContextLoaded``): that is how traded picks, an order set only when the draft starts,
  and ESPN's keeper rounds (which do not snake, see ESPN's "Keeper Leagues" help page)
  are followed. Differences from the snake are kept as traded picks.
* **Kept players are not picks anyone made.** In that board, a player at a pick after
  the first empty one was placed before the draft: a keeper. Before the draft has
  started, every player on it is one.
* **No order yet** (the league was read before ESPN set it): once the first round's
  picks are on the board, made by as many different teams as the league has, their
  order is the board's columns.
* **The room can undo several picks, or reset.** One pick (the clock goes back to the
  team that made our latest) is dropped at once. Further back, two signs must agree
  before anything is removed (see :meth:`_back_several`, :meth:`_rewind_to_init`); a
  sign alone never removes a pick, and when they disagree the board is left as it is.
  What a real room sends on an undo has never been recorded (#244): these are the
  plausible lines, not ESPN's.
* **Auctions** have no pick order: picks are numbered in the order they are won. A
  sale is a ``SOLD`` line, which carries the price; a keeper's price comes from the
  league (``bidAmount``). ``NOMINATION`` and ``BID`` lines say who is up for bids
  (:class:`~ontheclock.domain.events.AuctionBlockChanged`, which is not part of the
  board). The board is full once every roster spot is sold.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import count, islice

from ontheclock.adapters.espn.frames import (
    Autodraft,
    Bid,
    BoardPick,
    Clock,
    Frame,
    Ignored,
    Init,
    InitPick,
    Nomination,
    Selected,
    Selecting,
    Sold,
    State,
    Unknown,
)
from ontheclock.adapters.espn.players import PlayerResolver, SleeperIndex
from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Platform
from ontheclock.domain.events import (
    AuctionBlock,
    AuctionBlockChanged,
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from ontheclock.domain.models import DraftContext, DraftPick, Manager, TradedPick

log = logging.getLogger(__name__)

MAX_UNKNOWN_KINDS = 32

RECENT_LINES = 16
"""How many recent ``SELECTING`` / ``SELECTED`` lines are kept to spot an undo."""

UNDO_SECONDS_PER_PICK = 5
"""Lines lost for more than a round read exactly like the room going back, since a snake
repeats every two rounds. A loss that long takes time: the clock lines of an undo are
believed only if they follow the clock line for our next pick in less than a round of
picks at this pace. A slower undo waits for the room's list."""

REPEAT_WINDOW = timedelta(seconds=3)
"""A bid line this soon after a sale is the room repeating itself, not the sale undone."""

MAX_BLOCK_ID_CHARS = 12
"""The longest player id a block carries (``AuctionBlock.platform_id``)."""

AUCTION_BID_PHASE = 2
"""``CLOCK 2 <millis> <team> <player> <bid>``: an auction's bid clock."""

SNAKE_CLOCK_PHASE = 6
"""``CLOCK 6 <millis> <team>``: a snake's pick clock, sent every few seconds."""

CLOCK_SLACK = timedelta(seconds=3)
"""A pick clock that puts the start of the turn this much before the last pick's time, or
less, is the time a line takes to arrive, not news."""

AUCTION_NOMINATE_PHASE = 1
"""``CLOCK 1 <millis> <team>``: an auction's nomination clock, with the team choosing."""


@dataclass
class FrameStats:
    """What the tracker has seen, for the feed's status and for spotting a protocol
    change (a new command shows up in ``unknown``)."""

    frames: int = 0
    picks: int = 0
    duplicates: int = 0
    inits: int = 0
    untyped_inits: int = 0
    """INITs of a known league with no record typed as a pick: read with the older,
    looser search. More than zero means ESPN's layout may have changed."""
    unknown: dict[str, int] = field(default_factory=dict)
    refused: int = 0
    """Lines that carry account data and should never have been sent (``TOKEN``...)."""
    boards: int = 0
    """INITs whose whole board was read (the room's own pick order)."""
    order_changes: int = 0
    """Times the board's order replaced the one we had (a ``ContextLoaded``)."""
    sales: int = 0
    """Auction sales read (``SOLD``); each is also counted in ``picks``."""
    bids: int = 0


@dataclass(frozen=True, slots=True)
class Clocked:
    """Who is on the clock, as the room last said."""

    team_id: int
    millis: int | None
    observed_at: datetime


@dataclass(frozen=True, slots=True)
class _Line:
    """One recent snake line: a clock line (``player`` is ``None``) or a pick."""

    team: int
    player: int | None
    exact: bool
    """Every pick before it was numbered without a gap or a fill."""
    at: datetime
    latest: int
    """Our latest live pick when the line came."""


class PickTracker:
    """The board of one ESPN draft, built from its frames."""

    def __init__(self, context: DraftContext, players: PlayerResolver) -> None:
        if context.platform is not Platform.ESPN:
            raise ValueError("an ESPN board needs an ESPN draft context")
        self.context = context
        self.players = players
        self.picks: dict[int, DraftPick] = {}
        self._pick_of_player: dict[str, int] = {}
        self._undone: DraftPick | None = None
        """The pick the last clock-back dropped, until the room's next lines confirm the undo."""
        self._replacement: int | None = None
        """The number the pick after that undo landed at, awaiting the next clock line."""
        self._cursor = 0
        """The highest pick number placed from a live line (not from INIT)."""
        self.status = context.status
        self.clock: Clocked | None = None
        self.autodraft: dict[int, bool] = {}
        self.nominator: int | None = None
        """Auction: the team that put the player up (or is choosing whom to)."""
        self.block: AuctionBlock | None = None
        """Auction: who is up for bids, as the room last said."""
        self.choosing: int | None = None
        """Auction, with nobody up: the column of the team the room last said is choosing
        whom to put up; ``None`` once a sale (or a bid) moves it on, until the next line."""
        self.stats = FrameStats()
        self._missing_reported: tuple[int, ...] = ()
        self._lines: list[_Line] = []
        """Recent snake lines, oldest first."""
        self._exact = True
        """Picks so far were each the board's next empty pick: the numbers can be trusted.
        A pick that skipped one (a lost line) or filled one is not that, nor is a board
        whose list could not be read, until a list that reaches our latest pick fills it."""
        self._rewind: int | None = None
        """The first empty pick of the room's last list when it is before our latest pick:
        a clock line for that pick's owner then says the room went back to it."""

    # ----------------------------------------------------------------- queries

    @property
    def total_picks(self) -> int | None:
        settings = self.context.settings
        return None if settings.draft_type is DraftType.AUCTION else settings.total_picks

    def missing(self) -> tuple[int, ...]:
        """Empty picks before the last one heard: lines we never got."""
        return tuple(n for n in range(1, self._cursor) if n not in self.picks)

    @property
    def complete(self) -> bool:
        """Every pick made; in an auction, every roster spot sold (keepers count)."""
        total = self.total_picks
        if total is None:
            total = self.context.settings.total_picks
        return len(self.picks) >= total

    # ----------------------------------------------------------------- applying

    def apply(self, frame: Frame, observed_at: datetime) -> list[DraftEvent]:
        """The events one frame causes (often none). Never raises for any frame."""
        self.stats.frames += 1
        events: list[DraftEvent] = []
        match frame:
            case Selected():
                self._log(frame.team_id, frame.player_id, observed_at)
                events += self._selected(frame.team_id, frame.player_id, observed_at)
            case Sold() | Nomination() | Bid():
                events += self._auction_frame(frame, observed_at)
            case Init():
                self._undone = self._replacement = None
                self._lines.clear()
                self._count_init(frame)
                events += self._init_frame(frame, observed_at)
            case Selecting():
                events += self._confirm_undo(frame.team_id)
                events += self._rewind_to_init(frame.team_id, observed_at)
                events += self._clock_back(frame.team_id)
                self._log(frame.team_id, None, observed_at)
                events += self._back_several(observed_at)
                self.clock = Clocked(frame.team_id, frame.millis, observed_at)
                events += self.drafting()
            case State():
                if frame.value == 1:
                    events += self.drafting()
            case Autodraft():
                self.autodraft[frame.team_id] = frame.on
            case Clock():
                events += self._bid_clock(frame, observed_at)
                events += self._turn_began(frame, observed_at)
            case Ignored():
                if frame.command in ("TOKEN", "JOINED", "LEFT"):
                    self.stats.refused += 1
            case Unknown():
                unknown = self.stats.unknown
                if frame.command in unknown or len(unknown) < MAX_UNKNOWN_KINDS:
                    unknown[frame.command] = unknown.get(frame.command, 0) + 1
        events += self._learn_order()
        events += self._gaps()
        if self.complete and self.status is not DraftStatus.COMPLETE:
            events.append(self._status(DraftStatus.COMPLETE))
        return events

    def _status(self, status: DraftStatus) -> StatusChanged:
        previous, self.status = self.status, status
        return StatusChanged(previous=previous, current=status)

    def drafting(self) -> list[DraftEvent]:
        """The draft is under way (a pick or a clock was heard)."""
        if self.status in (DraftStatus.PRE_DRAFT, DraftStatus.PAUSED):
            return [self._status(DraftStatus.DRAFTING)]
        return []

    def _gaps(self) -> list[DraftEvent]:
        missing = self.missing()
        if missing == self._missing_reported:
            return []
        self._missing_reported = missing
        if not missing:
            return [SourceRecovered()]
        shown = ", ".join(str(n) for n in missing[:5]) + ("..." if len(missing) > 5 else "")
        return [
            SourceDegraded(
                consecutive_failures=len(missing),
                message=f"missing pick{'s' if len(missing) > 1 else ''} {shown}: "
                "the draft room's next update should fill "
                f"{'them' if len(missing) > 1 else 'it'}",
            )
        ]

    # --------------------------------------------------------------- matching

    def rematch(self, index: SleeperIndex, observed_at: datetime) -> list[DraftEvent]:
        """Sleeper's player list has arrived: match the board's players again. Every pick
        keeps its number; one whose new match is a player already at another pick keeps
        what it had."""
        self.players.use(index)
        events: list[DraftEvent] = []
        for pick_no in sorted(self.picks):
            pick = self.picks[pick_no]
            player = self.players.resolve(int(pick.player.platform_id))
            if player == pick.player or (
                player.player_key != pick.player.player_key
                and player.player_key in self._pick_of_player
            ):
                continue
            matched = pick.model_copy(update={"player": player})
            self._store(matched)
            events.append(PickMade(pick=matched))
        return events + self._rematch_block(observed_at)

    def _rematch_block(self, observed_at: datetime) -> list[DraftEvent]:
        block = self.block
        if block is None or not block.player_key.startswith("espn:"):
            return []
        player = self.players.resolve(int(block.player_key.removeprefix("espn:")))
        shown = player.player_key.removeprefix("sleeper:")
        if len(shown) > MAX_BLOCK_ID_CHARS:
            return []
        updated = block.model_copy(update={"platform_id": shown, "player_key": player.player_key})
        return self._set_block(updated, observed_at)

    # ------------------------------------------------------------------ picks

    def _owner(self, pick_no: int) -> str | None:
        if not self.context.has_pick_order:
            return None
        if pick_no > self.context.settings.total_picks:
            return None
        return self.context.owner_of_pick(pick_no)

    def _manager(self, team_id: int) -> Manager:
        try:
            return self.context.manager(str(team_id))
        except KeyError:
            return Manager(platform_id=str(team_id), team_name=f"Team {team_id}")

    def _place(self, team_id: int) -> int | None:
        """The pick number for a live ``SELECTED`` by ``team_id``."""
        total = self.total_picks
        team = str(team_id)
        if total is None:  # auction: in the order won
            return max(self.picks, default=0) + 1
        # A pick we missed and this team owns: the replay after a reconnect.
        for pick_no in self.missing():
            if self._owner(pick_no) == team:
                return pick_no
        candidates = [n for n in range(self._cursor + 1, total + 1) if n not in self.picks]
        if not candidates:
            return None
        if not self.context.has_pick_order:
            return candidates[0]
        look_ahead = self.context.settings.teams
        for pick_no in candidates[:look_ahead]:
            if self._owner(pick_no) == team:
                return pick_no
        # Not this team's turn anywhere near here: trust the order the room sent it in.
        return candidates[0]

    # ---------------------------------------------------------------- auctions

    def _auction_frame(
        self, frame: Sold | Nomination | Bid, observed_at: datetime
    ) -> list[DraftEvent]:
        match frame:
            case Sold():
                return self._sold(frame, observed_at)
            case Nomination():
                self.nominator = frame.team_id
                choosing = self._manager(frame.team_id).draft_slot
                return self.drafting() + self._set_block(None, observed_at, choosing)
            case Bid():
                self.stats.bids += 1
                undone = self._sale_undone(frame.player_id, observed_at)
                if self._sold_already(frame.player_id):
                    return self.drafting()
                block = self._block_of(frame, observed_at)
                return undone + self.drafting() + self._set_block(block, observed_at)

    def _sold(self, frame: Sold, observed_at: datetime) -> list[DraftEvent]:
        events = self._resale(frame, observed_at)
        events += self._selected(frame.team_id, frame.player_id, observed_at, price=frame.price)
        if events:
            self.stats.sales += 1
        return events + self._set_block(None, observed_at)

    def _drop_sale(self, number: int) -> list[DraftEvent]:
        """Take the sale at ``number`` off the board; later sales move up to close the gap
        (picks are numbered in the order won)."""
        sold = {n: p for n, p in self.picks.items() if n >= number and not p.is_keeper}
        for n in sold:
            self._pick_of_player.pop(self.picks.pop(n).player.player_key, None)
        events: list[DraftEvent] = [PicksInvalidated(from_pick_no=number)]
        for n, old in sorted(sold.items()):
            if n == number:
                continue
            moved = self._pick(
                next(free for free in count(number) if free not in self.picks),
                int(old.manager.platform_id),
                int(old.player.platform_id),
                old.observed_at,
                price=old.auction_amount,
            )
            self._store(moved)
            events.append(PickMade(pick=moved))
        self._cursor = max(self.picks, default=0)
        self.stats.picks = len(self.picks)
        return events + self._reopen()

    def _reopen(self) -> list[DraftEvent]:
        """A draft that had every pick is not complete any more."""
        if self.status is DraftStatus.COMPLETE and not self.complete:
            return [self._status(DraftStatus.DRAFTING)]
        return []

    def _resale(self, frame: Sold, observed_at: datetime) -> list[DraftEvent]:
        """A player already sold, sold again to another team or for another price: the
        room undid the first sale. Replace it (later sales keep their order, the new one
        is last). The same sale again (a replay) is not news."""
        number = self._pick_of_player.get(self.players.resolve(frame.player_id).player_key)
        old = None if number is None else self.picks.get(number)
        if old is None or old.is_keeper:
            return []
        same_team = old.manager.platform_id == str(frame.team_id)
        if same_team and old.auction_amount in (None, frame.price):
            return []
        return self._drop_sale(old.pick_no)

    def _sale_undone(self, player_id: int, observed_at: datetime) -> list[DraftEvent]:
        """Bidding on a player we have as sold: the room undid that sale. Only our latest
        sale counts (a replay after a reconnect sends the bids of earlier sales again),
        and a line right after the sale is the room repeating itself."""
        if self.context.settings.draft_type is not DraftType.AUCTION:
            return []
        number = self._pick_of_player.get(self.players.resolve(player_id).player_key)
        pick = None if number is None else self.picks.get(number)
        if pick is None or pick.is_keeper or number != max(self.picks):
            return []
        if observed_at - pick.observed_at < REPEAT_WINDOW:
            return []
        return self._drop_sale(number)

    def _sold_already(self, player_id: int) -> bool:
        """A late bid clock tick or bid for a player already won (lines reordered, or
        resent after a restart) must not put him back on the block."""
        return self.players.resolve(player_id).player_key in self._pick_of_player

    def _block_of(self, frame: Bid, observed_at: datetime) -> AuctionBlock | None:
        """The block a bid leaves, or ``None`` (nobody known to be up) for a player
        whose id the clients can't be given whole."""
        player = self.players.resolve(frame.player_id)
        # The clients find a player by Sleeper id (or by the whole key for a player
        # with no Sleeper match).
        sleeper = player.player_key.removeprefix("sleeper:")
        shown = sleeper if sleeper != player.player_key else player.player_key
        if len(shown) > MAX_BLOCK_ID_CHARS:
            return None
        nominator = None if self.nominator is None else self._manager(self.nominator).draft_slot
        ends_at = (
            None
            if frame.millis_left is None
            else observed_at + timedelta(milliseconds=frame.millis_left)
        )
        return AuctionBlock(
            platform_id=shown,
            player_key=player.player_key,
            bid=frame.amount,
            bidder_slot=self._manager(frame.team_id).draft_slot,
            nominator_slot=nominator,
            ends_at=ends_at,
        )

    def _bid_clock(self, frame: Clock, observed_at: datetime) -> list[DraftEvent]:
        """An auction's bid clock names the high bid too: after a reload it is the
        first word on the block (a ``BID`` comes only with the next bid). Its nomination
        clock names the team choosing, with nobody up: after a reload during that turn the
        room says so again at once, where a ``NOMINATION`` comes only with the next one."""
        if (
            frame.phase == AUCTION_NOMINATE_PHASE
            and frame.team_id is not None
            and self.block is None
            and self.status is DraftStatus.DRAFTING
        ):
            choosing = self._manager(frame.team_id).draft_slot
            return self._set_block(None, observed_at, choosing)
        if (
            frame.phase != AUCTION_BID_PHASE
            or frame.team_id is None
            or frame.player_id is None
            or frame.amount is None
            or self.status is not DraftStatus.DRAFTING
        ):
            return []
        undone = self._sale_undone(frame.player_id, observed_at)
        if self._sold_already(frame.player_id):
            return undone
        bid = Bid(frame.team_id, frame.player_id, frame.amount, frame.millis)
        return undone + self._set_block(self._block_of(bid, observed_at), observed_at)

    def _turn_began(self, frame: Clock, observed_at: datetime) -> list[DraftEvent]:
        """A snake's pick clock says how long the turn has run. A board read after a
        reload or a restart dates the last pick to when it was read, so its countdown
        would start again from full time: date that pick to when this turn began, as its
        ``picked_at``. Only a turn that began well before the pick's time changes it, so
        a pick heard live is never sent again."""
        timer = self.context.settings.pick_timer_seconds
        if (
            frame.phase != SNAKE_CLOCK_PHASE
            or frame.team_id is None
            or frame.millis is None
            or not timer
            or not 0 <= frame.millis <= timer * 1000
            or self.context.settings.draft_type is DraftType.AUCTION
            or not self._owns_next_empty(self._cursor, frame.team_id)
        ):
            return []
        last = next(
            (
                self.picks[n]
                for n in sorted(self.picks, reverse=True)
                if not self.picks[n].is_keeper
            ),
            None,
        )
        if last is None:
            return []
        began = observed_at - timedelta(milliseconds=timer * 1000 - frame.millis)
        if (last.picked_at or last.observed_at) - began <= CLOCK_SLACK:
            return []
        dated = last.model_copy(update={"picked_at": began})
        self._store(dated)
        return [PickMade(pick=dated)]

    def _set_block(
        self, block: AuctionBlock | None, observed_at: datetime, choosing: int | None = None
    ) -> list[DraftEvent]:
        choosing = None if block is not None else choosing
        if self.context.settings.draft_type is not DraftType.AUCTION or (
            _same_block(block, self.block) and choosing == self.choosing
        ):
            return []
        self.block, self.choosing = block, choosing
        return [AuctionBlockChanged(block=block, at=observed_at, nominating_slot=choosing)]

    # ------------------------------------------------------------------ picks

    def _selected(
        self, team_id: int, player_id: int, observed_at: datetime, *, price: int | None = None
    ) -> list[DraftEvent]:
        player = self.players.resolve(player_id)
        if player.player_key in self._pick_of_player or any(
            p.player.platform_id == player.platform_id for p in self.picks.values()
        ):
            self.stats.duplicates += 1
            return []
        events: list[DraftEvent] = []
        pick_no = self._place(team_id)
        if pick_no is None:
            log.warning("draft %s: a pick past the end of the board", self.context.draft_id)
            return []
        if self.total_picks is not None and pick_no != self._next_empty(self._cursor):
            self._exact = False
        self._cursor = max(self._cursor, pick_no)
        pick = self._pick(pick_no, team_id, player_id, observed_at, price=price)
        self._store(pick)
        self.stats.picks += 1
        self._watch_replacement(pick)
        events += self.drafting()
        events.append(PickMade(pick=pick))
        return events

    def _watch_replacement(self, pick: DraftPick) -> None:
        """After a clock-back dropped a pick, the next pick is its replacement (the next
        clock line then says whether it was); any other pick ends the question."""
        undone = self._undone
        if undone is not None and self._replacement is None and (
            pick.pick_no == undone.pick_no and pick.manager == undone.manager
        ):  # fmt: skip
            self._replacement = pick.pick_no
        else:
            self._undone = self._replacement = None

    def _next_empty(self, after: int) -> int | None:
        total = self.total_picks
        if total is None:
            return None
        return next((n for n in range(after + 1, total + 1) if n not in self.picks), None)

    def _owns_next_empty(self, after: int, team_id: int) -> bool:
        following = self._next_empty(after)
        return following is not None and self._owner(following) == str(team_id)

    def _confirm_undo(self, team_id: int) -> list[DraftEvent]:
        """A clock line after a replacement. If the room undid a pick, the next clock line
        is for the owner of the next empty pick. The one other story is that the two lines
        between were missed and the "replacement" is the same team's later pick: that
        predicts a clock for the owner of the empty pick after that later turn, and only
        then is the dropped pick put back. Any other team leaves the board as it is, and
        the replacement's own team (a repeated or late line) is waited out."""
        undone, number = self._undone, self._replacement
        if undone is None or number is None:
            return []
        team = undone.manager.platform_id
        if team == str(team_id):
            return []
        self._undone = self._replacement = None
        following = self._next_empty(number)
        if following is None or self._owner(following) == str(team_id):
            return []
        replacement = self.picks.get(number)
        later = next(
            (
                n
                for n in range(number + 1, (self.total_picks or 0) + 1)
                if n not in self.picks and self._owner(n) == team
            ),
            None,
        )
        if replacement is None or later is None or not self._owns_next_empty(later, team_id):
            return []
        moved = self._pick(
            later,
            int(team),
            int(replacement.player.platform_id),
            replacement.observed_at,
        )
        self._store(undone)
        self._store(moved)
        self._cursor = later
        self.stats.picks = len(self.picks)
        return [
            PicksInvalidated(from_pick_no=number),
            PickMade(pick=undone),
            PickMade(pick=moved),
        ]

    def _log(self, team_id: int, player_id: int | None, observed_at: datetime) -> None:
        lines = self._lines
        lines.append(_Line(team_id, player_id, self._exact, observed_at, self._cursor))
        del lines[:-RECENT_LINES]

    def _number_of(self, player_id: int | None) -> int | None:
        if player_id is None:
            return None
        return self._pick_of_player.get(self.players.resolve(player_id).player_key)

    def _remove_from(self, number: int) -> list[DraftEvent]:
        """Take every pick from ``number`` on off a snake board (kept players stay)."""
        for n in [n for n in self.picks if n >= number and not self.picks[n].is_keeper]:
            self._pick_of_player.pop(self.picks.pop(n).player.player_key, None)
        self._cursor = number - 1
        self.stats.picks = len(self.picks)
        self._undone = self._replacement = None
        self._rewind = None
        self._exact = True  # everything below was listed or followed the board
        return [PicksInvalidated(from_pick_no=number)]

    def _live_picks(self, first: int) -> Iterator[int]:
        """Pick numbers from ``first`` on that the clock visits: not a kept player's."""
        for number in count(first):
            pick = self.picks.get(number)
            if pick is None or not pick.is_keeper:
                yield number

    def _turns_from(self, first: int, turns: int) -> tuple[str | None, ...]:
        """Who is on the clock for ``turns`` picks from ``first`` on (``None`` past the
        end of the draft)."""
        return tuple(self._owner(n) for n in islice(self._live_picks(first), turns))

    def _clock_jump(self) -> tuple[_Line, list[_Line]] | None:
        """The latest clock line for our next pick that was followed at once by another
        clock line, with no pick between them and too soon for a round of picks to have
        been lost (what an undo looks like, and lines lost for a round do not), and the
        lines since it, a clock line repeated at once counted once."""
        lines = self._lines
        round_time = timedelta(seconds=UNDO_SECONDS_PER_PICK * self.context.settings.teams)
        for i in range(len(lines) - 2, -1, -1):
            waiting, after = lines[i], lines[i + 1]
            if (
                waiting.player is None
                and after.player is None
                and after.at - waiting.at < round_time
                and self._owner(next(self._live_picks(waiting.latest + 1))) == str(waiting.team)
            ):
                since = [after]
                for line in lines[i + 2 :]:
                    if line.player is not None or (since[-1].team, since[-1].player) != (
                        line.team,
                        None,
                    ):
                        since.append(line)
                return waiting, since
        return None

    def _back_several(self, observed_at: datetime) -> list[DraftEvent]:
        """The clock went back more than one pick. The signs must agree: the room left our
        next pick for another clock line at once (see :meth:`_clock_jump`); since then at
        least three clock lines, each but the last with its pick, name the owners of as
        many picks in a row at or before the pick we had reached; and those picks are not
        on the board where those owners' picks are. Then everything from the first of them
        is removed and the picks heard since are placed again. Kept players are skipped, as
        the clock skips them. Anything less clean (a missing line, a board that already
        fits, lines that also fit the picks still to come, or numbers that could not be
        trusted when the clock left because a line had been lost) leaves the board as it
        is."""
        if self.total_picks is None or not self.context.has_pick_order:
            return []
        found = self._clock_jump()
        if found is None:
            return []
        jump, since = found
        clocks, picks = since[0::2], since[1::2]
        if (
            not jump.exact
            or len(since) < 5
            or len(since) % 2 == 0
            or any(line.player is not None for line in clocks)
            or any(
                p.player is None or p.team != c.team for c, p in zip(clocks, picks, strict=False)
            )
        ):
            return []
        numbers = [self._number_of(line.player) for line in picks]
        if any(number is None for number in numbers):
            return []
        teams = tuple(str(line.team) for line in clocks)
        latest = jump.latest
        ahead_of_us = islice(self._live_picks(latest + 1), self.context.settings.teams + 1)
        for ahead in ahead_of_us:
            owners = self._turns_from(ahead, len(teams))
            if all(o is None or o == t for o, t in zip(owners, teams, strict=True)):
                return []  # the clock lines fit the picks after our latest one
        start = next(
            (
                m
                for m in range(latest, 0, -1)
                if next(self._live_picks(m)) == m and self._turns_from(m, len(teams)) == teams
            ),
            None,
        )
        if start is None or start > (numbers[0] or 0):
            return []
        if numbers == list(islice(self._live_picks(start), len(numbers))):
            return []  # the picks are already where the clock says
        events = self._remove_from(start)
        self._lines = self._lines[-1:]
        for line in picks:
            events += self._selected(line.team, line.player or 0, observed_at)
        return events + self._reopen()

    def _rewind_to_init(self, team_id: int, observed_at: datetime) -> list[DraftEvent]:
        """After the room's list ended before our latest pick, the next clock line for the
        owner of its first empty pick (who is not due next on our board) says the room
        went back to it: remove from there. The list alone removes nothing; with no pick
        of ours that far back, or a clock line for anyone else, nothing changes."""
        number, self._rewind = self._rewind, None
        if number is None or self.total_picks is None:
            return []
        if self._owner(number) != str(team_id) or self._owns_next_empty(self._cursor, team_id):
            return []
        if not any(n >= number and not p.is_keeper for n, p in self.picks.items()):
            return []
        return self._remove_from(number) + self._reopen()

    def _last_by(self, team_id: int) -> DraftPick | None:
        """Our latest live pick, if this team made it (not a keeper, snake with known order)."""
        total = self.total_picks
        last = self.picks.get(self._cursor)
        if total is None or not self.context.has_pick_order or last is None or last.is_keeper:
            return None
        return last if last.manager.platform_id == str(team_id) else None

    def _undo_last(self, last: DraftPick) -> list[DraftEvent]:
        self.picks.pop(last.pick_no, None)
        self._pick_of_player.pop(last.player.player_key, None)
        self._cursor = last.pick_no - 1
        self.stats.picks = len(self.picks)
        self._undone, self._replacement = last, None
        return [PicksInvalidated(from_pick_no=last.pick_no)]

    def _clock_back(self, team_id: int) -> list[DraftEvent]:
        """The clock moved back to the team that made our latest pick, whose turn is not
        next: the room undid that pick."""
        last = self._last_by(team_id)
        before = self.clock
        if last is None or before is None or before.team_id == team_id:
            return []
        if self._owns_next_empty(self._cursor, team_id):
            return []
        return self._undo_last(last)

    def _pick(
        self,
        pick_no: int,
        team_id: int,
        player_id: int,
        observed_at: datetime,
        *,
        is_keeper: bool = False,
        price: int | None = None,
    ) -> DraftPick:
        context = self.context
        teams = context.settings.teams
        if context.settings.draft_type is DraftType.AUCTION or not context.has_pick_order:
            round_no, round_pick = (pick_no - 1) // teams + 1, (pick_no - 1) % teams + 1
            manager = self._manager(team_id)
            slot = manager.draft_slot or round_pick
        else:
            position = context.position_of(pick_no)
            round_no, round_pick, slot = position.round, position.round_pick, position.slot
            manager = self._manager(team_id)
            owner = self._owner(pick_no)
            if owner is not None and owner != manager.platform_id:
                log.warning(
                    "draft %s: pick %d is by team %s, the board says team %s",
                    context.draft_id, pick_no, manager.platform_id, owner,
                )  # fmt: skip
        return DraftPick(
            platform=Platform.ESPN,
            draft_id=context.draft_id,
            pick_no=pick_no,
            round=round_no,
            round_pick=round_pick,
            draft_slot=slot,
            manager=manager,
            player=self.players.resolve(player_id),
            is_keeper=is_keeper,
            auction_amount=price if context.settings.draft_type is DraftType.AUCTION else None,
            observed_at=observed_at,
        )

    def _store(self, pick: DraftPick) -> None:
        old = self.picks.get(pick.pick_no)
        if old is not None:
            self._pick_of_player.pop(old.player.player_key, None)
        self.picks[pick.pick_no] = pick
        self._pick_of_player[pick.player.player_key] = pick.pick_no

    def keepers(self, kept: Sequence[tuple[int, ...]], observed_at: datetime) -> list[DraftEvent]:
        """Kept players ESPN lists on the board before the draft: ``(pick number, team
        id, player id)``, and in an auction what the keeper costs as a fourth value."""
        events: list[DraftEvent] = []
        total = self.total_picks
        auction = self.context.settings.draft_type is DraftType.AUCTION
        for item in kept:
            pick_no, team_id, player_id = item[0], item[1], item[2]
            if pick_no < 1 or (total is not None and pick_no > total):
                continue
            if pick_no in self.picks:
                continue
            pick = self._pick(pick_no, team_id, player_id, observed_at, is_keeper=True)
            amount = item[3] if len(item) > 3 else None
            if auction and amount is not None and amount > 0:
                pick = pick.model_copy(update={"auction_amount": amount})
            self._add_unless_placed(pick, events)
        return events

    def _add_unless_placed(self, pick: DraftPick, events: list[DraftEvent]) -> None:
        """Store ``pick`` and report it, unless its player is on the board already."""
        if pick.player.player_key in self._pick_of_player:
            return
        self._store(pick)
        events.append(PickMade(pick=pick))

    # ------------------------------------------------------------------- INIT

    def _count_init(self, frame: Init) -> None:
        self.stats.inits += 1
        if frame.untyped:
            self.stats.untyped_inits += 1
            if self.stats.untyped_inits == 1:
                log.warning(
                    "draft %s: an INIT with no typed pick records (%d picks read "
                    "the older way); ESPN's layout may have changed",
                    self.context.draft_id,
                    len(frame.picks),
                )

    def _init_frame(self, frame: Init, observed_at: datetime) -> list[DraftEvent]:
        board = frame.board if self._whole_board(frame.board) else ()
        if not board:
            listed = {r.pick_no for r in frame.picks}
            if listed:  # a list we could not read looks like an empty one: it says nothing
                self._note_list_end(listed)
            elif any(not p.is_keeper for p in self.picks.values()):
                self._exact = False  # a list we should have had: picks may be missing
            events = self._init(frame.picks, observed_at)
            return events + self._under_way(bool(frame.picks))
        self.stats.boards += 1
        self._note_list_end({b.pick_no for b in board if b.player_id is not None})
        events = self._adopt_order(board)
        made = [(b.pick_no, b.team_id, b.player_id) for b in board if b.player_id is not None]
        if self.status is DraftStatus.PRE_DRAFT and self.context.league_kind is LeagueKind.KEEPER:
            # Nobody has picked yet: every player on the board was kept. (In a league
            # with no keepers, players there mean the draft has started after all.)
            return events + self.keepers(made, observed_at)
        first_empty = next((b.pick_no for b in board if b.player_id is None), None)
        events += self._init(frame.picks, observed_at)
        if first_empty is not None:
            events += self.keepers([m for m in made if m[0] > first_empty], observed_at)
        return events + self._under_way(bool(made))

    def _under_way(self, holds_picks: bool) -> list[DraftEvent]:
        """A browser that reconnects mid-draft gets the picks before any clock line: with
        no keepers, they say the draft has started. A pause or a finished draft stays."""
        if not holds_picks or self.status is not DraftStatus.PRE_DRAFT:
            return []
        if self.context.league_kind is LeagueKind.KEEPER:
            return []
        return self.drafting()

    def _note_list_end(self, listed: set[int]) -> None:
        """Remember where the room's list ends if that is before our latest pick. It ends
        at its first empty pick only if nothing but kept players comes after: a hole with
        picks behind it is a pick we could not read."""
        first_empty = next(n for n in count(1) if n not in listed)
        kept = all(n in self.picks and self.picks[n].is_keeper for n in listed if n > first_empty)
        past = any(n >= first_empty and not p.is_keeper for n, p in self.picks.items())
        ends = kept and past and self.total_picks is not None
        self._rewind = first_empty if ends else None

    def _whole_board(self, board: tuple[BoardPick, ...]) -> bool:
        total = self.total_picks
        return total is not None and len(board) == total

    def _adopt_order(self, board: tuple[BoardPick, ...]) -> list[DraftEvent]:
        """Take the board's owners as the draft's order, if they differ from ours."""
        context = self.context
        owners = [str(b.team_id) for b in board]
        known = {m.platform_id for m in context.managers}
        if any(owner not in known for owner in owners):
            return []
        teams = context.settings.teams
        slot_map = dict(context.slot_to_manager_id)
        if not slot_map:
            first = owners[:teams]
            if len(set(first)) != teams:
                return []  # a traded first-round pick: no way to tell the columns
            slot_map = {slot: owner for slot, owner in enumerate(first, start=1)}
        elif context.has_pick_order and all(
            context.owner_of_pick(n) == owner for n, owner in enumerate(owners, start=1)
        ):
            return []
        updated = _with_order(context, slot_map, owners)
        if updated is None or updated == context:
            return []
        self.context = updated
        self.stats.order_changes += 1
        return [ContextLoaded(context=updated)]

    def _learn_order(self) -> list[DraftEvent]:
        """With no order known, the first round's picks give it, once they are all in."""
        context = self.context
        if context.slot_to_manager_id or context.settings.draft_type is DraftType.AUCTION:
            return []
        teams = context.settings.teams
        first = [self.picks.get(n) for n in range(1, teams + 1)]
        if any(pick is None or pick.is_keeper for pick in first):
            return []
        owners = [pick.manager.platform_id for pick in first if pick is not None]
        known = {m.platform_id for m in context.managers}
        if len(set(owners)) != teams or not set(owners) <= known:
            return []
        updated = _with_order(context, dict(enumerate(owners, start=1)), None)
        if updated is None:
            return []
        self.context = updated
        self.stats.order_changes += 1
        return [ContextLoaded(context=updated)]

    def _init(self, picks: tuple[InitPick, ...], observed_at: datetime) -> list[DraftEvent]:
        total = self.total_picks
        auction = self.context.settings.draft_type is DraftType.AUCTION
        wanted: dict[int, tuple[int, int]] = {}
        prices: dict[int, int] = {}
        for record in picks:
            if total is not None and record.pick_no > total:
                break
            wanted[record.pick_no] = (record.team_id, record.player_id)
            if auction and record.price is not None and record.price > 0:
                prices[record.pick_no] = record.price
        if not wanted:
            return []
        events: list[DraftEvent] = []
        first_change = self._first_change(wanted, prices)
        # Fill what is missing ahead of any change (every pick, with none).
        for pick_no in sorted(wanted):
            if first_change is not None and pick_no >= first_change:
                break
            if pick_no in self.picks:
                continue
            team_id, player_id = wanted[pick_no]
            self._add_unless_placed(
                self._pick(pick_no, team_id, player_id, observed_at, price=prices.get(pick_no)),
                events,
            )
        if first_change is not None:
            later = {n: p for n, p in self.picks.items() if n >= first_change}
            self.picks = {n: p for n, p in self.picks.items() if n < first_change}
            self._pick_of_player = {p.player.player_key: n for n, p in self.picks.items()}
            events.append(PicksInvalidated(from_pick_no=first_change))
            # The picks INIT names, then any of ours past its end that are still free.
            for pick_no in sorted(n for n in wanted if n >= first_change):
                team_id, player_id = wanted[pick_no]
                self._add_unless_placed(
                    self._pick(pick_no, team_id, player_id, observed_at, price=prices.get(pick_no)),
                    events,
                )
            for pick_no, pick in sorted(later.items()):
                if pick_no not in wanted and pick_no not in self.picks:
                    self._add_unless_placed(pick, events)
        reaches = max(wanted) >= self._cursor
        self._cursor = max(self._cursor, max(wanted))
        self.stats.picks = len(self.picks)
        self._exact = self._exact or (reaches and not self.missing())
        return events

    def _first_change(
        self, wanted: dict[int, tuple[int, int]], prices: dict[int, int] | None = None
    ) -> int | None:
        """The first pick of ``wanted`` (pick number: team id, player id) that differs
        from the board, or (in an auction) whose price in ``prices`` does. A pick we
        never heard counts only if its player is placed at another pick: it shifts
        nothing, but that player must move to it."""
        prices = prices or {}
        for pick_no in sorted(wanted):
            team_id, player_id = wanted[pick_no]
            have = self.picks.get(pick_no)
            if have is None:
                if any(
                    p.player.platform_id == str(player_id) and n != pick_no
                    for n, p in self.picks.items()
                ):
                    return pick_no
            elif (
                have.player.platform_id != str(player_id)
                or have.manager.platform_id != str(team_id)
                or (pick_no in prices and have.auction_amount != prices[pick_no])
            ):
                return pick_no
        return None


BLOCK_CLOCK_SLACK = timedelta(seconds=2)
"""Bid clock ticks that move the end of bidding by less than this (the time a line
takes to arrive) are the same word on the block, not news."""


def _same_block(new: AuctionBlock | None, old: AuctionBlock | None) -> bool:
    if new is None or old is None:
        return new is old
    if new.model_copy(update={"ends_at": old.ends_at}) != old:
        return False
    if new.ends_at is None or old.ends_at is None:
        return new.ends_at is old.ends_at
    return abs(new.ends_at - old.ends_at) < BLOCK_CLOCK_SLACK


def _with_order(
    context: DraftContext, slot_map: dict[int, str], owners: list[str] | None
) -> DraftContext | None:
    """``context`` with these board columns and, if ``owners`` (the owner of every
    pick, in order) is given, the picks that differ from the columns' order as traded
    picks. ``None`` if that makes no valid context."""
    try:
        base = context.model_copy(
            update={
                "slot_to_manager_id": slot_map,
                "traded_picks": () if owners is not None else context.traded_picks,
                "managers": tuple(
                    m.model_copy(
                        update={
                            "draft_slot": next(
                                (s for s, o in slot_map.items() if o == m.platform_id), None
                            )
                        }
                    )
                    for m in context.managers
                ),
            }
        )
        if owners is None:
            return base
        traded: dict[tuple[int, str], str] = {}
        for pick_no, owner in enumerate(owners, start=1):
            position = base.position_of(pick_no)
            original = slot_map[position.slot]
            if owner != original:
                if traded.get((position.round, original), owner) != owner:
                    return None
                traded[(position.round, original)] = owner
        return base.model_copy(
            update={
                "traded_picks": tuple(
                    TradedPick(round=rnd, original_manager_id=original, owner_manager_id=owner)
                    for (rnd, original), owner in sorted(traded.items())
                )
            }
        )
    except ValueError:
        log.warning("draft %s: the room's board order could not be used", context.draft_id)
        return None
