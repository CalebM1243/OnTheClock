"""Season previews, worked out on a worker thread of their own and kept until the
rosters or the numbers change (as the draft report is, :mod:`ontheclock.sessions.report`):
one at a time, a few waiting at most, and never on the request's thread."""

from __future__ import annotations

import asyncio
import hashlib
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple

from ontheclock.backtest.season import SeasonFormat
from ontheclock.domain.models import ScoringSettings
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.report.preview import PreviewLeague, TeamPreview, preview_league
from ontheclock.sessions.advice import AdviceBusyError, Inputs
from ontheclock.sessions.report import ReportLimits

__all__ = ["PreviewService", "Previewed"]


class Previewed(NamedTuple):
    teams: list[TeamPreview]
    fmt: SeasonFormat | None


class PreviewService:
    def __init__(self, limits: ReportLimits | None = None) -> None:
        self.limits = limits or ReportLimits()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="preview")
        self._kept: OrderedDict[str, asyncio.Future[Previewed]] = OrderedDict()
        self.calculations = 0
        """How many were started (for tests)."""

    async def preview(
        self, league: PreviewLeague, scoring: ScoringSettings, inputs: Inputs
    ) -> Previewed:
        """Raises :class:`AdviceUnavailableError` (no preview: the message says why) or
        :class:`AdviceBusyError` (ask again)."""
        stamp = inputs.researched.stamp if inputs.researched else 0
        what = f"{league!r}\n{scoring.model_dump_json()}\n{inputs.payload.stamp}\n{stamp}"
        key = hashlib.sha256(what.encode()).hexdigest()
        task = self._kept.get(key)
        if task is None or (task.done() and (task.cancelled() or task.exception() is not None)):
            task = self._start(key, league, scoring, inputs)
        self._kept.move_to_end(key)
        try:
            # Shielded: one impatient request must not cancel what others wait for.
            return await asyncio.wait_for(asyncio.shield(task), self.limits.timeout_seconds)
        except TimeoutError:
            raise AdviceBusyError(
                "the season preview is still being worked out; try again in a moment"
            ) from None

    def _start(
        self, key: str, league: PreviewLeague, scoring: ScoringSettings, inputs: Inputs
    ) -> asyncio.Future[Previewed]:
        if sum(not t.done() for t in self._kept.values()) > self.limits.max_queued:
            raise AdviceBusyError("the server is busy with other previews; try again in a moment")
        loop = asyncio.get_running_loop()
        task = loop.run_in_executor(self._pool, self._work, league, scoring, inputs)
        task.add_done_callback(_looked_at)
        self.calculations += 1
        self._kept[key] = task
        while len(self._kept) > self.limits.max_kept:
            oldest = next(iter(self._kept.values()))
            if not oldest.done():
                break  # never drop one somebody may be waiting on
            self._kept.popitem(last=False)
        return task

    @staticmethod
    def _work(league: PreviewLeague, scoring: ScoringSettings, inputs: Inputs) -> Previewed:
        store, payload, researched = inputs
        board = store.board(payload, scoring)
        if not board.baselines:
            raise AdviceUnavailableError(
                f"there are no projections for the {payload.season} season yet"
            )
        findings = researched.findings if researched is not None else ()
        return Previewed(*preview_league(league, board.baselines, findings))

    def close(self) -> None:
        self._kept.clear()
        self._pool.shutdown(wait=False, cancel_futures=True)


def _looked_at(task: asyncio.Future[Previewed]) -> None:
    """One nobody waited for (the client left) must not log "never retrieved"."""
    if not task.cancelled():
        task.exception()
