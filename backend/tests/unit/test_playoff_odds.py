"""Weekly playoff and title odds: time-safety, seeding rules, formats, calibration."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import numpy as np
import pytest

from ontheclock.backtest.season import SeasonFormat
from ontheclock.inseason.seasons import LeagueKindCode, LeagueSeason, TeamRecord, TeamWeek, Week
from ontheclock.playoffodds import weekly
from ontheclock.playoffodds.calibrate import calibrate, calibrate_games, made_playoffs
from ontheclock.playoffodds.convert import NotASeasonError, games_of
from ontheclock.playoffodds.service import OddsNotReadyError, report_of
from ontheclock.playoffodds.weekly import SeasonGames, chances_ahead, odds_after, swing_weeks


def _schedule(teams: int, weeks: int) -> np.ndarray[Any, Any]:
    """Round-robin by the circle method, so every pair meets once before repeating."""
    ring = list(range(teams))
    out = np.full((weeks, teams), -1, dtype=np.int64)
    for w in range(weeks):
        for a in range(teams // 2):
            x, y = ring[a], ring[teams - 1 - a]
            out[w, x], out[w, y] = y, x
        ring = [ring[0], ring[-1], *ring[1:-1]]
    return out


def _games(points: list[list[float]], regular: int, playoff_teams: int, **fmt: Any) -> SeasonGames:
    p = np.array(points, dtype=float)
    teams = p.shape[0]
    f = SeasonFormat(regular_weeks=regular, playoff_teams=playoff_teams, **fmt)
    full = np.zeros((teams, f.weeks))
    cols = min(p.shape[1], f.weeks)
    full[:, :cols] = p[:, :cols]
    return SeasonGames(full, _schedule(teams, regular), f)


def _random_points(teams: int, weeks: int, seed: int = 1) -> list[list[float]]:
    rng = np.random.default_rng(seed)
    strength = rng.normal(100, 10, teams)
    rows: list[list[float]] = (
        (strength[:, None] + rng.normal(0, 15, (teams, weeks))).round(1).tolist()
    )
    return rows


def test_odds_sum_to_the_playoff_field_and_one_title() -> None:
    games = _games(_random_points(8, 8), regular=6, playoff_teams=4)
    odds = odds_after(games, 3, sims=200)
    assert sum(o.playoffs for o in odds) == pytest.approx(4, abs=1e-3)
    assert sum(o.title for o in odds) == pytest.approx(1, abs=1e-3)


@pytest.mark.parametrize("field", [2, 4, 6, 7])
def test_leagues_with_other_playoff_sizes(field: int) -> None:
    games = _games(_random_points(10, 10), regular=7, playoff_teams=field)
    odds = odds_after(games, 4, sims=150)
    assert sum(o.playoffs for o in odds) == pytest.approx(field, abs=1e-3)
    assert sum(o.title for o in odds) == pytest.approx(1, abs=1e-3)
    assert all(o.title <= o.playoffs for o in odds)


def test_week_n_ignores_everything_after_week_n() -> None:
    points = _random_points(6, 9)
    a = _games(points, regular=6, playoff_teams=4)
    later = [row[:3] + [9999.0 * (i + 1)] * 6 for i, row in enumerate(points)]
    b = _games(later, regular=6, playoff_teams=4)
    assert odds_after(a, 3, sims=100, seed=5) == odds_after(b, 3, sims=100, seed=5)
    assert odds_after(a, 4, sims=100, seed=5) != odds_after(b, 4, sims=100, seed=5)


def test_a_clinched_team_is_certain_and_a_dead_team_is_zero() -> None:
    # Teams 0 and 1 win every week by a mile, teams 6 and 7 lose every week.
    points = [
        [300.0] * 6,
        [250.0] * 6,
        *([[100.0 + i] * 6 for i in range(4)]),
        [1.0] * 6,
        [2.0] * 6,
    ]
    games = _games(points, regular=6, playoff_teams=2)
    odds = odds_after(games, 5, sims=100)
    assert odds[0].playoffs == odds[1].playoffs == 1.0
    assert odds[6].playoffs == odds[7].playoffs == 0.0
    assert odds[0].title > odds[2].title


def test_equal_wins_are_split_on_points_scored() -> None:
    # One week, three games: teams 0, 1 and 2 all win; two places go to the most points.
    points = [[100.0], [150.0], [120.0], [60.0], [50.0], [10.0]]
    games = _games(points, regular=1, playoff_teams=2)
    odds = odds_after(games, 1, sims=20)
    assert [o.playoffs for o in odds] == [0.0, 1.0, 1.0, 0.0, 0.0, 0.0]


def test_a_bye_week_earns_no_win() -> None:
    # Five teams: each week one team has no game. The team on a bye can't gain a win.
    games = _games([[10.0], [20.0], [30.0], [40.0], [50.0]], regular=1, playoff_teams=2)
    bye = int(np.where(games.opponent[0] == -1)[0][0])
    odds = odds_after(games, 1, sims=20)
    assert odds[bye].playoffs == 0.0


def test_division_winners_take_the_top_seeds() -> None:
    # Two divisions of three. Teams 0, 1 (division A) are the best two by record, team 3
    # leads division B with a worse record than team 1. Two playoff places go to the
    # division winners, so team 1 misses.
    points = [
        [200.0] * 4, [190.0] * 4, [10.0] * 4,
        [100.0] * 4, [90.0] * 4, [5.0] * 4,
    ]  # fmt: skip
    divisions = (0, 0, 0, 1, 1, 1)
    games = _games(points, regular=4, playoff_teams=2, divisions=divisions)
    odds = odds_after(games, 4, sims=20)
    assert [o.playoffs for o in odds] == [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    plain = _games(points, regular=4, playoff_teams=2)
    assert [o.playoffs for o in odds_after(plain, 4, sims=20)][:2] == [1.0, 1.0]


def test_the_median_game_adds_wins() -> None:
    points = [[100.0, 100.0], [100.0, 100.0], [100.0, 100.0], [10.0, 10.0]]
    games = _games(points, regular=2, playoff_teams=3, median_game=True)
    odds = odds_after(games, 2, sims=20)
    assert odds[3].playoffs == 0.0


def test_unknown_schedule_weeks_are_drawn_at_random() -> None:
    points = _random_points(6, 4)
    known = _games(points, regular=4, playoff_teams=3)
    opponent = known.opponent.copy()
    opponent[2:] = -2
    blind = SeasonGames(known.points, opponent, known.fmt)
    odds = odds_after(blind, 2, sims=100)
    assert sum(o.playoffs for o in odds) == pytest.approx(3, abs=1e-3)


def test_input_checks() -> None:
    games = _games(_random_points(4, 3), regular=3, playoff_teams=2)
    with pytest.raises(ValueError, match="week must be"):
        odds_after(games, 0)
    with pytest.raises(ValueError, match="week must be"):
        odds_after(games, 99)
    with pytest.raises(ValueError, match="not enough weeks"):
        SeasonGames(np.zeros((4, 2)), games.opponent, games.fmt)
    with pytest.raises(ValueError, match="schedule needs"):
        SeasonGames(games.points, games.opponent[:2], games.fmt)
    with pytest.raises(ValueError, match="divisions"):
        SeasonGames(
            games.points,
            games.opponent,
            SeasonFormat(regular_weeks=3, playoff_teams=2, divisions=(0, 1)),
        )


def test_swing_weeks_names_the_biggest_moves() -> None:
    curves = [[0.5, 0.52, 0.9, 0.1], [0.5, 0.2, 0.2, 0.19], [0.5, 0.5, 0.5, 0.5]]
    # One per team: team 0's biggest is the drop into week 4.
    assert swing_weeks(curves, count=3) == [(0, 4, -0.8), (1, 2, -0.3)]
    assert swing_weeks([[0.5]]) == []


# ------------------------------------------------------------------ from a league season


def _season(
    teams: int = 6, regular: int = 5, scored: int | None = None, **settings: float
) -> LeagueSeason:
    rng = np.random.default_rng(3)
    strength = rng.normal(100, 12, teams)
    schedule = _schedule(teams, regular)
    weeks = []
    played = regular + 2 if scored is None else scored
    for w in range(regular + 2):
        row = []
        for t in range(teams):
            opp = int(schedule[w, t]) if w < regular else (t ^ 1)
            pair = min(t, opp) + 1 if opp >= 0 else None
            pts = float(strength[t] + rng.normal(0, 15)) if w < played else 0.0
            row.append(TeamWeek(roster_id=t + 1, matchup_id=pair, points=round(pts, 1)))
        weeks.append(Week(week=w + 1, teams=tuple(row)))
    return LeagueSeason(
        league_hash="x",
        season="2025",
        kind=LeagueKindCode.REDRAFT,
        teams=teams,
        roster_positions=("QB",),
        scoring={},
        settings={"playoff_week_start": regular + 1, "playoff_teams": 4, **settings},
        rosters=tuple(TeamRecord(roster_id=t + 1) for t in range(teams)),
        weeks=tuple(weeks),
    )


def test_a_league_season_becomes_games() -> None:
    games, done, ids = games_of(_season())
    assert (done, ids) == (7, [1, 2, 3, 4, 5, 6])
    assert games.fmt.regular_weeks == 5
    assert games.fmt.playoff_teams == 4
    for w in range(5):  # every game is pairwise
        for t in range(6):
            assert games.opponent[w, games.opponent[w, t]] == t


def test_weeks_not_played_are_not_counted_and_their_schedule_is_kept() -> None:
    games, done, _ = games_of(_season(scored=3))
    assert done == 3
    assert (games.opponent[3:] >= 0).any()  # the pairings of weeks to come are known


def test_a_late_start_shifts_the_weeks() -> None:
    season = _season(regular=4, start_week=3.0, playoff_week_start=7.0)
    # The data was built for weeks 1..: move it to start at week 3.
    shifted = season.model_copy(
        update={"weeks": tuple(w.model_copy(update={"week": w.week + 2}) for w in season.weeks)}
    )
    games, done, _ = games_of(shifted)
    assert games.fmt.regular_weeks == 4
    assert done == 6


def test_leagues_without_playoffs_or_games_are_refused() -> None:
    with pytest.raises(NotASeasonError, match="playoffs start"):
        games_of(_season(playoff_week_start=0.0))
    with pytest.raises(NotASeasonError, match="no week"):
        games_of(_season(scored=0))
    with pytest.raises(NotASeasonError, match="at least two"):
        games_of(_season(playoff_teams=1.0))


def test_report_of_a_live_season() -> None:
    now = datetime(2026, 10, 1, tzinfo=UTC)
    report = report_of(_season(scored=3), through=None, divisions=None, sims=60, now=now)
    assert report.weeks == (1, 2, 3)
    assert report.in_season
    assert all(len(t.playoffs) == 3 for t in report.teams)
    cut = report_of(_season(scored=3), through=2, divisions=None, sims=60, now=now)
    assert cut.weeks == (1, 2)
    with pytest.raises(OddsNotReadyError):
        report_of(_season(scored=3), through=0, divisions=None, sims=60, now=now)
    with pytest.raises(OddsNotReadyError):
        report_of(_season(scored=0), through=None, divisions=None, sims=60, now=now)


def test_a_finished_season_is_not_in_season() -> None:
    now = datetime(2026, 12, 30, tzinfo=UTC)
    report = report_of(_season(), through=None, divisions=None, sims=60, now=now)
    assert not report.in_season  # the regular season is over
    assert report.weeks == (1, 2, 3, 4, 5)
    last = [t.playoffs[-1] for t in report.teams]
    assert sorted(last) == [0.0, 0.0, 1.0, 1.0, 1.0, 1.0]


# ------------------------------------------------------------------- calibration


def test_calibration_beats_a_naive_guess_on_simulated_leagues() -> None:
    seasons = [_season(teams=8, regular=10, playoff_week_start=11.0) for _ in range(1)]
    games, _, _ = games_of(seasons[0])
    assert sum(made_playoffs(games)) == 4
    result = calibrate(seasons, sims=60)
    assert result.seasons == 1
    late = float(np.mean(result.brier[9]))
    assert late < float(np.mean(result.naive[9]))
    assert "odds bin" in result.report()


def test_calibration_skips_unfinished_and_unreadable_seasons() -> None:
    result = calibrate([_season(scored=2), _season(playoff_week_start=0.0)], sims=20)
    assert result.seasons == 0


# --------------------------------------------------------------------------- the route

LEAGUE = "1180000000000000888"
ROUTE = f"/api/v1/sleeper/leagues/{LEAGUE}/playoff-odds"


def _fake_league(fake: Any, *, week: int = 4, season_type: str = "regular") -> None:
    teams, regular = 4, 5
    r = fake.responses
    r[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE,
        "season": "2026",
        "total_rosters": teams,
        "roster_positions": ["QB"],
        "scoring_settings": {},
        "settings": {
            "type": 0,
            "playoff_week_start": regular + 1,
            "playoff_teams": 2,
            "divisions": 2,
        },
    }
    r[f"/league/{LEAGUE}/rosters"] = [
        {"roster_id": i + 1, "owner_id": str(i + 1), "settings": {"division": 1 + i % 2}}
        for i in range(teams)
    ]
    r["/state/nfl"] = {"season": "2026", "season_type": season_type, "week": week}
    schedule = _schedule(teams, regular)
    for w in range(1, regular + 1):
        r[f"/league/{LEAGUE}/matchups/{w}"] = [
            {
                "roster_id": t + 1,
                "matchup_id": min(t, int(schedule[w - 1, t])) + 1,
                "points": 100.0 + 10 * t if w < week else 0.0,
                "starters": [],
                "players": [],
                "players_points": {},
            }
            for t in range(teams)
        ]
    r["/user/alice"] = {"user_id": "3", "username": "alice"}


def _api() -> Any:
    from fastapi.testclient import TestClient

    from ontheclock.config import Settings
    from ontheclock.main import create_app

    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))


def test_the_route_returns_each_teams_odds_by_week(fake_sleeper: Any) -> None:
    _fake_league(fake_sleeper)
    with _api() as api:
        response = api.get(ROUTE, params={"user": "alice"})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["weeks"] == [1, 2, 3]
        assert body["mine"] == 3
        assert body["playoffTeams"] == 2
        assert body["inSeason"] is True
        assert [t["team"] for t in body["teams"]] == [1, 2, 3, 4]
        assert all(len(t["playoffs"]) == 3 for t in body["teams"])
        assert sum(t["playoffs"][-1] for t in body["teams"]) == pytest.approx(2, abs=0.01)
        assert api.get(ROUTE, params={"user": "nobody_here"}).json()["mine"] is None
        assert api.get(ROUTE).json()["mine"] is None


def test_the_route_says_when_nothing_is_played_yet(fake_sleeper: Any) -> None:
    _fake_league(fake_sleeper, week=1)
    with _api() as api:
        assert api.get(ROUTE).status_code == 409


def test_a_finished_league_reads_every_week(fake_sleeper: Any) -> None:
    _fake_league(fake_sleeper, week=18, season_type="post")
    with _api() as api:
        body = api.get(ROUTE).json()
        assert body["weeks"] == [1, 2, 3, 4, 5]
        assert body["inSeason"] is False


# ------------------------------------------------------------------ odd league data


@pytest.mark.parametrize("start", [-100_000.0, -1.0, 19.0])
def test_a_start_week_outside_the_nfl_season_is_refused(start: float) -> None:
    """The season's arrays are sized by its weeks: a start far before week 1 once
    sized them by the setting itself."""
    with pytest.raises(NotASeasonError, match="outside the NFL season"):
        games_of(_season(start_week=start, playoff_week_start=30.0))


@pytest.mark.parametrize("playoff_start", [19.0, 20.0, 25.0, 1e12])
def test_the_regular_season_ends_at_week_18_however_late_the_playoffs(
    playoff_start: float,
) -> None:
    games = games_of(_season(playoff_week_start=playoff_start))[0]
    assert games.fmt.regular_weeks == 18
    assert games.points.shape[1] == games.fmt.weeks <= 22


def test_the_first_and_last_weeks_of_the_season_are_allowed() -> None:
    assert games_of(_season(start_week=1.0))[0].fmt.regular_weeks == 5
    season = _season(scored=1)
    last = season.weeks[0].model_copy(update={"week": 18})
    late = season.model_copy(
        update={
            "weeks": (last,),
            "settings": {"start_week": 18.0, "playoff_week_start": 19.0, "playoff_teams": 4},
        }
    )
    games, done, _ = games_of(late)
    assert (games.fmt.regular_weeks, done) == (1, 1)


@pytest.mark.parametrize(("points", "allowed"), [(10_000.0, True), (10_000.01, False)])
def test_the_largest_score_read(points: float, allowed: bool) -> None:
    season = _season(scored=3)
    week = season.weeks[0]
    odd = week.teams[0].model_copy(update={"points": points})
    first = week.model_copy(update={"teams": (odd, *week.teams[1:])})
    season = season.model_copy(update={"weeks": (first, *season.weeks[1:])})
    if allowed:
        assert games_of(season)[0].points[0, 0] == points
    else:
        with pytest.raises(NotASeasonError, match="out of range"):
            games_of(season)


def test_a_score_no_team_can_make_is_refused() -> None:
    """A score of 1e300 once overflowed the odds' spread (a 500, not a 409)."""
    season = _season(scored=3)
    week = season.weeks[1]
    odd = week.teams[0].model_copy(update={"points": 1e300})
    weeks = list(season.weeks)
    weeks[1] = week.model_copy(update={"teams": (odd, *week.teams[1:])})
    with pytest.raises(NotASeasonError, match="out of range"):
        games_of(season.model_copy(update={"weeks": tuple(weeks)}))
    now = datetime(2026, 10, 1, tzinfo=UTC)
    with pytest.raises(OddsNotReadyError):
        report_of(
            season.model_copy(update={"weeks": tuple(weeks)}),
            through=None, divisions=None, sims=10, now=now,
        )  # fmt: skip


