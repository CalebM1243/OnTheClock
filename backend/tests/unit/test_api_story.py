"""The week story routes (docs/STORY.md): a (fake) live Sleeper league and an ESPN history."""

from __future__ import annotations

from typing import Any

from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_transactions import LEAGUE, _api, _history, league  # noqa: F401

ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}/story"


def test_the_last_finished_week_is_told_with_team_names_and_the_series(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}
    with _api() as api:
        response = api.get(ROUTE)
        assert response.status_code == 200, response.text
        story = response.json()
        # The state says week 3 is being played: week 2 is the last finished.
        assert (story["week"], story["finishedWeeks"]) == (2, [1, 2])
        assert story["season"] == 2026
        assert not story["playoff"]
        assert not story["guillotine"]
        game = story["games"][0]
        assert (game["first"]["team"], game["first"]["points"]) == (1, 28.0)
        assert (game["second"]["team"], game["second"]["points"]) == (2, 11.0)
        assert game["first"]["name"] == "Team 1"
        assert game["winner"] == 1
        assert game["margin"] == 17.0
        assert [p["name"] for p in game["first"]["starters"]] == ["P star", "P other"]
        assert game["first"]["leftOnBench"] == 0.0
        assert game["second"]["swap"] is None or game["second"]["swap"]["gain"] > 0
        # Both meetings so far: team 2 won week 1 (20 to 14), team 1 week 2.
        series = game["series"]
        assert (series["firstWins"], series["secondWins"]) == (1, 1)
        assert series["runBefore"] == -1
        assert series["runAfter"] == 1
        assert series["endedRun"] == 1
        assert {a["kind"] for a in story["awards"]} >= {"high_score", "luckiest_win"}
        recap = story["recap"]
        assert recap["games"][0]["game"] == 0
        assert recap["headline"] == recap["games"][0]["headline"]
        assert recap["chat"].startswith("WEEK 2")
        assert len(recap["chat"]) <= 700
        assert "--- end of facts ---" in recap["ai"]
        one = api.get(ROUTE, params={"week": 1}).json()
        assert one["week"] == 1
        assert one["games"][0]["first"]["team"] == 2
        assert one["games"][0]["series"]["firstWins"] == 1


def test_a_week_still_being_played_or_never_played_is_never_half_told(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}
    with _api() as api:
        for week in (3, 9):
            response = api.get(ROUTE, params={"week": week})
            assert response.status_code == 409, response.text
            assert "no recap" in response.json()["detail"]
        assert api.get(ROUTE, params={"week": 0}).status_code == 422
        assert api.get("/api/v1/sleeper/leagues/abc/story").status_code == 422


def test_the_first_week_of_the_season_has_nothing_to_tell(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 1}
    with _api() as api:
        response = api.get(ROUTE)
        assert response.status_code == 409
        assert "no week has been played yet" in response.json()["detail"]


def test_a_past_season_is_told_through_its_last_week(league: FakeSleeperAPI) -> None:  # noqa: F811
    league.responses["/state/nfl"] = {"season": "2027", "season_type": "regular", "week": 1}
    for week in range(4, 19):  # a finished season is read to its last week; nothing was played
        league.responses[f"/league/{LEAGUE}/matchups/{week}"] = []
        league.responses[f"/league/{LEAGUE}/transactions/{week}"] = []
    with _api() as api:
        story = api.get(ROUTE).json()
        assert story["week"] == 3
        assert story["finishedWeeks"] == [1, 2, 3]


def test_the_story_makes_no_sleeper_call_the_card_and_rivalries_do_not(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    with _api() as api:
        assert api.get(ROUTE.replace("/story", "/transactions")).status_code == 200
        assert api.get(ROUTE.replace("/story", "/rivalries")).status_code == 200
        wanted = sorted(set(league.calls))
    league.calls.clear()
    with _api() as api:
        assert api.get(ROUTE).status_code == 200
        assert sorted(set(league.calls)) == wanted
        seen = len(league.calls)
        assert api.get(ROUTE, params={"week": 1}).status_code == 200
        assert len(league.calls) == seen  # kept: another week asks nothing


def test_the_espn_story_needs_a_read_and_is_told_from_it() -> None:
    url = "/api/v1/espn/leagues/555/story"
    with _api() as api:
        assert api.get(url).status_code == 404
        assert api.post("/api/v1/espn/leagues/555/transactions", json=_history()).status_code == 200
        story: dict[str, Any] = api.get(url).json()
        # This history has no head-to-head games: scores and awards only.
        assert story["week"] == 2
        assert story["guillotine"]
        assert story["games"] == []
        assert {a["kind"] for a in story["awards"]} >= {"high_score", "top_starter"}
        assert api.get(url, params={"week": 3}).status_code == 409
        assert api.get("/api/v1/espn/leagues/abc/story").status_code == 422


def test_a_sleeper_guillotine_story_reads_the_marks_from_the_rosters(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    league.responses[f"/league/{LEAGUE}"]["settings"] = {"type": 3}
    league.responses[f"/league/{LEAGUE}/rosters"][1]["settings"] = {"eliminated": 3}
    for week in (1, 2, 3):
        for row in league.responses[f"/league/{LEAGUE}/matchups/{week}"]:
            row["matchup_id"] = None  # nobody plays anybody
    with _api() as api:
        story = api.get(ROUTE).json()
        assert story["guillotine"]
        assert not story["playoff"]
        assert [t["team"] for t in story["knockedOut"]] == [2]
        assert story["champion"]["team"] == 1
        assert story["recap"]["lead"].startswith("Last one standing: ")
