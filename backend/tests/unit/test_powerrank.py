"""Power rankings: the formula (ties, byes, week one, missing weeks), the blurbs, the
routes for a Sleeper and an ESPN league, and the backtest helpers."""

from __future__ import annotations

import math
import random
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.powerrank.blurb import blurb
from ontheclock.powerrank.rank import (
    Ranking,
    TeamRank,
    all_play_rate,
    played_weeks,
    rank_through,
)
from ontheclock.powerrank.service import weeks_from_sleeper
from tests.conftest import FakeSleeperAPI

# ------------------------------------------------------------------------- formula


def test_week_one_ranks_by_that_weeks_score_and_has_no_movement() -> None:
    ranking = rank_through({1: {1: 100.0, 2: 120.0, 3: 90.0}}, 1)
    assert ranking is not None
    assert [(t.team, t.rank) for t in ranking.teams] == [(2, 1), (1, 2), (3, 3)]
    assert all(t.previous_rank is None and t.movement == 0 for t in ranking.teams)
    assert [t.rating for t in ranking.teams] == [1.0, 0.5, 0.0]


def test_no_data_gives_no_ranking() -> None:
    assert rank_through({}, 5) is None
    assert rank_through({1: {1: 0.0, 2: 0.0}}, 1) is None  # a week not played yet
    assert rank_through({1: {1: 90.0}}, 1) is None  # one team is not a game
    assert rank_through({3: {1: 90.0, 2: 80.0}}, 2) is None  # nothing up to week 2


def test_a_later_week_is_never_used() -> None:
    weekly = {1: {1: 100.0, 2: 90.0}, 2: {1: 10.0, 2: 200.0}}
    after_one = rank_through(weekly, 1)
    assert after_one is not None
    assert after_one.teams[0].team == 1
    assert rank_through({1: weekly[1]}, 1) == after_one


def test_ties_share_a_rank_only_when_rating_and_points_are_equal() -> None:
    same = rank_through({1: {1: 100.0, 2: 100.0, 3: 50.0}}, 1)
    assert same is not None
    assert [(t.team, t.rank) for t in same.teams] == [(1, 1), (2, 1), (3, 3)]
    # Equal all-play across two weeks but different points: points break the tie.
    weekly = {1: {1: 100.0, 2: 90.0}, 2: {1: 80.0, 2: 95.0}}
    split = rank_through(weekly, 2, half_life=1000)
    assert split is not None
    assert [(t.team, t.rank) for t in split.teams] == [(2, 1), (1, 2)]  # 92.5 against 90


def test_a_team_on_a_bye_is_not_penalised_and_a_missing_week_is_skipped() -> None:
    weekly = {
        1: {1: 100.0, 2: 90.0, 3: 80.0},
        2: {1: 100.0, 2: 90.0},  # team 3 had no game
        4: {1: 100.0, 2: 90.0, 3: 120.0},  # week 3 is missing altogether
    }
    ranking = rank_through(weekly, 4)
    assert ranking is not None
    by = {t.team: t for t in ranking.teams}
    assert by[3].all_play_games == 2 + 2  # weeks 1 and 4 only
    assert len(by[3].history) == 2
    assert len(by[1].history) == 3
    assert ranking.week == 4


def test_movement_and_history() -> None:
    weekly = {1: {1: 100.0, 2: 90.0, 3: 80.0}, 2: {1: 50.0, 2: 60.0, 3: 200.0}}
    ranking = rank_through(weekly, 2, half_life=1)
    assert ranking is not None
    by = {t.team: t for t in ranking.teams}
    assert by[3].rank == 1
    assert by[3].previous_rank == 3
    assert by[3].movement == 2
    assert by[3].history == (3, 1)
    assert by[1].movement < 0