@pytest.mark.parametrize("start", [-1000, 19, 10**12])
def test_a_league_start_week_outside_the_season_is_not_read_week_by_week(
    fake_sleeper: Any, start: Any
) -> None:
    """Each week is one Sleeper call from the league's start week: a start of -1000
    once made about a thousand calls."""
    _fake_league(fake_sleeper)
    fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"]["start_week"] = start
    with _api() as api:
        before = len(fake_sleeper.calls)
        assert api.get(ROUTE).status_code == 409
        assert len(fake_sleeper.calls) - before <= 3


def _without_read_time(body: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in body.items() if key != "readAt"}


@pytest.mark.parametrize("start", ["x", [1], None])
def test_a_start_week_that_is_not_a_number_counts_as_week_one(
    fake_sleeper: Any, start: Any
) -> None:
    """It once gave a 500 (``int("x")``); a missing start was already week 1."""
    _fake_league(fake_sleeper)
    with _api() as api:
        plain = api.get(ROUTE).json()
    fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"]["start_week"] = start
    with _api() as api:
        response = api.get(ROUTE)
        assert response.status_code == 200, response.text
        assert plain["weeks"] == [1, 2, 3]
        assert _without_read_time(response.json()) == _without_read_time(plain)


def test_a_start_week_sent_as_text_means_the_same_as_the_number(fake_sleeper: Any) -> None:
    """The matchups were read from week 3 while the season was built from week 1."""
    _fake_league(fake_sleeper)
    settings = fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"]
    settings["start_week"] = 3
    with _api() as api:
        number = api.get(ROUTE).json()
    settings["start_week"] = "3"
    with _api() as api:
        text = api.get(ROUTE).json()
    assert number["weeks"] == [3]
    assert _without_read_time(text) == _without_read_time(number)


