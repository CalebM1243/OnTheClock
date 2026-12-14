"""Head-to-head seasons: schedules, weekly wins, seeding, the playoff bracket and the
playoff and title shares over many schedules."""

from __future__ import annotations

from itertools import combinations

import numpy as np
import pytest

from ontheclock.backtest.season import (
    PLAYOFF_WEEKS,
    SeasonFormat,
    all_play,
    champion,
    round_robin,
    season_odds,
    seeds,
)


@pytest.mark.parametrize("teams", [4, 7, 10, 12, 14])
def test_a_schedule_pairs_every_team_once_a_week_and_meets_everyone(teams: int) -> None:
    rounds = teams - 1 + teams % 2
    schedule = round_robin(teams, 2 * rounds, np.random.default_rng(1))
    assert schedule.shape == (2 * rounds, teams)
    for week in schedule:
        for team, opponent in enumerate(week):
            if opponent >= 0:
                assert opponent != team
                assert week[opponent] == team
        # An odd league gives one team a bye each week; an even one none.
        assert int((week < 0).sum()) == teams % 2
    met = {
        frozenset((t, int(o))) for week in schedule[:rounds] for t, o in enumerate(week) if o >= 0
    }
    assert met == {frozenset(p) for p in combinations(range(teams), 2)}
    # After every pairing has been played once, the schedule repeats.
    assert (schedule[rounds:] == schedule[:rounds]).all()


def test_schedules_are_random_but_repeatable() -> None:
    a = round_robin(12, 14, np.random.default_rng(7))
    b = round_robin(12, 14, np.random.default_rng(7))
    c = round_robin(12, 14, np.random.default_rng(8))
    assert (a == b).all()
    assert not (a == c).all()


def test_all_play_counts_each_week_against_every_other_team() -> None:
    points = np.array([[10.0, 30.0, 5.0], [20.0, 20.0, 5.0], [0.0, 40.0, 5.0]])
    # Week 1: beats team 2, loses to 1. Week 2: beats 1, loses to 2. Week 3: ties both.
    assert all_play(points, 0, 3) == pytest.approx((0.5 + 0.5 + 0.5) / 3)
    assert all_play(points, 0, 1) == pytest.approx(0.5)
    assert all_play(points[:1], 0, 3) == 0.0


def test_seeds_go_by_wins_then_points_and_a_tie_is_half_a_win() -> None:
    points = np.array(
        [
            [100.0, 100.0],
            [90.0, 100.0],
            [80.0, 70.0],
            [200.0, 60.0],
        ]
    )
    schedule = np.array([[1, 0, 3, 2], [2, 3, 0, 1]])
    # Team 0: beats 1, beats 2 = 2 wins. Team 1: loses, beats 3 = 1. Team 2: loses to 3,
    # loses to 0 = 0. Team 3: beats 2, loses to 1 = 1, more points than team 1.
    assert seeds(points, schedule, 2) == [0, 3, 1, 2]
    tied = np.array([[50.0], [50.0], [10.0], [10.0]])
    assert seeds(tied, np.array([[1, 0, 3, 2]]), 1) == [0, 1, 2, 3]


def test_a_bye_week_counts_no_win() -> None:
    points = np.array([[10.0], [5.0], [1.0]])
    schedule = np.array([[-1, 2, 1]])
    # Team 1 beat team 2; team 0 had the bye and has no win despite the most points.
    assert seeds(points, schedule, 1) == [1, 0, 2]


def _bracket_points(teams: int, weeks: int) -> np.ndarray:
    """Team t scores 100 - t every week: better seeds always win unless changed."""
    return np.array([[100.0 - t] * weeks for t in range(teams)])


