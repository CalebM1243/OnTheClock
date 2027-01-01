"""The season preview between the draft and week 1 (#2714): a made-up Sleeper league and
a made-up ESPN one, with no week played."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.domain.models import SeasonSettings
from ontheclock.main import create_app
from ontheclock.report.build import report_draft
from ontheclock.report.preview import PreviewLeague, PreviewTeam, preview_league
from ontheclock.sealing import DataKey
from ontheclock.season_preview_store import MAX_PER_ACCOUNT, SeasonPreviewStore
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_grade import DRAFT, DRAFT_ID, PICKS, made_advice
from tests.unit.test_report_build import BASELINES, snake

LEAGUE = "1180000000000000999"
ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}/season-preview"
ESPN = "/api/v1/espn/leagues/555/season-preview"


# ------------------------------------------------------------- the calculation


def _from_draft(season: SeasonSettings | None) -> tuple[Any, Any]:
    """The report on a made-up draft, and the preview of the same rosters."""
    engine = snake(season=season)
    report = report_draft(engine, BASELINES)
    slots = engine.context.slot_to_manager_id
    states = {s.manager_id: s for s in engine.snapshot().teams}
    teams = tuple(
        PreviewTeam(team=slot, players=tuple(e.player for e in states[slots[slot]].entries))
        for slot in sorted(slots)
    )
    league = PreviewLeague(engine.context.roster, season, teams)
    rows, fmt = preview_league(league, BASELINES)
    return report, (rows, fmt)


@pytest.mark.parametrize(
    "season",
    [
        None,
        SeasonSettings(regular_weeks=14, playoff_teams=3),
        SeasonSettings(regular_weeks=13, playoff_teams=4, round_weeks=(1, 2), median_game=True),
    ],
)
def test_the_odds_are_those_of_the_draft_report(season: SeasonSettings | None) -> None:
    report, (rows, fmt) = _from_draft(season)
    reported = {t.slot: t for t in report.teams}
    for row in rows:
        same = reported[row.team]
        assert (row.playoffs, row.title, row.points) == (same.playoffs, same.title, same.points)
        assert (row.finish_best, row.finish_worst) == (same.finish_best, same.finish_worst)
    if fmt is not None:
        assert sum(r.playoffs or 0 for r in rows) == pytest.approx(fmt.playoff_teams, abs=0.001)
        assert sum(r.title or 0 for r in rows) == pytest.approx(1, abs=0.001)


def test_byes_go_to_the_top_seeds_when_the_bracket_is_short() -> None:
    _report, (rows, _fmt) = _from_draft(SeasonSettings(regular_weeks=14, playoff_teams=3))
    assert sum(r.bye or 0 for r in rows) == pytest.approx(1, abs=0.001)
    _report, (rows, _fmt) = _from_draft(SeasonSettings(regular_weeks=14, playoff_teams=4))
    assert all(r.bye is None for r in rows)


def test_a_player_who_changed_teams_changes_both() -> None:
    engine = snake()
    slots = engine.context.slot_to_manager_id
    states = {s.manager_id: s for s in engine.snapshot().teams}
    rosters = [[e.player for e in states[slots[s]].entries] for s in sorted(slots)]

    def points(given: list[list[Any]]) -> list[float]:
        teams = tuple(PreviewTeam(i, tuple(r)) for i, r in enumerate(given))
        league = PreviewLeague(engine.context.roster, None, teams)
        return [r.points for r in preview_league(league, BASELINES)[0]]

    before = points(rosters)
    rosters[0][0], rosters[1][0] = rosters[1][0], rosters[0][0]
    after = points(rosters)
    assert after[0] != before[0]
    assert after[1] != before[1]


def test_the_store_keeps_the_newest_leagues(tmp_path: Path) -> None:
    store = SeasonPreviewStore(tmp_path / "previews.sqlite3", DataKey("k" * 32))
    for n in range(MAX_PER_ACCOUNT + 2):
        store.put("1", "sleeper", str(n), "{}")
    assert store.count("1") == MAX_PER_ACCOUNT
    assert store.get("1", "sleeper", "0") is None
    assert store.get("1", "sleeper", str(MAX_PER_ACCOUNT + 1)) == "{}"
    assert store.get("2", "sleeper", str(MAX_PER_ACCOUNT + 1)) is None
    assert store.delete_account("1") == MAX_PER_ACCOUNT
    store.close()


# ------------------------------------------------------------------- the routes


class Lines:
    """Week 1's games; ``kickoff`` moves."""

    def __init__(self) -> None:
        self.kickoff = datetime.now(UTC) + timedelta(days=5)

    async def week(self, season: int, week: int) -> Any:
        return SimpleNamespace(games={"KC": SimpleNamespace(kickoff=self.kickoff)})


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    fake_sleeper.load_scenario("mock_linear")
    picks = [{**p, "roster_id": p["draft_slot"]} for p in PICKS]
    r = fake_sleeper.responses
    r[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE, "season": "2027", "status": "in_season", "draft_id": DRAFT_ID,
        "total_rosters": 8, "roster_positions": ["RB", "WR", "FLEX"], "scoring_settings": {},
        "settings": {"type": 0, "playoff_week_start": 15, "playoff_teams": 6},
    }  # fmt: skip
    r[f"/draft/{DRAFT_ID}"] = {**DRAFT, "status": "complete"}
    r[f"/draft/{DRAFT_ID}/picks"] = picks
    r[f"/league/{LEAGUE}/rosters"] = [
        {
            "roster_id": n,
            "owner_id": str(n),
            "players": [p["player_id"] for p in picks if p["roster_id"] == n],
            "settings": {},
        }
        for n in range(1, 9)
    ]
    r[f"/league/{LEAGUE}/users"] = [
        {"user_id": "3", "display_name": "three", "metadata": {"team_name": "Little Lambs"}}
    ]
    r["/user/three"] = {"user_id": "3", "username": "three"}
    r[f"/league/{LEAGUE}/matchups/1"] = [
        {"roster_id": n, "matchup_id": (n + 1) // 2} for n in range(1, 9)
    ]
    return fake_sleeper


@pytest.fixture
def lines() -> Lines:
    return Lines()


def _served(lines: Lines) -> Iterator[TestClient]:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as client:
        app.state.advice = made_advice()
        app.state.game_lines = lines
        yield client


@pytest.fixture
def api(lines: Lines) -> Iterator[TestClient]:
    yield from _served(lines)


def test_a_sleeper_league_gets_a_preview(league: FakeSleeperAPI, api: TestClient) -> None:
    response = api.get(ROUTE, params={"user": "three"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["season"], body["frozen"], body["myTeam"]) == ("2027", False, 3)
    assert (body["regularWeeks"], body["playoffTeams"], body["leagueSettings"]) == (14, 6, True)
    teams = {t["team"]: t for t in body["teams"]}
    assert len(teams) == 8
    assert teams[3]["name"] == "Little Lambs"
    assert teams[1]["name"] == "Team 1"
    assert (teams[1]["opponent"], teams[2]["opponent"]) == (2, 1)
    assert sum(t["playoffs"] for t in teams.values()) == pytest.approx(6, abs=0.001)
    assert sum(t["title"] for t in teams.values()) == pytest.approx(1, abs=0.001)
    assert sum(t["bye"] for t in teams.values()) == pytest.approx(2, abs=0.001)
    assert [s["label"] for s in teams[3]["lineup"]] == ["RB", "WR", "FLEX"]
    named = [s for t in teams.values() for s in t["lineup"] if s["playerName"]]
    assert named
    assert all(s["playerId"].startswith("sleeper:") for s in named)


def test_from_week_one_the_last_preview_is_answered_unchanged(
    league: FakeSleeperAPI, api: TestClient, lines: Lines
) -> None:
    before = api.get(ROUTE).json()
    lines.kickoff = datetime.now(UTC) - timedelta(hours=1)
    league.responses[f"/league/{LEAGUE}/rosters"][0]["settings"] = {"wins": 1}
    league.responses[f"/league/{LEAGUE}/rosters"][0]["players"] = []
    after = api.get(ROUTE).json()
    assert after["frozen"] is True
    assert after["madeAt"] == before["madeAt"]
    assert [t["playoffs"] for t in after["teams"]] == [t["playoffs"] for t in before["teams"]]
    assert after["teams"][0]["winsNow"] == 1


def test_a_league_that_had_none_before_week_one_says_so(
    league: FakeSleeperAPI, api: TestClient, lines: Lines
) -> None:
    lines.kickoff = datetime.now(UTC) - timedelta(hours=1)
    response = api.get(ROUTE)
    assert response.status_code == 409
    assert "before week 1" in response.json()["detail"]


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"status": "drafting"}, "drafted"),
        ({"draft_id": None}, "drafted"),
        ({"season": "2026"}, "coming season"),
        ({"settings": {"type": 0, "best_ball": 1}}, "best ball"),
        ({"settings": {"type": 3}}, "guillotine"),
        ({"roster_positions": ["QB", "RB", "RB", "WR", "WR"]}, "empty starting spots"),
    ],
)
def test_what_cannot_be_previewed_is_said_plainly(
    league: FakeSleeperAPI, api: TestClient, change: dict[str, Any], said: str
) -> None:
    league.responses[f"/league/{LEAGUE}"].update(change)
    response = api.get(ROUTE)
    assert response.status_code == 409, response.text
    assert said in response.json()["detail"]


