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
    bracket_order,
    champion,
    division_winners_first,
    median_wins,
    round_robin,
    season_odds,
    seeds,
)
from ontheclock.domain.models import MAX_PLAYOFF_TEAMS, SeasonSettings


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
    for teams in (0, 1, MAX_PLAYOFF_TEAMS + 1):
        with pytest.raises(ValueError, match="2 to 16"):
            SeasonFormat(regular_weeks=10, playoff_teams=teams)
    with pytest.raises(ValueError, match="6 playoff teams play 3 rounds"):
        SeasonFormat(regular_weeks=10, playoff_teams=6, round_weeks=(1, 2))
    with pytest.raises(ValueError, match="at least one week"):
        SeasonFormat(regular_weeks=10, playoff_teams=4, round_weeks=(1, 0))
    fmt = SeasonFormat(regular_weeks=10, playoff_teams=6)
    with pytest.raises(ValueError, match="not enough weeks"):
        season_odds(np.zeros((12, 12)), 0, fmt, [])
    # Four teams need one week less than six.
    four = SeasonFormat(regular_weeks=10, playoff_teams=4)
    assert season_odds(np.zeros((8, 12)), 0, four, []).playoffs == 0.0


# ------------------------------------------------------------- a league's own season


def test_a_fixed_bracket_meets_the_top_two_seeds_only_in_the_final() -> None:
    assert bracket_order(1) == [0]
    assert bracket_order(2) == [0, 1]
    assert bracket_order(4) == [0, 3, 1, 2]
    assert bracket_order(8) == [0, 7, 3, 4, 1, 6, 2, 5]
    sixteen = bracket_order(16)
    assert sorted(sixteen) == list(range(16))
    # Each first-round pair adds up to the last seed: 1 v 16, 8 v 9, ...
    assert {a + b for a, b in zip(sixteen[::2], sixteen[1::2], strict=True)} == {15}
    assert sixteen.index(1) >= 8 > sixteen.index(0)


def test_the_rounds_follow_the_playoff_field() -> None:
    for teams, rounds in ((2, 1), (3, 2), (4, 2), (5, 3), (6, 3), (8, 3), (10, 4), (16, 4)):
        fmt = SeasonFormat(regular_weeks=14, playoff_teams=teams)
        assert (fmt.rounds, fmt.playoff_weeks, fmt.weeks) == (rounds, rounds, 14 + rounds)
    two_week = SeasonFormat(regular_weeks=14, playoff_teams=6, round_weeks=(1, 1, 2))
    assert (two_week.weeks_per_round, two_week.playoff_weeks, two_week.weeks) == (
        (1, 1, 2),
        4,
        18,
    )


@pytest.mark.parametrize("teams", [2, 3, 5, 7, 8, 10])
def test_any_field_size_plays_down_to_one_champion(teams: int) -> None:
    fmt = SeasonFormat(regular_weeks=1, playoff_teams=teams)
    points = _bracket_points(12, 1 + fmt.rounds)
    seeded = list(range(12))
    assert champion(points, seeded, fmt) == 0
    # The last seed in, best every playoff week, wins it all; the next seed out can't.
    points[teams - 1, 1:] = 500.0
    assert champion(points, seeded, fmt) == teams - 1
    points = _bracket_points(12, 1 + fmt.rounds)
    points[teams, 1:] = 500.0
    assert champion(points, seeded, fmt) == 0


def test_eight_teams_play_one_against_eight_and_four_against_five() -> None:
    fmt = SeasonFormat(regular_weeks=1, playoff_teams=8)
    points = _bracket_points(8, 4)
    seeded = list(range(8))
    # Seed 8 beats seed 1 in round one (week 2), then the 4-5 winner (seed 4), then
    # loses the final to seed 2.
    points[7, 1] = 300.0
    points[7, 2] = 97.5
    assert champion(points, seeded, fmt) == 1
    # Had seed 8 been seeded 5th it would have met seed 4 first and lost (96 < 97).
    points = _bracket_points(8, 4)
    points[4, 1] = 96.5
    assert champion(points, seeded, fmt) == 0


def test_a_two_week_round_adds_up_both_weeks() -> None:
    fmt = SeasonFormat(regular_weeks=1, playoff_teams=4, round_weeks=(1, 2))
    points = _bracket_points(4, 4)
    seeded = list(range(4))
    # Seed 2 wins the final's first week by 60 and loses its second by 50: it wins.
    points[1, 2] = 160.0
    points[0, 3] = 150.0
    assert champion(points, seeded, fmt) == 1
    # A tie over the two weeks goes to the higher seed.
    points[0, 3] = 159.0
    assert points[0, 2:].sum() == points[1, 2:].sum()
    assert champion(points, seeded, fmt) == 0
    with pytest.raises(ValueError, match="not enough weeks"):
        season_odds(np.zeros((4, 3)), 0, fmt, [])


