"""Grading a pasted draft without an account (#2108): a fake Sleeper and made-up
projections."""

from __future__ import annotations

import asyncio
import copy
import threading
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.adapters.sleeper.source import SleeperDraftSource
from ontheclock.api import grade
from ontheclock.api.grade import GradeError, GradeRequest, GradeService
from ontheclock.config import Settings
from ontheclock.domain.events import PickMade
from ontheclock.engine import DraftEngine
from ontheclock.main import create_app
from ontheclock.report.build import report_draft
from ontheclock.sessions.advice import AdviceService
from ontheclock.sessions.report import ReportService
from ontheclock.valuation.value import Baseline
from tests.conftest import FakeSleeperAPI, load_sleeper
from tests.unit.test_sessions_advice import Clock, Sleeper, service_with
from tests.unit.test_sessions_report import SIM

SCENARIO = "mock_linear"
DRAFT = load_sleeper(SCENARIO, "draft")
PICKS = load_sleeper(SCENARIO, "picks")
DRAFT_ID = DRAFT["draft_id"]
LEAGUE = "1180000000000000777"


def rows() -> list[Any]:
    """Projections for the drafted players: the earlier the pick, the better."""
    return STAT_ROWS.validate_python(
        [
            {
                "player_id": pick["player_id"],
                "player": {
                    "first_name": pick["metadata"]["first_name"],
                    "last_name": pick["metadata"]["last_name"],
                    "position": pick["metadata"]["position"],
                    "team": pick["metadata"]["team"],
                },
                "stats": {"pts_std": 300.0 - 7 * pick["pick_no"], "rec": 20.0},
                "company": "madeup",
                "season": "2027",
                "week": None,
                "updated_at": 1_800_000_000_000,
            }
            for pick in PICKS
        ]
    )


def made_advice() -> AdviceService:
    sleeper = Sleeper()
    sleeper.rows = rows()
    return service_with(sleeper)


async def no_sleep(_: float) -> None:
    return None


@pytest.fixture
def sleeper(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    fake_sleeper.load_scenario(SCENARIO)
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"] = [
        {**DRAFT, "draft_id": DRAFT_ID, "league_id": LEAGUE}
    ]
    return fake_sleeper


@pytest.fixture
async def client() -> AsyncIterator[SleeperClient]:
    async with SleeperClient(sleep=no_sleep, max_attempts=2) as made:
        yield made


def service(client: SleeperClient, **more: Any) -> GradeService:
    advice = made_advice()
    return GradeService(client, advice, ReportService(advice, sim=SIM), **more)


def asked(
    draft_id: str = DRAFT_ID, kind: Literal["draft", "league", "any"] = "draft"
) -> GradeRequest:
    return GradeRequest(id=draft_id, kind=kind)


async def refused(made: GradeService, ask: GradeRequest, status: int, words: str) -> None:
    with pytest.raises(GradeError) as told:
        await made.grade(ask, "1.1.1.1")
    assert (told.value.status, str(told.value)) == (status, words)


