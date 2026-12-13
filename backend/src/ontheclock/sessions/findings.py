"""Research findings for the advice the server gives.

A research run (:mod:`ontheclock.research`) leaves findings in a folder. The server
reads them from that folder and never from a model: nothing here can spend money.

**They are checked before they are used.** Each time findings are read they go through
the check of a researched board (:func:`ontheclock.research.check.check_board`) with
the projections the advice is worked out from. Findings that fail it are not used:
advice goes on from the projections alone, and every answer says why. Nobody has to
remember to run the check, and a research pass that went wrong cannot reach a draft.

**Only what was checked is used.** The check is of the top of the draft board, so
findings about anyone else are left out. So are stale findings (judged from notes that
have since been gathered again, or with an older prompt) and findings older than
``max_age_days``: an injury note from June is wrong by August, and a run that was not
repeated must not keep steering advice.

**They are checked in every format.** The same findings are applied to leagues of any
scoring, so the check is made for each list of draft positions the payload has (PPR,
half PPR, standard, two quarterbacks) and the findings are used only if they pass all
of them. A pass that expects every running back to miss five games moves nobody in a
PPR ranking and is plain in a standard one.

**They are read rarely.** Once per season and projections payload, and again after
``ttl_seconds``, on a worker thread (reading a few thousand small files and ranking the
boards is no work for the event loop). Everyone asking at once waits for one read. A
folder that cannot be read means advice without findings until the next read (tried
again after ``retry_seconds``), never an error for the person asking.

**Nobody waits long for them.** A request waits ``wait_seconds`` for a read at most,
counted from when the read began, so a read that is slow costs the requests after the
first nothing at all. A request that gives up gets the findings read before (for the
same projections, for ``stale_seconds`` at most) or none, with the reason. A read that
never returns (a volume that hangs) holds one worker thread; no second read of the
same thing is started, and no more than ``max_seasons`` reads run at once.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.models import DomainModel
from ontheclock.research.check import (
    FORMATS,
    MAX_TEAMS,
    MIN_JUDGED_PLAYERS,
    check_board,
    current_findings,
)
from ontheclock.research.players import players_from_rows
from ontheclock.research.store import ResearchStore
from ontheclock.sessions.tasks import stop_tasks
from ontheclock.valuation.findings import Finding

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class FindingsLimits:
    ttl_seconds: float = 600.0
    """How long findings that were read are used before the folder is read again."""
    retry_seconds: float = 60.0
    """How long after a read that failed the folder is read again."""
    wait_seconds: float = 3.0
    """The longest a request waits for a read, counted from when the read began. (A
    read takes well under a second.)"""
    stale_seconds: float = 3600.0
    """For how long after they were read findings may stand in for a read that is
    slow. Findings age by the day, so an hour changes nothing; without an end, a read
    that never returns would keep old findings in use."""
    max_age_days: int = 21
    """Findings dated longer ago than this are left out."""
    top: int = 150
    """The check, and so the findings used, cover this many players by draft position."""
    adp_keys: tuple[str, ...] = tuple(FORMATS)
    """The lists of draft positions the findings are checked against: all of them
    must pass. A list the payload has nobody on is passed over."""
    teams: int = 12
    max_seasons: int = 2
    """Seasons held, and reads that may run at once."""

    def __post_init__(self) -> None:
        for name in ("ttl_seconds", "retry_seconds", "wait_seconds", "stale_seconds"):
            if not getattr(self, name) > 0:
                raise ValueError(f"{name} must be more than 0")
        if self.max_age_days < 1 or self.top < 1 or self.max_seasons < 1:
            raise ValueError("max_age_days, top and max_seasons must be at least 1")
        if not self.adp_keys or len(set(self.adp_keys)) != len(self.adp_keys):
            raise ValueError("adp_keys must name at least one list, each once")
        if any(key not in FORMATS for key in self.adp_keys):
            raise ValueError(f"adp_keys must be among {', '.join(FORMATS)}")
        if not 2 <= self.teams <= MAX_TEAMS:
            raise ValueError(f"teams must be between 2 and {MAX_TEAMS}")


class ResearchUsed(DomainModel):
    """What research is behind an advice, or why none is."""

    used: bool
    findings: int
    """Findings applied to the players' projections (0 when none are used)."""
    players: int
    """Players those findings are about."""
    newest: date | None
    """The date of the newest finding applied."""
    left_out_as_old: int = 0
    left_out_as_misdated: int = 0
    """Findings dated after today. Nothing can have been found out tomorrow, and a
    finding with such a date would never grow old."""
    left_out_as_stale: int = 0
    """Findings judged from older notes or with an older prompt than today's."""
    left_out_as_disputed: int = 0
    """Findings a checker objected to that were not given again. Their numbers may
    rest on a misread fact, so they wait for the next run to check them once more."""
    reason: str | None = None
    """Why no findings are used, when none are."""


