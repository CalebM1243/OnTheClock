"""Transaction grading on tiny synthetic leagues whose answers are known by hand."""

from __future__ import annotations

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.transactions.grade import (
    Move,
    MoveKind,
    SeasonData,
    Side,
    grade_move,
    grade_season,
)

SEATS = (RosterSlot.RB, RosterSlot.RB)
POS = {
    "star": Position.RB,
    "bad1": Position.RB,
    "bad2": Position.RB,
    "bad3": Position.RB,
    "mid": Position.RB,
    "other": Position.RB,
}


def data(
    rosters: dict[int, dict[int, set[str]]], points: dict[int, dict[str, float]], repl: float = 4.0
) -> SeasonData:
    weeks = rosters.keys()
    return SeasonData(
        SEATS,
        POS,
        {w: {t: frozenset(p) for t, p in r.items()} for w, r in rosters.items()},
        points,
        {w: {Position.RB: repl} for w in weeks},
    )


def trade(week: int = 1) -> Move:
    # team 1 gives bad1,bad2,bad3 and gets star; team 2 the reverse.
    return Move(
        MoveKind.TRADE,
        week,
        (
            Side(1, frozenset({"star"}), frozenset({"bad1", "bad2", "bad3"})),
            Side(2, frozenset({"bad1", "bad2", "bad3"}), frozenset({"star"})),
        ),
    )


def three_for_one() -> SeasonData:
    pts = {"star": 20.0, "bad1": 6.0, "bad2": 5.0, "bad3": 5.0, "other": 8.0}
    return data(
        {
            1: {1: {"bad1", "bad2", "bad3", "other"}, 2: {"star", "other"}},
            2: {1: {"star", "other"}, 2: {"bad1", "bad2", "bad3", "other"}},
            3: {1: {"star", "other"}, 2: {"bad1", "bad2", "bad3", "other"}},
        },
        {w: dict(pts) for w in (1, 2, 3)},
    )


def test_three_bad_for_one_star_favours_the_star_side() -> None:
    # Team 1 (before: other 8 + bad1 6 = 14) now starts star 20 + other 8 = 28: +14/week.
    # Team 2 (before: star 20 + other 8 = 28) now starts other 8 + bad1 6 = 14: -14/week.
    # Team 1 got 1 player's points, team 2 got 16; raw totals would pick team 2.
    grade = grade_move(three_for_one(), trade(1))
    a, b = grade.sides
    assert (a.team, b.team) == (1, 2)
    assert a.first_week == 2
    assert a.weeks == 2  # shows up on the roster in week 2
    assert a.gain == 28.0
    assert b.gain == -28.0
    assert grade.winner == 1
    assert grade.swing == 56.0


def test_replacement_fills_the_freed_slot() -> None:
    # Team 2 (gave the star for three) has only 2 starting slots; with replacement
    # level 4 available in both worlds the bench players never beat the real starters.
    d = data(
        {1: {1: {"star"}, 2: {"bad1"}}, 2: {1: {"bad1"}, 2: {"star"}}},
        {1: {"star": 20.0, "bad1": 2.0}, 2: {"star": 20.0, "bad1": 2.0}},
        repl=4.0,
    )
    move = Move(
        MoveKind.TRADE,
        1,
        (
            Side(1, frozenset({"bad1"}), frozenset({"star"})),
            Side(2, frozenset({"star"}), frozenset({"bad1"})),
        ),
    )
    a, b = grade_move(d, move).sides
    # Team 1 week 2 real: bad1 2 -> counts as replacement 4 (one slot) + 4 = 8;
    # without the move: star 20 + replacement 4 = 24 -> -16. Team 2 mirror +16.
    assert a.gain == -16.0
    assert b.gain == 16.0
    assert grade_move(d, move).winner == 2


def test_waiver_pickup_gain_and_moves_before_effect_ignored() -> None:
    rosters = {
        1: {1: {"mid", "other"}},
        2: {1: {"star", "other"}},
        3: {1: {"star", "other"}},
    }
    pts = {w: {"star": 15.0, "mid": 6.0, "other": 9.0} for w in (1, 2, 3)}
    move = Move(MoveKind.WAIVER, 1, (Side(1, frozenset({"star"}), frozenset({"mid"})),))
    side = grade_move(data(rosters, pts), move).sides[0]
    assert side.first_week == 2
    assert side.gain == 2 * (15.0 - 6.0)


def test_move_that_never_reaches_the_roster_is_zero() -> None:
    rosters = {1: {1: {"mid", "other"}}, 2: {1: {"mid", "other"}}}
    move = Move(MoveKind.WAIVER, 1, (Side(1, frozenset({"star"}), frozenset()),))
    side = grade_move(data(rosters, {1: {}, 2: {}}), move).sides[0]
    assert (side.gain, side.weeks, side.first_week) == (0.0, 0, None)


def test_even_trade_has_no_winner_and_report_totals() -> None:
    rosters = {
        1: {1: {"mid", "other"}, 2: {"bad1", "star"}},
        2: {1: {"bad1", "other"}, 2: {"mid", "star"}},
    }
    pts = {w: {"mid": 6.0, "bad1": 6.0, "other": 9.0, "star": 15.0} for w in (1, 2)}
    move = Move(
        MoveKind.TRADE,
        1,
        (
            Side(1, frozenset({"bad1"}), frozenset({"mid"})),
            Side(2, frozenset({"mid"}), frozenset({"bad1"})),
        ),
    )
    grade = grade_move(data(rosters, pts), move)
    assert grade.winner is None
    assert grade.swing == 0.0
    pickup = Move(MoveKind.FREE_AGENT, 1, (Side(2, frozenset({"mid"}), frozenset()),))
    report = grade_season(data(rosters, pts), [move, pickup])
    assert report.teams[0].team in (1, 2)
    assert sum(t.moves for t in report.teams) == 3
