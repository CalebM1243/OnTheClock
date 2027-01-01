"""The whole-draft planner beside the advice: today's advice first and unchanged, the
planner's order once it is in, and today's again whenever there is no plan."""

from __future__ import annotations

import asyncio
import builtins
import logging
import sys
import threading
import time
from collections.abc import AsyncIterator, Callable
from concurrent.futures import Future
from pathlib import Path
from typing import Any

import pytest

from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.prediction.live import LivePredictor, RebuildMemo
from ontheclock.prediction.simulate import SimulationStopped
from ontheclock.sessions import planning as planning_module
from ontheclock.sessions.advice import AdviceLimits, AdviceService, ProjectionStore, ServedAdvice
from ontheclock.sessions.planning import MAX_WAITING, Plan, PlanRequest, not_planned, reordered
from ontheclock.sessions.predictions import PlanningBasis
from tests.factories import make_context
from tests.prediction_helpers import best_or_worst, make_table
from tests.unit.test_sessions_advice import (
    Clock,
    Followed,
    Odds,
    Sleeper,
    draft_season,
    report_for,
)

pytestmark = pytest.mark.timeout(120)  # the first plan of a run may compile


class Watched(Followed):
    """A followed draft that counts the times its watchers were woken."""

    def __init__(self, **context: Any) -> None:
        super().__init__(**context)
        self.woken = 0

    def notify(self) -> None:
        self.woken += 1


class PlannerOdds(Odds):
    """The stand-in prediction service, with what the planner simulates the room from."""

    def __init__(self) -> None:
        super().__init__()
        self.generation = 0
        self.memo = RebuildMemo()

    def planning_basis(self, session: object, client: str | None = None) -> PlanningBasis:
        return PlanningBasis(
            lambda context: LivePredictor(best_or_worst(), make_table(), runs=100, team_range=None),
            {},
            {},
            None,
            self.memo,
            self.generation,
        )


class Room:
    def __init__(self, seconds: float = 30.0, workers: int = 1, **context: Any) -> None:
        limits = AdviceLimits(workers=workers, timeout_seconds=60.0)
        self.odds = PlannerOdds()
        self.followed = Watched(**context)
        store = ProjectionStore(Sleeper().fetch, limits, clock=Clock())
        self.service = AdviceService(
            store, self.odds.service, limits, today=draft_season, planner_seconds=seconds
        )
        self.on_the_clock("m1")

    def on_the_clock(self, manager: str) -> None:
        self.odds.report = report_for(self.followed, manager, 0.5)

    async def advice(self, manager: str = "m1") -> ServedAdvice:
        return await self.service.advice(self.followed.session, manager)

    async def planned(self) -> None:
        """Wait until no plan is waiting or running."""
        async with asyncio.timeout(60):
            await asyncio.sleep(0)
            if waiting := list(self.service.planning._waiting):
                await asyncio.wait(waiting)
            await asyncio.sleep(0)


@pytest.fixture
async def room() -> AsyncIterator[Room]:
    one = Room()
    yield one
    await one.service.close()


def options(served: ServedAdvice) -> list[str]:
    return [option.player_id for option in served.advice.advice.options]


def without_order(served: ServedAdvice) -> dict[str, Any]:
    """Everything the planner may not change."""
    data = served.model_dump(by_alias=False, exclude={"projections": {"read_at"}})
    del data["plan_pending"]  # only says whether the planner's order is still on its way
    advice = data["advice"]["advice"]
    del advice["ordered_by"]
    advice.pop("next_picks", None)  # whom the plan led to: there only with one
    for option in advice["options"]:
        del option["score"], option["behind_best"]
    advice["options"] = sorted(advice["options"], key=lambda o: o["player_id"])
    return data


async def test_todays_advice_comes_first_then_the_planners_order(
    room: Room, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=planning_module.__name__)
    first = await room.advice()
    assert first.advice.advice.ordered_by == "advice"
    await room.planned()
    assert room.followed.woken == 1  # whoever watches is told to ask again
    second = await room.advice()
    ranked = second.advice.advice
    assert ranked.ordered_by == "planner"
    assert without_order(second) == without_order(first)
    scores = [option.score for option in ranked.options]
    assert scores == sorted(scores, reverse=True)
    assert ranked.options[0].behind_best == 0
    assert ranked.options[0].score == first.advice.advice.options[0].score
    for option in ranked.options:
        if option.behind_best is not None:
            assert option.behind_best == pytest.approx(scores[0] - option.score)
    assert await room.advice() is second  # nothing new to send
    assert room.service.planning.plans == 1
    assert "plan for draft d1, version 0" in caplog.text