def test_playoffs_the_week_after_the_last_week_are_allowed(fake_sleeper: Any) -> None:
    _fake_league(fake_sleeper)
    settings = fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"]
    settings["start_week"], settings["playoff_week_start"] = 18, 19
    fake_sleeper.responses[f"/league/{LEAGUE}/matchups/18"] = fake_sleeper.responses[
        f"/league/{LEAGUE}/matchups/1"
    ]
    fake_sleeper.responses["/state/nfl"]["week"] = 19
    with _api() as api:
        response = api.get(ROUTE)
        assert response.status_code == 200, response.text
        assert response.json()["weeks"] == [18]


def test_playoffs_that_start_with_the_league_are_refused(fake_sleeper: Any) -> None:
    _fake_league(fake_sleeper)
    settings = fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"]
    settings["start_week"], settings["playoff_week_start"] = 3, 3
    with _api() as api:
        before = len(fake_sleeper.calls)
        assert api.get(ROUTE).status_code == 409
        assert len(fake_sleeper.calls) - before == 1  # the league alone
    with pytest.raises(NotASeasonError, match="do not say"):
        games_of(_season(start_week=3.0, playoff_week_start=3.0))


@pytest.mark.parametrize(
    "setting",
    [
        "playoff_week_start",
        "playoff_teams",
        "playoff_round_type",
        "playoff_seed_type",
        "league_average_match",
        "divisions",
        "start_week",
    ],
)
def test_an_integer_too_big_for_a_float_is_not_a_500(fake_sleeper: Any, setting: str) -> None:
    _fake_league(fake_sleeper)
    fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"][setting] = 10**400
    for week in range(6, 19):  # a late playoff start reads the weeks to come
        fake_sleeper.responses[f"/league/{LEAGUE}/matchups/{week}"] = []
    with _api() as api:
        assert api.get(ROUTE).status_code in (200, 409)