async def test_every_team_is_graded_with_its_players(
    sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    out = await service(client).grade(asked(), "1.1.1.1")
    assert (out.season, out.kind) == ("2027", "snake")
    assert [t.place for t in out.teams] == list(range(1, 9))
    assert sum(len(t.players) for t in out.teams) == len(PICKS)
    assert all(t.grade and t.points > 0 and t.name for t in out.teams)


async def test_the_grades_are_those_of_the_draft_followed_live(
    sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    advice = made_advice()
    engine = None
    async for event in SleeperDraftSource(client, DRAFT_ID, sleep=no_sleep).events():
        if engine is None:
            engine = DraftEngine(event.context)  # type: ignore[union-attr]
        else:
            engine.apply(event)
    assert engine is not None
    assert engine.is_complete()
    inputs = await advice.grading_inputs(engine.context)
    live = await ReportService(advice, sim=SIM).grade(engine, inputs, seconds=30)
    out = await GradeService(client, advice, ReportService(advice, sim=SIM)).grade(
        asked(), "1.1.1.1"
    )
    assert [(t.name, t.grade, t.points) for t in out.teams] == [
        (t.name, t.grade, round(t.points, 1)) for t in live.report.teams
    ]


async def test_a_league_or_a_bare_number_finds_the_finished_draft(
    sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    made = service(client)
    by_league = await made.grade(asked(LEAGUE, "league"), "a")
    assert await made.grade(asked(LEAGUE, "any"), "b") == by_league
    assert await made.grade(asked(DRAFT_ID, "any"), "c") == by_league


async def test_the_same_draft_is_calculated_once(
    sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    made = service(client)
    first, second = await asyncio.gather(made.grade(asked(), "a"), made.grade(asked(), "b"))
    calls = len(sleeper.calls)
    assert await made.grade(asked(), "c") == first == second
    assert len(sleeper.calls) == calls


@pytest.mark.parametrize(
    ("change", "status", "words"),
    [
        ({"status": "drafting"}, 409, grade.NOT_OVER),
        ({"season": "2025"}, 409, grade.SEASON_ONLY),
        ({"type": "auction"}, 409, grade.NO_PRICES),
    ],
)
async def test_what_cannot_be_graded_is_said_plainly(
    sleeper: FakeSleeperAPI,
    client: SleeperClient,
    change: dict[str, Any],
    status: int,
    words: str,
) -> None:
    draft = copy.deepcopy(DRAFT) | change
    if change.get("type") == "auction":
        draft["settings"]["budget"] = 200
    sleeper.responses[f"/draft/{DRAFT_ID}"] = draft
    await refused(service(client), asked(), status, words)


async def test_defenders_are_not_graded(sleeper: FakeSleeperAPI, client: SleeperClient) -> None:
    picks = copy.deepcopy(PICKS)
    picks[0]["metadata"]["position"] = "LB"
    sleeper.responses[f"/draft/{DRAFT_ID}/picks"] = picks
    await refused(service(client), asked(), 409, grade.NOT_GRADED)


@pytest.mark.parametrize("settings", [{"type": 2}, {"type": 0, "best_ball": 1}])
async def test_dynasty_and_best_ball_are_not_graded(
    sleeper: FakeSleeperAPI, client: SleeperClient, settings: dict[str, Any]
) -> None:
    sleeper.responses[f"/draft/{DRAFT_ID}"] = {**DRAFT, "league_id": LEAGUE}
    sleeper.responses[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE,
        "season": "2027",
        "total_rosters": 8,
        "roster_positions": ["QB", "RB", "BN"],
        "scoring_settings": {},
        "settings": settings,
    }
    sleeper.responses[f"/league/{LEAGUE}/users"] = []
    sleeper.responses[f"/league/{LEAGUE}/rosters"] = []
    await refused(service(client), asked(), 409, grade.NOT_GRADED)


async def test_a_league_with_no_finished_draft(
    sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    sleeper.responses[f"/league/{LEAGUE}/drafts"] = [{**DRAFT, "status": "pre_draft"}]
    await refused(service(client), asked(LEAGUE, "league"), 409, grade.NOT_OVER)


async def test_each_visitor_and_the_day_have_a_limit(
    sleeper: FakeSleeperAPI, client: SleeperClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeper.responses[f"/draft/{DRAFT_ID}"] = {**DRAFT, "status": "drafting"}
    made = service(client, clock=Clock())
    for _ in range(grade.PER_VISITOR):
        await refused(made, asked(), 409, grade.NOT_OVER)
    await refused(made, asked(), 429, grade.TOO_MANY)
    monkeypatch.setattr(grade, "PER_DAY", grade.PER_VISITOR)
    with pytest.raises(GradeError) as told:
        await made.grade(asked(), "2.2.2.2")
    assert told.value.status == 429


async def test_nothing_is_calculated_while_busy_or_too_slow(
    sleeper: FakeSleeperAPI, client: SleeperClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await refused(service(client, busy=lambda: True), asked(), 429, grade.TOO_MANY)
    monkeypatch.setattr(grade, "AT_ONCE", 0)
    await refused(service(client), asked(), 429, grade.TOO_MANY)
    monkeypatch.setattr(grade, "READ_SECONDS", 0.0)
    await refused(service(client), asked(), 503, grade.TOO_MANY)


async def finished(client: SleeperClient) -> DraftEngine:
    source = SleeperDraftSource(client, DRAFT_ID)
    context = await source.load_context()
    engine = DraftEngine(context)
    engine.apply_all(PickMade(pick=pick) for pick in await source.fetch_picks(context))
    return engine


async def test_a_grade_has_its_own_worker_and_stops_at_its_deadline(
    sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    advice = made_advice()
    reports = ReportService(advice, sim=SIM)
    engine = await finished(client)
    inputs = await advice.grading_inputs(engine.context)
    # The followed drafts' worker is taken: a pasted draft's grade doesn't wait for it,
    # and doesn't stand in its queue.
    taken = threading.Event()
    held = reports._pool.submit(taken.wait, 30)
    try:
        assert (await reports.grade(engine.copy(), inputs, seconds=30)).report.teams
        assert not held.done()
    finally:
        taken.set()
    with pytest.raises(TimeoutError):
        await reports.grade(engine.copy(), inputs, seconds=0)
    await reports.close()


async def test_the_calculation_itself_is_stopped(
    sleeper: FakeSleeperAPI, client: SleeperClient
) -> None:
    engine = await finished(client)
    calls = 0

    def check() -> None:
        nonlocal calls
        calls += 1
        if calls > 40:
            raise TimeoutError

    baselines = [
        Baseline(
            player_id=p.player.platform_id,
            name=p.player.name or "",
            position=p.player.position,
            points=200.0,
        )
        for p in engine.picks
    ]
    with pytest.raises(TimeoutError):
        report_draft(engine, baselines, sim=SIM, check=check)
    assert calls == 41  # in the middle of the seasons, and nothing after it


def app_with(features: str = "") -> Any:
    return create_app(
        Settings(environment="test", api_requests_per_minute=100_000, features=features)
    )


def test_off_it_is_a_plain_not_found() -> None:
    with TestClient(app_with()) as api:
        assert api.get("/api/v1/grade").status_code == 404
        answer = api.post("/api/v1/grade", json={"id": "1"})
        assert (answer.status_code, answer.json()) == (404, {"detail": "Not Found"})


@pytest.mark.parametrize(
    "sent",
    ["rubbish", "https://example.com/draft/1", "1; drop", "", "9" * 26],
)
def test_only_digits_leave_the_box(sent: str) -> None:
    with TestClient(app_with("grade_draft=all")) as api:
        assert api.post("/api/v1/grade", json={"id": sent}).status_code == 422


def test_the_route_answers_a_stranger_and_reads_only_sleeper(
    sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = app_with("grade_draft=all")
    with TestClient(app) as api:
        advice = made_advice()
        monkeypatch.setattr(
            app.state,
            "grades",
            GradeService(app.state.sleeper_client, advice, ReportService(advice, sim=SIM)),
        )
        assert api.get("/api/v1/grade").json() == {"season": "2027"}
        ok = api.post("/api/v1/grade", json={"id": DRAFT_ID, "kind": "draft"})
        assert ok.status_code == 200, ok.text
        assert len(ok.json()["teams"]) == 8
        missing = api.post("/api/v1/grade", json={"id": "123"})
        assert (missing.status_code, missing.json()["detail"]) == (404, grade.NOT_FOUND)


@pytest.mark.parametrize(
    ("broken", "status", "words"),
    [(503, 503, grade.UNAVAILABLE), (None, 502, grade.UNREADABLE)],
)
def test_sleeper_down_or_talking_nonsense(
    sleeper: FakeSleeperAPI,
    monkeypatch: pytest.MonkeyPatch,
    broken: int | None,
    status: int,
    words: str,
) -> None:
    if broken:
        sleeper.broken[f"/draft/{DRAFT_ID}"] = broken
    else:
        sleeper.responses[f"/draft/{DRAFT_ID}"] = {"nonsense": True}
    app = app_with("grade_draft=all")
    with TestClient(app) as api:
        answer = api.post("/api/v1/grade", json={"id": DRAFT_ID, "kind": "draft"})
        assert (answer.status_code, answer.json()["detail"]) == (status, words)


@pytest.mark.parametrize(("features", "status"), [("", 404), ("grade_draft=all", 200)])
def test_the_page_is_there_only_while_the_switch_is_on(
    tmp_path: Path, features: str, status: int
) -> None:
    (tmp_path / "grade").mkdir()
    (tmp_path / "grade" / "index.html").write_text("<title>Grade your draft</title>")
    (tmp_path / "index.html").write_text("<title>Front</title>")
    app = create_app(Settings(environment="test", dashboard_dir=tmp_path, features=features))
    with TestClient(app) as web:
        for address in ("/app/grade/", "/app/grade/index.html", "/app/grade"):
            assert web.get(address).status_code == status, address
        assert web.get("/app/").status_code == 200