async def test_a_team_that_is_not_on_the_clock_gets_no_plan(room: Room) -> None:
    room.on_the_clock("m2")
    served = await room.advice("m2")
    assert not served.advice.on_the_clock
    assert room.service.planning.plans == 0


async def test_odds_that_are_refreshed_keep_the_boards_plan(room: Room) -> None:
    await room.advice()
    await room.planned()
    room.on_the_clock("m1")  # a new report for the same board
    again = await room.advice()
    assert again.advice.advice.ordered_by == "planner"
    assert room.service.planning.plans == 1


async def test_a_word_about_a_manager_plans_the_board_again(room: Room) -> None:
    await room.advice()
    await room.planned()
    room.odds.generation += 1
    again = await room.advice()
    assert again.advice.advice.ordered_by == "advice"
    assert room.service.planning.plans == 2


async def test_advice_from_worker_processes_is_reordered_the_same() -> None:
    one, many = Room(), Room(workers=2)
    try:
        got: list[ServedAdvice] = []
        for each in (one, many):
            await each.advice()
            await each.planned()
            got.append(await each.advice())
        assert got[0].advice.advice.ordered_by == "planner"
        assert got[0].advice == got[1].advice
    finally:
        await one.service.close()
        await many.service.close()


# ------------------------------------------------------------------ no plan, no change


def stand_in(
    monkeypatch: pytest.MonkeyPatch, work: Callable[[PlanRequest, Callable[[], bool]], Plan]
) -> None:
    monkeypatch.setattr(planning_module, "make_plan", work)


async def today_again(room: Room, first: ServedAdvice) -> None:
    """Today's advice stands, no longer marked as waiting for a plan."""
    again = await room.advice()
    assert again == first.model_copy(update={"plan_pending": False})
    assert not again.plan_pending
    assert again.advice.advice.ordered_by == "advice"


