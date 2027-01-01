"""The week story routes (docs/STORY.md): a (fake) live Sleeper league and an ESPN history."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api import story as story_api
from ontheclock.main import create_app
from ontheclock.playoffodds.rounds import BracketGame, BracketRound, BracketSide
from ontheclock.playoffodds.service import OddsService
from ontheclock.research.costs import LIST_PRICES
from ontheclock.research.live import LiveBudget, LiveSettings
from ontheclock.story.writer import StoryWriter
from ontheclock.waivers.matchup import Game, WeekLines
from tests.anthropic_fake import FakeApi, message
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_transactions import LEAGUE, _api, _history, league  # noqa: F401
from tests.unit.test_features import ADMIN_EMAIL, FRIEND, ORIGIN, _as, _session, _settings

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


def _next_games(api: TestClient) -> list[tuple[int, int]]:
    response = api.get(ROUTE)
    assert response.status_code == 200, response.text
    assert response.json()["week"] == 2
    return [(g["first"], g["second"]) for g in response.json()["nextGames"]]


def test_the_newest_week_has_its_next_games(league: FakeSleeperAPI) -> None:  # noqa: F811
    """The week being played is read for its pairings, and never told or graded."""
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}
    with _api() as api:
        assert _next_games(api) == [(1, 2)]
        assert api.get(ROUTE).json()["recap"]["watch"] is not None
        assert api.get(ROUTE).json()["finishedWeeks"] == [1, 2]
    assert not [p for p in league.calls if p.endswith("/transactions/3")]


@pytest.mark.parametrize("rows", [None, {}, [], ["x", {"roster_id": 1, "matchup_id": None}]])
def test_a_next_week_that_cannot_be_read_leaves_only_its_card_out(
    league: FakeSleeperAPI,  # noqa: F811
    rows: Any,
) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}
    if rows is None:
        del league.responses[f"/league/{LEAGUE}/matchups/3"]
    else:
        league.responses[f"/league/{LEAGUE}/matchups/3"] = rows
    with _api() as api:
        assert _next_games(api) == []


def test_no_week_is_read_after_the_leagues_last_one(league: FakeSleeperAPI) -> None:  # noqa: F811
    settings = {"type": 0, "playoff_week_start": 2, "playoff_teams": 2}
    league.responses[f"/league/{LEAGUE}"]["settings"] = settings  # the final is week 2
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}
    with _api() as api:
        assert _next_games(api) == []
    assert not [p for p in league.calls if p.endswith("/matchups/3")]


@pytest.mark.parametrize(("divisions", "certain"), [(None, True), (1, True), (2, False)])
def test_the_race_is_left_out_where_the_league_has_divisions(
    league: FakeSleeperAPI,  # noqa: F811
    divisions: int | None,
    certain: bool,
) -> None:
    settings = {"type": 0, "playoff_week_start": 4, "playoff_teams": 1, "divisions": divisions}
    league.responses[f"/league/{LEAGUE}"]["settings"] = settings
    with _api() as api:  # week 3, the last of the regular season: team 1 is 2-1
        table = api.get(ROUTE).json()["table"]
    assert [t["race"] for t in table] == (["in", "out"] if certain else [None, None])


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
        assert not story["guillotine"]
        assert story["recap"]["lead"] is None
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


class _Schedule:
    """Week 2 ended on a Monday, week 3 starts on a Thursday."""

    MONDAY = datetime(2026, 9, 22, 0, 15, tzinfo=UTC)
    THURSDAY = datetime(2026, 9, 25, 0, 15, tzinfo=UTC)

    async def week(self, season: int, week: int) -> WeekLines:
        kickoff = self.MONDAY if week == 2 else self.THURSDAY
        return WeekLines({"KC": Game(None, None, True, kickoff)}, self.MONDAY)


def test_your_own_last_week_is_told_until_the_next_one_starts(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}
    league.responses["/user/ann"] = {"user_id": "1", "username": "ann"}
    with _api() as api:
        api.app.state.game_lines = _Schedule()  # type: ignore[attr-defined]
        story = api.get(ROUTE, params={"user": "ann"}).json()
        assert story["lastWeek"] == {
            "points": 28.0,
            "opponentPoints": 11.0,
            "won": True,
            "until": "2026-09-25T00:15:00Z",
        }
        # Nobody's team, or an older week: no result of your own to tell.
        assert api.get(ROUTE).json()["lastWeek"] is None
        assert api.get(ROUTE, params={"user": "ann", "week": 1}).json()["lastWeek"] is None


def test_a_sleeper_guillotine_team_is_told_it_got_through(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}
    league.responses["/user/ann"] = {"user_id": "1", "username": "ann"}
    league.responses[f"/league/{LEAGUE}"]["settings"] = {"type": 3}
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[1]["settings"] = {"eliminated": 2}
    rosters.append({"roster_id": 3, "owner_id": "3", "players": [], "settings": {}})
    for week in (1, 2, 3):
        rows = league.responses[f"/league/{LEAGUE}/matchups/{week}"]
        rows.append(rows[0] | {"roster_id": 3})
        for row in rows:
            row["matchup_id"] = None
    with _api() as api:
        api.app.state.game_lines = _Schedule()  # type: ignore[attr-defined]
        story = api.get(ROUTE, params={"user": "ann"}).json()
        assert story["lastWeek"] is None
        assert story["gotThrough"] == {
            "points": 28.0,
            "outName": story["knockedOut"][0]["name"],
            "outPoints": story["knockedOut"][0]["points"],
            "until": "2026-09-25T00:15:00Z",
        }
        assert api.get(ROUTE).json()["gotThrough"] is None  # nobody's team


def test_an_espn_team_is_told_how_its_last_week_ended(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = "/api/v1/espn/leagues/555/story"
    history = _history() | {
        "games": [
            {"week": 1, "home": 1, "away": 2, "homeScore": 10.0, "awayScore": 20.0},
            {"week": 2, "home": 1, "away": 2, "homeScore": 23.0, "awayScore": 3.0},
        ],
        "regularWeeks": 14,
        "playoffTeams": 1,
    }
    with _api() as api:
        api.app.state.game_lines = _Schedule()  # type: ignore[attr-defined]
        assert api.post("/api/v1/espn/leagues/555/transactions", json=history).status_code == 200
        monkeypatch.setattr(story_api, "own_team", lambda app, caller, league: 2)
        assert api.get(url).json()["lastWeek"] == {
            "points": 3.0,
            "opponentPoints": 23.0,
            "won": False,
            "until": "2026-09-25T00:15:00Z",
        }
        monkeypatch.setattr(story_api, "own_team", lambda app, caller, league: None)
        assert api.get(url).json()["lastWeek"] is None


def test_last_week_alone_says_what_the_story_says_and_asks_little(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}
    league.responses["/user/ann"] = {"user_id": "1", "username": "ann"}
    with _api() as api:
        api.app.state.game_lines = _Schedule()  # type: ignore[attr-defined]
        url = f"/api/v1/sleeper/leagues/{LEAGUE}/last-week"
        league.calls.clear()
        alone = api.get(url, params={"user": "ann"}).json()
        made = [path for path in league.calls if "projections" not in path]
        assert len(made) <= 5  # the league, the state, its rosters, the user, one week
        assert sum("matchups" in path for path in made) == 1
        assert not any("transactions" in path or "draft" in path for path in made)
        story = api.get(ROUTE, params={"user": "ann"}).json()
        assert alone == {"week": 2, "lastWeek": story["lastWeek"], "gotThrough": None}
        assert alone["lastWeek"] is not None


def test_last_week_alone_says_a_guillotine_team_got_through(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}
    league.responses["/user/ann"] = {"user_id": "1", "username": "ann"}
    league.responses[f"/league/{LEAGUE}"]["settings"] = {"type": 3}
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[1]["settings"] = {"eliminated": 2}
    rosters.append({"roster_id": 3, "owner_id": "3", "players": [], "settings": {}})
    for week in (1, 2, 3):
        rows = league.responses[f"/league/{LEAGUE}/matchups/{week}"]
        rows.append(rows[0] | {"roster_id": 3})
        for row in rows:
            row["matchup_id"] = None
    with _api() as api:
        api.app.state.game_lines = _Schedule()  # type: ignore[attr-defined]
        url = f"/api/v1/sleeper/leagues/{LEAGUE}/last-week"
        alone = api.get(url, params={"user": "ann"}).json()
        story = api.get(ROUTE, params={"user": "ann"}).json()
        assert alone["gotThrough"] is not None
        assert alone["gotThrough"] == story["gotThrough"]
        assert api.get(url, params={"user": "nobody"}).json()["gotThrough"] is None


OURS = {"Sec-Fetch-Site": "same-origin"}
"""What a browser sends from one of the server's own pages."""


