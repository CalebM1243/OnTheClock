"""Advice on several processors: the same answers as on one thread, workers that can
die, and the season's rows sent once.

These start real worker processes (``forkserver``), which take a second or two to import the
app, so each test keeps to a few calculations.
"""

from __future__ import annotations

import os
import signal
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceLimits,
    AdviceService,
    ProjectionStore,
    advice_cores,
)
from tests.unit.test_sessions_advice import (
    Clock,
    Followed,
    Odds,
    Sleeper,
    draft_season,
    made_up_rows,
    report_for,
)

pytestmark = pytest.mark.timeout(120)


def service(workers: int, sleeper: Sleeper, odds: Odds | None = None) -> AdviceService:
    limits = AdviceLimits(workers=workers, timeout_seconds=60.0)
    store = ProjectionStore(sleeper.fetch, limits, clock=Clock())
    return AdviceService(store, (odds or Odds()).service, limits, today=draft_season)


@pytest.fixture
async def pair() -> AsyncIterator[tuple[AdviceService, AdviceService, Sleeper, Odds]]:
    sleeper, odds = Sleeper(), Odds()
    one, many = service(1, sleeper, odds), service(2, sleeper, odds)
    yield one, many, sleeper, odds
    await one.close()
    await many.close()


async def test_two_processes_give_the_advice_one_thread_gives(
    pair: tuple[AdviceService, AdviceService, Sleeper, Odds],
) -> None:
    one, many, _sleeper, odds = pair
    followed = Followed()
    for step in range(5):
        followed.pick()
        manager = followed.context.slot_to_manager_id[1 + step % 2]
        odds.report = report_for(followed, manager, 0.4) if step % 2 else None
        if odds.report is None:
            odds.error = None
            odds.report = report_for(followed, manager, 0.9)
        expected = await one.advice(followed.session, manager)
        got = await many.advice(followed.session, manager)
        assert got.model_dump() == expected.model_dump()
        assert got.advice.advice.options  # something was advised
    assert many.calculations == 5


async def test_the_rows_go_to_the_workers_once_a_read(
    pair: tuple[AdviceService, AdviceService, Sleeper, Odds],
) -> None:
    _one, many, _sleeper, odds = pair
    followed = Followed()
    odds.report = report_for(followed, followed.context.slot_to_manager_id[1], 1.0)
    for _ in range(3):
        followed.pick()
        manager = followed.context.slot_to_manager_id[1]
        odds.report = report_for(followed, manager, 1.0)
        await many.advice(followed.session, manager)
    assert many._processes is not None
    assert many._processes._dir is not None
    assert len(list(many._processes._dir.glob("payload-*.pkl"))) == 1


async def test_a_worker_that_dies_means_ask_again_and_the_next_request_works(
    pair: tuple[AdviceService, AdviceService, Sleeper, Odds],
) -> None:
    _one, many, _sleeper, odds = pair
    followed = Followed()
    manager = followed.context.slot_to_manager_id[1]
    odds.report = report_for(followed, manager, 1.0)
    await many.advice(followed.session, manager)  # the workers are up
    assert many._processes is not None
    assert many._processes._pool is not None
    for process in list(many._processes._pool._processes.values()):
        assert process.pid is not None
        os.kill(process.pid, signal.SIGKILL)
        process.join(10)
    # The pool may not have noticed yet: this one is answered or told to ask again.
    for _ in range(2):
        followed.pick()
        odds.report = report_for(followed, manager, 1.0)
        try:
            served = await many.advice(followed.session, manager)
        except AdviceBusyError:
            continue
        assert served.advice.advice.options
        return
    raise AssertionError("advice never came back after a worker died")


async def test_a_refusal_in_a_worker_reaches_the_caller_as_itself() -> None:
    sleeper = Sleeper()
    sleeper.rows = [row for row in made_up_rows() if False]  # nobody projected
    many = service(2, sleeper)
    followed = Followed()
    manager = followed.context.slot_to_manager_id[1]
    try:
        with pytest.raises(AdviceUnavailableError):
            await many.advice(followed.session, manager)
    finally:
        await many.close()


async def test_closing_removes_the_rows_file_and_the_workers() -> None:
    sleeper, odds = Sleeper(), Odds()
    many = service(2, sleeper, odds)
    followed = Followed()
    manager = followed.context.slot_to_manager_id[1]
    odds.report = report_for(followed, manager, 1.0)
    await many.advice(followed.session, manager)
    assert many._processes is not None
    assert many._processes._dir is not None
    folder: Path = many._processes._dir
    await many.close()
    assert not os.path.exists(folder)  # noqa: ASYNC240


def test_one_worker_per_core_up_to_four(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "sched_getaffinity", lambda _pid: set(range(16)))
    assert advice_cores() == 4
    monkeypatch.setattr(os, "sched_getaffinity", lambda _pid: {0})
    assert advice_cores() == 1


def test_a_single_worker_uses_no_processes() -> None:
    limits = AdviceLimits(workers=1)
    many = AdviceService(None, Odds().service, limits)
    assert many._processes is None


_ = SleeperStatRow
