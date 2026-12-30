"""What the planner is fed (``make_plan`` and ``room_to_the_end``) and what stops it:
the served planner must be the tested one, on the server's own board."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest

from ontheclock.config import Settings
from ontheclock.domain.enums import LeagueKind, Position, RosterSlot
from ontheclock.domain.models import Keeper, ScoringSettings
from ontheclock.engine import DraftEngine
from ontheclock.main import _advice_service
from ontheclock.prediction import live as live_module
from ontheclock.prediction.live import LivePredictor
from ontheclock.prediction.simulate import NEVER_TAKEN, SimulationStopped, simulate_room
from ontheclock.recommend import planner
from ontheclock.recommend.live import open_levels
from ontheclock.recommend.picks import AdviceSettings
from ontheclock.sessions import planning as planning_module
from ontheclock.sessions.advice import ServedAdvice
from ontheclock.sessions.findings import Researched, ResearchUsed
from ontheclock.sessions.planning import Plan, PlanRequest, make_plan, not_planned, reordered
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.value import adjust
from tests.factories import make_context
from tests.prediction_helpers import best_or_worst, make_table
from tests.unit.test_sessions_planning import Room, options

pytestmark = pytest.mark.timeout(120)


def _finding() -> Finding:
    """Half the season lost for one player."""
    return Finding(
        player_id="sleeper:6",
        criterion="injury",
        games_expected=8.0,
        confidence=1.0,
        as_of=date(2027, 8, 1),
    )


@pytest.fixture
async def room() -> AsyncIterator[Room]:
    one = Room()
    yield one
    await one.service.close()


async def request_for(room: Room, **changes: Any) -> PlanRequest:
    """The request the service would make for m1's pick, with ``changes``."""
    served = await room.advice()
    await room.planned()
    store = room.service._projections
    assert store is not None
    _store, payload, _ = await room.service.inputs(room.followed.session)
    engine = room.followed.engine.copy()
    report = room.odds.report
    assert report is not None
    return replace(
        PlanRequest(
            engine=engine,
            manager_id="m1",
            baselines=lambda: store.board(payload, engine.context.scoring).baselines,
            findings=(),
            report=report,
            settings=None,
            basis=room.odds.planning_basis(None),
            served=served,
        ),
        **changes,
    )


