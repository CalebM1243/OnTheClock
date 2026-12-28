"""A finished Sleeper league's rosters and player list (issue #2497): the teams as they
ended, each player's points of the season in the league's scoring, and everything that
gives advice still closed."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp.server.mcpserver.exceptions import ToolError

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.connector.tools import _still_playing
from ontheclock.domain.enums import Position
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import LEAGUE, ROUTE, install
from tests.unit.test_api_player_view import SCHEDULE, USER, Lines, _api, _weeks

SEASON_OVER = {"season": "2026", "season_type": "post", "week": 2}
FEBRUARY = {"season": "2026", "season_type": "off", "week": 0}
PLAYOFFS = {"playoff_week_start": 15, "playoff_teams": 2}
WEEK_AFTER_THE_FINAL = {"season": "2026", "season_type": "regular", "week": 16}


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    install(fake_sleeper, settings={"waiver_type": 2, "waiver_budget": 100, **PLAYOFFS})
    _weeks(fake_sleeper)
    return fake_sleeper


def _named(api: TestClient) -> None:
    listed = {
        pid: SleeperPlayer(pid, name, Position.RB, "KC", None)
        for pid, name in (("q1", "Quinn Alpha"), ("fa", "Fay Free"), ("theirs", "Theo Theirs"))
    }
    api.app.state.sleeper_players = SimpleNamespace(positions=lambda: listed)  # type: ignore[attr-defined]


def _get(api: TestClient, what: str, status: int = 200, **query: Any) -> dict[str, Any]:
    response = api.get(f"{ROUTE}/{what}", params={**USER, **query})
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    return body


@pytest.mark.parametrize("state", [WEEK_AFTER_THE_FINAL, SEASON_OVER, FEBRUARY, None])
def test_a_finished_league_shows_each_team_with_the_seasons_points(
    league: FakeSleeperAPI, state: dict[str, Any] | None
) -> None:
    """``None``: a later season's state, so this season's games aren't read."""
    league.responses["/state/nfl"] = state or {"season": "2027", "season_type": "pre", "week": 1}
    with _api(Lines(SCHEDULE)) as api:
        _named(api)
        if state == FEBRUARY:  # an offseason state of the same season is only over by status
            league.responses[f"/league/{LEAGUE}"]["status"] = "complete"
        body = _get(api, "trade-league")
    assert body["over"].startswith("This league's season ended after week 15.")
    assert body["weeksCounted"] == 0
    mine, theirs = body["teams"]
    assert (mine["mine"], theirs["mine"], theirs["label"]) == (True, False, "The Rivals")
    [him] = theirs["players"]
    assert (him["name"], him["rosPoints"]) == ("Theo Theirs", 0.0)
    assert ("seasonPoints" in him) is (state is not None)


@pytest.mark.parametrize("state", [WEEK_AFTER_THE_FINAL, SEASON_OVER])
def test_a_finished_league_lists_the_whole_season(
    league: FakeSleeperAPI, state: dict[str, Any]
) -> None:
    league.responses["/state/nfl"] = state
    with _api(Lines(SCHEDULE)) as api:
        _named(api)
        body = _get(api, "players", over="1")
        free = _get(api, "players", who="free")
    by_id = {p["playerId"]: p for p in body["players"]}
    assert body["over"].startswith("This league's season ended")
    assert body["firstWeek"] == 1 < body["weeks"]
    assert (by_id["theirs"]["status"], by_id["theirs"]["owner"]) == ("taken", "The Rivals")
    assert by_id["q1"]["status"] == "yours"
    assert (by_id["fa"]["status"], by_id["fa"]["expected"]) == ("free", None)
    assert by_id["fa"]["points"] > 0
    assert {p["status"] for p in free["players"]} == {"free"}


def test_the_advice_stays_closed(league: FakeSleeperAPI) -> None:
    league.responses["/state/nfl"] = SEASON_OVER
    body = {"teamA": "1", "teamB": "2", "aGives": ["r1"], "bGives": ["theirs"]}
    with _api(Lines(SCHEDULE)) as api:
        assert api.post(f"{ROUTE}/trade-analysis", json=body).status_code == 409
        assert api.post(f"{ROUTE}/trade-ideas", json={"team": "1"}).status_code == 409
        _get(api, "waivers", status=409)


def test_during_the_season_nothing_is_added(league: FakeSleeperAPI) -> None:
    with _api(Lines(SCHEDULE)) as api:
        rosters = _get(api, "trade-league")
        listed = _get(api, "players")
    assert "over" not in rosters
    assert "over" not in listed
    assert all("seasonPoints" not in p for t in rosters["teams"] for p in t["players"])


@pytest.mark.parametrize("status", ["pre_draft", "drafting"])
def test_a_league_that_never_drafted_has_nothing_to_look_back_at(
    league: FakeSleeperAPI, status: str
) -> None:
    league.responses["/state/nfl"] = SEASON_OVER
    league.responses[f"/league/{LEAGUE}"]["status"] = status
    with _api(Lines(SCHEDULE)) as api:
        _get(api, "trade-league", status=409)
        _get(api, "players", status=409)


def test_a_decided_guillotine_league_keeps_the_winners_team(league: FakeSleeperAPI) -> None:
    league.responses[f"/league/{LEAGUE}"]["settings"]["type"] = 3
    league.responses["/state/nfl"] = SEASON_OVER
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[1]["players"] = []  # knocked out: back to everyone
    rosters[1]["settings"] = {"eliminated": 5}
    with _api(Lines(SCHEDULE)) as api:
        body = _get(api, "trade-league")
    mine, theirs = body["teams"]
    assert mine["players"]
    assert theirs["players"] == []


def test_the_connector_says_the_season_is_over_instead_of_a_roster_of_noughts() -> None:
    _still_playing({"teams": []})
    with pytest.raises(ToolError, match="ended after week 15"):
        _still_playing({"over": "This league's season ended after week 15."})