def test_a_score_too_big_for_a_float_is_not_a_500(fake_sleeper: Any) -> None:
    _fake_league(fake_sleeper)
    fake_sleeper.responses[f"/league/{LEAGUE}/matchups/2"][0]["points"] = 10**400
    with _api() as api:
        assert api.get(ROUTE).status_code in (200, 409)


@pytest.mark.parametrize("start", ["x", [6], None])
def test_a_playoff_start_that_is_not_a_week_is_refused(fake_sleeper: Any, start: Any) -> None:
    _fake_league(fake_sleeper)
    fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"]["playoff_week_start"] = start
    for week in range(6, 19):  # weeks to come: Sleeper lists none yet
        fake_sleeper.responses[f"/league/{LEAGUE}/matchups/{week}"] = []
    with _api() as api:
        assert api.get(ROUTE).status_code == 409


def test_a_playoff_start_far_past_the_season_reads_no_more_than_18_weeks(
    fake_sleeper: Any,
) -> None:
    _fake_league(fake_sleeper)
    fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"]["playoff_week_start"] = 10**12
    for week in range(6, 19):
        fake_sleeper.responses[f"/league/{LEAGUE}/matchups/{week}"] = []
    with _api() as api:
        before = len(fake_sleeper.calls)
        response = api.get(ROUTE)
        assert response.status_code == 200, response.text
        assert response.json()["regularWeeks"] == 18
        assert len(fake_sleeper.calls) - before <= 22  # league, state, rosters, users, 18 weeks