def test_recent_weeks_count_more_with_a_short_half_life() -> None:
    weekly = {w: {1: 100.0, 2: 90.0} for w in range(1, 7)}
    weekly[7] = {1: 90.0, 2: 100.0}
    weekly[8] = {1: 90.0, 2: 100.0}
    flat = rank_through(weekly, 8, half_life=1000)
    quick = rank_through(weekly, 8, half_life=1)
    assert flat is not None
    assert quick is not None
    assert flat.teams[0].team == 1
    assert quick.teams[0].team == 2


def test_streaks_count_weeks_above_or_below_the_median() -> None:
    weekly = {w: {1: 100.0 + w, 2: 90.0, 3: 80.0} for w in range(1, 5)}
    weekly[3] = {1: 100.0, 2: 90.0, 3: 120.0}  # team 3 beats the median once
    ranking = rank_through(weekly, 4)
    assert ranking is not None
    by = {t.team: t for t in ranking.teams}
    assert by[1].streak == 1
    assert by[3].streak == -1
    assert by[2].streak == 0
    assert by[3].average_points == pytest.approx((80 * 3 + 120) / 4)
    long = rank_through({w: {1: 100.0, 2: 90.0, 3: 80.0} for w in range(1, 6)}, 5)
    assert long is not None
    assert {t.team: t.streak for t in long.teams} == {1: 5, 2: 0, 3: -5}


def test_all_play_rate_counts_ties_as_half() -> None:
    assert all_play_rate({1: 10.0, 2: 10.0, 3: 5.0}, 1) == 0.75


def test_non_finite_scores_are_ignored_and_a_bad_half_life_is_refused() -> None:
    weekly = {1: {1: 100.0, 2: math.nan, 3: 80.0}}
    ranking = rank_through(weekly, 1)
    assert ranking is not None
    assert {t.team for t in ranking.teams} == {1, 3}
    assert played_weeks({1: {1: math.inf, 2: math.nan}}) == []
    with pytest.raises(ValueError, match="half_life"):
        rank_through(weekly, 1, half_life=0)


# ------------------------------------------------------------------------- blurbs


def _team(**kw: Any) -> TeamRank:
    base: dict[str, Any] = {
        "team": 1, "rank": 5, "previous_rank": 5, "rating": 0.5, "all_play_wins": 5.0,
        "all_play_games": 10, "average_points": 100.0, "recent_points": 100.0, "streak": 0,
        "history": (5, 5, 5),
    }  # fmt: skip
    return TeamRank(**(base | kw))


def _ranking(team: TeamRank, size: int = 10, league: float = 100.0) -> Ranking:
    return Ranking(3, (team,) * size, league, league)


@pytest.mark.parametrize(
    ("team", "expect"),
    [
        (_team(rank=1, previous_rank=1), "Still on top"),
        (_team(rank=1, previous_rank=4), "Takes over first place"),
        (_team(rank=2, previous_rank=6, recent_points=112.0), "Up 4 spots"),
        (_team(rank=8, previous_rank=4, recent_points=90.0), "Down 4 spots"),
        (_team(rank=4, streak=3), "3 straight weeks above"),
        (_team(rank=4, streak=-4), "4 straight weeks below"),
        (_team(rank=10, previous_rank=10), "Last place at"),
        (_team(rank=4, previous_rank=5), "Climbs 1 spot"),
        (_team(rank=6, previous_rank=5), "Slips 1 spot"),
        (_team(), "Holds at"),
    ],
)
def test_blurb_templates(team: TeamRank, expect: str) -> None:
    text = blurb(team, _ranking(team))
    assert text.startswith(expect), text
    assert text.endswith(".")


def test_form_clause_follows_the_sign_of_the_gap() -> None:
    hot = blurb(_team(recent_points=112.0), _ranking(_team()))
    cold = blurb(_team(recent_points=88.0), _ranking(_team()))
    level = blurb(_team(recent_points=100.2), _ranking(_team()))
    assert (
        hot
        == "Holds at 100.0 points a game, 12.0 points a week above average over the last 3 weeks."
    )
    assert "12.0 points a week below average" in cold
    assert "right at the league average" in level
    one_week = blurb(_team(history=(5,), recent_points=110.0), replace(_ranking(_team()), week=1))
    assert one_week == "100.0 points, 10.0 above the league average in week 1."
    rising_cold = blurb(_team(rank=2, previous_rank=6, recent_points=90.0), _ranking(_team()))
    assert rising_cold.startswith("Up 4 spots this week despite 10.0 points a week below")
    falling_hot = blurb(_team(rank=6, previous_rank=5, recent_points=110.0), _ranking(_team()))
    assert falling_hot.startswith("Slips 1 spot despite 10.0 points a week above")


