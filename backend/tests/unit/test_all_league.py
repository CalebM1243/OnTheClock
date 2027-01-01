"""The all-league team (issue #2312), from a season small enough to work out by hand."""

from __future__ import annotations

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.transactions.all_league import all_league_of
from ontheclock.transactions.grade import Move, MoveKind, SeasonData, Side
from ontheclock.transactions.whatif import Schedule

QB, RB, WR, TE = Position.QB, Position.RB, Position.WR, Position.TE
FLEX = (RosterSlot.QB, RosterSlot.RB, RosterSlot.FLEX)
POSITIONS = {"q1": QB, "q2": QB, "r1": RB, "r2": RB, "w1": WR, "w2": WR, "t1": TE}
NAMES = {p: p.upper() for p in POSITIONS}
SCHEDULE = Schedule((), 2, 4)


def _season(
    weeks: dict[int, dict[int, tuple[str, str]]],
    points: dict[int, dict[str, float]],
    seats: tuple[RosterSlot, ...] = FLEX,
) -> SeasonData:
    """``weeks``: week -> team -> (started, benched), each a space-separated list."""
    rosters = {
        w: {t: frozenset(f"{a} {b}".split()) for t, (a, b) in teams.items()}
        for w, teams in weeks.items()
    }
    starters = {
        w: {t: frozenset(a.split()) for t, (a, _) in teams.items()} for w, teams in weeks.items()
    }
    return SeasonData(seats, POSITIONS, rosters, points, {}, starters)


# Team 1 trades r1 to team 2 after week 1 for w1; week 3 is the playoffs.
WEEKS = {
    1: {1: ("q1 r1 t1", "w2"), 2: ("q2 r2 w1", "")},
    2: {1: ("q1 w1 t1", "w2"), 2: ("q2 r2 r1", "")},
    3: {1: ("q1 w1 t1", "w2"), 2: ("q2 r2 r1", "")},
}
POINTS: dict[int, dict[str, float]] = {
    1: {"q1": 20, "r1": 15, "t1": 5, "w2": 30, "q2": 10, "r2": 8, "w1": 12},
    2: {"q1": 20, "w1": 14, "t1": 6, "w2": 1, "q2": 10, "r2": 9, "r1": 11},
    3: {"q1": 99, "w1": 99, "t1": 99, "w2": 99, "q2": 99, "r2": 99, "r1": 99},
}
TRADE = Move(
    MoveKind.TRADE,
    2,
    (Side(1, frozenset({"w1"}), frozenset({"r1"})), Side(2, frozenset({"r1"}), frozenset({"w1"}))),
)
PICKUP = Move(MoveKind.WAIVER, 1, (Side(1, frozenset({"t1"}), frozenset()),))


def test_the_best_starters_fill_the_spots_and_the_rest_the_second_team() -> None:
    found = all_league_of(_season(WEEKS, POINTS), [TRADE, PICKUP], NAMES, SCHEDULE)
    assert [(p.slot, p.player_id, p.fantasy_team, p.points) for p in found.first] == [
        ("QB", "q1", 1, 40),
        ("RB", "r2", 2, 17),
        # r1's better part is the week team 1 started him (15), not team 2's (11); the
        # flex goes to the best left, which is that.
        ("FLEX", "r1", 1, 15),
    ]
    assert [(p.slot, p.player_id, p.fantasy_team) for p in found.second] == [
        ("QB", "q2", 2),
        # w1 for team 1 (14) beats his own week for team 2 (12).
        ("RB", "r1", 2),
        ("FLEX", "w1", 1),
    ]
    assert found.weeks == 2
    assert found.over


def test_a_bench_counts_for_no_team_and_is_named_apart() -> None:
    found = all_league_of(_season(WEEKS, POINTS), [TRADE, PICKUP], NAMES, SCHEDULE)
    assert all(p.player_id != "w2" for p in found.first + found.second)
    assert found.benched is not None
    bench = found.benched
    assert (bench.player_id, bench.fantasy_team, bench.points) == ("w2", 1, 31)
    assert found.pickup is not None
    assert (found.pickup.player_id, found.pickup.points) == ("t1", 11)


def test_two_quarterbacks_and_a_season_under_way() -> None:
    seats = (RosterSlot.QB, RosterSlot.QB)
    data = _season({1: WEEKS[1]}, POINTS, seats)
    found = all_league_of(data, [], NAMES, SCHEDULE)
    assert [p.player_id for p in found.first] == ["q1", "q2"]
    assert found.second == ()
    assert found.pickup is None
    assert not found.over


def test_a_tie_goes_to_more_points_a_week_and_no_week_means_no_team() -> None:
    seats = (RosterSlot.RB,)
    weeks = {1: {1: ("r1", ""), 2: ("r2", "")}, 2: {1: ("r1", "")}}
    points = {1: {"r1": 5.0, "r2": 10.0}, 2: {"r1": 5.0}}
    found = all_league_of(_season(weeks, points, seats), [], NAMES, SCHEDULE)
    assert found.first[0].player_id == "r2"
    empty = all_league_of(_season({}, {}), [], NAMES, SCHEDULE)
    assert (empty.first, empty.weeks, empty.over, empty.benched) == ((), 0, False, None)