def test_week_settings_sent_as_text_or_whole_floats_still_work(fake_sleeper: Any) -> None:
    _fake_league(fake_sleeper)
    settings = fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"]
    settings["start_week"], settings["playoff_week_start"] = "1", 6.0
    with _api() as api:
        response = api.get(ROUTE)
        assert response.status_code == 200, response.text
        assert response.json()["weeks"] == [1, 2, 3]


def test_a_huge_score_from_sleeper_is_a_409_not_a_500(fake_sleeper: Any) -> None:
    _fake_league(fake_sleeper)
    fake_sleeper.responses[f"/league/{LEAGUE}/matchups/2"][0]["points"] = 1e300
    with _api() as api:
        assert api.get(ROUTE).status_code == 409


def test_a_league_without_playoffs_says_so(fake_sleeper: Any) -> None:
    _fake_league(fake_sleeper)
    fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"]["playoff_week_start"] = 0
    with _api() as api:
        response = api.get(ROUTE)
    assert response.status_code == 409
    assert response.json()["detail"] == "This league has no playoffs, so there are no playoff odds."


def test_a_league_whose_teams_never_play_each_other_has_no_odds(fake_sleeper: Any) -> None:
    _fake_league(fake_sleeper)
    for path, rows in fake_sleeper.responses.items():
        if "/matchups/" in path:
            for row in rows:
                row["matchup_id"] = None
    with _api() as client:
        response = client.get(f"/api/v1/sleeper/leagues/{LEAGUE}/playoff-odds")
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Teams in this league don't play each other, so there are no playoff odds."
    )


