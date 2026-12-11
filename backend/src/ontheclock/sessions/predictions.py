"""Availability predictions for the drafts the server follows.

A prediction is a simulation: about a second of processor time for a few thousand
simulated drafts. The server must stay responsive while it runs, and a room full of
people asking about the same pick must not start a room full of simulations. So:

* simulations run on a small pool of worker threads, on a **copy** of the draft's
  engine, never on the event loop and never on the engine the feed is updating;
* at most ``workers`` run at once. A request waits for a free worker in the event loop
  and takes its copy of the draft only when it gets one, so a queued request never
  works on a board that has since moved on;
* one simulation per draft and team at a time: requests that arrive while it runs get
  its result;
* the last report per draft and team is kept and served until the draft's state
  changes, so polling costs nothing between picks;
* a request waits at most ``timeout_seconds``. The simulation it was waiting for carries
  on (a thread can't be stopped) and its result is there for the retry;
* reports are kept for at most ``max_drafts`` drafts, the least recently asked about
  dropped first.

The models are read once, by the first prediction, from the folder
``ontheclock predict train --out`` wrote. A server without that folder answers that
predictions are not set up; nothing else on it depends on them.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import threading
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ontheclock.domain.models import DraftContext
from ontheclock.engine import DraftEngine
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.live import (
    AvailabilityReport,
    LivePredictor,
    PredictionUnavailableError,
    adp_for,
    check_predictable,
    load_book,
)
from ontheclock.prediction.models import PickModel, load_model
from ontheclock.prediction.pipeline import trained_max_rounds
from ontheclock.prediction.simulate import MAX_RUNS
from ontheclock.sessions.hub import DraftSession

log = logging.getLogger(__name__)

PredictorFactory = Callable[[DraftContext], LivePredictor]
"""The predictor for a draft, or :class:`PredictionUnavailableError` with the reason.
Called on a worker thread, once per simulation."""


class PredictionsNotSetUpError(PredictionUnavailableError):
    """This server has no models folder (``ONTHECLOCK_MODELS_DIR``)."""


class PredictionBusyError(Exception):
    """The simulation did not finish in time; asking again shortly will get it."""


@dataclass(frozen=True)
class PredictionLimits:
    runs: int = 3000
    """Simulated drafts per report."""
    workers: int = 2
    timeout_seconds: float = 10.0
    max_drafts: int = 30

    def __post_init__(self) -> None:
        if not 1 <= self.runs <= MAX_RUNS:
            raise ValueError(f"runs must be in 1..{MAX_RUNS}")
        if not 1 <= self.workers <= 16:
            raise ValueError("workers must be in 1..16")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be > 0")
        if self.max_drafts < 1:
            raise ValueError("max_drafts must be >= 1")


class ModelStore:
    """The fitted model and ADP tables in a models folder, read once and shared by
    every draft. Safe to use from several threads."""

    def __init__(self, models_dir: Path, *, model: str = "archetypes", runs: int = 3000) -> None:
        self.models_dir = models_dir
        self.model_name = model
        self.runs = runs
        self._lock = threading.Lock()
        self._loaded: tuple[PickModel, AdpBook, int | None] | None = None

    def _load(self) -> tuple[PickModel, AdpBook, int | None]:
        with self._lock:
            if self._loaded is None:
                path = self.models_dir / f"{self.model_name}.json"
                if not path.is_file():
                    # Nothing is remembered: the folder may be filled in later.
                    raise PredictionUnavailableError(
                        f"the server's models folder has no {path.name}"
                    )
                try:
                    loaded = (
                        load_model(path),
                        load_book(self.models_dir),
                        trained_max_rounds(self.models_dir),
                    )
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    log.warning("the models folder could not be read (%s)", type(exc).__name__)
                    raise PredictionUnavailableError(
                        "the server's models could not be read"
                    ) from None
                self._loaded = loaded
                log.info("prediction models loaded (%s)", self.model_name)
            return self._loaded

    def predictor_for(self, context: DraftContext) -> LivePredictor:
        model, book, max_rounds = self._load()
        check_predictable(context, max_rounds=max_rounds)
        return LivePredictor(model, adp_for(book, context), runs=self.runs, max_rounds=max_rounds)


def _not_set_up(_context: DraftContext) -> LivePredictor:
    raise PredictionsNotSetUpError("predictions are not set up on this server")


def _seed(draft_id: str, manager_id: str, version: int) -> int:
    """The same draft state gives the same report, on any process."""
    digest = hashlib.sha256(f"{draft_id}:{manager_id}:{version}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


@dataclass
class _Draft:
    session: DraftSession
    reports: dict[str, AvailabilityReport] = field(default_factory=dict)
    running: dict[str, asyncio.Task[AvailabilityReport]] = field(default_factory=dict)


class PredictionService:
    """Availability reports for followed drafts (see the module docstring)."""

    def __init__(
        self, predictor_for: PredictorFactory | None, limits: PredictionLimits | None = None
    ) -> None:
        """``predictor_for=None``: predictions are not set up; every request says so."""
        self.limits = limits or PredictionLimits()
        self._predictor_for = predictor_for or _not_set_up
        self._pool = ThreadPoolExecutor(
            max_workers=self.limits.workers, thread_name_prefix="prediction"
        )
        self._free = asyncio.Semaphore(self.limits.workers)
        self._drafts: OrderedDict[str, _Draft] = OrderedDict()
        self._closed = False
        self.simulations = 0
        """How many simulations have been started (for tests and logs)."""

    # ------------------------------------------------------------------- cache

    def _draft(self, session: DraftSession) -> _Draft:
        draft = self._drafts.get(session.draft_id)
        if draft is None or draft.session is not session:
            # A new session for the same draft counts its versions from zero again, so
            # nothing kept for the old one may be served for it.
            if draft is not None:
                self._forget(draft)
            draft = _Draft(session)
            self._drafts[session.draft_id] = draft
        self._drafts.move_to_end(session.draft_id)
        for draft_id in list(self._drafts):
            if len(self._drafts) <= self.limits.max_drafts:
                break
            old = self._drafts[draft_id]
            if old is not draft and not old.running:
                del self._drafts[draft_id]
        return draft

    @staticmethod
    def _forget(draft: _Draft) -> None:
        for task in draft.running.values():
            task.cancel()

    def __len__(self) -> int:
        return len(self._drafts)

    # ----------------------------------------------------------------- reports

    async def availability(self, session: DraftSession, manager_id: str) -> AvailabilityReport:
        """The report for ``manager_id`` in the session's draft as it stands now.

        Raises :class:`PredictionUnavailableError` (this draft can't be predicted, with
        the reason), :class:`PredictionBusyError` (not ready in time; ask again), or
        ``KeyError`` (no such manager in the draft).
        """
        if self._closed:
            raise PredictionBusyError("the server is shutting down")
        engine = session.engine
        if manager_id not in engine.context.slot_to_manager_id.values():
            raise KeyError(f"no manager {manager_id!r} in draft {session.draft_id}")
        draft = self._draft(session)
        kept = draft.reports.get(manager_id)
        if kept is not None and kept.engine_version == engine.version:
            return kept
        task = draft.running.get(manager_id)
        if task is None:
            task = asyncio.create_task(
                self._simulate(draft, manager_id), name=f"prediction-{session.draft_id}"
            )
            draft.running[manager_id] = task
            task.add_done_callback(lambda done: self._finished(draft, manager_id, done))
        try:
            # Shielded: one impatient request must not cancel what others wait for.
            return await asyncio.wait_for(asyncio.shield(task), self.limits.timeout_seconds)
        except TimeoutError:
            raise PredictionBusyError(
                "the prediction is still being worked out; try again in a moment"
            ) from None

    @staticmethod
    def _finished(draft: _Draft, manager_id: str, task: asyncio.Task[AvailabilityReport]) -> None:
        draft.running.pop(manager_id, None)
        if task.cancelled():
            return
        error = task.exception()  # retrieved here, so a result nobody waited for is quiet
        if error is not None and not isinstance(error, (PredictionUnavailableError, KeyError)):
            log.error(
                "prediction for draft %s failed (%s)", draft.session.draft_id, type(error).__name__
            )

    async def _simulate(self, draft: _Draft, manager_id: str) -> AvailabilityReport:
        async with self._free:
            # Taken now, not when the request came in: this is the board as it stands
            # when a worker is free. The copy is the worker's alone.
            engine = draft.session.engine.copy()
            self.simulations += 1
            loop = asyncio.get_running_loop()
            report = await loop.run_in_executor(self._pool, self._work, engine, manager_id)
        draft.reports[manager_id] = report
        return report

    def _work(self, engine: DraftEngine, manager_id: str) -> AvailabilityReport:
        """On a worker thread. Touches nothing but its own copy of the engine."""
        predictor = self._predictor_for(engine.context)
        seed = _seed(engine.context.draft_id, manager_id, engine.version)
        return predictor.predict(engine, manager_id, rng=np.random.default_rng(seed))

    async def close(self) -> None:
        """Stop taking requests and wait for nothing: running simulations finish on
        their threads (each is bounded) and their results are dropped."""
        self._closed = True
        tasks = [task for draft in self._drafts.values() for task in draft.running.values()]
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._drafts.clear()
        self._pool.shutdown(wait=False, cancel_futures=True)
