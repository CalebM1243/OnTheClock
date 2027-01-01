"""Yahoo draft-room frames as the board's picks.

Unlike ESPN's lines, Yahoo's pick frames carry the pick number, so the board is a table
of numbered picks and the rules are short. :class:`YahooBoard` is a plain object: frames
go in, domain events come out, and it does no I/O.

* **A pick has one place.** ``0`` (one pick) and ``P`` (every pick so far) say the pick
  number, the player and the team. A pick the board holds the same way is ignored (a room
  replays the draft to a browser that reconnects, and a frame can arrive twice).
* **A difference is a correction.** A pick that differs from the one held, or a player
  that is held at another pick, is the room's word against ours: the board is rewound to
  the first difference (``PicksInvalidated``) and the room's picks are put back.
* **``P`` is the room's own record.** A pick we hold below its last that it doesn't list
  was undone. Picks after its end are never removed on its word alone: a list cut short
  looks the same as a short one.
* **``R`` is the order.** The team that owns every pick, in order. It settles the number
  of teams and rounds (the league's settings count only teams that have joined), the
  columns, and which picks were traded (a new ``ContextLoaded``). Team ids are not draft
  positions in a real league.
* **Undo and reset.** ``u`` takes pick *n* and everything after it off the board; ``r``
  empties it and returns the draft to "not started".
* **Gaps.** A pick missing before the last one heard is a frame we never got: the board
  says so (``SourceDegraded``) until a replay or a ``P`` fills it.
* **Finished.** The draft is complete when every pick is on the board. Yahoo's own
  "finished" status (``H``) alone doesn't end it: a board with picks missing is not done.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.yahoo.frames import (
    Autopick,
    Frame,
    OnClock,
    Order,
    Pick,
    PickRecord,
    Picks,
    Reset,
    Status,
    Tick,
    Undone,
    Unknown,
)
from ontheclock.adapters.yahoo.mapping import context_for_order
from ontheclock.adapters.yahoo.players import YahooPlayerResolver
from ontheclock.domain.enums import DraftStatus, Platform
from ontheclock.domain.events import (
    ContextLoaded,
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from ontheclock.domain.models import DraftContext, DraftPick, Manager, PlayerRef

log = logging.getLogger(__name__)

MAX_UNKNOWN_KINDS = 32


@dataclass
class FrameStats:
    """What the board has seen, for the feed's status and for spotting a protocol
    change (a new command shows up in ``unknown``)."""

    frames: int = 0
    picks: int = 0
    duplicates: int = 0
    orders: int = 0
    order_changes: int = 0
    corrections: int = 0
    undone: int = 0
    resets: int = 0
    autopicks: int = 0
    unknown: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Clocked:
    """Who is on the clock, as the room last said."""

    team_id: int
    pick_no: int
    seconds: int
    observed_at: datetime


class YahooBoard:
    """The board of one Yahoo draft, built from its frames."""

    def __init__(self, context: DraftContext, players: YahooPlayerResolver) -> None:
        if context.platform is not Platform.YAHOO:
            raise ValueError("a Yahoo board needs a Yahoo draft context")
        self.context = context
        self.players = players
        self.picks: dict[int, DraftPick] = {}
        self._pick_of_player: dict[str, int] = {}
        self._cursor = 0
        """The highest pick number placed."""
        self.status = context.status
        self.clock: Clocked | None = None
        self.owners: tuple[int, ...] = ()
        """The team that owns each pick, as the room's ``R`` frame last said."""
        self.autopicked: set[int] = set()
        self.stats = FrameStats()
        self._missing_reported: tuple[int, ...] = ()
        self._disagreed = False
        """Whether a pick that disagrees with the order was logged since it last changed."""

    # ----------------------------------------------------------------- queries

    @property
    def total_picks(self) -> int:
        return self.context.settings.total_picks

    def missing(self) -> tuple[int, ...]:
        """Empty picks before the last one heard: frames we never got."""
        return tuple(n for n in range(1, self._cursor) if n not in self.picks)

    @property
    def complete(self) -> bool:
        return len(self.picks) >= self.total_picks

    # ----------------------------------------------------------------- applying

    def apply(self, frame: Frame, observed_at: datetime) -> list[DraftEvent]:
        """The events one frame causes (often none). Never raises for any frame."""
        self.stats.frames += 1
        events: list[DraftEvent] = []
        match frame:
            case Order():
                events += self._order(frame)
            case Picks():
                events += self._reconcile(frame.picks, observed_at, complete=True)
            case Pick():
                events += self._reconcile((frame.record,), observed_at, complete=False)
            case Undone():
                events += self._undo(frame.pick_no)
            case Reset():
                events += self._reset()
            case OnClock():
                self.clock = Clocked(frame.team_id, frame.pick_no, frame.seconds, observed_at)
                # A pick on the clock that we hold was taken back: an undo we missed.
                events += self._undo(frame.pick_no)
                events += self.drafting()
            case Status():
                if frame.value == 1:
                    events += self.drafting()
            case Autopick():
                if frame.team_id is not None:
                    self.autopicked.add(frame.team_id)
                    self.stats.autopicks += 1
            case Tick():
                pass
            case Unknown():
                unknown = self.stats.unknown
                if frame.command in unknown or len(unknown) < MAX_UNKNOWN_KINDS:
                    unknown[frame.command] = unknown.get(frame.command, 0) + 1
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
        """Sleeper's player list has arrived: match the board's players again. Every
        pick keeps its number; one whose new match is a player already at another pick
        keeps what it had."""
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
        return events

    def keepers(self, kept: Sequence[tuple[int, ...]], observed_at: datetime) -> list[DraftEvent]:
        """Yahoo keeper leagues aren't followed yet: no player is a keeper."""
        return []

    # ------------------------------------------------------------------ order

    def _order(self, frame: Order) -> list[DraftEvent]:
        self.stats.orders += 1
        self.owners = frame.owners
        updated = context_for_order(self.context, frame.owners)
        if updated is None or updated == self.context:
            return []
        self.context = updated
        self._disagreed = False
        self.stats.order_changes += 1
        events: list[DraftEvent] = [ContextLoaded(context=updated)]
        if self.picks:
            # The picks' rounds and columns were worked out from the old order.
            held = [self.picks[n] for n in sorted(self.picks)]
            self.picks.clear()
            self._pick_of_player.clear()
            events.append(PicksInvalidated(from_pick_no=1))
            for pick in held:
                if pick.pick_no > self.total_picks:
                    continue
                again = self._make(
                    pick.pick_no, pick.manager.platform_id, pick.player, pick.observed_at
                )
                self._store(again)
                events.append(PickMade(pick=again))
            self._cursor = max(self.picks, default=0)
        return events

    # ------------------------------------------------------------------ picks

    def _manager(self, team_id: int) -> Manager:
        try:
            return self.context.manager(str(team_id))
        except KeyError:
            return Manager(platform_id=str(team_id), team_name=f"Team {team_id}")

    def _make(
        self, pick_no: int, team_id: int | str, player: PlayerRef, observed_at: datetime
    ) -> DraftPick:
        """The board's pick for these facts."""
        context = self.context
        teams = context.settings.teams
        manager = self._manager(int(team_id))
        if context.has_pick_order:
            position = context.position_of(pick_no)
            round_no, round_pick, slot = position.round, position.round_pick, position.slot
            owner = context.owner_of_pick(pick_no)
            if owner != manager.platform_id and not self._disagreed:
                self._disagreed = True  # once for each order, not for every pick
                log.warning(
                    "draft %s: pick %d is by team %s, the board says team %s",
                    context.draft_id, pick_no, manager.platform_id, owner,
                )  # fmt: skip
        else:
            round_no, round_pick = (pick_no - 1) // teams + 1, (pick_no - 1) % teams + 1
            slot = manager.draft_slot or round_pick
        return DraftPick(
            platform=Platform.YAHOO,
            draft_id=context.draft_id,
            pick_no=pick_no,
            round=round_no,
            round_pick=round_pick,
            draft_slot=slot,
            manager=manager,
            player=player,
            observed_at=observed_at,
        )

    def _store(self, pick: DraftPick) -> None:
        old = self.picks.get(pick.pick_no)
        if old is not None:
            self._pick_of_player.pop(old.player.player_key, None)
        self.picks[pick.pick_no] = pick
        self._pick_of_player[pick.player.player_key] = pick.pick_no

    def _drop_from(self, pick_no: int) -> None:
        self.picks = {n: p for n, p in self.picks.items() if n < pick_no}
        self._pick_of_player = {p.player.player_key: n for n, p in self.picks.items()}
        self._cursor = max(self.picks, default=0)

    def _differs(self, record: PickRecord) -> bool:
        """Whether the room's pick is not the one held at its number (nothing held is
        not a difference), or its player is held at another number."""
        have = self.picks.get(record.pick_no)
        if have is None:
            return False
        return have.player.platform_id != str(record.player_id) or have.manager.platform_id != str(
            record.team_id
        )

    def _first_change(self, wanted: dict[int, PickRecord], *, complete: bool) -> int | None:
        found: list[int] = []
        last = max(wanted, default=0)
        held_at: dict[str, int] = {p.player.platform_id: n for n, p in self.picks.items()}
        for pick_no, record in wanted.items():
            if self._differs(record):
                found.append(pick_no)
            # The room's word is where the player went: held at another pick, he moves.
            elsewhere = held_at.get(str(record.player_id))
            if elsewhere is not None and elsewhere != pick_no:
                found.extend([pick_no, elsewhere])
        if complete:
            # The room's whole record leaves out a pick we hold below its end: undone.
            found.extend(n for n in self.picks if n <= last and n not in wanted)
        return min(found, default=None)

    def _reconcile(
        self, records: Sequence[PickRecord], observed_at: datetime, *, complete: bool
    ) -> list[DraftEvent]:
        total = self.total_picks
        wanted: dict[int, PickRecord] = {}
        for record in records:
            if record.pick_no > total:
                log.warning("draft %s: a pick past the end of the board", self.context.draft_id)
                continue
            wanted[record.pick_no] = record
        if not wanted:  # nothing listed: not a reason to remove what is held
            return []
        events: list[DraftEvent] = []
        change = self._first_change(wanted, complete=complete)
        later: dict[int, DraftPick] = {}
        if change is not None:
            later = {n: p for n, p in self.picks.items() if n >= change}
            self._drop_from(change)
            events.append(PicksInvalidated(from_pick_no=change))
            self.stats.corrections += 1
        for pick_no in sorted(wanted):
            if pick_no in self.picks:
                self.stats.duplicates += 1
                continue
            record = wanted[pick_no]
            made = self._make(
                pick_no, record.team_id, self.players.resolve(record.player_id), observed_at
            )
            if made.player.player_key in self._pick_of_player:
                self.stats.duplicates += 1
                continue
            self._store(made)
            self._cursor = max(self._cursor, pick_no)
            self.stats.picks += 1
            events += self.drafting()
            events.append(PickMade(pick=made))
        # Picks past the room's list that were not undone stay (see the module notes).
        # (Below its end, a pick the whole record leaves out was undone.)
        end = max(wanted) if complete else 0
        for pick_no, pick in sorted(later.items()):
            if pick_no <= end:
                continue
            if pick_no not in self.picks and pick.player.player_key not in self._pick_of_player:
                self._store(pick)
                self._cursor = max(self._cursor, pick_no)
                events.append(PickMade(pick=pick))
        self.stats.picks = len(self.picks)
        return events

    def _undo(self, pick_no: int) -> list[DraftEvent]:
        if not any(n >= pick_no for n in self.picks):
            return []
        self.stats.undone += 1
        self._drop_from(pick_no)
        self._cursor = max(self.picks, default=0)
        return [PicksInvalidated(from_pick_no=pick_no)]

    def _reset(self) -> list[DraftEvent]:
        self.stats.resets += 1
        events: list[DraftEvent] = []
        if self.picks:
            self._drop_from(1)
            events.append(PicksInvalidated(from_pick_no=1))
        self._cursor = 0
        self.clock = None
        self.autopicked.clear()
        if self.status is not DraftStatus.PRE_DRAFT:
            events.append(self._status(DraftStatus.PRE_DRAFT))
        return events