def test_reseeding_sends_the_best_seed_left_against_the_worst() -> None:
    points = _bracket_points(8, 5)
    seeded = list(range(8))
    # Round one (week 3): 4 v 5 and 3 v 6, seed 6 (team 5) wins. Round two (week 4):
    # fixed, seed 6 meets seed 2 (99) and wins with 99.5; re-seeded it meets seed 1 (100)
    # and loses.
    points[5, 2] = 500.0
    points[5, 3] = 99.5
    points[5, 4] = 200.0
    fixed = SeasonFormat(regular_weeks=2, playoff_teams=6)
    assert champion(points, seeded, fixed) == 5
    reseeded = SeasonFormat(regular_weeks=2, playoff_teams=6, reseed=True)
    assert champion(points, seeded, reseeded) == 0


def test_the_median_game_is_one_more_win_or_loss_a_week() -> None:
    points = np.array([[100.0, 10.0], [90.0, 90.0], [80.0, 80.0], [10.0, 100.0]])
    # Week 1 median 85: teams 0, 1 above. Week 2 median 85: teams 1, 3 above.
    assert list(median_wins(points, 2)) == [1.0, 2.0, 0.0, 1.0]
    assert list(median_wins(points, 1)) == [1.0, 1.0, 0.0, 0.0]
    even = np.array([[5.0], [5.0], [5.0]])
    assert list(median_wins(even, 1)) == [0.5, 0.5, 0.5]
    # Head to head, 0 beats 1 and 2 beats 3, then 3 beats 0 and 1 beats 2: one win each,
    # so points decide (0 and 3 tie on 110: the lower index first). With the median
    # game, team 2 (no median win) drops from second to last.
    schedule = np.array([[1, 0, 3, 2], [3, 2, 1, 0]])
    assert seeds(points, schedule, 2) == [1, 2, 0, 3]
    assert seeds(points, schedule, 2, median_game=True) == [1, 0, 3, 2]


def test_a_leagues_settings_fit_the_teams_that_play() -> None:
    own = SeasonSettings(regular_weeks=13, playoff_teams=6, round_weeks=(1, 1, 2), reseed=True)
    assert SeasonFormat.for_settings(own, 12) == SeasonFormat(
        regular_weeks=13, playoff_teams=6, round_weeks=(1, 1, 2), reseed=True
    )
    # Fewer teams than the playoffs take: all of them play, the last rounds keep their
    # weeks (the two-week final stays two weeks).
    assert SeasonFormat.for_settings(own, 4) == SeasonFormat(
        regular_weeks=13, playoff_teams=4, round_weeks=(1, 2), reseed=True
    )
    assert SeasonFormat.for_settings(own, 1) is None
    median = SeasonSettings(regular_weeks=14, playoff_teams=4, median_game=True)
    fmt = SeasonFormat.for_settings(median, 10)
    assert fmt is not None
    assert fmt.median_game
    assert fmt.round_weeks == ()


def test_the_common_format_is_the_league_format_with_its_defaults() -> None:
    # A league whose own settings are the common ones gets the same format.
    common = SeasonFormat.for_league(12, 17)
    own = SeasonSettings(regular_weeks=14, playoff_teams=6)
    assert SeasonFormat.for_settings(own, 12) == common


# ------------------------------------------------------------------------ divisions


def test_each_divisions_best_team_moves_ahead_of_everyone_else() -> None:
    order = [0, 1, 2, 3, 4, 5]
    assert division_winners_first(order, ()) == order
    # Divisions A (0, 1, 2) and B (3, 4, 5): B's best (3) jumps to second.
    assert division_winners_first(order, (0, 0, 0, 1, 1, 1)) == [0, 3, 1, 2, 4, 5]
    # The winners keep their own order: the better record seeds first.
    assert division_winners_first([4, 0, 1, 5, 2, 3], (0, 0, 0, 1, 1, 1)) == [4, 0, 1, 5, 2, 3]
    # Three divisions; a team in none never wins one.
    assert division_winners_first(order, (None, 0, 0, 1, 2, 2)) == [1, 3, 4, 0, 2, 5]
    # One division: its best team is already first.
    assert division_winners_first(order, (7,) * 6) == order


def test_a_division_winner_with_a_worse_record_is_seeded_ahead() -> None:
    points = _bracket_points(4, 2)
    schedule = np.array([[1, 0, 3, 2], [2, 3, 0, 1]])
    assert seeds(points, schedule, 2) == [0, 1, 2, 3]
    # Team 3, alone in its division, wins it with no wins at all.
    assert seeds(points, schedule, 2, divisions=(0, 0, 0, 1)) == [0, 3, 1, 2]


def test_a_lone_division_sends_its_team_to_the_playoffs_every_time() -> None:
    teams, weeks = 10, 17
    points = _bracket_points(teams, weeks)
    fmt = SeasonFormat(regular_weeks=14, playoff_teams=4, divisions=(0,) * 9 + (1,))
    schedules = [round_robin(teams, weeks, np.random.default_rng(s)) for s in range(10)]
    worst = season_odds(points, teams - 1, fmt, schedules)
    assert (worst.win_rate, worst.playoffs, worst.title) == (0.0, 1.0, 0.0)
    # The fourth-best team loses the place it takes to it.
    plain = SeasonFormat(regular_weeks=14, playoff_teams=4)
    assert season_odds(points, 3, fmt, schedules).playoffs < 0.5
    assert season_odds(points, 3, plain, schedules).playoffs > 0.5
    with pytest.raises(ValueError, match="one per team"):
        season_odds(points, 0, SeasonFormat(14, 4, divisions=(0, 1)), schedules)
