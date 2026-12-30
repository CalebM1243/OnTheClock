"""The draft report for drafts the server follows, once they are over.

The report (:mod:`ontheclock.report`) is worked out from the same projections and
research as the pick advice (:meth:`AdviceService.inputs`), so a server with no advice
has no report either. It plays the league's season a couple of thousand times, which
takes about a second of processor time for a twelve-team league, so:

* it runs on a worker thread of its own, on a copy of the draft's engine, one at a
  time (``workers``) with at most ``max_queued`` waiting; past that a request is told
  to come back;
* it is worked out once per draft: everyone in the draft room asking for it at the
  end gets the same calculation, and the result is kept (the last ``max_kept`` drafts)
  until the board or the projections change;
* a request waits at most ``timeout_seconds``; a calculation under way finishes, and
  its result is there for the retry;
* a pasted draft (:meth:`ReportService.grade`) has its own worker thread, so it never
  stands in front of a followed draft's report, and is stopped at its deadline.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Literal

from pydantic import Field

from ontheclock.adapters.sleeper.projections import LIST_FIELDS
from ontheclock.board.shown_picks import ShownPicks, match, our_players
from ontheclock.domain.models import DomainModel
from ontheclock.engine import DraftEngine
from ontheclock.prediction.corpus import scoring_bucket
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.report.build import (
    DraftReport,
    ReportUnavailableError,
    report_draft,
    with_market,
)
from ontheclock.report.left import OMITTED
from ontheclock.report.simulate import SimSettings
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceService,
    Inputs,
    ProjectionsUsed,
    format_list,
)
from ontheclock.sessions.findings import ResearchUsed
from ontheclock.sessions.hub import DraftSession
from ontheclock.sessions.tasks import stop_tasks

log = logging.getLogger(__name__)

__all__ = ["ReportLimits", "ReportService", "ServedReport"]


@dataclass(frozen=True)
class ReportLimits:
    workers: int = 1
    max_queued: int = 4
    timeout_seconds: float = 20.0
    max_kept: int = 50

    def __post_init__(self) -> None:
        if self.workers < 1 or self.max_kept < 1 or self.max_queued < 0:
            raise ValueError("workers and max_kept must be >= 1, max_queued >= 0")
        if not self.timeout_seconds > 0:
            raise ValueError("timeout_seconds must be more than 0")


class ServedReport(DomainModel):
    report: DraftReport
    projections: ProjectionsUsed
    research: ResearchUsed | None = None
    picks_from: Literal["sleeper", "ffc"] = Field(
        default="sleeper", exclude_if=lambda v: v == "sleeper", json_schema_extra=dict(OMITTED)
    )
    """Whose average picks the report names (#2918); left out for Sleeper's."""


@dataclass(eq=False)
class _Kept:
    session: DraftSession
    version: int
    stamp: tuple[int, int]
    task: asyncio.Task[ServedReport]


class ReportService:
    """Draft reports for followed drafts (see the module description)."""

    def __init__(
        self,
        advice: AdviceService,
        limits: ReportLimits | None = None,
        *,
        sim: SimSettings | None = None,
    ) -> None:
        self.limits = limits or ReportLimits()
        self._advice = advice
        self._sim = sim
        self._pool = ThreadPoolExecutor(
            max_workers=self.limits.workers, thread_name_prefix="report"
        )
        self._grades = ThreadPoolExecutor(max_workers=1, thread_name_prefix="grade")
        self._kept: OrderedDict[str, _Kept] = OrderedDict()
        self._closed = False
        self.calculations = 0
        """How many were started (for tests and logs)."""

    def _running(self) -> int:
        return sum(not kept.task.done() for kept in self._kept.values())

    async def report(
        self, session: DraftSession, *, owner: bool = False, others: ShownPicks | None
    ) -> ServedReport:
        """The report on the session's draft, once it is over. ``others``: the list to
        hold the picks against for a caller who may not see Sleeper's (#2918); ``None``
        only for one who may.

        Raises :class:`AdviceUnavailableError` (no report for this draft, or not yet:
        the message says why; ``AdviceNotSetUpError`` when the server has no advice),
        ``ProjectionsUnavailableError`` or :class:`AdviceBusyError` (ask again)."""
        if self._closed:
            raise AdviceBusyError("the server is shutting down")
        engine = session.engine
        if not engine.is_complete():
            raise ReportUnavailableError("the draft is not over yet")
        inputs = await self._advice.inputs(session, owner=owner)
        if self._closed:
            raise AdviceBusyError("the server is shutting down")
        version = session.engine.version
        stamp = (inputs.payload.stamp, inputs.researched.stamp if inputs.researched else 0)
        key = session.draft_id
        kept = self._kept.get(key)
        if (
            kept is None
            or kept.session is not session
            or (kept.version, kept.stamp) != (version, stamp)
            or (kept.task.done() and (kept.task.cancelled() or kept.task.exception() is not None))
        ):
            kept = self._start(session, inputs, version, stamp)
        self._kept.move_to_end(key)
        try:
            # Shielded: one impatient request must not cancel what others wait for.
            served = await asyncio.wait_for(asyncio.shield(kept.task), self.limits.timeout_seconds)
        except TimeoutError:
            raise AdviceBusyError(
                "the draft report is still being worked out; try again in a moment"
            ) from None
        return served if others is None else await _for_others(served, engine, inputs, others)

    async def grade(self, engine: DraftEngine, inputs: Inputs, *, seconds: float) -> ServedReport:
        """The report on a finished draft nobody follows (#2108), worked out on a
        worker of its own. Its id is not logged. The caller limits how many it asks for.

        Raises :class:`TimeoutError` when ``seconds`` pass first, waiting for the worker
        included: the calculation stops there and doesn't run on."""
        if self._closed:
            raise AdviceBusyError("the server is shutting down")
        deadline = time.monotonic() + seconds

        def check() -> None:
            if self._closed or time.monotonic() >= deadline:
                raise TimeoutError("the grade took too long")

        work = self._grades.submit(self._work, engine, inputs, self._sim, quiet=True, check=check)
        self.calculations += 1
        return await asyncio.wrap_future(work)

    def _start(
        self, session: DraftSession, inputs: Inputs, version: int, stamp: tuple[int, int]
    ) -> _Kept:
        if self._running() >= self.limits.workers + self.limits.max_queued:
            raise AdviceBusyError("the server is busy with other reports; try again in a moment")
        engine = session.engine.copy()  # the worker's alone
        work = self._pool.submit(self._work, engine, inputs, self._sim)
        self.calculations += 1
        task = asyncio.create_task(_result_of(work), name=f"report-{session.draft_id}")
        task.add_done_callback(_looked_at)
        kept = _Kept(session, version, stamp, task)
        self._kept[session.draft_id] = kept
        while len(self._kept) > self.limits.max_kept:
            oldest = next(iter(self._kept.values()))
            if not oldest.task.done():
                break  # never drop one somebody may be waiting on
            self._kept.popitem(last=False)
        return kept

    @staticmethod
    def _work(
        engine: DraftEngine,
        inputs: Inputs,
        sim: SimSettings | None,
        *,
        quiet: bool = False,
        check: Callable[[], None] | None = None,
    ) -> ServedReport:
        """On a worker thread: touches only its own engine copy and rows nobody changes."""
        if check is not None:
            check()
        started = time.monotonic()
        store, payload, researched = inputs
        board = store.board(payload, engine.context.scoring)
        if not board.baselines:
            raise AdviceUnavailableError(
                f"there are no projections for the {payload.season} season yet"
            )
        findings = researched.findings if researched is not None else ()
        report = report_draft(
            engine,
            board.baselines,
            findings,
            adp=format_list(engine.context, payload.rows),
            sim=sim,
            check=check,
        )
        log.info(
            "draft report for %s (%d teams): %.2f s",
            "a pasted draft" if quiet else engine.context.draft_id,
            len(report.teams),
            time.monotonic() - started,
        )
        return ServedReport(
            report=report,
            projections=ProjectionsUsed.of(board, payload, engine.context.season),
            research=researched.summary if researched is not None else None,
        )

    async def close(self) -> None:
        self._closed = True
        await stop_tasks(*(kept.task for kept in self._kept.values()))
        self._kept.clear()
        self._pool.shutdown(wait=False, cancel_futures=True)
        self._grades.shutdown(wait=False, cancel_futures=True)


async def _for_others(
    served: ServedReport, engine: DraftEngine, inputs: Inputs, others: ShownPicks
) -> ServedReport:
    """The kept report as someone who may not see Sleeper's average picks gets it. Made for
    each request: what is kept is the same for everyone."""
    engine = engine.copy()
    context = engine.context
    field = LIST_FIELDS[
        scoring_bucket(context.scoring.points_per_reception, context.roster.is_superflex)
    ]
    theirs = await others.soon(context.season, field)

    def work() -> ServedReport:
        board = inputs.store.board(inputs.payload, context.scoring)
        names = {b.player_id: b.name for b in board.baselines if b.name}
        places = match(theirs, our_players(inputs.payload.rows))
        report = with_market(
            served.report, engine, names, {f"sleeper:{pid}": at for pid, at in places.items()}
        )
        return served.model_copy(update={"report": report, "picks_from": "ffc"})

    return await asyncio.to_thread(work)


async def _result_of(work: Future[ServedReport]) -> ServedReport:
    return await asyncio.wrap_future(work)


def _looked_at(task: asyncio.Task[ServedReport]) -> None:
    """A report nobody waited for (the client left) must not log "never retrieved"."""
    if not task.cancelled():
        error = task.exception()
        if error is not None and not isinstance(error, AdviceUnavailableError):
            log.error("draft report failed (%s)", type(error).__name__)
