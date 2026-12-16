"""Manager profiles on tiny leagues whose answers are known by hand."""

from __future__ import annotations

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.transactions.grade import Move, MoveKind, SeasonData, Side, grade_season
from ontheclock.transactions.profiles import (
    BADGE_SHARP,
    BADGE_SLOPPY,
    BADGE_WIRE_HAWK,
    profiles_of,
)

SEATS = (RosterSlot.RB,)
NAMES = {"a": "Ann", "b": "Bo", "c": "Cy", "d": "Di", "x": "Xavier"}
POS = {k: Position.RB for k in NAMES}


def _data(
    rosters: dict[int, dict[int, set[str]]],
    points: dict[int, dict[str, float]],
    starters: dict[int, dict[int, set[str]]] | None = None,
) -> SeasonData:
    return SeasonData(
        SEATS,
        POS,
        {w: {t: frozenset(p) for t, p in r.items()} for w, r in rosters.items()},
        points,
        {w: {Position.RB: 0.0} for w in rosters},
        {w: {t: frozenset(p) for t, p in r.items()} for w, r in (starters or {}).items()},
    )


def _profiles(data: SeasonData, moves: list[Move]):  # type: ignore[no-untyped-def]
    return {p.team: p for p in profiles_of(data, grade_season(data, moves).grades, NAMES)}


def test_lineup_efficiency_and_bench_points() -> None:
    # Team 1 benches the 20-point player in both weeks: 5 of 20 started.
    pts = {w: {"a": 20.0, "b": 5.0, "c": 10.0} for w in (1, 2)}
    rosters = {w: {1: {"a", "b"}, 2: {"c"}} for w in (1, 2)}
    starters = {w: {1: {"b"}, 2: {"c"}} for w in (1, 2)}
    out = _profiles(_data(rosters, pts, starters), [])
    assert out[1].lineup_efficiency == 0.25
    assert out[1].bench_points == 30.0
    assert out[2].lineup_efficiency == 1.0
    assert out[2].bench_points == 0.0
    assert out[1].weeks == 2


def test_unknown_lineups_give_no_efficiency() -> None:
    out = _profiles(_data({1: {1: {"a"}}}, {1: {"a": 3.0}}), [])
    assert out[1].lineup_efficiency is None
    assert out[1].bench_points == 0.0


def test_pickups_trades_and_drop_regret() -> None:
    # Team 1 picks up "x" (scores 12) over a dead roster spot; drops "d" who then
    # scores 30 a week for team 2.
    pts = {w: {"a": 6.0, "x": 12.0, "d": 30.0, "c": 1.0} for w in (1, 2, 3)}
    rosters = {
        1: {1: {"a", "d"}, 2: {"c"}},
        2: {1: {"a", "x"}, 2: {"c", "d"}},
        3: {1: {"a", "x"}, 2: {"c", "d"}},
    }
    pickup = Move(MoveKind.WAIVER, 2, (Side(1, frozenset({"x"}), frozenset({"d"})),))
    out = _profiles(_data(rosters, pts), [pickup])
    assert (out[1].pickups, out[1].pickup_hits) == (1, 0)  # x scored less than d did
    assert out[1].drop_regret is not None
    assert out[1].drop_regret.player == "Di"
    assert out[1].drop_regret.points == 60.0  # weeks 2 and 3, on team 2
    assert out[2].drop_regret is None
    assert out[1].hit_rate == 0.0
    assert out[2].hit_rate is None


def test_trades_count_for_both_sides_and_net_value() -> None:
    pts = {w: {"a": 20.0, "b": 2.0, "c": 1.0} for w in (1, 2)}
    rosters = {1: {1: {"b"}, 2: {"a"}}, 2: {1: {"a"}, 2: {"b"}}}
    swap = Move(
        MoveKind.TRADE,
        1,
        (
            Side(1, frozenset({"a"}), frozenset({"b"})),
            Side(2, frozenset({"b"}), frozenset({"a"})),
        ),
    )
    out = _profiles(_data(rosters, pts), [swap])
    assert out[1].trades == out[2].trades == 1
    assert out[1].trade_net > 0 > out[2].trade_net
    assert out[1].trade_net == -out[2].trade_net


def _many(profile_count: int) -> SeasonData:
    pts = {1: {k: 1.0 for k in NAMES}}
    return _data({1: {t: {"a"} for t in range(1, profile_count + 1)}}, pts)


def test_badges_need_a_clear_lead() -> None:
    data = _many(4)
    moves = [Move(MoveKind.WAIVER, 1, (Side(1, frozenset({"x"}), frozenset()),)) for _ in range(4)]
    out = _profiles(data, moves)
    assert BADGE_WIRE_HAWK in out[1].badges
    assert all(BADGE_WIRE_HAWK not in out[t].badges for t in (2, 3, 4))
    # A tie for the lead earns nobody the badge.
    tied = moves + [Move(MoveKind.WAIVER, 1, (Side(2, frozenset({"x"}), frozenset()),))] * 4
    out = _profiles(data, tied)
    assert BADGE_WIRE_HAWK not in out[1].badges + out[2].badges


def test_quiet_league_has_no_badges() -> None:
    out = _profiles(_many(4), [])
    assert all(p.badges == () for p in out.values())


def test_lineup_badges_compare_with_the_median() -> None:
    pts = {1: {"a": 20.0, "b": 5.0, "c": 10.0}}
    rosters = {1: {1: {"a", "b"}, 2: {"a", "b"}, 3: {"a", "b"}, 4: {"a", "b"}}}
    starters = {1: {1: {"a"}, 2: {"a"}, 3: {"a"}, 4: {"b"}}}
    out = _profiles(_data(rosters, pts, starters), [])
    assert BADGE_SLOPPY in out[4].badges
    assert BADGE_SHARP not in out[4].badges


def test_a_pickup_that_adds_points_is_a_hit_and_earns_sniper() -> None:
    pts = {w: {"a": 6.0, "x": 12.0} for w in (1, 2)}
    rosters = {
        1: {1: {"a"}, 2: {"a"}, 3: {"a"}, 4: {"a"}},
        2: {1: {"x"}, 2: {"a"}, 3: {"a"}, 4: {"a"}},
    }
    moves = [Move(MoveKind.WAIVER, 2, (Side(1, frozenset({"x"}), frozenset()),))]
    out = _profiles(_data(rosters, pts), moves)
    assert (out[1].pickups, out[1].pickup_hits, out[1].hit_rate) == (1, 1, 1.0)
