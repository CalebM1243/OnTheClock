"""Advice on several processors: the same answers as on one thread, workers that can
die, and the season's rows sent once.

These start real worker processes (``forkserver``), which take a second or two to import the
app, so each test keeps to a few calculations.
"""

from __future__ import annotations

import contextlib
import os
import pickle
import signal
from collections.abc import AsyncIterator
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from typing import Any, cast

import pytest

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.config import Settings
from ontheclock.main import _advice_limits
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceLimits,
    AdviceService,
    Payload,
    ProjectionStore,
    ServedAdvice,
    _ProcessWorkers,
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


def comparable(served: ServedAdvice) -> dict[str, Any]:
    """The answer without the clock time its service read the projections at."""
    return served.model_dump(exclude={"projections": {"read_at"}})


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
        assert comparable(got) == comparable(expected)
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


async def test_a_worker_that_dies_costs_at_most_one_answer_and_one_new_pool(
    pair: tuple[AdviceService, AdviceService, Sleeper, Odds],
) -> None:
    one, many, _sleeper, odds = pair
    followed = Followed()
    manager = followed.context.slot_to_manager_id[1]
    odds.report = report_for(followed, manager, 1.0)
    await many.advice(followed.session, manager)  # the workers are up
    assert many._processes is not None
    dead = many._processes._pool
    assert dead is not None
    for process in list(dead._processes.values()):
        assert process.pid is not None
        os.kill(process.pid, signal.SIGKILL)
        process.join(10)
    # The pool may not have noticed yet: this one is answered or told to ask again.
    followed.pick()
    odds.report = report_for(followed, manager, 1.0)
    with contextlib.suppress(AdviceBusyError):
        await many.advice(followed.session, manager)
    # The one after is answered, as a thread would, on one new pool that then stays.
    followed.pick()
    odds.report = report_for(followed, manager, 1.0)
    served = await many.advice(followed.session, manager)
    assert comparable(served) == comparable(await one.advice(followed.session, manager))
    fresh = many._processes._pool
    assert fresh is not None
    assert fresh is not dead
    followed.pick()
    odds.report = report_for(followed, manager, 1.0)
    await many.advice(followed.session, manager)
    assert many._processes._pool is fresh


class FakePool:
    def __init__(self) -> None:
        self.shut_down = False

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        self.shut_down = True


def fake(pool: FakePool) -> ProcessPoolExecutor:
    return cast(ProcessPoolExecutor, pool)


async def test_a_dead_pools_later_failures_leave_the_new_pool_alone() -> None:
    workers = _ProcessWorkers(2)
    old, new = FakePool(), FakePool()
    workers._pool = fake(new)  # the pool that took the dead one's place
    service_ = AdviceService(None, Odds().service, AdviceLimits(workers=2))
    service_._processes = workers
    for _ in range(2):  # two jobs of the old pool fail, one after the other
        failed: Future[ServedAdvice] = Future()
        failed.set_exception(BrokenProcessPool("died"))
        with pytest.raises(AdviceBusyError):
            await service_._result_of(failed, fake(old))
    assert old.shut_down
    assert not new.shut_down
    assert workers._pool is fake(new)
    workers.reset()  # no pool named: whichever there is
    assert new.shut_down
    assert workers._pool is None


async def test_the_rows_are_written_once_and_only_the_newest_files_are_kept(
    pair: tuple[AdviceService, AdviceService, Sleeper, Odds], monkeypatch: pytest.MonkeyPatch
) -> None:
    _one, many, _sleeper, odds = pair
    writes: list[object] = []
    real_dump = pickle.dump

    def counted(obj: object, *args: Any, **kwargs: Any) -> None:
        writes.append(obj)
        real_dump(obj, *args, **kwargs)

    monkeypatch.setattr(pickle, "dump", counted)
    followed = Followed()
    manager = followed.context.slot_to_manager_id[1]
    for _ in range(3):
        followed.pick()
        odds.report = report_for(followed, manager, 1.0)
        await many.advice(followed.session, manager)
    assert len(writes) == 1
    assert many._processes is not None
    for stamp in (11, 12, 13, 14):
        many._processes._payload_file(Payload("2027", (), stamp, 0.0))
    assert many._processes._dir is not None
    names = sorted(path.name for path in many._processes._dir.glob("payload-*.pkl"))
    assert names == ["payload-12.pkl", "payload-13.pkl", "payload-14.pkl"]


def test_the_servers_advice_workers_follow_the_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "sched_getaffinity", lambda _pid: set(range(3)))
    assert _advice_limits(Settings(advice_workers=0)).workers == 3
    assert _advice_limits(Settings(advice_workers=2)).workers == 2
    assert _advice_limits(Settings()).workers == 1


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
