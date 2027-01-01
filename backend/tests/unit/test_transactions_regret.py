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
    assert [(p.player_id, p.points) for p in blunder.benched_players] == [("rb2", 12), ("wr2", 9)]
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


def two_teams(
    mine: dict[str, float], started: set[str], rival: float
) -> tuple[SeasonData, dict[int, dict[int, int]]]:
    """Team 1 holds ``mine`` and starts ``started``; team 2 starts one RB scoring ``rival``."""
    points = {**mine, "opp": rival}
    positions = {**POS, "opp": Position.RB}
    data = SeasonData(
        SEATS,
        positions,
        {1: {1: frozenset(mine), 2: frozenset({"opp"})}},
        {1: points},
        {},
        {1: {1: frozenset(started), 2: frozenset({"opp"})}},
    )
    return data, pairings([(1, 1, 2)])


MINE = {"rb1": 5.0, "rb2": 12.0, "wr1": 3.0, "wr2": 9.0}  # started rb1+wr1 = 8, best 21


@pytest.mark.parametrize(
    ("rival", "lost"),
    [
        (8.0, False),  # a real tie is not a loss
        (8.5, True),  # lost, and the best lineup (21) wins
        (20.5, True),
        (21.0, False),  # the best lineup only ties: not a win
        (21.5, False),  # the best lineup loses too
        (7.0, False),  # won anyway
    ],
)
def test_lost_win_chain_at_both_ends(rival: float, lost: bool) -> None:
    data, opponents = two_teams(MINE, {"rb1", "wr1"}, rival)
    card = lineup_regret(data, NAMES, opponents)
    mine = next(t for t in card.teams if t.team == 1)
    assert mine.wins_lost == int(lost)
    assert mine.weeks[0].lost_win is lost
    assert mine.weeks[0].opponent == 2
    assert card.blunders[0].lost_win is lost


def test_no_lost_win_or_blunder_when_regret_is_under_the_noise_floor() -> None:
    # real 10.0 < rival 10.01 < best 10.03: a loss the "best" lineup would win, but by a
    # gap that is rounding noise, so it is neither regret, nor a lost win, nor a blunder.
    mine = {"rb1": 7.0, "rb2": 7.03, "wr1": 3.0, "wr2": 1.0}
    data, opponents = two_teams(mine, {"rb1", "wr1"}, 10.01)
    card = lineup_regret(data, NAMES, opponents)
    team = next(t for t in card.teams if t.team == 1)
    assert team.weeks[0].regret == 0.0
    assert team.weeks[0].lost_win is False
    assert team.wins_lost == 0
    assert card.blunders == ()


def test_a_gap_just_over_the_noise_floor_is_regret_and_a_blunder() -> None:
    mine = {"rb1": 7.0, "rb2": 7.06, "wr1": 3.0, "wr2": 1.0}
    data, opponents = two_teams(mine, {"rb1", "wr1"}, 10.03)
    card = lineup_regret(data, NAMES, opponents)
    team = next(t for t in card.teams if t.team == 1)
    assert team.weeks[0].regret == pytest.approx(0.06)
    assert team.weeks[0].lost_win is True
    (blunder,) = card.blunders
    assert blunder.regret == 0.1  # shown to a tenth
    assert blunder.benched == ("Ray Back 7.1",)
    assert blunder.started == ("Rex Back 7.0",)


def test_the_rival_with_no_regret_has_no_lost_win_or_blunder() -> None:
    data, opponents = two_teams(MINE, {"rb1", "wr1"}, 30.0)
    card = lineup_regret(data, NAMES, opponents)
    rival = next(t for t in card.teams if t.team == 2)
    assert (rival.regret, rival.wins_lost) == (0.0, 0)
    assert all(b.team == 1 for b in card.blunders)


def test_a_gap_of_exactly_the_noise_floor_is_regret() -> None:
    mine = {"rb1": 0.0, "rb2": 0.05, "wr1": 0.0, "wr2": 0.0}  # 0.05 - 0 is exact
    data, _ = two_teams(mine, {"rb1", "wr1"}, 1.0)
    team = next(t for t in lineup_regret(data, NAMES).teams if t.team == 1)
    assert team.weeks[0].regret == 0.05


def test_a_blunder_names_at_most_four_players_a_side() -> None:
    seats = (RosterSlot.RB,) * 5
    benched = {f"good{i}": 10.0 + i for i in range(5)}
    started = {f"poor{i}": float(i) for i in range(5)}
    data = SeasonData(
        seats,
        {p: Position.RB for p in benched | started},
        {1: {1: frozenset(benched | started)}},
        {1: benched | started},
        {},
        {1: {1: frozenset(started)}},
    )
    (blunder,) = lineup_regret(data, {}).blunders
    assert blunder.benched == tuple(f"Unknown player {v:.1f}" for v in (14, 13, 12, 11))
    assert blunder.started == tuple(f"Unknown player {v:.1f}" for v in (0, 1, 2, 3))


def test_the_card_lists_the_eight_biggest_blunders() -> None:
    # Ten teams each bench a better RB by 1 to 10 points.
    teams = range(1, 11)
    points = {f"b{t}": float(t) for t in teams} | {f"s{t}": 0.0 for t in teams}
    data = SeasonData(
        (RosterSlot.RB,),
        {p: Position.RB for p in points},
        {1: {t: frozenset({f"b{t}", f"s{t}"}) for t in teams}},
        {1: points},
        {},
        {1: {t: frozenset({f"s{t}"}) for t in teams}},
    )
    card = lineup_regret(data, {})
    assert [b.team for b in card.blunders] == [10, 9, 8, 7, 6, 5, 4, 3]
    assert [t.team for t in card.teams][:3] == [10, 9, 8]


def test_a_blunders_players_carry_what_draws_them() -> None:
    data = season({"rb1": 5, "rb2": 12, "wr1": 3, "wr2": 3}, {1: {"rb1", "wr1"}})
    (blunder,) = lineup_regret(data, NAMES, about=lambda p: (POS[p].value, "KC")).blunders
    (sat,), (played,) = blunder.benched_players, blunder.started_players
    assert (sat.name, sat.position, sat.team) == ("Ray Back", "RB", "KC")
    assert (played.player_id, played.points) == ("rb1", 5.0)


def test_the_best_man_is_who_scored_most_while_started() -> None:
    pts: dict[str, float] = {"rb1": 5, "rb2": 12, "wr1": 3, "wr2": 9}
    data = season(pts, {1: {"rb1", "wr1"}}, weeks=3)
    # He sits in week 2, so only his two starts count; rb2 scored more but never started.
    started = {**data.starters, 2: {1: frozenset({"wr1"})}}
    data = SeasonData(data.seats, data.positions, data.rosters, data.points, {}, started)
    (team,) = lineup_regret(data, NAMES, about=lambda _p: ("RB", "DET")).teams
    man = team.best_man
    assert man is not None
    assert (man.player_id, man.name, man.points, man.starts) == ("rb1", "Rex Back", 10.0, 2)
    assert (man.position, man.team) == ("RB", "DET")


def test_no_best_man_when_nobody_started_scored() -> None:
    data = season({"rb1": 0, "rb2": 12, "wr1": 0, "wr2": 9}, {1: {"rb1", "wr1"}})
    assert lineup_regret(data, NAMES).teams[0].best_man is None
