"""Schedule luck: all-play records, expected wins and luck (docs/LUCK.md)."""

from __future__ import annotations

import pytest

from ontheclock.inseason.seasons import (
    LeagueKindCode,
    LeagueSeason,
    TeamRecord,
    TeamWeek,
    Week,
)
from ontheclock.luck.compute import LuckInputError, Standing, luck_of, luck_table
from ontheclock.transactions.season import sleeper_schedule
from ontheclock.transactions.whatif import Game, Schedule, schedule_of_weeks


def test_the_best_schedule_luck_is_a_win_that_scores_did_not_earn() -> None:
    # Scores 100, 90, 80, 70; pairs 1-4 and 2-3: the 90 beats the 80 (earned 2 of 3).
    games = [Game(1, 1, 4, 100, 70), Game(1, 2, 3, 90, 80)]
    teams = {t.team: t for t in luck_table(games).teams}
    assert [teams[i].expected_wins for i in (1, 2, 3, 4)] == [1.0, 0.67, 0.33, 0.0]
    assert [teams[i].luck for i in (1, 2, 3, 4)] == [0.0, 0.33, -0.33, 0.0]
    assert (teams[2].all_play_wins, teams[2].all_play_losses) == (2, 1)
    assert (teams[2].wins, teams[2].losses) == (1, 0)
    assert (teams[1].points_for, teams[1].points_against) == (100.0, 70.0)


def test_a_loss_that_the_score_should_have_won_is_bad_luck() -> None:
    # 2 scores the second most but meets the top score: unlucky.
    games = [Game(1, 1, 2, 100, 95), Game(1, 3, 4, 50, 40)]
    teams = {t.team: t for t in luck_table(games).teams}
    assert teams[2].luck == pytest.approx(-0.67, abs=0.01)
    assert teams[3].luck == pytest.approx(0.67, abs=0.01)  # won with the third best score


def test_luck_sums_to_zero_over_a_league_and_week_by_week() -> None:
    games = [
        Game(1, 1, 2, 100, 95), Game(1, 3, 4, 50, 40),
        Game(2, 1, 3, 70, 80), Game(2, 2, 4, 60, 61),
    ]  # fmt: skip
    table = luck_table(games)
    assert sum(t.luck for t in table.teams) == pytest.approx(0, abs=0.02)
    assert table.weeks == (1, 2)
    for team in table.teams:
        assert len(team.by_week) == 2
        assert team.by_week[-1] == pytest.approx(team.luck, abs=0.02)


def test_the_luckiest_team_comes_first() -> None:
    games = [Game(1, 1, 4, 100, 70), Game(1, 2, 3, 90, 80)]
    order = [t.team for t in luck_table(games).teams]
    assert (order[0], order[-1]) == (2, 3)


def test_equal_scores_split_the_win() -> None:
    games = [Game(1, 1, 2, 80, 80), Game(1, 3, 4, 90, 70)]
    teams = {t.team: t for t in luck_table(games).teams}
    assert (teams[1].ties, teams[1].wins, teams[1].losses) == (1, 0, 0)
    assert (teams[1].all_play_wins, teams[1].all_play_ties, teams[1].all_play_losses) == (1, 1, 1)
    # Real: half a win. Expected: (1 win + half a tie) / 3 = 0.5. No luck either way.
    assert teams[1].expected_wins == 0.5
    assert teams[1].luck == 0.0


def test_a_week_nobody_played_does_not_count_and_a_bye_is_not_a_game() -> None:
    games = [Game(1, 1, 2, 90, 80), Game(3, 1, 2, 70, 75)]
    table = luck_table(games)
    assert table.weeks == (1, 3)
    assert luck_table([]).teams == ()


def test_the_regular_season_only() -> None:
    games = (Game(1, 1, 2, 90, 80), Game(2, 1, 2, 90, 80), Game(3, 1, 2, 10, 80))
    table = luck_of(Schedule(games, 2, None))
    assert table is not None
    assert table.weeks == (1, 2)
    assert luck_of(Schedule((), 14, None)) is None
    assert luck_of(Schedule(games, 0, None)) is None


def test_a_team_twice_in_a_week_or_playing_itself_is_not_a_season() -> None:
    twice = [Game(1, 1, 2, 90, 80), Game(1, 1, 3, 70, 60)]
    with pytest.raises(LuckInputError):
        luck_table(twice)
    with pytest.raises(LuckInputError):
        luck_table([Game(1, 1, 1, 90, 80)])
    assert luck_of(Schedule(tuple(twice), 14, None)) is None


