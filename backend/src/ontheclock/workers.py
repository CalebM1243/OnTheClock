"""Running many independent jobs, here or in worker processes, with a time budget and a
guard against a stuck worker.

The backtest and the sanity checker each replay many drafts that know nothing of each
other. Both run them the same way: one after another in this process (for tests and
debugging), or in a pool of processes that is never handed more than two jobs per
worker ahead, so a time budget can stop the run between jobs. A job whose result takes
far too long means the run is stuck, not slow: the workers are ended instead of waited
for, and the run raises.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable
from concurrent.futures import Future, ProcessPoolExecutor, wait
from typing import Any

QUEUED_PER_WORKER = 2
"""Jobs handed to the pool per worker before the oldest one's result is waited for."""


def _never() -> bool:
    return False


def run_jobs[J, R](
    jobs: Iterable[J],
    take: Callable[[R], None],
    *,
    here: Callable[[J], R],
    workers: int = 0,
    there: Callable[[J], R] | None = None,
    initializer: Callable[..., object] | None = None,
    initargs: tuple[Any, ...] = (),
    wait_s: float,
    stuck: Callable[[], Exception],
    out_of_time: Callable[[], bool] = _never,
    failed: Callable[[Exception], R] | None = None,
) -> int:
    """Run ``jobs`` in order and hand each one's result to ``take``, in the same order.
    Return how many jobs were started: no job starts once ``out_of_time()`` is true.

    ``workers=0`` runs each job here, with ``here``. ``workers`` >= 1 runs them in that
    many processes with ``there`` (``here`` if not given; the pool pickles it, so it must
    be a module-level function), each process set up once with
    ``initializer(*initargs)``. A result that takes longer than ``wait_s`` to come back
    raises ``stuck()``; that, or any other exception (out of a job, ``take`` or a
    ``KeyboardInterrupt``), ends the workers at once, so nothing is left running.

    ``failed``: what a job that raises gives instead of a result. Without it, a job's
    exception ends the run.
    """
    if workers < 0:
        raise ValueError("workers must be >= 0")
    if workers == 0:
        return _run_here(jobs, take, here, out_of_time, failed)
    return _run_in_pool(
        jobs,
        take,
        there if there is not None else here,
        workers=workers,
        initializer=initializer,
        initargs=initargs,
        wait_s=wait_s,
        stuck=stuck,
        out_of_time=out_of_time,
        failed=failed,
    )


def _run_here[J, R](
    jobs: Iterable[J],
    take: Callable[[R], None],
    work: Callable[[J], R],
    out_of_time: Callable[[], bool],
    failed: Callable[[Exception], R] | None,
) -> int:
    started = 0
    for job in jobs:
        if out_of_time():
            break
        started += 1
        if failed is None:
            result = work(job)
        else:
            try:
                result = work(job)
            except Exception as exc:
                result = failed(exc)
        take(result)
    return started


def _run_in_pool[J, R](
    jobs: Iterable[J],
    take: Callable[[R], None],
    work: Callable[[J], R],
    *,
    workers: int,
    initializer: Callable[..., object] | None,
    initargs: tuple[Any, ...],
    wait_s: float,
    stuck: Callable[[], Exception],
    out_of_time: Callable[[], bool],
    failed: Callable[[Exception], R] | None,
) -> int:
    started = 0
    pool = ProcessPoolExecutor(max_workers=workers, initializer=initializer, initargs=initargs)
    try:
        waiting: deque[Future[R]] = deque()
        queue = iter(jobs)
        while True:
            while len(waiting) < QUEUED_PER_WORKER * workers and not out_of_time():
                try:
                    job = next(queue)
                except StopIteration:
                    break
                waiting.append(pool.submit(work, job))
                started += 1
            if not waiting:
                break
            # Wait first, then read: a job that raises TimeoutError itself is a failed
            # job, not a stuck one (concurrent.futures.TimeoutError is that same class).
            oldest = waiting.popleft()
            done, _ = wait([oldest], timeout=wait_s)
            if not done:
                raise stuck()
            try:
                result = oldest.result()
            except Exception as exc:
                if failed is None:
                    raise
                result = failed(exc)
            take(result)
    except BaseException:
        stop_now(pool)
        raise
    pool.shutdown(wait=True)
    return started


def stop_now(pool: ProcessPoolExecutor) -> None:
    """Shut ``pool`` down without waiting for a stuck worker: cancel what has not
    started and end the worker processes."""
    processes = list((getattr(pool, "_processes", None) or {}).values())
    pool.shutdown(wait=False, cancel_futures=True)
    for process in processes:
        process.terminate()
    for process in processes:
        process.join(timeout=5)
        if process.is_alive():  # pragma: no cover - terminate is refused
            process.kill()