def test_six_team_playoffs_use_the_fixed_bracket() -> None:
    fmt = SeasonFormat(regular_weeks=2, playoff_teams=6)
    points = _bracket_points(8, 5)
    seeded = list(range(8))
    assert champion(points, seeded, fmt) == 0
    # Seed 6 (team 5) beats seed 3 in round one, then seed 2, then seed 1 in the final.
    points[5, 2:] = 200.0
    assert champion(points, seeded, fmt) == 5
    # In Sleeper's bracket the 3-6 winner meets seed 2 (no re-seeding): seed 6 (team 5)
    # wins round one, then edges team 1 (99) with 99.5, though it would lose to
    # team 0 (100), and wins the final. Re-seeded, it would meet team 0 and go out.
    points = _bracket_points(8, 5)
    points[5, 2] = 500.0
    points[5, 3] = 99.5
    points[0, 4] = 0.0
    assert champion(points, seeded, fmt) == 5


def test_four_team_playoffs_and_ties_go_to_the_higher_seed() -> None:
    fmt = SeasonFormat(regular_weeks=1, playoff_teams=4)
    points = _bracket_points(6, 3)
    seeded = [3, 2, 1, 0, 4, 5]
    # Seeds are by the list, not the index: seed 1 is team 3, who scores less than all.
    points[:, 1:] = 50.0
    assert champion(points, seeded, fmt) == 3
    points[0, 1:] = 60.0
    assert champion(points, seeded, fmt) == 0


@pytest.mark.parametrize(("teams", "weeks"), [(12, 17), (10, 13), (8, 17), (7, 9)])
def test_playoff_and_title_shares_add_up_over_the_league(teams: int, weeks: int) -> None:
    rng = np.random.default_rng(teams * weeks)
    points = rng.normal(100.0, 20.0, size=(teams, weeks))
    fmt = SeasonFormat.for_league(teams, weeks)
    assert fmt is not None
    schedules = [round_robin(teams, weeks, rng) for _ in range(50)]
    odds = [season_odds(points, t, fmt, schedules) for t in range(teams)]
    rounding = teams * 1e-4  # each share is rounded to 4 places
    assert sum(o.playoffs for o in odds) == pytest.approx(fmt.playoff_teams, abs=rounding)
    assert sum(o.title for o in odds) == pytest.approx(1.0, abs=rounding)
    assert sum(o.win_rate for o in odds) == pytest.approx(teams / 2, abs=rounding)


def test_the_best_team_every_week_wins_everything_and_the_worst_nothing() -> None:
    points = _bracket_points(12, 17)
    fmt = SeasonFormat.for_league(12, 17)
    assert fmt == SeasonFormat(regular_weeks=17 - PLAYOFF_WEEKS, playoff_teams=6)
    schedules = [round_robin(12, 17, np.random.default_rng(s)) for s in range(10)]
    best = season_odds(points, 0, fmt, schedules)
    assert (best.win_rate, best.playoffs, best.title) == (1.0, 1.0, 1.0)
    worst = season_odds(points, 11, fmt, schedules)
    assert (worst.win_rate, worst.playoffs, worst.title) == (0.0, 0.0, 0.0)


def test_league_formats_default_by_size() -> None:
    assert SeasonFormat.for_league(12, 13) == SeasonFormat(regular_weeks=10, playoff_teams=6)
    assert SeasonFormat.for_league(10, 17) == SeasonFormat(regular_weeks=14, playoff_teams=6)
    assert SeasonFormat.for_league(8, 17) == SeasonFormat(regular_weeks=14, playoff_teams=4)
    assert SeasonFormat.for_league(4, 17) is None
    assert SeasonFormat.for_league(12, PLAYOFF_WEEKS) is None


def test_bad_formats_and_short_seasons_are_refused() -> None:
    with pytest.raises(ValueError, match="regular week"):
        SeasonFormat(regular_weeks=0, playoff_teams=6)
    with pytest.raises(ValueError, match="4 or 6"):
        SeasonFormat(regular_weeks=10, playoff_teams=8)
    fmt = SeasonFormat(regular_weeks=10, playoff_teams=6)
    with pytest.raises(ValueError, match="not enough weeks"):
        season_odds(np.zeros((12, 12)), 0, fmt, [])
    # Four teams need one week less than six.
    four = SeasonFormat(regular_weeks=10, playoff_teams=4)
    assert season_odds(np.zeros((8, 12)), 0, four, []).playoffs == 0.0
