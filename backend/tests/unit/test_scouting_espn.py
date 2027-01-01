"""The ESPN scouting report: the extension sends a league's past drafts from the league
page (team names and owner keys only); the server makes the report, keeps the drafts
for the account like the draft room's, and keeps the report for the dashboard."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.scouting import MAX_SCOUTING_BYTES
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.privacy import ExclusionList
from ontheclock.scouting import store as store_module
from ontheclock.scouting.report import ScoutingReport
from ontheclock.scouting.service import ESPN_EARLY, UNREADABLE
from ontheclock.scouting.store import KEEP_SECONDS, MAX_LEAGUES_PER_CALLER, ReportStore
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import TEAM_IDS, espn_past_season, owner_key, whole_list
from tests.prediction_helpers import add_adp_season, write_sleeper_models
from tests.unit.test_accounts import ADMIN
from tests.unit.test_espn_history import sleeper_index_payload
from tests.unit.test_league_imports import IMPORTS, new_account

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
    fake_sleeper.responses["/players/nfl"] = whole_list(sleeper_index_payload())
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


# ------------------------------------------------------------ accounts and privacy


def accounts_api(fake_sleeper: FakeSleeperAPI, tmp_path: Path, models_dir: Path) -> TestClient:
    return api(
        fake_sleeper,
        tmp_path,
        models_dir=models_dir,
        accounts_db=tmp_path / "accounts.sqlite3",
        admin_token=ADMIN,
    )


def test_an_accounts_drafts_are_kept_and_its_report_is_its_own(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    with accounts_api(fake_sleeper, tmp_path, models_dir) as client:
        caleb, friend = new_account(client), new_account(client, "friend")
        sent = client.post(PATH, json=snapshot("2026", "2025"), headers=caleb)
        assert sent.status_code == 200, sent.text
        assert client.get(IMPORTS, headers=caleb).json() == []  # not shared: nothing kept
        shared = {"season": 2026, "seasons": snapshot("2025")["seasons"]}
        share_path = PATH.removesuffix("scouting") + "share"
        assert client.post(share_path, json=shared, headers=caleb).status_code == 200
        sent = client.post(PATH, json=snapshot("2026", "2025"), headers=caleb)
        assert sent.status_code == 200, sent.text
        # Shared: the report's read refreshes it (no league id shown).
        (league,) = client.get(IMPORTS, headers=caleb).json()
        assert (league["platform"], league["seasons"]) == ("espn", ["2026", "2025"])
        kept = client.get("/api/v1/account", headers=caleb).json()["kept"]
        assert {"what": "ESPN leagues' scouting reports", "count": 1} in kept
        # Another account sees neither.
        assert client.get(PATH, headers=friend).status_code == 404
        assert client.get(IMPORTS, headers=friend).json() == []
        # Deleting the account drops the report too.
        gone = client.request("DELETE", "/api/v1/account", json={"confirm": "caleb"}, headers=caleb)
        assert gone.status_code == 200, gone.text
        store = client.app.state.espn_scouting  # type: ignore[attr-defined]
        assert sum(store.count(f"account:{n}") for n in range(1, 5)) == 0


def test_a_report_made_while_the_account_is_deleted_is_not_kept(
    fake_sleeper: FakeSleeperAPI,
    models_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Issue #226: the read was let in before DELETE and writes after the delete's last
    drop; the report and the drafts are dropped again, not kept under the dead id."""
    with accounts_api(fake_sleeper, tmp_path, models_dir) as client:
        caleb = new_account(client)
        state: Any = client.app.state  # type: ignore[attr-defined]
        account_id = state.accounts.get("caleb").id
        real = state.scouting.espn

        async def delete_then_report(*args: Any) -> ScoutingReport:
            state.accounts.delete("caleb")
            state.account_data.forget(account_id)  # the delete's last drop
            report: ScoutingReport = await real(*args)
            return report  # kept after it

        monkeypatch.setattr(state.scouting, "espn", delete_then_report)
        client.post(PATH, json=snapshot("2026"), headers=caleb)
        assert state.espn_scouting.count(f"account:{account_id}") == 0
        assert len(state.imports) == 0


def test_an_opted_out_owner_new_this_season_is_never_shown(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    exclusions = ExclusionList.load(tmp_path / "exclusions", salt_file=tmp_path / "salt")
    exclusions.add(owner_key(99))
    exclusions.save(tmp_path / "exclusions")
    body = snapshot("2026")
    body["teams"][1]["ownerKey"] = owner_key(99)  # in no past draft
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        report = client.post(PATH, json=body).json()
    names = [m["teamName"] for m in report["leaguemates"]]
    assert "Club 2" not in names
    assert len(names) == len(TEAM_IDS) - 1


def test_a_body_over_the_cap_is_refused_unread(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        too_big = client.post(PATH, content=b" " * (MAX_SCOUTING_BYTES + 1))
        assert too_big.status_code == 413
        assert client.get(PATH).status_code == 404


def test_teams_with_the_same_name_keep_the_order_of_their_ids(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    body = snapshot("2026")
    body["teams"] = [{**team, "name": "Club"} for team in reversed(body["teams"])]
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        report = client.post(PATH, json=body).json()
    assert [m["managerId"] for m in report["leaguemates"]] == [str(t) for t in TEAM_IDS]


def test_the_store_drops_the_least_recently_written(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store_module, "MAX_CALLERS", 2)
    monkeypatch.setattr(store_module, "MAX_LEAGUES_PER_CALLER", 2)
    store = ReportStore(monotonic=lambda: 0.0)
    report = ScoutingReport(platform="espn", seasons_read=(), teams=0, leaguemates=())
    store.put("a", "1", report)
    store.put("b", "1", report)
    store.put("a", "2", report)  # "a" written last: "b" goes first
    store.put("c", "1", report)
    assert (store.count("a"), store.count("b"), store.count("c")) == (2, 0, 1)
    store.put("a", "1", report)  # league "1" written again: "2" is the oldest now
    store.put("a", "3", report)
    assert store.get("a", "2") is None
    assert store.get("a", "1") is report
    assert store.get("a", "3") is report


def test_a_report_from_a_league_that_has_not_drafted_stays_kept_for_weeks(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    """Issue #997, without a restart: the POST itself sets the life (100 days with
    ``drafted: false``, a week with ``true`` or no flag from an older extension)."""
    now = [1000.0]
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        client.app.state.espn_scouting = ReportStore(monotonic=lambda: now[0])  # type: ignore[attr-defined]
        for league, flag in (("1", False), ("2", True), ("3", None)):
            body = snapshot("2025")
            if flag is not None:
                body["drafted"] = flag
            path = f"/api/v1/espn/leagues/{league}/scouting"
            assert client.post(path, json=body).status_code == 200
        now[0] += 6 * 86400
        assert [client.get(f"/api/v1/espn/leagues/{n}/scouting").status_code for n in "123"] == [
            200,
            200,
            200,
        ]
        now[0] += 2 * 86400  # day 8
        assert [client.get(f"/api/v1/espn/leagues/{n}/scouting").status_code for n in "123"] == [
            200,
            404,
            404,
        ]
        now[0] += 91 * 86400  # day 99
        assert client.get("/api/v1/espn/leagues/1/scouting").status_code == 200
        now[0] += 1 * 86400  # day 100
        assert client.get("/api/v1/espn/leagues/1/scouting").status_code == 404