def test_a_league_no_team_can_reach_the_playoffs_of_says_so(fake_sleeper: Any) -> None:
    _fake_league(fake_sleeper)
    fake_sleeper.responses[f"/league/{LEAGUE}"]["settings"]["playoff_teams"] = 0
    with _api() as client:
        response = client.get(f"/api/v1/sleeper/leagues/{LEAGUE}/playoff-odds")
    assert response.json()["detail"].startswith("This league has no playoffs")


# ------------------------------------------------------------- the games ahead (#1928)


def _sides(games: SeasonGames, week: int) -> dict[tuple[int, int], float]:
    return {(g.week, g.team): g.chance for g in chances_ahead(games, week)}


def test_games_ahead_cover_every_later_regular_week_and_add_to_one() -> None:
    games = _games(_random_points(8, 9), regular=7, playoff_teams=4)
    found = chances_ahead(games, 3)
    assert sorted({g.week for g in found}) == [4, 5, 6, 7]
    assert len(found) == 4 * 8
    sides = _sides(games, 3)
    for g in found:
        assert games.opponent[g.week - 1, g.team] == g.opponent
        assert g.chance + sides[(g.week, g.opponent)] == pytest.approx(1)
    assert chances_ahead(games, 7) == []


def test_two_equal_teams_are_even_and_a_better_team_is_favoured() -> None:
    points = [[100.0, 90.0], [100.0, 90.0], [150.0, 140.0], [60.0, 50.0]]
    games = _games(points, regular=5, playoff_teams=2)
    sides = _sides(games, 2)
    for (week, team), chance in sides.items():
        other = int(games.opponent[week - 1, team])
        if {team, other} == {0, 1}:
            assert chance == 0.5
        if team == 2:
            assert chance > 0.5