def test_a_self_game_gives_no_table() -> None:
    assert luck_of(Schedule((Game(1, 1, 1, 90, 80), Game(1, 2, 3, 70, 60)), 14, None)) is None


def test_scores_a_hair_apart_are_a_tie_in_the_record_and_all_play() -> None:
    games = [Game(1, 1, 2, 100.0, 100.0000000001), Game(1, 3, 4, 120, 50)]
    teams = {t.team: t for t in luck_table(games).teams}
    for team in (1, 2):
        assert (teams[team].wins, teams[team].losses, teams[team].ties) == (0, 0, 1)
        assert (teams[team].all_play_wins, teams[team].all_play_ties) == (1, 1)
        assert teams[team].all_play_losses == 1


def test_a_week_with_one_scored_team_adds_nothing() -> None:
    from collections import defaultdict

    from ontheclock.luck.compute import _all_play, _Totals

    totals: defaultdict[int, _Totals] = defaultdict(_Totals)
    _all_play(totals, {5: 99.0}, week=1)  # no other team: nothing to compare, no division
    assert totals[5].expected == 0.0
    assert totals[5].ap_wins == totals[5].ap_losses == totals[5].ap_ties == 0
    assert totals[5].luck_by_week == {}


def _four_teams() -> Schedule:
    """Two weeks of four teams: 1 and 3 win week one, 1 and 4 win week two."""
    return schedule_of_weeks(
        {
            1: [(1, 1, 100.0), (2, 1, 90.0), (3, 2, 80.0), (4, 2, 70.0)],
            2: [(1, 1, 95.0), (3, 1, 85.0), (2, 2, 60.0), (4, 2, 75.0)],
        },
        regular_weeks=14,
        playoff_teams=None,
    )


def _standings(*records: tuple[int, int]) -> dict[int, Standing]:
    return {team: Standing(w, lost, 0) for team, (w, lost) in enumerate(records, start=1)}


def test_standings_that_agree_leave_the_table_and_bring_their_points() -> None:
    standings = _standings((2, 0), (0, 2), (1, 1), (1, 1))
    standings[1] = Standing(2, 0, 0, points_for=196.04, points_against=175.0)
    plain = luck_of(_four_teams())
    table = luck_of(_four_teams(), standings)
    assert plain is not None
    assert table is not None
    assert not table.standings_differ
    first = next(t for t in table.teams if t.team == 1)
    assert (first.points_for, first.points_against) == (196.0, 175.0)
    assert [t.by_week for t in table.teams] == [t.by_week for t in plain.teams]


def test_standings_that_disagree_win_and_drop_the_weekly_series() -> None:
    """Sleeper re-scored a past week: team 2 won that game when it was played."""
    plain = luck_of(_four_teams())
    table = luck_of(_four_teams(), _standings((1, 1), (1, 1), (1, 1), (1, 1)))
    assert plain is not None
    assert table is not None
    assert table.standings_differ
    before = {t.team: t for t in plain.teams}
    for t in table.teams:
        assert (t.wins, t.losses, t.by_week) == (1, 1, ())
        assert t.expected_wins == before[t.team].expected_wins
        assert t.luck == round(t.wins - t.expected_wins, 2)
    assert sum(t.luck for t in table.teams) == pytest.approx(0, abs=0.05)
    assert [t.luck for t in table.teams] == sorted((t.luck for t in table.teams), reverse=True)


def test_a_week_the_standings_do_not_count_yet_is_left_out() -> None:
    table = luck_of(_four_teams(), _standings((1, 0), (0, 1), (1, 0), (0, 1)))
    assert table is not None
    assert table.weeks == (1,)
    assert not table.standings_differ


def test_standings_counting_something_else_change_nothing() -> None:
    for standings in (_standings((0, 0), (0, 0), (0, 0), (0, 0)), _standings((5, 0))):
        assert luck_of(_four_teams(), standings) == luck_of(_four_teams())


def test_weeks_before_the_leagues_start_week_are_not_games() -> None:
    """Sleeper lists scores for them, but its standings begin at start_week."""
    teams = tuple(TeamWeek(roster_id=t, matchup_id=(t + 1) // 2, points=90.0 + t) for t in (1, 2))
    season = LeagueSeason(
        league_hash="x",
        season="2026",
        kind=LeagueKindCode.REDRAFT,
        teams=2,
        roster_positions=("QB",),
        scoring={},
        settings={"start_week": 2},
        rosters=tuple(TeamRecord(roster_id=i) for i in (1, 2)),
        weeks=tuple(Week(week=n, teams=teams) for n in (1, 2)),
    )
    assert [g.week for g in sleeper_schedule(season).games] == [2]