@dataclass(frozen=True)
class Researched:
    """The findings to apply, as read at one moment."""

    findings: tuple[Finding, ...]
    stamp: int
    """Changes when the findings do: two with the same stamp are the same findings."""
    summary: ResearchUsed


@dataclass(frozen=True)
class _Held:
    rows_stamp: int
    read_at: float
    researched: Researched
    failed: bool
    """The read went wrong (nothing is used): it is tried again sooner."""


def _nothing(reason: str) -> Researched:
    """No findings, for a reason that is not about the findings (stamp 0: advice
    worked out from this is advice from the projections alone)."""
    summary = ResearchUsed(used=False, findings=0, players=0, newest=None, reason=reason)
    return Researched((), 0, summary)


def _today() -> date:
    return datetime.now(UTC).date()


class FindingsSource:
    """The checked findings of a research folder (see the module docstring)."""

    def __init__(
        self,
        root: Path,
        limits: FindingsLimits | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        today: Callable[[], date] | None = None,
    ) -> None:
        self.root = root
        self.limits = limits or FindingsLimits()
        self._clock = clock
        self._today = today if today is not None else _today
        self._held: OrderedDict[str, _Held] = OrderedDict()
        self._reading: dict[tuple[str, int], tuple[asyncio.Task[Researched], float]] = {}
        """Reads that are running, and when each began."""
        self._stamp = 0
        self._closed = False
        self.reads = 0
        """How many times the folder was read (for tests and logs)."""

    async def researched(
        self, season: str, rows: Sequence[SleeperStatRow], rows_stamp: int
    ) -> Researched:
        """The findings to apply for ``season`` on top of the projections in ``rows``
        (``rows_stamp`` names that payload: a new one means a new check). Never
        raises for a folder or a finding that is wrong, and never waits longer than
        ``wait_seconds``: the answer then says that nothing is used, and why."""
        limits = self.limits
        now = self._clock()
        held = self._held.get(season)
        standing_in: Researched | None = None
        if held is not None and held.rows_stamp == rows_stamp:
            age = now - held.read_at
            if age < (limits.retry_seconds if held.failed else limits.ttl_seconds):
                self._held.move_to_end(season)
                return held.researched
            if age < limits.stale_seconds:
                # Checked on these projections, and read again by now if the read
                # were not slow: better than nothing while it is.
                standing_in = held.researched
        if self._closed:
            return _nothing("the server is shutting down")
        slow = standing_in or _nothing("the research is still being read")
        key = (season, rows_stamp)
        running = self._reading.get(key)
        if running is not None and running[0].done():
            # It finished this very moment and has not been cleared away yet: its
            # answer was looked at above, so this request needs a read of its own.
            del self._reading[key]
            running = None
        if running is None:
            if len(self._reading) >= limits.max_seasons:
                # Reads that do not come back: no more threads are given to them.
                log.warning(
                    "research for %s was not read: %d reads are still out",
                    season,
                    len(self._reading),
                )
                return slow
            reading = asyncio.create_task(
                self._read(season, rows, rows_stamp), name=f"findings-{season}"
            )
            self._reading[key] = (reading, now)
            reading.add_done_callback(lambda done: self._cleared(key, done))
            began = now
        else:
            reading, began = running
        patience = limits.wait_seconds - (now - began)
        if patience <= 0:
            return slow
        # The read is for everyone, whoever asked first: giving up on it (or being
        # cancelled while waiting) leaves it running.
        done, _ = await asyncio.wait({reading}, timeout=patience)
        if not done:
            log.warning("research for %s is slow to read; going on without waiting", season)
            return slow
        if reading.cancelled():
            # The source was closed under the request: nothing is used.
            return _nothing("the server is shutting down")
        return reading.result()

    def _cleared(self, key: tuple[str, int], done: asyncio.Task[Researched]) -> None:
        """Forget a finished read, unless a newer read has taken its place."""
        running = self._reading.get(key)
        if running is not None and running[0] is done:
            del self._reading[key]

    async def _read(
        self, season: str, rows: Sequence[SleeperStatRow], rows_stamp: int
    ) -> Researched:
        self.reads += 1
        failed = False
        try:
            findings, summary = await asyncio.to_thread(self._checked, season, rows)
        except Exception as exc:
            # A folder that cannot be listed, a payload no board can be made of, a
            # fault of ours: advice goes on without research.
            log.warning("research for %s could not be used (%s)", season, type(exc).__name__)
            failed = True
            findings = ()
            summary = ResearchUsed(
                used=False,
                findings=0,
                players=0,
                newest=None,
                reason=f"the research could not be read ({type(exc).__name__})",
            )
        before = self._held.get(season)
        if before is not None and (before.researched.findings, before.researched.summary) == (
            findings,
            summary,
        ):
            stamp = before.researched.stamp  # nothing changed: advice kept stays good
        else:
            self._stamp += 1
            stamp = self._stamp
        researched = Researched(findings, stamp, summary)
        self._held[season] = _Held(rows_stamp, self._clock(), researched, failed)
        self._held.move_to_end(season)
        while len(self._held) > self.limits.max_seasons:
            self._held.popitem(last=False)
        return researched

    def _checked(
        self, season: str, rows: Sequence[SleeperStatRow]
    ) -> tuple[tuple[Finding, ...], ResearchUsed]:
        """On a worker thread: read the folder, leave out what is old, check the rest."""
        limits = self.limits
        stored, stale, disputed = current_findings(ResearchStore(self.root), season)
        today = self._today()
        # A day's grace: a run dates its findings by the clock of where it ran.
        dated = [one for one in stored if (one.as_of - today).days <= 1]
        misdated = len(stored) - len(dated)
        current = [one for one in dated if (today - one.as_of).days <= limits.max_age_days]
        old = len(dated) - len(current)

        def unused(reason: str) -> tuple[tuple[Finding, ...], ResearchUsed]:
            summary = ResearchUsed(
                used=False,
                findings=0,
                players=0,
                newest=None,
                left_out_as_old=old,
                left_out_as_misdated=misdated,
                left_out_as_stale=stale,
                left_out_as_disputed=disputed,
                reason=reason,
            )
            return (), summary

        every = {
            key: players_from_rows(rows, top=limits.top, adp_key=key) for key in limits.adp_keys
        }
        # A list the payload does not have, or has only the start of (the two-
        # quarterback list months before a season), cannot judge findings. It is
        # passed over, and so are the players only it names: one thin list must not
        # switch research off for every league, nor let anything through unjudged.
        boards = {
            key: players for key, players in every.items() if len(players) >= MIN_JUDGED_PLAYERS
        }
        if not boards and any(every.values()):
            return unused(
                "no list of draft positions in the projections has the "
                f"{MIN_JUDGED_PLAYERS} players it takes to check research"
            )
        listed = {player.player_id for players in boards.values() for player in players}
        mine = tuple(one for one in current if one.player_id in listed)
        if not mine:
            if current:
                return unused(
                    f"none of the research for {season} is about the top {limits.top} "
                    "players of the draft"
                )
            if old:
                return unused(
                    f"the research for {season} is more than {limits.max_age_days} days old"
                )
            if misdated:
                return unused(f"the research for {season} is dated after today")
            if stale:
                return unused(
                    f"the research for {season} was made from older notes or an older "
                    "prompt and has to be run again"
                )
            return unused(f"there is no research for {season} yet")
        for key, players in boards.items():
            check = check_board(rows, players, mine, adp_key=key, teams=limits.teams)
            if check.passed:
                continue
            log.warning(
                "research for %s failed its check (%s) and is not used: %s",
                season,
                check.scoring,
                "; ".join(check.failures),
            )
            more = len(check.failures) - 1
            return unused(
                f"the research did not pass its check ({check.scoring}): {check.failures[0]}"
                + (f" (and {more} more)" if more else "")
            )
        summary = ResearchUsed(
            used=True,
            findings=len(mine),
            players=len({one.player_id for one in mine}),
            newest=max(one.as_of for one in mine),
            left_out_as_old=old,
            left_out_as_misdated=misdated,
            left_out_as_stale=stale,
            left_out_as_disputed=disputed,
        )
        return mine, summary

    async def close(self) -> None:
        """Stop waiting for reads. (A read that hangs keeps its thread; nothing can
        take that back.)"""
        self._closed = True
        await stop_tasks(*(reading for reading, _ in self._reading.values()))


__all__ = ["FindingsLimits", "FindingsSource", "ResearchUsed", "Researched"]
