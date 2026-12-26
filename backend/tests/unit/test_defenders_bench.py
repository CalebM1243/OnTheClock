"""Bench points in leagues that start individual defenders (issue #1537)."""

from dataclasses import replace

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.story.facts import best_swap
from ontheclock.transactions.defenders import with_defenders
from ontheclock.transactions.grade import SeasonData
from ontheclock.transactions.regret import lineup_regret


def test_bench_points_are_seen_in_a_league_with_defenders() -> None:
    data = SeasonData(
        (RosterSlot.RB, RosterSlot.LB),
        {"a": Position.RB, "b": Position.RB},  # "d", the linebacker, isn't known
        {1: {1: frozenset({"a", "b", "d"})}},
        {1: {"a": 5.0, "b": 15.0, "d": 12.0}},
        {},
        {1: {1: frozenset({"a", "d"})}},
    )
    (team,) = lineup_regret(data, {}).teams
    assert (team.actual, team.best, team.regret) == (17.0, 27.0, 10.0)


def _season(
    seats: tuple[RosterSlot, ...], started: set[str], points: dict[str, float]
) -> SeasonData:
    known = {"a": Position.RB, "b": Position.RB, "k": Position.LB}
    held = {p: pos for p, pos in known.items() if p in points}
    return SeasonData(
        seats, held, {1: {1: frozenset(points)}}, {1: points}, {}, {1: {1: frozenset(started)}}
    )


def _regret(data: SeasonData) -> tuple[float, float, float]:
    (team,) = lineup_regret(data, {}).teams
    return team.actual, team.best, team.regret


def test_without_defender_seats_an_unknown_starter_adds_no_seat() -> None:
    data = _season((RosterSlot.RB,), {"a", "d"}, {"a": 5.0, "b": 15.0, "d": 12.0})
    assert _regret(data) == (17.0, 17.0, 0.0)


def test_a_defender_with_a_position_is_not_counted_twice() -> None:
    seats = (RosterSlot.RB, RosterSlot.LB)
    data = _season(seats, {"a", "k"}, {"a": 5.0, "b": 15.0, "k": 12.0})
    assert _regret(data) == (17.0, 27.0, 10.0)


def test_unknown_starters_take_no_more_than_the_defender_seats() -> None:
    seats = (RosterSlot.RB, RosterSlot.LB)
    data = _season(seats, {"d", "e"}, {"a": 5.0, "d": 12.0, "e": 9.0})
    assert _regret(data) == (21.0, 21.0, 0.0)


def test_an_unknown_running_back_does_not_take_the_defenders_seat() -> None:
    """The back "r" isn't listed and outscored the linebacker "d": the best is 15 and 2."""
    seats = (RosterSlot.RB, RosterSlot.LB)
    data = _season(seats, {"r", "d"}, {"b": 15.0, "r": 10.0, "d": 2.0})
    assert _regret(data) == (12.0, 17.0, 5.0)


def test_a_win_lost_on_the_bench_is_found() -> None:
    data = _season((RosterSlot.RB, RosterSlot.LB), {"a", "d"}, {"a": 5.0, "b": 15.0, "d": 12.0})
    both = replace(
        data,
        rosters={1: {**data.rosters[1], 2: frozenset({"x"})}},
        points={1: {**data.points[1], "x": 20.0}},
        starters={1: {**data.starters[1], 2: frozenset({"x"})}},
    )
    card = lineup_regret(both, {}, {1: {1: 2, 2: 1}})
    assert next(t for t in card.teams if t.team == 1).wins_lost == 1


def _with_defenders(
    seats: tuple[RosterSlot, ...],
    started: set[str],
    points: dict[str, float],
    **defenders: Position,
) -> SeasonData:
    return with_defenders(_season(seats, started, points), defenders)


def test_a_better_defender_on_the_bench_is_points_left_there() -> None:
    seats = (RosterSlot.RB, RosterSlot.IDP_FLEX)
    points = {"a": 5.0, "d": 2.0, "e": 9.0}
    data = _with_defenders(seats, {"a", "d"}, points, d=Position.LB, e=Position.DL)
    assert _regret(data) == (7.0, 14.0, 7.0)
    (blunder,) = lineup_regret(data, {"e": "Aidan Hutchinson"}).blunders
    assert blunder.benched == ("Aidan Hutchinson 9.0",)
    assert best_swap([("a", 5.0), ("d", 2.0)], [("e", 9.0)], data) == ("d", "e", 7.0)


def test_a_benched_defender_needs_a_seat_of_his_own_kind() -> None:
    points = {"a": 5.0, "d": 2.0, "e": 9.0}
    kinds = {"d": Position.LB, "e": Position.DL}
    for seats in ((RosterSlot.RB, RosterSlot.LB), (RosterSlot.RB, RosterSlot.FLEX)):
        assert _regret(_with_defenders(seats, {"a", "d"}, points, **kinds)) == (7.0, 7.0, 0.0)


def test_a_defender_started_in_another_kind_of_seat_keeps_it() -> None:
    """Sleeper lists some at two positions, and we hold one of them."""
    seats = (RosterSlot.RB, RosterSlot.DL)
    points = {"a": 5.0, "b": 15.0, "d": 8.0}
    data = _with_defenders(seats, {"a", "d"}, points, d=Position.LB)
    assert _regret(data) == (13.0, 23.0, 10.0)