def test_a_draft_still_going_has_no_preview(league: FakeSleeperAPI, api: TestClient) -> None:
    league.responses[f"/draft/{DRAFT_ID}"]["status"] = "drafting"
    assert api.get(ROUTE).status_code == 409


def test_an_unknown_league_and_a_broken_sleeper(league: FakeSleeperAPI, api: TestClient) -> None:
    assert api.get("/api/v1/sleeper/leagues/1/season-preview").status_code == 404
    league.broken[f"/league/{LEAGUE}/rosters"] = 503
    assert api.get(ROUTE).status_code == 503


def _espn_snapshot() -> dict[str, Any]:
    """A 4-team league starting an RB and a WR, its players named as the projections are."""
    named = [p["metadata"] for p in PICKS if p["metadata"]["position"] in ("RB", "WR")]
    backs = [m for m in named if m["position"] == "RB"][:4]
    wide = [m for m in named if m["position"] == "WR"][:4]
    players = [
        {
            "id": n + 1,
            "fullName": f"{m['first_name']} {m['last_name']}",
            "defaultPositionId": 2 if m["position"] == "RB" else 3,
        }
        for n, m in enumerate([*backs, *wide])
    ]
    return {
        "season": 2027, "period": 1, "teamId": 2, "opponentTeamId": 3, "drafted": True,
        "lineupSlotCounts": {"2": 1, "4": 1, "20": 2},
        "scoringItems": [{"statId": 53, "points": 1}],
        "regularWeeks": 14, "playoffTeams": 2,
        "teams": [{"id": t, "name": f"Club {t}", "players": [t, t + 4]} for t in range(1, 5)],
        "players": players,
    }  # fmt: skip


def test_an_espn_league_gets_a_preview(api: TestClient, lines: Lines) -> None:
    real, api.app.state.game_lines = lines, None  # type: ignore[attr-defined]
    assert api.get(ESPN).status_code == 404
    posted = api.post("/api/v1/espn/leagues/555/waivers", json=_espn_snapshot())
    assert posted.status_code == 200, posted.text
    api.app.state.game_lines = real  # type: ignore[attr-defined]
    response = api.get(ESPN)
    assert response.status_code == 200, response.text
    body = response.json()
    teams = {t["team"]: t for t in body["teams"]}
    assert body["myTeam"] == 2
    assert teams[2]["name"] == "Club 2"
    assert (teams[2]["opponent"], teams[3]["opponent"], teams[1]["opponent"]) == (3, 2, None)
    assert sum(t["playoffs"] for t in teams.values()) == pytest.approx(2, abs=0.001)
    assert all(s["playerName"] for t in teams.values() for s in t["lineup"])
