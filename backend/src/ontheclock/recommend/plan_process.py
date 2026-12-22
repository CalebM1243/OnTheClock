"""The auction roster plan in a process of its own.

The plan (:mod:`ontheclock.recommend.auction_plan`) is many small array operations, each
of which gives up the interpreter lock. Beside another busy thread (the event loop, a
second sheet) it waits to get the lock back after every one, and a sheet of half a second
takes many. A process of its own has the lock to itself; sheets asked for at once take
their turns in it.
"""

from __future__ import annotations

import contextlib
import logging
import multiprocessing
import threading
from collections.abc import Iterator
from concurrent.futures import CancelledError, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

import numpy as np
from numpy.typing import NDArray

from ontheclock.recommend import auction_plan
from ontheclock.workers import stop_now

WAIT_S = 15.0
"""The longest a sheet waits for its plan, its turn and the process's start included."""

log = logging.getLogger(__name__)


class PlanProcess:
    """Runs plans in one process, started when first needed and again after it dies."""

    def __init__(
        self, wait_s: float = WAIT_S, work: auction_plan.Runner = auction_plan.average_bids
    ) -> None:
        """``work``: what the process runs (a module-level function)."""
        self._wait_s = wait_s
        self._work = work
        self._pool: ProcessPoolExecutor | None = None
        self._lock = threading.Lock()

    def __call__(self, job: auction_plan.Job) -> list[NDArray[np.float64]] | None:
        pool = self._pool_now()
        try:
            return pool.submit(self._work, job).result(timeout=self._wait_s)
        except TimeoutError:
            log.error("the auction plan took over %.0f s; starting a new process", self._wait_s)
        except (BrokenProcessPool, CancelledError, RuntimeError):
            # It died, or another sheet ended it (a pool shut down takes no more jobs).
            log.error("the auction plan process was lost")
        self._end(pool)
        return None

    def _pool_now(self) -> ProcessPoolExecutor:
        with self._lock:
            if self._pool is None:
                context = multiprocessing.get_context("spawn")
                self._pool = ProcessPoolExecutor(1, mp_context=context)
            return self._pool

    def _end(self, pool: ProcessPoolExecutor) -> None:
        with self._lock:
            if self._pool is pool:
                self._pool = None
        stop_now(pool)

    def close(self) -> None:
        with self._lock:
            pool, self._pool = self._pool, None
        if pool is not None:
            stop_now(pool)


@contextlib.contextmanager
def planning_in_a_process() -> Iterator[PlanProcess]:
    """While inside, this process's auction plans run in a :class:`PlanProcess`."""
    process = PlanProcess()
    before = auction_plan.set_runner(process)
    try:
        yield process
    finally:
        auction_plan.set_runner(before)
        process.close()
