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
* **Auctions** have no pick order: picks are numbered in the order they are won. What
  a player cost is not in any line seen so far.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime

from ontheclock.adapters.espn.frames import (
    Autodraft,
    Clock,
    Frame,
    Ignored,
    Init,
    InitPick,
    Selected,
    Selecting,
    State,
    Unknown,
)
from ontheclock.adapters.espn.players import PlayerResolver
from ontheclock.domain.enums import DraftStatus, DraftType, Platform
from ontheclock.domain.events import (
    DraftEvent,
    PickMade,
    PicksInvalidated,
    SourceDegraded,
    SourceRecovered,
    StatusChanged,
)
from ontheclock.domain.models import DraftContext, DraftPick, Manager

log = logging.getLogger(__name__)

MAX_UNKNOWN_KINDS = 32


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


@dataclass(frozen=True, slots=True)
class Clocked:
    """Who is on the clock, as the room last said."""

    team_id: int
    millis: int | None
    observed_at: datetime


class PickTracker:
    """The board of one ESPN draft, built from its frames."""

    def __init__(self, context: DraftContext, players: PlayerResolver) -> None:
        if context.platform is not Platform.ESPN:
            raise ValueError("an ESPN board needs an ESPN draft context")
        self.context = context
        self.players = players
        self.picks: dict[int, DraftPick] = {}
        self._pick_of_player: dict[str, int] = {}
        self._cursor = 0
        """The highest pick number placed from a live line (not from INIT)."""
        self.status = context.status
        self.clock: Clocked | None = None
        self.autodraft: dict[int, bool] = {}
        self.stats = FrameStats()
        self._missing_reported: tuple[int, ...] = ()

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
        total = self.total_picks
        return total is not None and len(self.picks) >= total

    # ----------------------------------------------------------------- applying

    def apply(self, frame: Frame, observed_at: datetime) -> list[DraftEvent]:
        """The events one frame causes (often none). Never raises for any frame."""
        self.stats.frames += 1
        events: list[DraftEvent] = []
        match frame:
            case Selected():
                events += self._selected(frame, observed_at)
            case Init():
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
                events += self._init(frame.picks, observed_at)
            case Selecting():
                self.clock = Clocked(frame.team_id, frame.millis, observed_at)
                events += self._drafting()
            case State():
                if frame.value == 1:
                    events += self._drafting()
            case Autodraft():
                self.autodraft[frame.team_id] = frame.on
            case Clock():
                pass
            case Ignored():
                if frame.command in ("TOKEN", "JOINED", "LEFT"):
                    self.stats.refused += 1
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

    def _drafting(self) -> list[DraftEvent]:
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

    def _selected(self, frame: Selected, observed_at: datetime) -> list[DraftEvent]:
        player = self.players.resolve(frame.player_id)
        if player.player_key in self._pick_of_player or any(
            p.player.platform_id == player.platform_id for p in self.picks.values()
        ):
            self.stats.duplicates += 1
            return []
        pick_no = self._place(frame.team_id)
        if pick_no is None:
            log.warning("draft %s: a pick past the end of the board", self.context.draft_id)
            return []
        self._cursor = max(self._cursor, pick_no)
        pick = self._pick(pick_no, frame.team_id, frame.player_id, observed_at)
        self._store(pick)
        self.stats.picks += 1
        events: list[DraftEvent] = self._drafting()
        events.append(PickMade(pick=pick))
        return events

    def _pick(
        self,
        pick_no: int,
        team_id: int,
        player_id: int,
        observed_at: datetime,
        *,
        is_keeper: bool = False,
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
            observed_at=observed_at,
        )

    def _store(self, pick: DraftPick) -> None:
        old = self.picks.get(pick.pick_no)
        if old is not None:
            self._pick_of_player.pop(old.player.player_key, None)
        self.picks[pick.pick_no] = pick
        self._pick_of_player[pick.player.player_key] = pick.pick_no

    def keepers(self, kept: list[tuple[int, int, int]], observed_at: datetime) -> list[DraftEvent]:
        """Kept players ESPN lists on the board before the draft: ``(pick number, team
        id, player id)``."""
        events: list[DraftEvent] = []
        total = self.total_picks
        for pick_no, team_id, player_id in kept:
            if total is not None and pick_no > total:
                continue
            if pick_no in self.picks:
                continue
            pick = self._pick(pick_no, team_id, player_id, observed_at, is_keeper=True)
            if pick.player.player_key in self._pick_of_player:
                continue
            self._store(pick)
            events.append(PickMade(pick=pick))
        return events

    # ------------------------------------------------------------------- INIT

    def _init(self, picks: tuple[InitPick, ...], observed_at: datetime) -> list[DraftEvent]:
        total = self.total_picks
        wanted: dict[int, tuple[int, int]] = {}
        for record in picks:
            if total is not None and record.pick_no > total:
                break
            wanted[record.pick_no] = (record.team_id, record.player_id)
        if not wanted:
            return []
        # The first pick that differs from what we have (a pick we never heard counts:
        # it shifts nothing, but a player we placed elsewhere must move to it).
        first_change: int | None = None
        for pick_no in sorted(wanted):
            team_id, player_id = wanted[pick_no]
            have = self.picks.get(pick_no)
            if have is None:
                elsewhere = any(
                    p.player.platform_id == str(player_id) and n != pick_no
                    for n, p in self.picks.items()
                )
                if elsewhere:
                    first_change = pick_no
                    break
                continue
            if have.player.platform_id != str(player_id) or have.manager.platform_id != str(
                team_id
            ):
                first_change = pick_no
                break
        events: list[DraftEvent] = []
        if first_change is not None:
            kept = {n: p for n, p in self.picks.items() if n < first_change}
            later = {n: p for n, p in self.picks.items() if n >= first_change}
            self.picks = kept
            self._pick_of_player = {p.player.player_key: n for n, p in kept.items()}
            events.append(PicksInvalidated(from_pick_no=first_change))
            # The picks INIT names, then any of ours past its end that are still free.
            for pick_no in sorted(n for n in wanted if n >= first_change):
                team_id, player_id = wanted[pick_no]
                pick = self._pick(pick_no, team_id, player_id, observed_at)
                if pick.player.player_key in self._pick_of_player:
                    continue
                self._store(pick)
                events.append(PickMade(pick=pick))
            for pick_no, pick in sorted(later.items()):
                if pick_no in wanted or pick_no in self.picks:
                    continue
                if pick.player.player_key in self._pick_of_player:
                    continue
                self._store(pick)
                events.append(PickMade(pick=pick))
        else:
            for pick_no in sorted(wanted):
                if pick_no in self.picks:
                    continue
                team_id, player_id = wanted[pick_no]
                pick = self._pick(pick_no, team_id, player_id, observed_at)
                if pick.player.player_key in self._pick_of_player:
                    continue
                self._store(pick)
                events.append(PickMade(pick=pick))
        self._cursor = max(self._cursor, max(wanted))
        self.stats.picks = len(self.picks)
        return events
