"""Running independent jobs here or in worker processes (``ontheclock.workers``)."""

from __future__ import annotations

import multiprocessing
import time
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import pytest

from ontheclock import workers as pool_module
from ontheclock.workers import run_jobs


class StuckError(RuntimeError):
    pass


def _stuck() -> StuckError:
    return StuckError("stuck")


def _square(n: int) -> int:
    if n < 0:
        raise KeyError(n)
    return n * n


def _times_out_on_one(n: int) -> int:
    if n == 1:
        raise TimeoutError("the job's own")
    return n


def _sleep_on_seven(n: int) -> int:
    if n == 7:
        time.sleep(120)
    return n


_OFFSET = 0


def _set_offset(offset: int) -> None:
    global _OFFSET
    _OFFSET = offset


def _plus_offset(n: int) -> int:
    return n + _OFFSET


def _failed(exc: Exception) -> int:
    return -1 if isinstance(exc, KeyError) else -2


def _children() -> set[int]:
    return {child.pid for child in multiprocessing.active_children() if child.pid is not None}


def _gone_soon(before: set[int]) -> bool:
    """Whether every worker started since ``before`` is gone within a few seconds. Not
    at once: the pool's own thread reaps an ended worker too, and until it has, the
    worker can still look alive from here."""
    deadline = time.monotonic() + 5
    while not _children() <= before:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


@pytest.fixture
def clean_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start the pool's workers from a process with no threads of its own. Forked from
    the test process, which has several, a worker can now and then fail to exit, and a
    run that waits for its workers at the end then hangs (#1438, still to be fixed in
    ``workers.py``). For the tests that get that far: the others end their workers."""
    if "forkserver" in multiprocessing.get_all_start_methods():
        context = multiprocessing.get_context("forkserver")
        monkeypatch.setattr(
            pool_module, "ProcessPoolExecutor", partial(ProcessPoolExecutor, mp_context=context)
        )


@pytest.mark.usefixtures("clean_workers")
@pytest.mark.parametrize("workers", [0, 2])
def test_results_come_back_in_the_jobs_order(workers: int) -> None:
    taken: list[int] = []
    started = run_jobs(
        range(10), taken.append, here=_square, workers=workers, wait_s=30, stuck=_stuck
    )
    assert taken == [n * n for n in range(10)]
    assert started == 10


@pytest.mark.usefixtures("clean_workers")
@pytest.mark.parametrize("workers", [0, 2])
def test_no_job_starts_once_the_time_is_up(workers: int) -> None:
    taken: list[int] = []

    def out_of_time() -> bool:
        return len(taken) >= 3

    started = run_jobs(
        range(100),
        taken.append,
        here=_square,
        workers=workers,
        wait_s=30,
        stuck=_stuck,
        out_of_time=out_of_time,
    )
    # Here, a job starts only after the last one was taken; a pool already holds a few.
    assert started == len(taken)
    assert 3 <= started <= 3 + 2 * workers
    assert taken == [n * n for n in range(started)]


@pytest.mark.usefixtures("clean_workers")
def test_a_spent_budget_starts_nothing() -> None:
    taken: list[int] = []
    for workers in (0, 1):
        started = run_jobs(
            range(5),
            taken.append,
            here=_square,
            workers=workers,
            wait_s=30,
            stuck=_stuck,
            out_of_time=lambda: True,
        )
        assert started == 0
    assert taken == []


@pytest.mark.usefixtures("clean_workers")
@pytest.mark.parametrize("workers", [0, 1])
def test_a_job_that_fails_gives_what_failed_says(workers: int) -> None:
    taken: list[int] = []
    started = run_jobs(
        [1, -1, 2],
        taken.append,
        here=_square,
        workers=workers,
        wait_s=30,
        stuck=_stuck,
        failed=_failed,
    )
    assert taken == [1, -1, 4]
    assert started == 3


@pytest.mark.parametrize("workers", [0, 1])
def test_without_failed_a_job_that_fails_ends_the_run(workers: int) -> None:
    before = _children()
    taken: list[int] = []
    with pytest.raises(KeyError):
        run_jobs([1, -1, 2], taken.append, here=_square, workers=workers, wait_s=30, stuck=_stuck)
    assert taken == [1]
    assert _gone_soon(before)


@pytest.mark.usefixtures("clean_workers")
@pytest.mark.parametrize("workers", [0, 1])
def test_a_job_that_raises_timeout_error_has_failed_and_is_not_stuck(workers: int) -> None:
    taken: list[int] = []
    run_jobs(
        [0, 1, 2],
        taken.append,
        here=_times_out_on_one,
        workers=workers,
        wait_s=30,
        stuck=_stuck,
        failed=_failed,
    )
    assert taken == [0, -2, 2]
    with pytest.raises(TimeoutError, match="the job's own"):
        run_jobs(
            [0, 1, 2],
            taken.append,
            here=_times_out_on_one,
            workers=workers,
            wait_s=30,
            stuck=_stuck,
        )


@pytest.mark.usefixtures("clean_workers")
def test_the_pool_runs_there_after_setting_each_worker_up_once() -> None:
    taken: list[int] = []
    run_jobs(
        range(5),
        taken.append,
        here=_square,
        workers=2,
        there=_plus_offset,
        initializer=_set_offset,
        initargs=(100,),
        wait_s=30,
        stuck=_stuck,
    )
    assert taken == [100, 101, 102, 103, 104]
    assert _OFFSET == 0  # set in the workers only


@pytest.mark.usefixtures("clean_workers")
def test_the_pool_is_never_handed_more_than_two_jobs_per_worker_ahead() -> None:
    pulled = 0

    def jobs() -> Iterator[int]:
        nonlocal pulled
        for n in range(20):
            pulled += 1
            yield n

    ahead: list[int] = []
    taken: list[int] = []

    def take(result: int) -> None:
        taken.append(result)
        ahead.append(pulled - len(taken))

    run_jobs(jobs(), take, here=_square, workers=2, wait_s=30, stuck=_stuck)
    assert len(taken) == 20
    assert max(ahead) <= 2 * 2 - 1


@pytest.mark.timeout(60)
def test_a_stuck_worker_ends_the_run_and_the_workers_at_once() -> None:
    before = _children()
    taken: list[int] = []
    began = time.monotonic()
    with pytest.raises(StuckError):
        run_jobs(range(10), taken.append, here=_sleep_on_seven, workers=2, wait_s=2.0, stuck=_stuck)
    assert time.monotonic() - began < 20
    assert taken == list(range(7))
    assert _gone_soon(before)


@pytest.mark.timeout(60)
def test_an_error_in_take_ends_the_workers_too() -> None:
    before = _children()

    def take(result: int) -> None:
        if result == 4:
            raise ValueError("no")

    with pytest.raises(ValueError, match="no"):
        run_jobs(range(10), take, here=_square, workers=2, wait_s=30, stuck=_stuck)
    assert _gone_soon(before)


def test_workers_must_not_be_negative() -> None:
    with pytest.raises(ValueError, match="workers"):
        run_jobs(range(3), print, here=_square, workers=-1, wait_s=30, stuck=_stuck)
