"""Rivalries: the adding up, the Sleeper read across seasons, and the route."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.rivalry.compute import Game, rivalries
from ontheclock.rivalry.sleeper import MAX_SEASONS, games_of_week, owners, regular_weeks
from tests.conftest import FakeSleeperAPI


def test_records_split_by_winner_and_ties_count_apart() -> None:
    games = [
        Game(2026, 1, 1, 2, 100.0, 90.0),
        Game(2026, 2, 2, 1, 80.0, 70.0),  # team 2 wins again (teams listed the other way)
        Game(2026, 3, 1, 2, 75.5, 75.5),
        Game(2026, 4, 1, 3, 60.0, 61.0),
    ]
    result = rivalries(games)
    one_two = result.pairs[0]
    assert (one_two.team_a, one_two.team_b) == (1, 2)
    assert (one_two.wins_a, one_two.wins_b, one_two.ties) == (1, 1, 1)
    assert one_two.points_a == pytest.approx(100 + 70 + 75.5)
    assert one_two.points_b == pytest.approx(90 + 80 + 75.5)
    assert one_two.games == 3
    assert (result.pairs[1].team_a, result.pairs[1].team_b, result.pairs[1].wins_b) == (1, 3, 1)


def test_streak_is_the_run_the_latest_games_ended_in_whatever_order_they_come() -> None:
    games = [
        Game(2026, 3, 2, 1, 90.0, 80.0),  # team 2 wins
        Game(2025, 14, 1, 2, 70.0, 60.0),  # team 1 wins (listed first, played first)
        Game(2025, 15, 1, 2, 70.0, 60.0),  # team 1 wins
        Game(2026, 1, 1, 2, 70.0, 60.0),  # team 1 wins
        Game(2026, 2, 2, 1, 70.0, 80.0),  # team 1 wins
        Game(2026, 4, 1, 3, 10.0, 20.0),  # team 3 wins
        Game(2026, 5, 1, 3, 20.0, 10.0),  # team 1 wins
        Game(2026, 6, 1, 3, 20.0, 20.0),  # tie ends any run
        Game(2026, 7, 2, 3, 20.0, 10.0),
        Game(2026, 8, 2, 3, 20.0, 10.0),
    ]
    streaks = {(p.team_a, p.team_b): p.streak for p in rivalries(games).pairs}
    assert streaks[(1, 2)] == -1
    assert streaks[(1, 3)] == 0
    assert streaks[(2, 3)] == 2


def test_a_float_noise_difference_is_a_tie() -> None:
    result = rivalries([Game(2026, 1, 1, 2, 100.0, 100.0000000001)])
    assert (result.pairs[0].wins_a, result.pairs[0].wins_b, result.pairs[0].ties) == (0, 0, 1)
    assert result.closest == ()


def test_two_hundred_millionths_of_a_point_still_win() -> None:
    result = rivalries([Game(2026, 1, 1, 2, 100.0, 100.00000002)])
    assert (result.pairs[0].wins_a, result.pairs[0].wins_b, result.pairs[0].ties) == (0, 1, 0)


def test_equal_blowouts_list_the_newest_season_first() -> None:
    games = [Game(2024, 1, 1, 2, 150.0, 50.0), Game(2026, 1, 1, 2, 150.0, 50.0)]
    assert [g.season for g in rivalries(games).blowouts] == [2026, 2024]


def test_closest_skips_ties_and_blowouts_lead_with_the_biggest() -> None:
    games = [
        Game(2025, 1, 1, 2, 100.0, 99.0),
        Game(2025, 2, 1, 2, 80.0, 80.0),
        Game(2026, 1, 3, 4, 150.0, 50.0),
        Game(2026, 2, 3, 4, 90.0, 80.0),
    ]
    result = rivalries(games)
    assert result.closest[0].margin == pytest.approx(1.0)
    assert all(g.winner is not None for g in result.closest)
    assert result.blowouts[0].margin == pytest.approx(100.0)
    assert result.games == 4
    assert result.seasons == 2


def test_the_lists_are_capped_and_a_self_game_is_ignored() -> None:
    games = [Game(2026, w, 1, 2, 100.0 + w, 50.0) for w in range(1, 15)]
    games.append(Game(2026, 15, 1, 1, 10.0, 5.0))
    result = rivalries(games)
    assert len(result.closest) == len(result.blowouts) == 5
    assert result.games == 14


def test_no_games_is_an_empty_result() -> None:
    result = rivalries([])
    assert result.pairs == ()
    assert result.games == 0
    assert result.seasons == 0


def _entry(roster: int, group: Any, points: Any) -> dict[str, Any]:
    return {"roster_id": roster, "matchup_id": group, "points": points}


def test_a_week_pairs_by_matchup_id_and_skips_unplayed_odd_and_unknown() -> None:
    week = [
        _entry(1, 1, 120.5), _entry(2, 1, 100.0),  # a game
        _entry(3, 2, 0), _entry(4, 2, 0),  # not played yet
        _entry(5, 3, 70.0),  # alone in its group
        _entry(6, 4, 90.0), _entry(7, 4, 80.0),  # roster 7 has no current team
        _entry(1, None, 5.0), {"roster_id": "x"}, "junk", _entry(8, 5, "9"),
    ]  # fmt: skip
    games, left_out = games_of_week(2026, 3, week, {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6})
    assert games == [Game(2026, 3, 1, 2, 120.5, 100.0)]
    assert left_out == 1
    assert games_of_week(2026, 1, "not a list", {}) == ([], 0)


def test_owners_skip_team_zero_and_teams_without_a_manager() -> None:
    rosters = [
        {"roster_id": 0, "owner_id": "zero"},
        {"roster_id": 1, "owner_id": "a"},
        {"roster_id": 2, "owner_id": None},
        {"roster_id": True, "owner_id": "bool"},
        "junk",
    ]
    assert owners(rosters) == {1: "a"}
    assert owners("not a list") == {}


def _league_of(settings: dict[str, Any], season: str = "2026") -> dict[str, Any]:
    return {"season": season, "settings": settings}


def test_regular_season_stops_before_the_playoffs() -> None:
    done = {"season": "2026", "season_type": "post"}
    assert regular_weeks(_league_of({"playoff_week_start": 15, "last_scored_leg": 17}), done) == 14
    assert regular_weeks(_league_of({"last_scored_leg": 9}), done) == 9
    assert regular_weeks(_league_of({"playoff_week_start": 15, "last_scored_leg": 6}), done) == 6
    assert regular_weeks(_league_of({}), done) == 18
    # A playoff start of 19 or later cuts nothing: every scored week is regular.
    assert regular_weeks(_league_of({"playoff_week_start": 19, "last_scored_leg": 18}), done) == 18
    assert regular_weeks(_league_of({"playoff_week_start": 25, "last_scored_leg": 17}), done) == 17
    assert regular_weeks(_league_of({"playoff_week_start": 1, "last_scored_leg": 17}), done) == 17


def test_weeks_nobody_has_played_are_not_read() -> None:
    league = _league_of({"playoff_week_start": 15})  # nothing scored yet: 18 weeks by itself
    pre = {"season": "2026", "season_type": "pre", "week": 1}
    assert regular_weeks(league, pre) == 0
    assert regular_weeks(league, {**pre, "season_type": "regular"}) == 0  # week 1 running
    assert regular_weeks(league, {**pre, "season_type": "regular", "week": 6}) == 5
    assert regular_weeks(league, {**pre, "season_type": "regular", "week": 17}) == 14
    assert regular_weeks(league, {**pre, "season_type": "off"}) == 14
    # A past season's league is read whole when the NFL has moved on, never when it hasn't begun.
    assert regular_weeks(_league_of({"playoff_week_start": 15}, "2025"), pre) == 14
    assert regular_weeks(_league_of({"playoff_week_start": 15}, "2027"), pre) == 0


NOW, BEFORE = "1180000000000000001", "1180000000000000002"


def _league(season: str, previous: str, weeks: int = 2) -> dict[str, Any]:
    return {
        "league_id": "x", "season": season, "previous_league_id": previous, "total_rosters": 2,
        "settings": {"playoff_week_start": weeks + 1, "last_scored_leg": weeks + 1},
    }  # fmt: skip


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    r = fake_sleeper.responses
    r["/state/nfl"] = {"season": "2026", "season_type": "post", "week": 18}
    r[f"/league/{NOW}"] = _league("2026", BEFORE)
    r[f"/league/{NOW}/rosters"] = [
        {"roster_id": 1, "owner_id": "a"},
        {"roster_id": 2, "owner_id": "b"},
        {"roster_id": 3, "owner_id": None},
    ]
    r[f"/league/{NOW}/matchups/1"] = [_entry(1, 1, 100), _entry(2, 1, 90)]
    r[f"/league/{NOW}/matchups/2"] = [_entry(1, 1, 70), _entry(2, 1, 71)]
    # Last year the same two managers sat in the other seats, and a third has left.
    r[f"/league/{BEFORE}"] = _league("2025", "0")
    r[f"/league/{BEFORE}/rosters"] = [
        {"roster_id": 1, "owner_id": "b"},
        {"roster_id": 2, "owner_id": "a"},
        {"roster_id": 3, "owner_id": "gone"},
    ]
    r[f"/league/{BEFORE}/matchups/1"] = [_entry(1, 1, 130), _entry(2, 1, 100), _entry(3, 2, 50)]
    r[f"/league/{BEFORE}/matchups/2"] = [_entry(1, 1, 60), _entry(2, 1, 61)]
    return fake_sleeper


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def test_the_route_follows_managers_across_seasons(league: FakeSleeperAPI) -> None:
    with _api() as api:
        response = api.get(f"/api/v1/sleeper/leagues/{NOW}/rivalries")
        assert response.status_code == 200, response.text
        body = response.json()
    assert body["teams"] == [1, 2]
    assert body["seasons"] == 2
    assert body["games"] == 4
    (pair,) = body["pairs"]
    # Team 1 (manager a): beat b in 2026 wk1, lost wk2; in 2025 a (seat 2) lost, then won.
    assert (pair["teamA"], pair["teamB"]) == (1, 2)
    assert (pair["winsA"], pair["winsB"], pair["ties"]) == (2, 2, 0)
    assert body["closest"][0]["margin"] == 1.0
    assert body["blowouts"][0]["season"] == 2025
    assert body["blowouts"][0]["margin"] == 30.0
    assert body["leftOut"] == 0


def test_every_meeting_adds_up_to_the_record_and_follows_the_manager(
    league: FakeSleeperAPI,
) -> None:
    base = f"/api/v1/sleeper/leagues/{NOW}/rivalries"
    with _api() as api:
        pair = api.get(base).json()["pairs"][0]
        one = api.get(f"{base}/1/games", params={"with": 2}).json()
        two = api.get(f"{base}/2/games", params={"with": 1}).json()
        nobody = api.get(f"{base}/1/games", params={"with": 9}).json()
        herself = api.get(f"{base}/1/games", params={"with": 1}).json()
    assert one["seasons"] == 2
    assert [(g["season"], g["week"]) for g in one["games"]] == [
        (2026, 2),
        (2026, 1),
        (2025, 2),
        (2025, 1),
    ]
    won = sum(g["points"] > g["rivalPoints"] for g in one["games"])
    assert (won, len(one["games"]) - won) == (pair["winsA"], pair["winsB"])
    # Last year's seats were swapped: the manager's own scores still come first.
    assert one["games"][-1] == {"season": 2025, "week": 1, "points": 100.0, "rivalPoints": 130.0}
    assert [g["points"] for g in two["games"]] == [g["rivalPoints"] for g in one["games"]]
    assert nobody["games"] == herself["games"] == []


def test_a_missing_current_league_is_404_and_no_games_yet_is_409(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    with _api() as api:
        assert api.get(f"/api/v1/sleeper/leagues/{NOW}/rivalries").status_code == 404
        fake_sleeper.responses["/state/nfl"] = {"season": "2026", "season_type": "post"}
        other = "1180000000000000009"  # (Sleeper's answers are cached per path)
        fake_sleeper.responses[f"/league/{other}"] = _league("2026", "0")
        fake_sleeper.responses[f"/league/{other}/rosters"] = [{"roster_id": 1, "owner_id": "a"}]
        assert api.get(f"/api/v1/sleeper/leagues/{other}/rivalries").status_code == 409


def test_a_past_season_that_sleeper_lacks_just_ends_the_history(
    league: FakeSleeperAPI,
) -> None:
    del league.responses[f"/league/{BEFORE}"]
    with _api() as api:
        body = api.get(f"/api/v1/sleeper/leagues/{NOW}/rivalries").json()
    assert body["seasons"] == 1
    assert body["games"] == 2


ESPN = "/api/v1/espn/leagues/5551234/rivalries"


def _game(week: int, home: int, away: int, hs: float, as_: float) -> dict[str, Any]:
    return {"week": week, "home": home, "away": away, "homeScore": hs, "awayScore": as_}


def _espn(**changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "teams": [1, 2, 3],
        "myTeam": 2,
        "seasons": [
            {"season": 2026, "games": [_game(1, 1, 2, 100, 90), _game(2, 2, 3, 80, 0)]},
            {"season": 2025, "games": [_game(5, 2, 1, 120, 60), _game(6, 1, 3, 0, 0)]},
        ],
        "leftOut": 4,
    }
    body.update(changes)
    return body


def test_espn_games_are_added_up_kept_and_read_back() -> None:
    with _api() as api:
        assert api.get(ESPN).status_code == 404
        posted = api.post(ESPN, json=_espn())
        assert posted.status_code == 200, posted.text
        body = api.get(ESPN).json()
    assert body["myTeam"] == 2
    assert body["teams"] == [1, 2, 3]
    assert body["seasons"] == 2
    assert body["games"] == 3  # the 0-0 game is not played
    assert body["leftOut"] == 4
    assert body["readAt"] is not None
    one_two = next(p for p in body["pairs"] if (p["teamA"], p["teamB"]) == (1, 2))
    assert (one_two["winsA"], one_two["winsB"], one_two["streak"]) == (1, 1, 1)


def test_espn_drops_games_of_teams_not_in_the_league_and_a_foreign_my_team() -> None:
    games = [_game(1, 1, 9, 100, 90), _game(2, 1, 2, 70, 80)]
    with _api() as api:
        body = api.post(
            ESPN, json=_espn(myTeam=9, seasons=[{"season": 2026, "games": games}])
        ).json()
    assert body["games"] == 1
    assert body["myTeam"] is None


def test_espn_with_no_game_played_is_409_and_bad_bodies_are_422() -> None:
    with _api() as api:
        empty = _espn(seasons=[{"season": 2026, "games": [_game(1, 1, 2, 0, 0)]}])
        assert api.post(ESPN, json=empty).status_code == 409
        assert api.post(ESPN, json=_espn(teams=[])).status_code == 422
        assert api.post(ESPN, json=_espn(seasons=[])).status_code == 422
        too_many = [{"season": 2020 + i, "games": []} for i in range(7)]
        assert api.post(ESPN, json=_espn(seasons=too_many)).status_code == 422
        bad_score = _espn(seasons=[{"season": 2026, "games": [_game(1, 1, 2, 1e9, 0)]}])
        assert api.post(ESPN, json=bad_score).status_code == 422
        assert api.post("/api/v1/espn/leagues/abc/rivalries", json=_espn()).status_code == 422


def test_a_long_chain_is_read_back_six_seasons_and_no_more(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    ids = [f"11800000000000001{n:02d}" for n in range(MAX_SEASONS + 1)]
    r = fake_sleeper.responses
    r["/state/nfl"] = {"season": "2026", "season_type": "post", "week": 18}
    for n, league_id in enumerate(ids):
        previous = ids[n + 1] if n + 1 < len(ids) else "0"
        r[f"/league/{league_id}"] = _league(str(2026 - n), previous, weeks=1)
        r[f"/league/{league_id}/rosters"] = [
            {"roster_id": 1, "owner_id": "a"},
            {"roster_id": 2, "owner_id": "b"},
        ]
        r[f"/league/{league_id}/matchups/1"] = [_entry(1, 1, 100), _entry(2, 1, 90)]
    with _api() as api:
        body = api.get(f"/api/v1/sleeper/leagues/{ids[0]}/rivalries").json()
    assert body["seasons"] == MAX_SEASONS == 6
    assert body["games"] == MAX_SEASONS
    assert f"/league/{ids[-1]}" not in fake_sleeper.calls
    assert fake_sleeper.calls.count("/state/nfl") == 1  # asked once for the whole chain


def test_a_season_before_its_first_week_reads_no_matchups_but_last_year_still_counts(
    league: FakeSleeperAPI,
) -> None:
    for state in (
        {"season": "2026", "season_type": "pre", "week": 1},
        {"season": "2026", "season_type": "regular", "week": 1},
    ):
        league.responses["/state/nfl"] = state
        league.calls.clear()
        with _api() as api:
            body = api.get(f"/api/v1/sleeper/leagues/{NOW}/rivalries").json()
        assert body["games"] == 2  # only last season's two weeks
        assert not [c for c in league.calls if c.startswith(f"/league/{NOW}/matchups/")]


def test_a_league_with_no_week_played_anywhere_is_409(fake_sleeper: FakeSleeperAPI) -> None:
    r = fake_sleeper.responses
    r["/state/nfl"] = {"season": "2026", "season_type": "pre", "week": 1}
    r[f"/league/{NOW}"] = {"season": "2026", "previous_league_id": "0", "settings": {}}
    r[f"/league/{NOW}/rosters"] = [{"roster_id": 1, "owner_id": "a"}]
    with _api() as api:
        assert api.get(f"/api/v1/sleeper/leagues/{NOW}/rivalries").status_code == 409
    assert not [c for c in fake_sleeper.calls if "/matchups/" in c]


def test_the_running_week_is_left_out_of_the_games(league: FakeSleeperAPI) -> None:
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 2}
    with _api() as api:
        body = api.get(f"/api/v1/sleeper/leagues/{NOW}/rivalries").json()
    assert body["games"] == 3  # this season's week 1 only, plus both of last season's


def test_espn_meetings_come_from_the_kept_games_with_a_tie() -> None:
    games = [_game(1, 1, 2, 100, 100), _game(2, 2, 3, 80, 70)]
    with _api() as api:
        url = f"{ESPN}/1/games"
        assert api.get(url, params={"with": 2}).status_code == 404
        api.post(ESPN, json=_espn(seasons=[{"season": 2026, "games": games}]))
        body = api.get(url, params={"with": 2}).json()
        assert api.get(url, params={"with": 3}).json()["games"] == []
        assert api.get(url).status_code == 422
    assert body == {
        "games": [{"season": 2026, "week": 1, "points": 100.0, "rivalPoints": 100.0}],
        "seasons": 1,
    }