def test_one_played_week_has_its_own_sentences() -> None:
    def one(week: int = 1, **kw: Any) -> str:
        team = _team(history=(kw.get("rank", 5),), **kw)
        return blurb(team, replace(_ranking(team), week=week))

    assert one(rank=1, previous_rank=1, average_points=162.5, recent_points=162.5) == (
        "First at 162.5 points, 62.5 above the league average in week 1."
    )
    assert one(rank=10, average_points=70.0, recent_points=70.0) == (
        "Last at 70.0 points, 30.0 below the league average in week 1."
    )
    assert one(rank=4, average_points=100.2, recent_points=100.2) == (
        "100.2 points, right at the league average in week 1."
    )
    # A league whose only played week is week 3 says so.
    assert one(week=3, rank=4, average_points=100.2, recent_points=100.2) == (
        "100.2 points, right at the league average in week 3."
    )
    for text in (one(rank=1), one(rank=10), one(rank=4, recent_points=120.0)):
        assert not any(word in text for word in ("Still", "Holds", "last week"))


def test_two_played_weeks_keep_the_usual_sentences() -> None:
    first = _team(rank=1, previous_rank=1, history=(1, 1))
    assert blurb(first, _ranking(first)).startswith("Still on top")
    assert blurb(_team(history=(5, 5)), _ranking(_team())).endswith("over the last 2 weeks.")


def test_blurbs_are_never_blank_or_contradictory_on_random_seasons() -> None:
    rng = random.Random(7)  # noqa: S311 - a fixed seed, not a secret
    for _ in range(60):
        teams = rng.randint(2, 14)
        weeks = rng.randint(1, 16)
        weekly = {
            w: {t: rng.choice([rng.gauss(110, 25), 100.0]) for t in range(1, teams + 1)}
            for w in range(1, weeks + 1)
        }
        ranking = rank_through(weekly, weeks)
        assert ranking is not None
        for team in ranking.teams:
            text = blurb(team, ranking)
            assert text.strip()
            assert text.endswith(".")
            assert ("Up " in text) == (team.movement >= 3 and team.rank != 1)
            assert ("Down " in text) == (-team.movement >= 3 and team.rank != 1)
            assert text.count(".") >= 1
            assert "  " not in text
            if "points a week above" in text:
                assert team.recent_points > ranking.league_recent_points
            if "points a week below" in text:
                assert team.recent_points < ranking.league_recent_points
            if "Takes over" in text:
                assert team.movement > 0
                assert team.rank == 1


# ---------------------------------------------------------------------- the routes

LEAGUE = "1180000000000000888"


