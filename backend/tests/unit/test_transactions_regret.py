"""Lineup regret on tiny leagues whose answers are known by hand."""

from __future__ import annotations

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.transactions.grade import SeasonData, best_lineup_points
from ontheclock.transactions.regret import lineup_regret, pairings

SEATS = (RosterSlot.RB, RosterSlot.WR)
POS = {"rb1": Position.RB, "rb2": Position.RB, "wr1": Position.WR, "wr2": Position.WR}
NAMES = {"rb1": "Rex Back", "rb2": "Ray Back", "wr1": "Wes Wide", "wr2": "Walt Wide"}


def season(points: dict[str, float], started: dict[int, set[str]], weeks: int = 1) -> SeasonData:
    roster = frozenset({"rb1", "rb2", "wr1", "wr2"})
    return SeasonData(
        SEATS,
        POS,
        {w: {t: roster for t in started} for w in range(1, weeks + 1)},
        {w: dict(points) for w in range(1, weeks + 1)},
        {},
        {w: {t: frozenset(s) for t, s in started.items()} for w in range(1, weeks + 1)},
    )


def test_best_lineup_points_has_no_fill() -> None:
    data = season({"rb1": 5, "rb2": 12, "wr1": 3, "wr2": 9}, {1: {"rb1", "wr1"}})
    assert best_lineup_points(data, 1, frozenset({"rb1", "rb2", "wr1", "wr2"})) == 21.0
    assert best_lineup_points(data, 1, frozenset({"rb1"})) == 5.0


def test_regret_is_best_minus_started_with_the_swap_named() -> None:
    data = season({"rb1": 5, "rb2": 12, "wr1": 3, "wr2": 9}, {1: {"rb1", "wr1"}})
    card = lineup_regret(data, NAMES)
    (team,) = card.teams
    assert (team.actual, team.best, team.regret) == (8.0, 21.0, 13.0)
    (blunder,) = card.blunders
    assert blunder.benched == ("Ray Back 12.0", "Walt Wide 9.0")
    assert blunder.started == ("Wes Wide 3.0", "Rex Back 5.0")  # worst first
    assert blunder.regret == 13.0
    assert not card.opponents_known


def test_a_perfect_lineup_has_no_regret_and_no_blunder() -> None:
    data = season({"rb1": 5, "rb2": 12, "wr1": 3, "wr2": 9}, {1: {"rb2", "wr2"}})
    card = lineup_regret(data, NAMES)
    assert card.teams[0].regret == 0.0
    assert card.blunders == ()


def test_lost_win_needs_a_loss_that_the_best_lineup_would_have_won() -> None:
    pts: dict[str, float] = {"rb1": 5, "rb2": 12, "wr1": 3, "wr2": 9}
    data = season(pts, {1: {"rb1", "wr1"}, 2: {"rb2", "wr1"}})  # team 1: 8, team 2: 15
    card = lineup_regret(data, NAMES, pairings([(1, 1, 2)]))
    by = {t.team: t for t in card.teams}
    assert by[1].wins_lost == 1  # 8 < 15 < 21
    assert by[2].wins_lost == 0  # won already
    assert card.blunders[0].lost_win is True
    assert card.opponents_known


def test_a_loss_the_best_lineup_would_not_have_won_is_not_a_lost_win() -> None:
    pts: dict[str, float] = {"rb1": 5, "rb2": 12, "wr1": 3, "wr2": 9}
    data = season(pts, {1: {"rb1", "wr1"}, 2: {"rb2", "wr2"}})  # 8 vs 21, best also 21
    card = lineup_regret(data, NAMES, pairings([(1, 1, 2)]))
    assert {t.team: t.wins_lost for t in card.teams} == {1: 0, 2: 0}


def test_a_tie_with_the_best_lineup_is_not_a_win() -> None:
    pts: dict[str, float] = {"rb1": 5, "rb2": 12, "wr1": 3, "wr2": 9}
    data = season(pts, {1: {"rb1", "wr1"}, 2: {"rb2", "wr2"}})
    # rival scores exactly team 1's best (21): needs strictly more to win
    card = lineup_regret(data, NAMES, pairings([(1, 1, 2)]))
    assert card.teams[0].wins_lost == 0


def test_weeks_filter_and_ordering() -> None:
    data = season(
        {"rb1": 5, "rb2": 12, "wr1": 3, "wr2": 9}, {1: {"rb1", "wr1"}, 2: {"rb2", "wr2"}}, 3
    )
    card = lineup_regret(data, NAMES, weeks=[1, 2])
    assert card.weeks == 2
    assert [t.team for t in card.teams] == [1, 2]  # most regret first
    assert [len(t.weeks) for t in card.teams] == [2, 2]


def test_pairings_both_directions() -> None:
    assert pairings([(1, 3, 4), (2, 3, 5)]) == {1: {3: 4, 4: 3}, 2: {3: 5, 5: 3}}


@pytest.mark.parametrize("gap", [0.01, 0.04])
def test_rounding_noise_is_not_regret(gap: float) -> None:
    data = season({"rb1": 5, "rb2": 5 + gap, "wr1": 3, "wr2": 3}, {1: {"rb1", "wr1"}})
    assert lineup_regret(data, NAMES).teams[0].regret == 0.0


def test_regret_of_uses_the_schedule_and_stops_at_the_regular_season() -> None:
    from ontheclock.transactions.regret import regret_of
    from ontheclock.transactions.whatif import Game, Schedule

    pts: dict[str, float] = {"rb1": 5, "rb2": 12, "wr1": 3, "wr2": 9}
    data = season(pts, {1: {"rb1", "wr1"}, 2: {"rb2", "wr1"}}, weeks=3)
    schedule = Schedule((Game(1, 1, 2, 8.0, 15.0), Game(3, 1, 2, 8.0, 15.0)), 2, None)
    card = regret_of(data, NAMES, schedule)
    assert card.weeks == 2  # week 3 is a playoff week
    assert card.opponents_known
    assert {t.team: t.wins_lost for t in card.teams} == {1: 1, 2: 0}
    assert all(w.week <= 2 for t in card.teams for w in t.weeks)


def test_a_starter_missing_from_the_roster_list_still_counts() -> None:
    # The platform listed rb2 as started but left him out of the roster: the best lineup
    # must still be able to start him, or it would score below the real one.
    data = season({"rb1": 5, "rb2": 12, "wr1": 3, "wr2": 9}, {1: {"rb2", "wr1"}})
    rosters = {1: {1: frozenset({"rb1", "wr1", "wr2"})}}
    data = SeasonData(data.seats, data.positions, rosters, data.points, {}, data.starters)
    (team,) = lineup_regret(data, NAMES).teams
    assert (team.actual, team.best, team.regret) == (15.0, 21.0, 6.0)
