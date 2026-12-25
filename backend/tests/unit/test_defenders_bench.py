"""Bench points in leagues that start individual defenders (issue #1537)."""

from dataclasses import replace

from ontheclock.domain.enums import Position, RosterSlot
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