def test_a_league_with_no_spread_at_all_does_not_divide_by_zero() -> None:
    games = _games([[0.0], [0.0], [0.0], [0.0]], regular=3, playoff_teams=2)
    assert {g.chance for g in chances_ahead(games, 1)} == {0.5}


def test_games_ahead_ignore_every_later_score() -> None:
    points = _random_points(6, 9)
    later = [row[:3] + [9999.0 * (i + 1)] * 6 for i, row in enumerate(points)]
    a = _games(points, regular=6, playoff_teams=4)
    b = _games(later, regular=6, playoff_teams=4)
    assert chances_ahead(a, 3) == chances_ahead(b, 3)


def test_a_bye_has_no_chance_and_an_unknown_week_is_left_out() -> None:
    games = _games(_random_points(5, 8), regular=6, playoff_teams=2)
    opponent = games.opponent.copy()
    opponent[4, 0] = -2  # week 5: one pairing unknown
    found = chances_ahead(SeasonGames(games.points, opponent, games.fmt), 2)
    assert sorted({g.week for g in found}) == [3, 4, 6]
    assert all(len([g for g in found if g.week == w]) == 4 for w in (3, 4, 6))


def test_the_week_asked_for_must_be_in_the_season() -> None:
    games = _games(_random_points(4, 6), regular=4, playoff_teams=2)
    for week in (0, games.fmt.weeks + 1):
        with pytest.raises(ValueError, match="week must be"):
            chances_ahead(games, week)


