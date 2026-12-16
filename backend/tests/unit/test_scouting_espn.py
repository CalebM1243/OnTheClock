"""The ESPN scouting report: the extension sends a league's past drafts from the league
page (team names and owner keys only); the server makes the report, keeps the drafts
for the account like the draft room's, and keeps the report for the dashboard."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.privacy import ExclusionList
from ontheclock.scouting.report import ScoutingReport
from ontheclock.scouting.service import ESPN_EARLY, UNREADABLE
from ontheclock.scouting.store import KEEP_SECONDS, MAX_LEAGUES_PER_CALLER, ReportStore
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import TEAM_IDS, espn_past_season, owner_key
from tests.prediction_helpers import add_adp_season, write_sleeper_models
from tests.unit.test_espn_history import sleeper_index_payload

LEAGUE = "424242"
PATH = f"/api/v1/espn/leagues/{LEAGUE}/scouting"
SWID = "{11111111-1111-4111-8111-111111111111}"


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    folder = write_sleeper_models(tmp_path / "models")
    add_adp_season(folder, "2025/ppr")
    add_adp_season(folder, "2026/ppr")
    return folder


def snapshot(*seasons: str, season: int = 2026) -> dict[str, Any]:
    return {
        "season": season,
        "teams": [
            {"id": team, "name": f"Club {team}", "ownerKey": owner_key(team)} for team in TEAM_IDS
        ],
        "seasons": [espn_past_season(s) for s in seasons],
    }


def api(fake_sleeper: FakeSleeperAPI, tmp_path: Path, **settings: object) -> TestClient:
    fake_sleeper.responses["/players/nfl"] = sleeper_index_payload()
    values: dict[str, object] = {
        "environment": "test",
        "api_requests_per_minute": 100_000,
        "profile_exclusions_file": tmp_path / "exclusions",
        "profile_salt_file": tmp_path / "salt",
        **settings,
    }
    return TestClient(create_app(Settings(**values)))  # type: ignore[arg-type]


def test_a_league_page_read_makes_a_report_kept_for_the_dashboard(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        assert client.get(PATH).status_code == 404  # nothing sent yet
        # This season's finished draft counts (the page is read after the draft), and
        # next season's never does.
        sent = client.post(PATH, json=snapshot("2026", "2025", "2027"))
        assert sent.status_code == 200, sent.text
        body = sent.json()
        assert body["platform"] == "espn"
        assert body["seasonsRead"] == ["2026", "2025"]
        assert body["earlyRounds"] == 0
        assert ESPN_EARLY in body["notes"]
        assert "2027: not an earlier season than this draft's" in body["notes"]
        assert body["readAt"] is not None
        mates = body["leaguemates"]
        # No draft order before the draft room: teams by name.
        assert [m["teamName"] for m in mates] == sorted(f"Club {t}" for t in TEAM_IDS)
        assert {m["seasons"] for m in mates} == {2}
        assert client.get(PATH).json() == body
        assert client.get("/api/v1/espn/leagues/1/scouting").status_code == 404


def test_teams_are_matched_by_owner_key_and_raw_espn_ids_are_dropped(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    body = snapshot("2026")
    body["teams"][0]["ownerKey"] = SWID  # an ESPN account id: never kept, never matched
    body["teams"][1]["ownerKey"] = owner_key(99)  # someone new this season
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        report = ScoutingReport.model_validate(client.post(PATH, json=body).json())
    seasons = {m.team_name: m.seasons for m in report.leaguemates}
    assert seasons["Club 1"] == 0
    assert seasons["Club 2"] == 0
    assert seasons["Club 3"] == 1
    assert SWID not in report.model_dump_json()


def test_people_who_opted_out_are_never_shown(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    exclusions = ExclusionList.load(tmp_path / "exclusions", salt_file=tmp_path / "salt")
    exclusions.add(owner_key(5))
    exclusions.save(tmp_path / "exclusions")
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        report = client.post(PATH, json=snapshot("2026")).json()
    names = [m["teamName"] for m in report["leaguemates"]]
    assert "Club 5" not in names
    assert len(names) == len(TEAM_IDS) - 1


def test_without_the_opt_out_list_or_models_the_report_says_why(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    with api(fake_sleeper, tmp_path, models_dir=models_dir, profile_exclusions_file=None) as client:
        off = client.post(PATH, json=snapshot("2026"))
    assert off.status_code == 200, off.text
    assert off.json()["notes"] == ["Past drafts are turned off on this server."]
    assert {m["seasons"] for m in off.json()["leaguemates"]} == {0}
    with api(fake_sleeper, tmp_path) as client:  # no pick model: habits, but no ADP habit
        bare = client.post(PATH, json=snapshot("2026")).json()
    assert "No ADP tables on this server: the ADP habit is left out." in bare["notes"]
    assert {m["seasons"] for m in bare["leaguemates"]} == {1}


def test_an_unreadable_opt_out_list_shows_nobody(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    (tmp_path / "exclusions").mkdir()
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        report = client.post(PATH, json=snapshot("2026")).json()
    assert report["leaguemates"] == []
    assert report["notes"] == [UNREADABLE]


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b.update(season=1900),
        lambda b: b.update(teams=[{"id": 1, "name": "", "ownerKey": None}]),
        lambda b: b.update(seasons=[espn_past_season(str(2015 + n)) for n in range(6)]),
        lambda b: b.pop("teams"),
    ],
)
def test_unusable_snapshots_are_refused(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path, change: Any
) -> None:
    body = snapshot("2026")
    change(body)
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        answer = client.post(PATH, json=body)
        assert answer.status_code == 422
        assert "Club" not in answer.text  # the error never echoes the league's names
        assert client.post("/api/v1/espn/leagues/abc/scouting", json=body).status_code == 422


def test_the_store_keeps_a_week_ten_leagues_and_forgets_on_request() -> None:
    now = [0.0]
    store = ReportStore(monotonic=lambda: now[0])
    report = ScoutingReport(platform="espn", seasons_read=(), teams=0, leaguemates=())
    for n in range(MAX_LEAGUES_PER_CALLER + 1):
        store.put("me", str(n), report)
    assert store.count("me") == MAX_LEAGUES_PER_CALLER
    assert store.get("me", "0") is None
    assert store.get("me", "1") is report
    assert store.get("you", "1") is None
    now[0] = KEEP_SECONDS
    assert store.get("me", "1") is None
    assert store.count("me") == 0
    store.put("me", "1", report)
    assert store.forget("me") == 1
    assert store.forget("me") == 0