async def test_a_planner_that_is_too_slow_ends_itself_and_todays_advice_stands(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def slow(request: PlanRequest, stop: Callable[[], bool]) -> Plan:
        ends = time.monotonic() + 20
        while not stop():
            assert time.monotonic() < ends
            time.sleep(0.005)
        return Plan(order=(("sleeper:5", 0.0),), extras={})  # finishes, but late

    stand_in(monkeypatch, slow)
    room = Room(seconds=0.1)
    try:
        first = await room.advice()
        assert first.plan_pending
        await room.planned()
        await today_again(room, first)
        assert room.followed.woken == 1  # told that the checking is over
        assert room.service.planning.plans == 1  # not tried again for this board
        assert "over the time limit" in caplog.text
    finally:
        await room.service.close()


async def test_the_flag_ends_at_the_limit_for_a_plan_still_waiting_for_the_thread() -> None:
    room = Room(seconds=0.2)
    try:
        planning = room.service.planning
        assert planning.ready is not None
        assert planning._pool is not None
        await asyncio.wrap_future(planning.ready)
        gate = threading.Event()
        planning._pool.submit(gate.wait, 10)  # another draft's plan is ahead
        first = await room.advice()
        assert first.plan_pending
        await asyncio.sleep(0.6)
        assert room.followed.woken == 1  # told once, at the limit
        assert not (await room.advice()).plan_pending
        gate.set()
        await room.planned()
        assert room.followed.woken == 1  # not told again when the late plan ends
        assert not (await room.advice()).plan_pending
    finally:
        await room.service.close()


async def test_a_planner_that_raises_leaves_todays_advice(
    room: Room, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(request: PlanRequest, stop: Callable[[], bool]) -> Plan:
        raise RuntimeError("boom")

    stand_in(monkeypatch, broken)
    first = await room.advice()
    assert first.plan_pending
    await room.planned()
    assert room.followed.woken == 1
    await today_again(room, first)
    assert "it failed (RuntimeError)" in caplog.text


async def test_the_advice_says_so_while_a_plan_is_being_worked_out(room: Room) -> None:
    first = await room.advice()
    assert first.plan_pending
    assert first.advice.advice.ordered_by == "advice"
    assert await room.advice() is first  # asked again meanwhile: the same, nothing new to send
    await room.planned()
    second = await room.advice()
    assert not second.plan_pending
    assert second.advice.advice.ordered_by == "planner"
    # A client that missed the clearing message and asks again gets the plain state.
    assert (await room.advice()) is second
    assert room.followed.woken == 1


async def test_nothing_is_pending_when_no_plan_is_started(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Not this team's pick.
    room.on_the_clock("m2")
    assert not (await room.advice("m2")).plan_pending
    # Memory is high: no plan is started, so none is "under way".
    monkeypatch.setattr(planning_module, "memory_share", lambda: 0.9)
    room.on_the_clock("m1")
    assert not (await room.advice()).plan_pending
    assert room.service.planning.plans == 0


async def test_nothing_is_pending_with_no_planner() -> None:
    off = Room(seconds=0)
    try:
        assert not (await off.advice()).plan_pending
    finally:
        await off.service.close()


async def test_a_plan_for_a_board_that_has_moved_on_is_dropped(
    room: Room, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=planning_module.__name__)

    def waits(request: PlanRequest, stop: Callable[[], bool]) -> Plan:
        ends = time.monotonic() + 20
        while not stop():
            assert time.monotonic() < ends
            time.sleep(0.005)
        return Plan(order=(("sleeper:5", 0.0),), extras={})

    stand_in(monkeypatch, waits)
    await room.advice()
    room.followed.pick()
    await room.planned()
    room.on_the_clock("m1")
    after = await room.advice()
    assert after.advice.engine_version == 1
    assert after.advice.advice.ordered_by == "advice"
    assert room.followed.woken == 0
    assert "the board moved on" in caplog.text


async def test_only_so_many_plans_wait(
    room: Room, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=planning_module.__name__)
    stand_in(monkeypatch, lambda request, stop: Plan((), {}))
    served = await room.advice()
    planning = room.service.planning
    planning._states.clear()
    planning._waiting.update(asyncio.get_running_loop().create_future() for _ in range(MAX_WAITING))
    before = planning.plans
    report = room.odds.report
    assert report is not None
    planning.apply(
        room.followed.session,
        "m1",
        served,
        stamp=0,
        basis=lambda: room.odds.planning_basis(None),
        request=lambda basis, odds: pytest.fail("asked for"),
        report=report,
    )
    assert planning.plans == before
    assert "too many plans waiting" in caplog.text
    planning._waiting.clear()


async def test_no_plan_is_started_while_memory_is_high(
    room: Room, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=planning_module.__name__)
    monkeypatch.setattr(planning_module, "memory_share", lambda: 0.9)
    first = await room.advice()
    assert room.service.planning.plans == 0
    monkeypatch.setattr(planning_module, "memory_share", lambda: 0.5)
    await today_again(room, first)
    assert "memory is high" in caplog.text


@pytest.mark.parametrize(
    ("folder", "names", "key"),
    [
        (".", ("memory.max", "memory.current"), "inactive_file"),
        ("memory", ("memory.limit_in_bytes", "memory.usage_in_bytes"), "total_inactive_file"),
    ],
    ids=["cgroup v2", "cgroup v1"],
)
def test_memory_in_use_is_read_from_the_container(
    tmp_path: Path, folder: str, names: tuple[str, str], key: str
) -> None:
    assert planning_module.memory_share(tmp_path) is None
    (tmp_path / folder).mkdir(exist_ok=True)
    (tmp_path / folder / names[0]).write_text("1000\n")
    (tmp_path / folder / names[1]).write_text("700\n")
    (tmp_path / folder / "memory.stat").write_text(f"anon 400\n{key} 100\n")
    assert planning_module.memory_share(tmp_path) == pytest.approx(0.6)
    (tmp_path / folder / names[0]).write_text("max\n")
    assert planning_module.memory_share(tmp_path) is None


async def same_as_without_a_planner(room: Room) -> None:
    plain = Room(seconds=0)
    plain.followed = room.followed
    plain.odds.report, plain.odds.error = room.odds.report, room.odds.error
    try:
        first = await room.advice()
        await room.planned()
        again = await room.advice()
        expected = await plain.advice()
        for got in (first, again):
            assert got.model_dump(exclude={"projections"}) == expected.model_dump(
                exclude={"projections"}
            )
        assert room.service.planning.plans == 0
        assert not first.plan_pending
        assert not again.plan_pending
    finally:
        await plain.service.close()


@pytest.mark.parametrize(
    "context",
    [
        {"draft_type": DraftType.LINEAR},
        {"league_kind": LeagueKind.KEEPER},
        {"league_kind": LeagueKind.DYNASTY},
        {"league_kind": LeagueKind.GUILLOTINE},
        {"best_ball": True},
    ],
    ids=["linear", "keeper", "dynasty", "guillotine", "best ball"],
)
async def test_a_draft_that_was_not_tested_gets_todays_advice(context: dict[str, Any]) -> None:
    room = Room(**context)
    try:
        await same_as_without_a_planner(room)
    finally:
        await room.service.close()


async def test_a_draft_with_no_odds_gets_todays_advice(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=planning_module.__name__)
    room = Room()
    room.odds.report = None
    try:
        await same_as_without_a_planner(room)
        assert "no pick odds" in caplog.text
    finally:
        await room.service.close()


def test_only_snake_redrafts_are_planned() -> None:
    assert not_planned(make_context()) is None
    assert not_planned(make_context(draft_type=DraftType.AUCTION)) == "an auction"
    assert not_planned(make_context(reversal_round=3)) is None
    assert not_planned(make_context(league_kind=LeagueKind.MOCK, league_id=None)) is None
    assert not_planned(make_context(lineup=[RosterSlot.QB], rounds=1)) is None
    assert not_planned(make_context(best_ball=True)) == "a best ball draft"


async def test_without_numba_todays_advice_is_served(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    real = builtins.__import__

    def no_numba(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "numba":
            raise ImportError("no numba here")
        return real(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "ontheclock.recommend.planner", raising=False)
    monkeypatch.delattr("ontheclock.recommend.planner", raising=False)
    monkeypatch.setattr(builtins, "__import__", no_numba)
    room = Room()
    try:
        assert room.service.planning.ready is not None
        room.service.planning.ready.result(10)
        await same_as_without_a_planner(room)
        assert "no whole-draft plans" in caplog.text
    finally:
        await room.service.close()


async def test_a_planner_that_is_off_starts_no_thread() -> None:
    room = Room(seconds=0)
    try:
        await room.advice()
        assert room.service.planning.ready is None
        assert room.service.planning.plans == 0
    finally:
        await room.service.close()


@pytest.mark.parametrize("seconds", [-1.0, float("nan")])
def test_the_time_limit_is_checked(seconds: float) -> None:
    with pytest.raises(ValueError, match="planner"):
        planning_module.Planning(seconds)


# ------------------------------------------------------------------------ the order


async def test_the_planners_options_lead_and_the_rest_keep_todays_order(room: Room) -> None:
    served = await room.advice()
    today = options(served)
    plan = Plan(order=((today[3], 0.0), (today[1], 2.5), ("sleeper:999", 3.0)), extras={})
    got = reordered(served, plan)
    assert options(got) == [today[3], today[1], today[0], today[2], *today[4:]]
    scores = [option.score for option in got.advice.advice.options]
    assert scores == sorted(scores, reverse=True)
    behind = [option.behind_best for option in got.advice.advice.options]
    assert behind[:3] == [0.0, 2.5, None]
    assert reordered(served, Plan((("sleeper:999", 0.0),), {})) is served


async def test_an_option_beyond_those_shown_is_listed_when_asked_for(room: Room) -> None:
    from ontheclock.recommend.live import advise_draft
    from ontheclock.recommend.picks import AdviceSettings

    board = room.service._projections
    assert board is not None
    _store, payload, _ = await room.service.inputs(room.followed.session)
    baselines = board.board(payload, room.followed.context.scoring).baselines
    engine = room.followed.engine
    few = AdviceSettings(show=3)
    plain = advise_draft(engine, "m1", baselines, settings=few).advice.options
    more = advise_draft(engine, "m1", baselines, settings=few, also={"sleeper:30"}).advice.options
    assert [o.player_id for o in more] == [*(o.player_id for o in plain), "sleeper:30"]


# --- What /healthz shows (#931) ---------------------------------------------------------


def counted(planning: planning_module.Planning) -> dict[str, Any]:
    """The health fields, after checking that every started plan has ended in exactly one
    way (or is still running)."""
    health = planning.health()
    ended = sum(
        int(health[name])
        for name in ("plannerFinished", "plannerLate", "plannerFailed", "plannerDropped")
    )
    assert isinstance(health["plannerStarted"], int)
    assert health["plannerStarted"] == ended + len(planning._waiting)
    return health


async def test_a_plan_in_time_is_counted_with_its_times(room: Room) -> None:
    planning = room.service.planning
    assert counted(planning)["plannerStarted"] == 0
    assert counted(planning)["plannerLastSeconds"] == ""
    await room.advice()
    assert counted(planning)["plannerStarted"] == 1  # running
    await room.planned()
    health = counted(planning)
    assert health["planner"] == "ok"
    assert (health["plannerStarted"], health["plannerFinished"]) == (1, 1)
    assert (health["plannerLate"], health["plannerFailed"], health["plannerDropped"]) == (0, 0, 0)
    assert (health["plannerSkippedBusy"], health["plannerSkippedMemory"]) == (0, 0)
    last = health["plannerLastSeconds"]
    assert float(last) >= 0
    assert health["plannerSlowestSeconds"] == last  # the only one so far
    assert len(last.split(".")[1]) == 2


async def test_asking_again_for_the_same_board_counts_once(room: Room) -> None:
    await room.advice()
    await room.advice()
    await room.planned()
    await room.advice()
    await room.advice()
    health = counted(room.service.planning)
    assert (health["plannerStarted"], health["plannerFinished"]) == (1, 1)


async def test_the_slowest_and_the_last_time_are_kept(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    times = iter([0.0, 3.0, 3.0, 4.0, 4.0, 4.5])  # asked/ended of three plans, in turn
    planning = room.service.planning
    monkeypatch.setattr(planning, "_clock", lambda: next(times))
    for _ in range(3):
        state = planning_module._State(room.followed.session, (), 0)
        done: asyncio.Future[Plan] = asyncio.get_running_loop().create_future()
        done.set_result(Plan((), {}))
        planning._waiting.add(done)
        planning.plans += 1
        planning._finished(state, done, planning._clock())
    health = counted(planning)
    assert (health["plannerLastSeconds"], health["plannerSlowestSeconds"]) == ("0.50", "3.00")


async def test_a_late_plan_is_counted_late(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(request: PlanRequest, stop: Callable[[], bool]) -> Plan:
        ends = time.monotonic() + 20
        while not stop():
            assert time.monotonic() < ends
            time.sleep(0.005)
        return Plan(order=(("sleeper:5", 0.0),), extras={})

    stand_in(monkeypatch, slow)
    room = Room(seconds=0.1)
    try:
        await room.advice()
        await room.planned()
        health = counted(room.service.planning)
        assert (health["plannerStarted"], health["plannerLate"]) == (1, 1)
        assert health["plannerFinished"] == 0
        assert health["plannerLastSeconds"] == ""  # only plans in time are timed
    finally:
        await room.service.close()


async def test_a_plan_that_waited_behind_another_past_its_limit_is_late() -> None:
    room = Room(seconds=0.2)
    try:
        planning = room.service.planning
        assert planning.ready is not None
        assert planning._pool is not None
        await asyncio.wrap_future(planning.ready)
        gate = threading.Event()
        planning._pool.submit(gate.wait, 10)
        await room.advice()
        await asyncio.sleep(0.5)
        gate.set()
        await room.planned()
        health = counted(planning)
        assert (health["plannerStarted"], health["plannerLate"]) == (1, 1)
    finally:
        await room.service.close()


async def test_a_plan_that_fails_is_counted_failed(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(request: PlanRequest, stop: Callable[[], bool]) -> Plan:
        raise RuntimeError("boom at /secret/path")

    stand_in(monkeypatch, broken)
    await room.advice()
    await room.planned()
    health = counted(room.service.planning)
    assert (health["plannerStarted"], health["plannerFailed"]) == (1, 1)
    assert "boom" not in str(health)


async def test_a_plan_for_a_board_that_moved_on_is_counted_dropped(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    def waits(request: PlanRequest, stop: Callable[[], bool]) -> Plan:
        ends = time.monotonic() + 20
        while not stop():
            assert time.monotonic() < ends
            time.sleep(0.005)
        return Plan(order=(("sleeper:5", 0.0),), extras={})

    stand_in(monkeypatch, waits)
    await room.advice()
    room.followed.pick()
    await room.planned()
    health = counted(room.service.planning)
    assert (health["plannerStarted"], health["plannerDropped"]) == (1, 1)
    assert health["plannerLate"] == 0


async def test_a_plan_cancelled_at_shutdown_is_counted_dropped() -> None:
    room = Room(seconds=30)
    planning = room.service.planning
    assert planning.ready is not None
    assert planning._pool is not None
    await asyncio.wrap_future(planning.ready)
    gate = threading.Event()
    planning._pool.submit(gate.wait, 10)  # keeps this board's plan from starting
    await room.advice()
    assert counted(planning)["plannerStarted"] == 1
    await room.service.close()
    gate.set()
    for _ in range(5):
        await asyncio.sleep(0.01)
    health = counted(planning)
    assert (health["plannerStarted"], health["plannerDropped"]) == (1, 1)


async def test_a_busy_planner_and_high_memory_are_skips_not_plans(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    stand_in(monkeypatch, lambda request, stop: Plan((), {}))
    planning = room.service.planning
    served = await room.advice()
    await room.planned()
    planning._states.clear()
    planning._waiting.update(asyncio.get_running_loop().create_future() for _ in range(MAX_WAITING))
    report = room.odds.report
    assert report is not None

    def ask(stamp: int) -> None:
        planning.apply(
            room.followed.session,
            "m1",
            served,
            stamp=stamp,
            basis=lambda: room.odds.planning_basis(None),
            request=lambda basis, odds: pytest.fail("asked for"),
            report=report,
        )

    ask(1)
    ask(1)  # the same board again: not a second skip
    health = planning.health()
    assert (health["plannerSkippedBusy"], health["plannerSkippedMemory"]) == (1, 0)
    planning._waiting.clear()
    monkeypatch.setattr(planning_module, "memory_share", lambda: 0.9)
    ask(2)
    health = counted(planning)
    assert (health["plannerSkippedBusy"], health["plannerSkippedMemory"]) == (1, 1)
    assert health["plannerStarted"] == 1  # a skip is not a start


@pytest.mark.parametrize(
    "context",
    [{"draft_type": DraftType.LINEAR}, {"league_kind": LeagueKind.KEEPER}, {"best_ball": True}],
)
async def test_a_draft_never_planned_by_design_counts_nothing(context: dict[str, Any]) -> None:
    room = Room(**context)
    try:
        await room.advice()
        health = counted(room.service.planning)
        assert health["plannerStarted"] == 0
        assert (health["plannerSkippedBusy"], health["plannerSkippedMemory"]) == (0, 0)
    finally:
        await room.service.close()


async def test_a_draft_with_no_odds_counts_nothing() -> None:
    room = Room()
    room.odds.report = None
    try:
        await room.advice()
        health = counted(room.service.planning)
        assert health["plannerStarted"] == 0
        assert (health["plannerSkippedBusy"], health["plannerSkippedMemory"]) == (0, 0)
    finally:
        await room.service.close()


async def test_the_planner_states() -> None:
    off = planning_module.Planning(0)
    assert off.health()["planner"] == "off"
    on = planning_module.Planning(5)
    try:
        on.ready = Future()  # the warm-up is not over
        assert on.health()["planner"] == "loading"
        on.ready.set_result(None)
        assert on.health()["planner"] == "ok"
        on._broken = "the planner can't run here (ImportError: /home/someone/numba)"
        health = on.health()
        assert health["planner"] == "broken"
        assert "someone" not in str(health)
        assert "numba" not in str(health)
        assert not any(isinstance(value, str) and "/" in value for value in health.values())
    finally:
        await on.close()


async def test_a_plan_whose_request_cannot_be_built_is_started_and_failed(room: Room) -> None:
    planning = room.service.planning
    served = await room.advice()
    await room.planned()
    planning._states.clear()
    report = room.odds.report
    assert report is not None

    def cannot(basis: PlanningBasis, odds: Any) -> PlanRequest:
        raise RuntimeError("no request")

    before = planning.health()
    planning.apply(
        room.followed.session,
        "m1",
        served,
        stamp=7,
        basis=lambda: room.odds.planning_basis(None),
        request=cannot,
        report=report,
    )
    health = counted(planning)
    assert health["plannerStarted"] == int(before["plannerStarted"]) + 1
    assert health["plannerFailed"] == int(before["plannerFailed"]) + 1


@pytest.mark.parametrize("way", ["done", "failed", "late", "dropped", "shutdown"])
async def test_every_way_a_plan_can_end_ends_the_hold(
    monkeypatch: pytest.MonkeyPatch, room: Room, way: str
) -> None:
    release = threading.Event()

    def work(request: PlanRequest, stop: Callable[[], bool]) -> Plan:
        assert release.wait(30)
        if way == "failed":
            raise RuntimeError("no")
        if way == "late":
            raise SimulationStopped
        return Plan((), {})

    stand_in(monkeypatch, work)
    planning = room.service.planning
    told: list[bool] = []
    planning.on_end(lambda: told.append(planning.busy))
    assert not planning.busy
    await room.advice()
    assert planning.busy
    assert not told
    try:
        if way == "shutdown":
            await room.service.close()
        else:
            if way == "dropped":
                room.followed.pick()
            release.set()
            await room.planned()
    finally:
        release.set()
    assert not planning.busy
    assert told
    assert told[-1] is False


async def test_the_final_answer_is_the_same_with_and_without_the_hold() -> None:
    held, free = Room(), Room()
    free.service._gate.held = None
    try:
        got: list[ServedAdvice] = []
        for each in (held, free):
            await each.advice()
            await each.planned()
            got.append(await each.advice())
        assert got[0].advice.advice.ordered_by == "planner"
        assert got[0].advice == got[1].advice
    finally:
        await held.service.close()
        await free.service.close()


async def test_one_account_has_one_plan_at_a_time_and_its_next_draft_waits_its_turn(
    monkeypatch: pytest.MonkeyPatch, room: Room
) -> None:
    release = threading.Event()

    def work(request: PlanRequest, stop: Callable[[], bool]) -> Plan:
        assert release.wait(30)
        return Plan((), {})

    stand_in(monkeypatch, work)
    planning = room.service.planning
    second = Watched(draft_id="d2")

    async def ask(followed: Watched, client: str) -> ServedAdvice:
        room.odds.report = report_for(followed, "m1", 0.5)
        return await room.service.advice(followed.session, "m1", client=client)

    try:
        assert (await ask(room.followed, "account:1")).plan_pending
        waiting = await ask(second, "account:1")
        assert waiting.plan_pending
        assert planning.plans == 1  # not a second place in the queue
        assert planning.skipped_busy == 0
        again = await room.service.advice(second.session, "m1", client="account:1")
        assert again is waiting  # nothing new to send
        third = Watched(draft_id="d3")
        await ask(third, "account:2")
        assert planning.plans == 2  # another account is not held back
        woken = second.woken
        release.set()
        await room.planned()
        assert second.woken > woken  # told to ask again
        await ask(second, "account:1")
        assert planning.plans == 3
        await room.planned()
    finally:
        release.set()


async def test_a_plan_leaves_out_kickers_where_the_league_starts_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lineup = [RosterSlot.RB, RosterSlot.WR, RosterSlot.BENCH, RosterSlot.BENCH]
    advice_tests = "tests.unit.test_sessions_advice"
    monkeypatch.setattr(f"{advice_tests}.LINEUP", lineup)
    cycle = [Position.K, Position.RB, Position.WR]
    monkeypatch.setattr(f"{advice_tests}.position_of", lambda n: cycle[n % 3])
    plans: list[Plan] = []

    def kept(served: ServedAdvice, plan: Plan) -> ServedAdvice:
        plans.append(plan)
        return reordered(served, plan)

    monkeypatch.setattr(planning_module, "reordered", kept)
    room = Room()
    try:
        await room.advice()
        await room.planned()
        served = await room.advice()
    finally:
        await room.service.close()
    assert served.advice.advice.ordered_by == "planner"
    position = {option.player_id: option.position for option in served.advice.advice.options}
    assert set(position.values()) <= {Position.RB, Position.WR}
    assert plans[0].order
    assert {key for key, _ in plans[0].order} <= set(position)