@pytest.mark.timeout(60)
def test_the_closed_form_agrees_with_drawing_the_same_model() -> None:
    games = _games(_random_points(6, 9, seed=7), regular=8, playoff_teams=4)
    week, draws = 4, 20_000
    mean, spread = weekly._model(games.points[:, :week])
    level_spread = weekly.MEAN_SPREAD * spread / np.sqrt(week + weekly.PRIOR_WEEKS)
    rng = np.random.default_rng(3)
    level = rng.normal(mean, level_spread, size=(draws, games.teams))
    scored = rng.normal(level, spread)
    for g in chances_ahead(games, week):
        share = float((scored[:, g.team] > scored[:, g.opponent]).mean())
        assert g.chance == pytest.approx(share, abs=0.03)


def test_the_present_odds_are_unchanged_by_the_games_ahead() -> None:
    games = _games(_random_points(8, 8), regular=6, playoff_teams=4)
    before = odds_after(games, 3, sims=100)
    chances_ahead(games, 3)
    assert odds_after(games, 3, sims=100) == before


def test_a_report_lists_games_by_team_number_and_league_week() -> None:
    now = datetime(2026, 10, 1, tzinfo=UTC)
    report = report_of(_season(scored=3), through=None, divisions=None, sims=40, now=now)
    _, _, ids = games_of(_season(scored=3))
    assert report.ahead
    assert {g.week for g in report.ahead} == {4, 5}
    assert {g.team for g in report.ahead} <= set(ids)
    assert not report.median_game
    over = report_of(_season(), through=None, divisions=None, sims=40, now=now)
    assert over.ahead == ()


def test_the_route_sends_the_games_left(fake_sleeper: Any) -> None:
    _fake_league(fake_sleeper)
    with _api() as api:
        body = api.get(ROUTE).json()
    assert body["medianGame"] is False
    assert [(g["week"], g["team"]) for g in body["ahead"]] == [
        (w, t) for w in (4, 5) for t in (1, 2, 3, 4)
    ]
    for g in body["ahead"]:
        assert g["chance"] == round(g["chance"], 2)
        assert 0 <= g["chance"] <= 1
        other = next(
            o for o in body["ahead"] if o["week"] == g["week"] and o["team"] == g["opponent"]
        )
        assert g["chance"] + other["chance"] == pytest.approx(1, abs=0.011)


def test_game_chances_are_scored_against_who_won() -> None:
    season = _season(teams=8, regular=10, playoff_week_start=11.0)
    result = calibrate_games([season, _season(scored=2)])
    assert result.seasons == 1
    seen = sum(len(v) for v in result.brier.values())
    assert 0 < seen <= 8 * sum(10 - w for w in range(1, 10))
    assert {n for v in result.naive.values() for n in v} == {0.25}