def _with_writer(api: TestClient, folder: Path, answers: int) -> FakeApi:
    def answer(body: dict[str, Any]) -> dict[str, Any]:
        parts = {"headline": "A week", "games": [], "watch": "", "chat": "That was a week."}
        return message(json.dumps(parts))

    fake = FakeApi(*[answer] * answers)
    model = "claude-haiku-5-5"
    budget = LiveBudget(LiveSettings(model=model), spend_file=folder / "spend.json")
    api.app.state.story_writer = StoryWriter(  # type: ignore[attr-defined]
        fake.sdk(), budget, LIST_PRICES, folder, model=model
    )
    return fake


def test_claudes_version_is_offered_only_when_on_and_written_when_asked(
    league: FakeSleeperAPI,  # noqa: F811
    tmp_path: Path,
) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}
    with _api() as api:
        assert api.get(ROUTE).json()["written"] is None
        assert api.get(ROUTE, params={"style": "roast"}, headers=OURS).json()["written"] is None
        fake = _with_writer(api, tmp_path, 2)
        assert api.get(ROUTE).json()["written"]["state"] == "none"
        assert fake.sent == []  # reading the page starts nothing
        first = api.get(ROUTE, params={"style": "roast"}, headers=OURS).json()["written"]
        assert (first["state"], first["style"]) == ("writing", "roast")
        for _ in range(200):
            found = api.get(ROUTE, params={"style": "roast"}, headers=OURS).json()["written"]
            if found["state"] != "writing":
                break
            time.sleep(0.01)
        assert (found["state"], found["headline"]) == ("ready", "A week")
        assert len(fake.sent) == 2  # the games were missing: asked once more
        assert api.get(ROUTE, params={"style": "rude"}).status_code == 422