def _api() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def _fill(fake: FakeSleeperAPI) -> None:
    r = fake.responses
    r[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE, "season": "2026", "total_rosters": 3,
        "roster_positions": ["RB", "BN"], "scoring_settings": {}, "settings": {"type": 0},
    }  # fmt: skip
    r["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 3}
    r[f"/league/{LEAGUE}/users"] = [
        {"user_id": "a", "display_name": "Ann", "metadata": {"team_name": "Ann's Aces"}},
        {"user_id": "b", "display_name": "Bo", "metadata": {}},
    ]
    r[f"/league/{LEAGUE}/rosters"] = [
        {"roster_id": 1, "owner_id": "a", "players": []},
        {"roster_id": 2, "owner_id": "b", "players": []},
        {"roster_id": 3, "owner_id": None, "players": []},
    ]
    scores = {1: (100.0, 110.0, 0.0), 2: (90.0, 95.0, 0.0), 3: (80.0, 120.0, 0.0)}
    for week in (1, 2, 3):
        r[f"/league/{LEAGUE}/matchups/{week}"] = [
            {"roster_id": i, "matchup_id": 1, "points": scores[i][week - 1]} for i in (1, 2, 3)
        ]


def test_the_sleeper_route_ranks_the_league_and_names_the_teams(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    _fill(fake_sleeper)
    with _api() as api:
        response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/power")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["week"] == 2  # week 3 is all zeros: not played
        teams = {t["team"]: t for t in body["teams"]}
        assert teams[1]["name"] == "Ann's Aces"
        assert teams[2]["name"] == "Team 2"  # no team name: never the username
        assert "Bo" not in response.text
        assert teams[3]["name"] == "Team 3"
        assert all(t["blurb"] for t in body["teams"])
        assert [t["rank"] for t in body["teams"]] == sorted(t["rank"] for t in body["teams"])
        calls = len(fake_sleeper.calls)
        assert api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/power").status_code == 200
        assert len(fake_sleeper.calls) == calls  # kept for a few minutes


def test_the_power_rankings_say_which_team_is_the_persons(fake_sleeper: FakeSleeperAPI) -> None:
    _fill(fake_sleeper)
    fake_sleeper.responses["/user/bo"] = {"user_id": "b", "username": "bo"}
    url = f"/api/v1/sleeper/leagues/{LEAGUE}/power"
    with _api() as api:
        assert api.get(url, params={"user": "bo"}).json()["myTeam"] == 2
        assert "myTeam" not in api.get(url).json()  # never kept in the shared answer
        assert "myTeam" not in api.get(url, params={"user": "nobody"}).json()


def test_a_league_before_week_one_is_not_ready(fake_sleeper: FakeSleeperAPI) -> None:
    _fill(fake_sleeper)
    for week in (1, 2, 3):
        fake_sleeper.responses[f"/league/{LEAGUE}/matchups/{week}"] = [
            {"roster_id": i, "matchup_id": 1, "points": 0.0} for i in (1, 2, 3)
        ]
    with _api() as api:
        assert api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/power").status_code == 409


def test_odd_league_ids_never_reach_sleeper(fake_sleeper: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.get("/api/v1/sleeper/leagues/abc/power").status_code == 422
        assert api.get("/api/v1/espn/leagues/abc/power").status_code == 422
    assert fake_sleeper.calls == []


def _history() -> dict[str, Any]:
    def team(i: int, pts: float) -> dict[str, Any]:
        return {"id": i, "players": [i], "starters": [i], "points": {str(i): pts}}

    return {
        "season": 2026,
        "lineupSlotCounts": {"2": 1, "20": 1},
        "weeks": [
            {"week": 1, "teams": [team(1, 10.0), team(2, 20.0)]},
            {"week": 2, "teams": [team(1, 30.0), team(2, 20.0)]},
            {"week": 3, "teams": [{"id": 1, "players": [], "starters": [], "points": {}}]},
        ],
        "moves": [],
        "teams": [{"id": 1, "name": "Ann's Aces"}],
        "players": [{"id": i, "fullName": f"P{i}", "defaultPositionId": 2} for i in (1, 2)],
    }


def test_the_espn_upload_feeds_the_power_rankings() -> None:
    with _api() as api:
        url = "/api/v1/espn/leagues/555/power"
        assert api.get(url).status_code == 404
        assert api.post("/api/v1/espn/leagues/555/transactions", json=_history()).status_code == 200
        body = api.get(url).json()
        assert body["week"] == 2
        assert [(t["team"], t["rank"]) for t in body["teams"]] == [(1, 1), (2, 2)]
        assert body["teams"][0]["name"] == "Ann's Aces"
        assert body["teams"][1]["name"] == "Team 2"
        assert api.get("/api/v1/espn/leagues/556/power").status_code == 404


def test_sleeper_payload_parsing_skips_junk() -> None:
    league = weeks_from_sleeper(
        {1: [{"roster_id": 1, "points": 5}, {"roster_id": "x", "points": 1}, 7, {"points": 2}],
         2: "nope"},
        [{"user_id": "a", "display_name": "  "}, "x", {"user_id": 3, "display_name": "N"}],
        [{"roster_id": 1, "owner_id": "a"}, {"roster_id": 2}, "x"],
    )  # fmt: skip
    assert league.weekly == {1: {1: 5.0}, 2: {}}
    assert league.names == {}


# ------------------------------------------------- edge rules (each one pinned)


def test_recent_points_use_the_last_three_weeks_only() -> None:
    weekly = {w: {1: float(10 * w), 2: 5.0} for w in range(1, 5)}
    ranking = rank_through(weekly, 4)
    assert ranking is not None
    by = {t.team: t for t in ranking.teams}
    assert by[1].recent_points == pytest.approx((20 + 30 + 40) / 3)
    assert ranking.league_recent_points == pytest.approx((20 + 30 + 40 + 15) / 6)
    assert ranking.league_average_points == pytest.approx((100 + 20) / 8)


def test_all_play_wins_count_every_other_team() -> None:
    ranking = rank_through({1: {1: 30.0, 2: 20.0, 3: 10.0}, 2: {1: 30.0, 2: 40.0, 3: 10.0}}, 2)
    assert ranking is not None
    by = {t.team: t for t in ranking.teams}
    assert (by[1].all_play_wins, by[1].all_play_games) == (3.0, 4)
    assert (by[3].all_play_wins, by[3].all_play_games) == (0.0, 4)


def test_the_median_of_an_even_league_is_between_the_middle_two() -> None:
    # Median of 10, 20, 30, 40 is 25: the 20 team is below, the 30 team above.
    ranking = rank_through({1: {1: 10.0, 2: 20.0, 3: 30.0, 4: 40.0}}, 1)
    assert ranking is not None
    assert {t.team: t.streak for t in ranking.teams} == {1: -1, 2: -1, 3: 1, 4: 1}
    # Odd league: the middle team sits on the median (no streak either way).
    odd = rank_through({1: {1: 10.0, 2: 20.0, 3: 30.0}}, 1)
    assert odd is not None
    assert {t.team: t.streak for t in odd.teams} == {1: -1, 2: 0, 3: 1}


def test_a_streak_stops_at_a_median_week_or_a_turn() -> None:
    weekly = {
        1: {1: 30.0, 2: 20.0, 3: 10.0},  # team 1 above
        2: {1: 20.0, 2: 30.0, 3: 10.0},  # team 1 on the median
        3: {1: 30.0, 2: 20.0, 3: 10.0},  # above
        4: {1: 30.0, 2: 10.0, 3: 20.0},  # above; team 2 turns below, team 3 on the median
    }
    ranking = rank_through(weekly, 4)
    assert ranking is not None
    by = {t.team: t.streak for t in ranking.teams}
    assert by == {1: 2, 2: -1, 3: 0}
    turned = rank_through({1: {1: 10.0, 2: 20.0, 3: 30.0}, 2: {1: 30.0, 2: 20.0, 3: 10.0}}, 2)
    assert turned is not None
    assert {t.team: t.streak for t in turned.teams} == {1: 1, 2: 0, 3: -1}


@pytest.mark.parametrize(
    ("team", "expect"),
    [
        (_team(rank=1, previous_rank=2, recent_points=90.0), "Takes over first place despite "),
        (_team(rank=1, previous_rank=1, recent_points=90.0), "points a game despite "),
        (_team(rank=4, streak=3, recent_points=90.0), "median despite "),
        (_team(rank=4, previous_rank=5, recent_points=90.0), "Climbs 1 spot despite "),
        (_team(rank=8, previous_rank=4, recent_points=110.0), "Down 4 spots this week despite "),
        (_team(rank=4, streak=-3, recent_points=110.0), "median despite "),
        (_team(rank=10, previous_rank=10, recent_points=110.0), "points a game despite "),
        (_team(rank=6, previous_rank=5, recent_points=110.0), "Slips 1 spot despite "),
        (_team(rank=2, previous_rank=6, recent_points=90.0), "Up 4 spots this week despite "),
        (_team(rank=8, previous_rank=4, recent_points=100.8), "Down 4 spots this week despite 0.8"),
        (_team(rank=2, previous_rank=6, recent_points=99.2), "Up 4 spots this week despite 0.8"),
    ],
)
def test_despite_joins_a_lead_and_form_that_disagree(team: TeamRank, expect: str) -> None:
    assert expect in blurb(team, _ranking(team))


@pytest.mark.parametrize(
    ("team", "expect"),
    [
        (_team(recent_points=88.0), "Holds at 100.0 points a game, 12.0 points a week below"),
        (_team(recent_points=112.0), "Holds at 100.0 points a game, 12.0 points a week above"),
        (_team(), "Holds at 100.0 points a game, right at the league average"),
        (_team(rank=6, previous_rank=5), "Slips 1 spot, right at the league average"),
        (_team(rank=4, previous_rank=5), "Climbs 1 spot, right at the league average"),
        (_team(rank=8, previous_rank=4, recent_points=90.0), "Down 4 spots this week, 10.0"),
        (
            _team(rank=4, streak=-3, recent_points=90.0),
            "3 straight weeks below the league median, ",
        ),
        (
            _team(rank=10, previous_rank=10, recent_points=90.0),
            "Last place at 100.0 points a game, ",
        ),
        (_team(recent_points=100.5), "Holds at 100.0 points a game, 0.5 points a week above"),
        (_team(recent_points=99.6), "Holds at 100.0 points a game, right at the league"),
    ],
)
def test_a_lead_and_form_that_agree_or_are_level_take_a_comma(team: TeamRank, expect: str) -> None:
    text = blurb(team, _ranking(team))
    assert text.startswith(expect), text
    assert "despite" not in text


def test_blurb_boundaries() -> None:
    assert blurb(_team(rank=1, previous_rank=2), _ranking(_team())).startswith("Takes over")
    assert blurb(_team(rank=3, previous_rank=5), _ranking(_team())).startswith("Climbs 2 spots")
    assert blurb(_team(rank=7, previous_rank=5), _ranking(_team())).startswith("Slips 2 spots")
    assert blurb(_team(rank=4, previous_rank=4, streak=2), _ranking(_team())).startswith("Holds")
    assert blurb(_team(rank=4, previous_rank=4, streak=-2), _ranking(_team())).startswith("Holds")
    two = _team(rank=2, previous_rank=2)
    assert blurb(two, _ranking(two, size=2)).startswith("Last place")
    assert blurb(two, _ranking(two, size=3)).startswith("Holds")


@pytest.mark.parametrize(("start", "expected"), [(2, True), (3, False), (None, False)])
def test_the_sleeper_route_flags_a_ranking_that_includes_playoff_weeks(
    fake_sleeper: FakeSleeperAPI, start: int | None, expected: bool
) -> None:
    """Issue #814: the league's first playoff week reaches the answer (week 2 is the last
    one played here)."""
    _fill(fake_sleeper)
    league = fake_sleeper.responses[f"/league/{LEAGUE}"]
    league["settings"] = {} if start is None else {"playoff_week_start": start}
    with _api() as api:
        body = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/power").json()
    assert body["includesPlayoffs"] is expected


@pytest.mark.parametrize(("regular", "expected"), [(1, True), (2, False), (None, False)])
def test_the_espn_route_flags_a_ranking_that_includes_playoff_weeks(
    regular: int | None, expected: bool
) -> None:
    history = _history()
    if regular is not None:
        history["regularWeeks"] = regular
    with _api() as api:
        assert api.post("/api/v1/espn/leagues/555/transactions", json=history).status_code == 200
        body = api.get("/api/v1/espn/leagues/555/power").json()
    assert body["week"] == 2
    assert body["includesPlayoffs"] is expected