def watched(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Record what reaches ``planner.rank`` and ``room_to_the_end``."""
    seen: dict[str, Any] = {}
    real_rank = planner.rank
    real_room = LivePredictor.room_to_the_end

    def rank(
        inputs: planner.PlanInputs,
        taken: planner.Ints,
        rng: np.random.Generator,
        stop: Callable[[], bool] | None = None,
    ) -> planner.Ranking:
        seen.update(inputs=inputs, taken=taken)
        return real_rank(inputs, taken, rng, stop=stop)

    def to_the_end(self: LivePredictor, engine: Any, manager: str, **more: Any) -> Any:
        seen.update(room=more)
        return real_room(self, engine, manager, **more)

    monkeypatch.setattr(planner, "rank", rank)
    monkeypatch.setattr(LivePredictor, "room_to_the_end", to_the_end)
    return seen


async def test_the_planner_sees_the_board_the_roster_and_the_levels(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    for _ in range(4):  # two picks each: m1 is on the clock again with the fifth
        room.followed.pick()
    room.on_the_clock("m1")
    findings = (_finding(),)
    request = await request_for(room, findings=findings)
    seen = watched(monkeypatch)
    make_plan(request, lambda: False)
    inputs: planner.PlanInputs = seen["inputs"]
    engine = request.engine

    everyone, _ = adjust(request.baselines(), findings, None)
    taken = engine.taken_player_keys()
    available = {key: one for key, one in everyone.items() if key not in taken}
    assert set(inputs.board_ids) <= set(available)
    assert not set(inputs.board_ids) & taken
    points = dict(zip(inputs.board_ids, inputs.board_pts, strict=True))
    assert points["sleeper:6"] == pytest.approx(available["sleeper:6"].points)
    assert points["sleeper:6"] < request.baselines()[6].points  # the finding counts
    assert len(inputs.own_pos) == 2
    assert inputs.picks.tolist() == [5, 8]
    levels = open_levels(engine.context.roster, engine.snapshot().teams, available.values())
    assert inputs.waiver.tolist() == [levels.waiver.get(p, 0.0) for p in planner.POSITIONS]
    assert any(inputs.waiver)
    assert inputs.slots == planner.slot_masks(engine.context.roster)


async def test_position_limits_reach_the_planner(monkeypatch: pytest.MonkeyPatch) -> None:
    room = Room()
    try:
        room.followed.pick()
        room.followed.pick()
        room.followed.pick()
        room.followed.pick()
        room.on_the_clock("m1")
        report = room.odds.report
        assert report is not None
        room.odds.report = report.model_copy(update={"position_limits": {Position.RB: 3}})
        request = await request_for(room)
        seen = watched(monkeypatch)
        make_plan(request, lambda: False)
        mine = seen["inputs"].own_pos.tolist()
        rb = planner.POSITIONS.index(Position.RB)
        assert seen["inputs"].room[rb] == 3 - mine.count(rb)
        assert seen["inputs"].room[planner.POSITIONS.index(Position.QB)] == 99
    finally:
        await room.service.close()


async def test_what_is_known_of_the_managers_reaches_the_room(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    basis = room.odds.planning_basis(None)
    priors = {"m2": np.array([0.5, 0.5])}
    presence: dict[str, Any] = {}
    room_list = {"p001": 1.0}
    request = await request_for(
        room, basis=replace(basis, priors=priors, presence=presence, room_list=room_list)
    )
    seen = watched(monkeypatch)
    given: dict[str, Any] = {}
    real = simulate_room

    def spy(*args: Any, **kwargs: Any) -> Any:
        given.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(live_module, "simulate_room", spy)
    make_plan(request, lambda: False)
    assert seen["room"]["priors"] is priors
    assert seen["room"]["presence"] is presence
    assert seen["room"]["room_list"] is room_list
    assert seen["room"]["memo"] is room.odds.memo
    assert given["log_posteriors"]  # beliefs about the other team
    assert seen["taken"].shape == (planner.RUNS, len(seen["inputs"].board_ids))


async def test_options_ruled_out_stay_out_and_new_ones_are_listed(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = await request_for(room)
    shown = options(request.served)
    one = request.served.advice.advice.model_copy(
        update={"options": request.served.advice.advice.options[:1]}
    )
    served = request.served.model_copy(
        update={"advice": request.served.advice.model_copy(update={"advice": one})}
    )
    # Today's advice made to show one player, so the planner's second needs listing.
    request = replace(request, served=served, settings=AdviceSettings(show=1))

    def rank(inputs: planner.PlanInputs, *args: Any, **kwargs: Any) -> planner.Ranking:
        chosen = [inputs.board_ids.index(key) for key in shown[:3]]
        return planner.Ranking(np.array(chosen), np.array([10.0, 8.0, -1e9]), 10.0)

    monkeypatch.setattr(planner, "rank", rank)
    plan = make_plan(request, lambda: False)
    assert plan.order == ((shown[0], 0.0), (shown[1], 2.0))
    assert set(plan.extras) == {shown[1]}
    assert options(reordered(served, plan))[:2] == shown[:2]


async def test_the_answer_says_whom_we_would_get_next(room: Room) -> None:
    today = await room.advice()
    assert "nextPicks" not in today.model_dump_json(by_alias=True)  # left out without a plan
    plan = make_plan(await request_for(room), lambda: False)
    level = {key for key, behind in plan.order if behind <= planner.NEAR}
    assert plan.next_picks
    assert {one.player_id for one in plan.next_picks} <= level
    assert plan.next_picks[0].player_id == plan.order[0][0]
    engine = room.followed.engine
    mine = [p.pick_no for p in engine.remaining_picks() if p.manager_id == "m1"]
    for one in plan.next_picks:
        assert [turn.pick_no for turn in one.turns] == mine[1:3]
        for turn in one.turns:
            assert turn.runs == planner.RUNS
            assert all(p.name and p.player_id != one.player_id for p in turn.players)
    served = reordered(today, plan)
    assert served.advice.advice.next_picks == plan.next_picks
    assert '"nextPicks":[{"playerId":' in served.model_dump_json(by_alias=True)


async def test_the_rest_never_score_above_the_planned(room: Room) -> None:
    served = await room.advice()
    today = options(served)
    got = reordered(served, Plan(((today[0], 0.0), (today[1], 1000.0)), {}))
    scores = [option.score for option in got.advice.advice.options]
    assert scores == sorted(scores, reverse=True)


# ----------------------------------------------------------------------- the room


def room_setup(engine: Any) -> tuple[LivePredictor, Any]:
    predictor = LivePredictor(best_or_worst(), make_table(), runs=100, team_range=None)
    return predictor, predictor.rebuild(engine)


def test_the_room_names_the_pick_at_which_a_player_goes() -> None:
    context = make_context(teams=4, rounds=4, lineup=[RosterSlot.QB, *[RosterSlot.BENCH] * 3])
    draft = DraftEngine(context)
    _predictor, live = room_setup(draft)
    upcoming = [(1, 6), (2, 7), (3, 8)]
    taken = simulate_room(
        live.model,
        live.universe,
        live.state,
        upcoming,
        runs=5,
        rng=np.random.default_rng(1),
    )
    for run in taken:
        assert sorted(run[run != NEVER_TAKEN].tolist()) == [6, 7, 8]
    with pytest.raises(SimulationStopped):
        simulate_room(
            live.model,
            live.universe,
            live.state,
            upcoming,
            runs=5,
            rng=np.random.default_rng(1),
            stop=lambda: True,
        )


def test_the_room_has_only_the_others_picks_after_ours(monkeypatch: pytest.MonkeyPatch) -> None:
    draft = DraftEngine(
        make_context(teams=4, rounds=3, lineup=[RosterSlot.QB, *[RosterSlot.BENCH] * 2])
    )
    predictor = LivePredictor(best_or_worst(), make_table(), runs=100, team_range=None)
    seen: list[list[int]] = []
    real = simulate_room

    def spy(model: Any, universe: Any, state: Any, upcoming: Any, **kwargs: Any) -> Any:
        seen.append([pick_no for _, pick_no in upcoming])
        return real(model, universe, state, upcoming, **kwargs)

    monkeypatch.setattr(live_module, "simulate_room", spy)
    predictor.room_to_the_end(draft, "m3", runs=5, rng=np.random.default_rng(1))
    # m3 picks 3rd, 6th and 11th: their first is 3, and picks before it are not simulated
    assert seen == [[4, 5, 7, 8, 9, 10, 12]]


# ----------------------------------------------------------- what stops and starts it


class Waiting:
    """The stand-in plans that have started."""

    def __init__(self) -> None:
        self.stops: list[Callable[[], bool]] = []
        self.begun = threading.Event()


def waiting_plan(monkeypatch: pytest.MonkeyPatch, *, ends: threading.Event) -> Waiting:
    """A plan that waits until it is told to stop, or ``ends`` is set."""
    waiting = Waiting()

    def work(request: PlanRequest, stop: Callable[[], bool]) -> Plan:
        waiting.stops.append(stop)
        waiting.begun.set()
        until = time.monotonic() + 20
        while not stop() and not ends.is_set():
            assert time.monotonic() < until
            time.sleep(0.005)
        return Plan((("sleeper:5", 0.0),), {})

    monkeypatch.setattr(planning_module, "make_plan", work)
    return waiting


async def started(waiting: Waiting) -> Callable[[], bool]:
    """The first plan's ``stop``, once it is running."""
    assert await asyncio.to_thread(waiting.begun.wait, 20)
    return waiting.stops[0]


async def test_a_board_that_moves_stops_its_plan(
    room: Room, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    ends = threading.Event()
    waiting = waiting_plan(monkeypatch, ends=ends)
    await room.advice()
    stop = await started(waiting)
    assert not stop()
    room.followed.pick()  # and nobody asks for advice again
    assert stop()
    await room.planned()
    assert room.followed.woken == 0


async def test_new_research_plans_the_board_again(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    ends = threading.Event()
    waiting = waiting_plan(monkeypatch, ends=ends)
    served = await room.advice()
    first = await started(waiting)
    report = room.odds.report
    assert report is not None
    planning = room.service.planning
    request = await request_for_stamp(room, served)
    planning.apply(
        room.followed.session,
        "m1",
        served,
        stamp=("new",),
        basis=lambda: room.odds.planning_basis(None),
        request=request,
        report=report,
    )
    assert first()  # the old board's plan is told to stop
    assert planning.plans == 2
    ends.set()
    await room.planned()
    assert room.followed.woken == 1  # for the new plan only: the old one was dropped


async def request_for_stamp(room: Room, served: ServedAdvice) -> Callable[..., PlanRequest]:
    engine = room.followed.engine

    def request(basis: Any, report: Any) -> PlanRequest:
        return PlanRequest(engine.copy(), "m1", lambda: (), (), report, None, basis, served)

    return request


async def test_closing_the_service_stops_the_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    ends = threading.Event()
    waiting = waiting_plan(monkeypatch, ends=ends)
    room = Room()
    await room.advice()
    stop = await started(waiting)
    await room.service.close()
    assert stop()


async def test_advice_for_an_old_board_starts_no_plan(room: Room) -> None:
    served = await room.advice()
    await room.planned()
    room.followed.pick()
    report = room.odds.report
    assert report is not None
    before = room.service.planning.plans
    room.service.planning.apply(
        room.followed.session,
        "m1",
        served,
        stamp=0,
        basis=lambda: room.odds.planning_basis(None),
        request=lambda basis, odds: pytest.fail("asked for"),
        report=report,
    )
    assert room.service.planning.plans == before


async def test_research_findings_reach_the_plan(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = (_finding(),)

    summary = ResearchUsed(used=True, findings=1, players=1, newest=None)

    real = room.service.inputs

    async def inputs(session: Any, **kwargs: Any) -> Any:
        store, payload, _ = await real(session, **kwargs)
        return store, payload, Researched(found, 3, summary)

    monkeypatch.setattr(room.service, "inputs", inputs)
    got: list[PlanRequest] = []

    def work(request: PlanRequest, stop: Callable[[], bool]) -> Plan:
        got.append(request)
        return Plan((), {})

    monkeypatch.setattr(planning_module, "make_plan", work)
    await room.advice()
    await room.planned()
    assert got[0].findings == found


def test_keepers_and_dynasty_are_not_planned() -> None:
    # A startup set up as a mock is dynasty only by its room's label.
    startup = make_context(
        league_kind=LeagueKind.MOCK,
        league_id=None,
        scoring=ScoringSettings(platform_label="dynasty_ppr"),
    )
    assert not_planned(startup) == "a dynasty draft"
    kept = (Keeper(manager_id="m1", player_platform_id="1", round=1),)
    assert not_planned(make_context(keepers=kept)) is not None
    assert not_planned(make_context(keepers=kept, league_kind=LeagueKind.REDRAFT)) == (
        "a keeper draft"
    )


@pytest.mark.parametrize(("seconds", "expected"), [(None, 12.0), ("7", 7.0), ("0", 0.0)])
async def test_the_time_limit_reaches_the_service(
    monkeypatch: pytest.MonkeyPatch, seconds: str | None, expected: float
) -> None:
    if seconds is None:
        monkeypatch.delenv("ONTHECLOCK_PLANNER_SECONDS", raising=False)
    else:
        monkeypatch.setenv("ONTHECLOCK_PLANNER_SECONDS", seconds)
    settings = Settings()
    predictions: Any = Mock()
    client: Any = type("Client", (), {"get_raw_players": AsyncMock()})()
    service = _advice_service(settings, None, predictions, client)
    try:
        assert service.planning.seconds == expected
    finally:
        await service.close()
