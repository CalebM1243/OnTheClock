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

**They are read rarely.** Once per season and projections payload, and again after
``ttl_seconds``, on a worker thread (reading a few thousand small files and ranking the
board twice is no work for the event loop). Everyone asking at once waits for one
read. A folder that cannot be read means advice without findings until the next read,
never an error for the person asking.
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
from ontheclock.research.check import FORMATS, MAX_TEAMS, check_board, current_findings
from ontheclock.research.players import players_from_rows
from ontheclock.research.store import ResearchStore
from ontheclock.sessions.tasks import stop_tasks
from ontheclock.valuation.findings import Finding

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class FindingsLimits:
    ttl_seconds: float = 600.0
    """How long findings that were read are used before the folder is read again."""
    max_age_days: int = 21
    """Findings dated longer ago than this are left out."""
    top: int = 150
    """The check, and so the findings used, cover this many players by draft position."""
    adp_key: str = "adp_ppr"
    teams: int = 12
    max_seasons: int = 2

    def __post_init__(self) -> None:
        if not self.ttl_seconds > 0:
            raise ValueError("ttl_seconds must be more than 0")
        if self.max_age_days < 1 or self.top < 1 or self.max_seasons < 1:
            raise ValueError("max_age_days, top and max_seasons must be at least 1")
        if self.adp_key not in FORMATS:
            raise ValueError(f"adp_key must be one of {', '.join(FORMATS)}")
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
    left_out_as_stale: int = 0
    """Findings judged from older notes or with an older prompt than today's."""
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
        self._reading: dict[tuple[str, int], asyncio.Task[Researched]] = {}
        self._stamp = 0
        self.reads = 0
        """How many times the folder was read (for tests and logs)."""

    async def researched(
        self, season: str, rows: Sequence[SleeperStatRow], rows_stamp: int
    ) -> Researched:
        """The findings to apply for ``season`` on top of the projections in ``rows``
        (``rows_stamp`` names that payload: a new one means a new check). Never
        raises for a folder or a finding that is wrong: the answer then says that
        nothing is used, and why."""
        held = self._held.get(season)
        if (
            held is not None
            and held.rows_stamp == rows_stamp
            and self._clock() - held.read_at < self.limits.ttl_seconds
        ):
            self._held.move_to_end(season)
            return held.researched
        key = (season, rows_stamp)
        reading = self._reading.get(key)
        if reading is None:
            reading = asyncio.create_task(
                self._read(season, rows, rows_stamp), name=f"findings-{season}"
            )
            self._reading[key] = reading
            reading.add_done_callback(lambda _done: self._reading.pop(key, None))
        try:
            # Shielded: the read is for everyone, whoever asked first.
            return await asyncio.shield(reading)
        except asyncio.CancelledError:
            current = asyncio.current_task()
            if reading.cancelled() and not (current is not None and current.cancelling()):
                # The source was closed under the request: nothing is used.
                closing = ResearchUsed(
                    used=False,
                    findings=0,
                    players=0,
                    newest=None,
                    reason="the server is shutting down",
                )
                return Researched((), 0, closing)
            raise

    async def _read(
        self, season: str, rows: Sequence[SleeperStatRow], rows_stamp: int
    ) -> Researched:
        self.reads += 1
        try:
            findings, summary = await asyncio.to_thread(self._checked, season, rows)
        except Exception as exc:
            # A folder that cannot be listed, a payload no board can be made of, a
            # fault of ours: advice goes on without research.
            log.warning("research for %s could not be used (%s)", season, type(exc).__name__)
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
        self._held[season] = _Held(rows_stamp, self._clock(), researched)
        self._held.move_to_end(season)
        while len(self._held) > self.limits.max_seasons:
            self._held.popitem(last=False)
        return researched

    def _checked(
        self, season: str, rows: Sequence[SleeperStatRow]
    ) -> tuple[tuple[Finding, ...], ResearchUsed]:
        """On a worker thread: read the folder, leave out what is old, check the rest."""
        limits = self.limits
        stored, stale = current_findings(ResearchStore(self.root), season)
        today = self._today()
        current = [one for one in stored if (today - one.as_of).days <= limits.max_age_days]
        old = len(stored) - len(current)

        def unused(reason: str) -> tuple[tuple[Finding, ...], ResearchUsed]:
            summary = ResearchUsed(
                used=False,
                findings=0,
                players=0,
                newest=None,
                left_out_as_old=old,
                left_out_as_stale=stale,
                reason=reason,
            )
            return (), summary

        players = players_from_rows(rows, top=limits.top, adp_key=limits.adp_key)
        listed = {player.player_id for player in players}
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
            if stale:
                return unused(
                    f"the research for {season} was made from older notes or an older "
                    "prompt and has to be run again"
                )
            return unused(f"there is no research for {season} yet")
        check = check_board(rows, players, mine, adp_key=limits.adp_key, teams=limits.teams)
        if not check.passed:
            log.warning(
                "research for %s failed its check and is not used: %s",
                season,
                "; ".join(check.failures),
            )
            return unused("the research did not pass its check: " + check.failures[0])
        summary = ResearchUsed(
            used=True,
            findings=len(mine),
            players=len({one.player_id for one in mine}),
            newest=max(one.as_of for one in mine),
            left_out_as_old=old,
            left_out_as_stale=stale,
        )
        return mine, summary

    async def close(self) -> None:
        await stop_tasks(*self._reading.values())


__all__ = ["FindingsLimits", "FindingsSource", "ResearchUsed", "Researched"]