def test_the_espn_story_writes_too(tmp_path: Path) -> None:
    url = "/api/v1/espn/leagues/555/story"
    with _api() as api:
        api.post("/api/v1/espn/leagues/555/transactions", json=_history())
        _with_writer(api, tmp_path, 1)
        found = api.get(url, params={"style": "friendly"}, headers=OURS).json()["written"]
        assert found["state"] == "writing"


def test_a_link_on_another_site_starts_no_writing(tmp_path: Path) -> None:
    url = "/api/v1/espn/leagues/555/story"
    with _api() as api:
        api.post("/api/v1/espn/leagues/555/transactions", json=_history())
        fake = _with_writer(api, tmp_path, 1)
        for headers in ({"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}, {}):
            found = api.get(url, params={"style": "roast"}, headers=headers).json()["written"]
            assert found["state"] == "none"
        assert fake.counts == []


def test_claudes_version_is_the_owners_alone_until_opened(tmp_path: Path) -> None:
    url = "/api/v1/espn/leagues/555/story"
    with TestClient(create_app(_settings(tmp_path)), base_url=ORIGIN) as api:
        _with_writer(api, tmp_path, 1)
        seen = []
        for subject, email in (("f", FRIEND), ("b", ADMIN_EMAIL)):
            key = _as(_session(api, subject, email)[1])
            api.post("/api/v1/espn/leagues/555/transactions", json=_history(), headers=key)
            answer = api.get(url, params={"style": "roast"}, headers=key)
            seen.append(answer.json()["written"])
        assert seen[0] is None
        assert seen[1]["state"] == "writing"


def test_a_week_with_a_two_week_matchup_keeps_the_built_in_recap(
    league: FakeSleeperAPI,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}
    choose = story_api.choose

    def two_weeks(*args: Any) -> Any:
        facts = choose(*args)
        assert facts.games
        return replace(facts, games=tuple(replace(g, half=2) for g in facts.games))

    monkeypatch.setattr(story_api, "choose", two_weeks)
    with _api() as api:
        fake = _with_writer(api, tmp_path, 1)
        assert api.get(ROUTE, params={"style": "roast"}, headers=OURS).json()["written"] is None
        assert fake.counts == []


def _final() -> Any:
    """A bracket whose final, in week 2, is teams 1 and 2."""
    game = BracketGame(BracketSide(1), BracketSide(2), 1)
    return SimpleNamespace(rounds=(BracketRound("final", (2,), (game,)),))


def _final_is_week_two(league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """The made-up league has two teams, too few for playoff odds: its bracket is given."""
    settings = {"type": 0, "playoff_week_start": 2, "playoff_teams": 2}
    league.responses[f"/league/{LEAGUE}"]["settings"] = settings
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}

    async def report(self: OddsService, league_id: str, user: str | None) -> Any:
        return SimpleNamespace(bracket=_final()), None

    monkeypatch.setattr(OddsService, "report", report)


def test_the_week_of_a_sleeper_final_leads_with_the_champion(
    league: FakeSleeperAPI,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _final_is_week_two(league, monkeypatch)
    with _api() as api:
        story = api.get(ROUTE, params={"week": 2}).json()
        assert story["games"][0]["titleRace"] == "final"
        assert story["titleWinner"]["team"] == story["games"][0]["winner"]
        won = f"{story['titleWinner']['name']} won the title"
        assert story["recap"]["headline"] == won
        assert story["recap"]["chat"].split("\n")[1] == won
        assert f"Fact: {won}" in story["recap"]["ai"]
        before = api.get(ROUTE, params={"week": 1}).json()
        assert "titleWinner" not in before
        assert "titleRace" not in before["games"][0]


def test_a_slow_bracket_leaves_the_recap_as_it_was(
    league: FakeSleeperAPI,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _final_is_week_two(league, monkeypatch)
    monkeypatch.setattr(story_api, "BRACKET_WAIT", 0.0)

    async def never(self: OddsService, league_id: str, user: str | None) -> Any:
        await asyncio.sleep(60)

    monkeypatch.setattr(OddsService, "report", never)
    with _api() as api:
        response = api.get(ROUTE, params={"week": 2})
        assert response.status_code == 200, response.text
        assert "titleWinner" not in response.json()


def test_a_best_ball_league_keeps_its_recap(
    league: FakeSleeperAPI,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _final_is_week_two(league, monkeypatch)
    league.responses[f"/league/{LEAGUE}"]["settings"]["best_ball"] = 1
    with _api() as api:
        assert "titleWinner" not in api.get(ROUTE, params={"week": 2}).json()


def test_the_week_of_an_espn_final_leads_with_the_champion(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(story_api, "_espn_bracket", lambda *_: _final())
    score = {"home": 1, "away": 2, "homeScore": 23.0, "awayScore": 3.0}
    history = _history() | {
        "regularWeeks": 1,
        "playoffTeams": 2,
        "games": [{"week": 1, **score}, {"week": 2, **score}],
    }
    with _api() as api:
        assert api.post("/api/v1/espn/leagues/555/transactions", json=history).status_code == 200
        story = api.get("/api/v1/espn/leagues/555/story").json()
        assert story["titleWinner"]["team"] == 1
        assert (
            story["recap"]["chat"].split("\n")[1] == f"{story['titleWinner']['name']} won the title"
        )
