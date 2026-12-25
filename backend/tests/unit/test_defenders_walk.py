"""Leagues that start individual defenders: the live score and the bench points (issue #1537)."""

from dataclasses import replace
from datetime import timedelta

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.lineups.advice import advise
from ontheclock.lineups.live import live_week
from ontheclock.transactions.grade import SeasonData
from ontheclock.transactions.regret import lineup_regret
from tests.unit.test_lineup_defenders_advice import _league
from tests.unit.test_lineup_live import AFTER, GAMES, MONDAY, _player, _week


def test_the_live_score_counts_my_own_defenders_too() -> None:
    week = _league(scored={"m1": 10.0, "dm": 6.0, "do1": 3.0, "do2": 1.0, "o1": 8.0})
    advice = advise(live_week(week, GAMES, AFTER))
    board = advice.scoreboard
    assert board is not None
    assert board.opponent_points == 12.0
    assert board.points == 16.0
    assert advice.points_best >= advice.points_set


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


def _opened(**extra: object):  # type: ignore[no-untyped-def]
    week = _league(scored={"m1": 10.0, "dm": 6.0, "do1": 3.0, "do2": 1.0, "o1": 8.0}, **extra)
    return live_week(week, GAMES, AFTER)


def test_a_defender_keeps_his_seat_once_games_have_started() -> None:
    advice = advise(_opened())
    assert advice.best == (("WR", "m1"), ("LB", "dm"), ("DL", None))
    assert [(h.slot, h.player) for h in advice.holes] == [("DL", None)]  # an empty seat is one
    assert advice.changes == ()
    assert (advice.points_set, advice.points_best) == (16.0, 16.0)


def test_filling_a_hole_keeps_the_other_teams_defenders() -> None:
    week = _week(
        [
            _player("m1", "THU", 10.0),
            _player("o1", "THU", 8.0),
            _player("o2", "MNF", 9.0),
            _player("m2", "MNF", 9.0),
        ],
        ("m1", "m2", "dm"),
        ("o1", "0", "do1"),
        seats=(RosterSlot.WR, RosterSlot.WR, RosterSlot.LB),
        scored={"m1": 10.0, "dm": 2.0, "o1": 8.0, "do1": 30.0},
    )
    assert week.opponent is not None
    week = replace(week, opponent=replace(week.opponent, active=("o1", "o2", "do1")))
    advice = advise(live_week(week, GAMES, MONDAY - timedelta(hours=1)))
    assert advice.odds_set is not None
    assert advice.odds_if_they_fix is not None
    # They're 26 ahead and can add a player: that never helps me.
    assert advice.odds_if_they_fix <= advice.odds_set < 0.1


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
