"""Scouting reports for a (fake) Sleeper league, through the service and the route."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.privacy import ExclusionList
from ontheclock.scouting.report import ScoutingReport
from ontheclock.scouting.service import UNREADABLE, Models, ScoutingService
from ontheclock.sessions.history import HistorySettings
from ontheclock.sessions.predictions import ModelStore
from tests.conftest import FakeSleeperAPI, load_sleeper
from tests.prediction_helpers import add_adp_season, write_sleeper_models

SCENARIO = "league_snake_3rr"
LEAGUE = "1180000000000000001"
LAST_YEAR = "1050000000000000001"


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    folder = write_sleeper_models(tmp_path / "models")
    add_adp_season(folder, "2026/ppr-sf")
    return folder


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    """The fixture league before its draft (order set, no picks), with last season."""
    fake_sleeper.load_scenario(SCENARIO)
    draft = load_sleeper(SCENARIO, "draft")
    before = draft | {"status": "pre_draft"}
    fake_sleeper.responses[f"/draft/{draft['draft_id']}"] = before
    fake_sleeper.responses[f"/draft/{draft['draft_id']}/picks"] = []
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"] = [before]
    fake_sleeper.add_past_season(SCENARIO, league_id=LAST_YEAR, season="2026")
    return fake_sleeper


def service(
    client: SleeperClient, models_dir: Path | None, tmp_path: Path, *, history: bool = True
) -> ScoutingService:
    settings = HistorySettings(exclusions_file=tmp_path / "exclusions", salt_file=tmp_path / "salt")
    store = ModelStore(models_dir, runs=200) if models_dir is not None else None
    models = Models(store.loaded, store.predictor_for) if store is not None else None
    return ScoutingService(client, settings if history else None, models)


async def test_a_league_before_its_draft_gets_habits_and_predicted_picks(
    league: FakeSleeperAPI, sleeper_client: SleeperClient, models_dir: Path, tmp_path: Path
) -> None:
    report = await service(sleeper_client, models_dir, tmp_path).sleeper(LEAGUE)
    assert report.seasons_read == ("2026",)
    assert report.early_rounds == 2
    assert len(report.leaguemates) == 12
    owned = [m for m in report.leaguemates if m.seasons == 1]
    assert len(owned) == 11  # one team has nobody behind it
    assert all(m.confidence_text == "1 season: low confidence" for m in owned)
    assert all({h.key for h in m.habits} <= {"first_k", "first_def"} for m in owned)
    # Rounds 1-2 of a 12-team draft: 24 picks, two per team, in slot order.
    picks = sorted(p.pick_no for m in report.leaguemates for p in m.early_picks)
    assert picks == list(range(1, 25))
    first = next(m for m in report.leaguemates if m.team_slot == 1)
    # Its own two picks, and pick 16, which the fixture's team in slot 4 traded to it.
    assert [p.pick_no for p in first.early_picks] == [1, 16, 24]
    # The best ADP (4984) is a keeper on a roster: the best one left goes first.
    assert first.early_picks[0].likely[0].player_id == "5000"
    # Names are team names (or the seat), never account names.
    users = load_sleeper(SCENARIO, "users")
    dumped = report.model_dump_json()
    for user in users:
        assert user["user_id"] not in dumped
        if not (user.get("metadata") or {}).get("team_name"):
            assert user["display_name"] not in dumped
    assert "Team Ppr" in {m.team_name for m in report.leaguemates}


async def test_reports_are_kept_and_made_once(
    league: FakeSleeperAPI, sleeper_client: SleeperClient, models_dir: Path, tmp_path: Path
) -> None:
    scouting = service(sleeper_client, models_dir, tmp_path)
    one, two = await asyncio.gather(scouting.sleeper(LEAGUE), scouting.sleeper(LEAGUE))
    assert one is two
    calls = len(league.calls)
    assert await scouting.sleeper(LEAGUE) is one
    assert len(league.calls) == calls  # kept: Sleeper not read again


async def test_at_most_max_kept_reports_are_kept_oldest_dropped(
    sleeper_client: SleeperClient, tmp_path: Path
) -> None:
    scouting = ScoutingService(sleeper_client, None, None, max_kept=2)
    made: list[str] = []

    async def make(league_id: str) -> ScoutingReport:
        made.append(league_id)
        return ScoutingReport(platform="sleeper", seasons_read=(), teams=0, leaguemates=())

    scouting._make = make  # type: ignore[method-assign]
    for league_id in ("1", "2", "1", "3", "2", "1"):
        await scouting.sleeper(league_id)
    # "1" and "2" kept; "3" pushes out "1" (oldest kept), so "1" is made again at the end
    # while "2" is still kept.
    assert made == ["1", "2", "3", "1"]


async def test_an_unreadable_opt_out_list_shows_nobody(
    league: FakeSleeperAPI, sleeper_client: SleeperClient, models_dir: Path, tmp_path: Path
) -> None:
    (tmp_path / "exclusions").mkdir()  # can't be read as the list
    report = await service(sleeper_client, models_dir, tmp_path).sleeper(LEAGUE)
    assert report.leaguemates == ()
    assert report.seasons_read == ()
    assert report.notes == (UNREADABLE,)


async def test_excluded_people_are_left_out(
    league: FakeSleeperAPI, sleeper_client: SleeperClient, models_dir: Path, tmp_path: Path
) -> None:
    draft = load_sleeper(SCENARIO, "draft")
    someone, slot = next(iter(draft["draft_order"].items()))
    exclusions = ExclusionList.load(tmp_path / "exclusions", salt_file=tmp_path / "salt")
    exclusions.add(someone)
    exclusions.save(tmp_path / "exclusions")
    report = await service(sleeper_client, models_dir, tmp_path).sleeper(LEAGUE)
    assert len(report.leaguemates) == 11
    assert slot not in {m.team_slot for m in report.leaguemates}


async def test_without_history_or_models_the_report_says_why(
    league: FakeSleeperAPI, sleeper_client: SleeperClient, tmp_path: Path
) -> None:
    off = await service(sleeper_client, None, tmp_path, history=False).sleeper(LEAGUE)
    assert off.notes == ("Past drafts are turned off on this server.",)
    assert all(m.seasons == 0 for m in off.leaguemates)
    bare = await service(sleeper_client, None, tmp_path).sleeper(LEAGUE)
    assert bare.early_rounds == 0
    assert "No pick model on this server: predicted picks are left out." in bare.notes
    # Habits need no model: K and D/ST timing are still read.
    assert sum(m.seasons == 1 for m in bare.leaguemates) == 11


async def test_a_draft_under_way_or_finished_gets_no_predicted_picks(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient, models_dir: Path, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario(SCENARIO)  # the fixture draft is under way
    report = await service(sleeper_client, models_dir, tmp_path).sleeper(LEAGUE)
    assert report.early_rounds == 0
    assert "The draft has started: the draft panel has the live predictions." in report.notes


def test_the_route(league: FakeSleeperAPI, models_dir: Path, tmp_path: Path) -> None:
    settings = Settings(
        environment="test",
        api_requests_per_minute=100_000,
        models_dir=models_dir,
        profile_exclusions_file=tmp_path / "exclusions",
        profile_salt_file=tmp_path / "salt",
    )
    with TestClient(create_app(settings)) as api:
        answer = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/scouting")
        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert len(body["leaguemates"]) == 12
        assert body["earlyRounds"] == 2
        assert api.get("/api/v1/sleeper/leagues/999/scouting").status_code == 404
        assert api.get("/api/v1/sleeper/leagues/abc/scouting").status_code == 422
