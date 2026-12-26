"""Manager profiles on tiny leagues whose answers are known by hand."""

from __future__ import annotations

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.transactions.extras import MoveKey, move_key
from ontheclock.transactions.grade import Move, MoveKind, SeasonData, Side, grade_season
from ontheclock.transactions.profiles import (
    BADGE_SHARP,
    BADGE_SLOPPY,
    BADGE_SNIPER,
    BADGE_TRADE_SHARK,
    BADGE_TRADE_VICTIM,
    BADGE_TRADER,
    BADGE_WIRE_HAWK,
    profiles_of,
)
from ontheclock.transactions.regret import lineup_regret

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


def test_the_shark_and_victim_badges_skip_trades_with_picks_or_money() -> None:
    # Team 1 gets the star and team 2 gets picks or waiver money back (issue #1579).
    pts = {w: {"a": 40.0, "b": 2.0, "c": 1.0} for w in (1, 2)}
    rosters = {1: {1: {"b"}, 2: {"a"}}, 2: {1: {"a"}, 2: {"b"}}}
    data = _data(rosters, pts)
    sides = (
        Side(1, frozenset({"a"}), frozenset({"b"})),
        Side(2, frozenset({"b"}), frozenset({"a"})),
    )
    players_only = Move(MoveKind.TRADE, 2, sides)
    with_picks = Move(MoveKind.TRADE, 2, sides, picks=2)

    def badges(move: Move, money: frozenset[MoveKey] = frozenset()) -> dict[int, tuple[str, ...]]:
        grades = grade_season(data, [move]).grades
        return {p.team: p.badges for p in profiles_of(data, grades, NAMES, money=money)}

    plain = badges(players_only)
    assert BADGE_TRADE_SHARK in plain[1]
    assert BADGE_TRADE_VICTIM in plain[2]
    for skipped in (badges(with_picks), badges(players_only, frozenset({move_key(players_only)}))):
        assert BADGE_TRADE_SHARK not in skipped[1]
        assert BADGE_TRADE_VICTIM not in skipped[2]
    out = {p.team: p for p in profiles_of(data, grade_season(data, [with_picks]).grades, NAMES)}
    assert out[1].trade_net > 0 > out[2].trade_net  # the table keeps every trade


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


def _pos_for(points: dict[int, dict[str, float]], unknown: frozenset[str] = frozenset()):  # type: ignore[no-untyped-def]
    return {p: Position.RB for week in points.values() for p in week if p not in unknown}


def _data_with(
    rosters: dict[int, dict[int, set[str]]],
    points: dict[int, dict[str, float]],
    starters: dict[int, dict[int, set[str]]] | None = None,
    unknown: frozenset[str] = frozenset(),
) -> SeasonData:
    return SeasonData(
        SEATS,
        _pos_for(points, unknown),
        {w: {t: frozenset(p) for t, p in r.items()} for w, r in rosters.items()},
        points,
        {w: {Position.RB: 0.0} for w in rosters},
        {w: {t: frozenset(p) for t, p in r.items()} for w, r in (starters or {}).items()},
    )


def _regret_league() -> SeasonData:
    # Team 1 drops c and d in week 2 (after getting b), then drops b in week 3.
    # Later points: c 25.0 exactly, d 30.5, b 33.33 (b's 50 in week 1, for team 2
    # before team 1 ever had him, must not count).
    rosters = {
        1: {1: {"a", "c", "d"}, 2: {"b", "e"}, 3: {"x"}},
        2: {1: {"a", "b"}, 2: {"e", "c"}, 3: {"x", "d"}},
        3: {1: {"a"}, 2: {"e", "c"}, 3: {"x", "d", "b"}},
        4: {1: {"a"}, 2: {"e", "c"}, 3: {"x", "d", "b"}},
    }
    points = {
        1: {"a": 1.0, "b": 50.0, "c": 0.0, "d": 0.0, "e": 1.0, "x": 1.0},
        2: {"a": 1.0, "b": 0.0, "c": 10.0, "d": 10.0, "e": 1.0, "x": 1.0},
        3: {"a": 1.0, "b": 16.66, "c": 10.0, "d": 10.0, "e": 1.0, "x": 1.0},
        4: {"a": 1.0, "b": 16.67, "c": 5.0, "d": 10.5, "e": 1.0, "x": 1.0},
    }
    return _data_with(rosters, points)


GOT_B = Move(MoveKind.WAIVER, 2, (Side(1, frozenset({"b"}), frozenset({"c", "d"})),))
DROP_B = Move(MoveKind.FREE_AGENT, 3, (Side(1, frozenset(), frozenset({"b"})),))
NAMED = {"b": "Bo", "c": "Cy", "d": "Di"}


def test_drop_regret_keeps_the_biggest_and_counts_only_after_the_drop() -> None:
    data = _regret_league()
    team = {p.team: p for p in profiles_of(data, grade_season(data, [GOT_B, DROP_B]).grades, NAMED)}
    assert team[1].drop_regret is not None
    assert (team[1].drop_regret.player, team[1].drop_regret.points) == ("Bo", 33.3)
    alone = profiles_of(data, grade_season(data, [GOT_B]).grades, NAMED)[0]
    assert alone.drop_regret is not None
    assert (alone.drop_regret.player, alone.drop_regret.points) == ("Di", 30.5)
    assert team[2].drop_regret is None


def test_a_drop_regret_of_exactly_the_minimum_counts() -> None:
    data = _regret_league()
    only_c = Move(MoveKind.WAIVER, 2, (Side(1, frozenset({"b"}), frozenset({"c"})),))
    profile = profiles_of(data, grade_season(data, [only_c]).grades, NAMED)[0]
    assert profile.drop_regret is not None
    assert (profile.drop_regret.player, profile.drop_regret.points) == ("Cy", 25.0)


def test_a_pickup_that_adds_nothing_is_a_miss() -> None:
    points = {w: {"a": 6.0, "x": 0.0} for w in (1, 2)}
    rosters = {1: {1: {"a"}}, 2: {1: {"a", "x"}}}
    move = Move(MoveKind.WAIVER, 2, (Side(1, frozenset({"x"}), frozenset()),))
    data = _data_with(rosters, points)
    profile = profiles_of(data, grade_season(data, [move]).grades, {})[0]
    assert (profile.pickups, profile.pickup_hits, profile.hit_rate) == (1, 0, 0.0)


def _four_teams(weak: dict[int, float]) -> SeasonData:
    # Each team has a 20-point player and a weaker one, and starts the weaker one
    # where ``weak`` names it.
    points = {
        1: {f"s{t}": 20.0 for t in range(1, 5)} | {f"w{t}": weak.get(t, 1.0) for t in range(1, 5)}
    }
    rosters = {1: {t: {f"s{t}", f"w{t}"} for t in range(1, 5)}}
    starters = {1: {t: {f"w{t}"} if t in weak else {f"s{t}"} for t in range(1, 5)}}
    return _data_with(rosters, points, starters)


def test_lineup_badges_use_the_true_median() -> None:
    # Efficiencies 0.96, 0.95, 0.90, 0.502: the median is 0.925, so team 1 leads it by
    # 0.035 (a badge); against the upper-middle value 0.95 it would lead by only 0.01.
    data = _four_teams({1: 19.2, 2: 19.0, 3: 18.0, 4: 10.04})
    team = {p.team: p for p in profiles_of(data, (), {})}
    assert [team[t].lineup_efficiency for t in (1, 2, 3, 4)] == [0.96, 0.95, 0.9, 0.502]
    assert team[4].bench_points == 10.0  # 9.96 rounded
    assert BADGE_SHARP in team[1].badges  # 0.96 - 0.925 >= 0.02; 0.96 - 0.95 would not be
    assert BADGE_SLOPPY in team[4].badges
    assert team[2].badges == team[3].badges == ()


def test_lineup_accuracy_skips_unknown_weeks_and_empty_rosters() -> None:
    points = {1: {"a": 10.0, "z": 0.0}, 2: {"a": 10.0, "z": 0.0}}
    rosters = {w: {1: {"a"}, 2: {"z"}} for w in (1, 2)}
    starters: dict[int, dict[int, set[str]]] = {
        1: {1: {"a"}, 2: {"z"}},
        2: {1: set()},
    }  # week 2: team 1 lineup unknown
    team = {p.team: p for p in profiles_of(_data_with(rosters, points, starters), (), {})}
    assert (team[1].lineup_efficiency, team[1].weeks) == (1.0, 1)
    assert team[2].lineup_efficiency is None  # best lineup scored 0: nothing to judge


def test_lineup_numbers_are_the_lineup_regret_tabs_own() -> None:
    """Issue #814: a negative starter counts as scored (as on the Lineup regret tab), and
    both tabs read one function, so the two never differ."""
    points = {1: {"a": 10.0, "u": 30.0, "n": -3.0, "b": 5.0}}
    negative = _data_with({1: {1: {"n", "b"}}}, points, {1: {1: {"n"}}})
    [mine] = profiles_of(negative, (), {})
    [tab] = lineup_regret(negative, {}).teams
    assert (mine.bench_points, mine.lineup_efficiency) == (8.0, -0.6)  # 5 - (-3); -3 / 5
    assert mine.bench_points == round(tab.regret, 1)
    assert mine.lineup_efficiency == tab.actual / tab.best
    # An unmapped starter (IDP) is not lifted to 0 either: it counts what he scored.
    unknown = _data_with({1: {1: {"a", "u"}}}, points, {1: {1: {"u"}}}, frozenset({"u"}))
    assert profiles_of(unknown, (), {})[0].bench_points == 0.0
    crowded = _data_with({1: {1: {"a", "b"}}}, points, {1: {1: {"a", "b"}}})
    over = profiles_of(crowded, (), {})[0]
    [crowd_tab] = lineup_regret(crowded, {}).teams
    assert over.lineup_efficiency == crowd_tab.actual / crowd_tab.best == 1.0  # never above
    assert over.bench_points == 0.0


def test_a_starter_of_unknown_position_cannot_win_sharp_lineups() -> None:
    """The best lineup is never worth less than what was started: team 1's unknown starter
    scored 30 but sits outside every seat, which used to read as 300% and a badge."""
    points = {1: {"a1": 10.0, "u": 30.0, "a2": 10.0, "a3": 10.0, "a4": 10.0}}
    rosters = {1: {1: {"a1", "u"}, 2: {"a2"}, 3: {"a3"}, 4: {"a4"}}}
    starters = {1: {1: {"u"}, 2: {"a2"}, 3: {"a3"}, 4: {"a4"}}}
    data = _data_with(rosters, points, starters, frozenset({"u"}))
    rows = {p.team: p for p in profiles_of(data, (), {})}
    assert {r.lineup_efficiency for r in rows.values()} == {1.0}
    assert all(BADGE_SHARP not in r.badges for r in rows.values())
    assert lineup_regret(data, {}).teams[0].best >= lineup_regret(data, {}).teams[0].actual


def test_the_same_weeks_as_lineup_regret_when_it_is_given() -> None:
    """The Managers tab reads the weeks the Lineup regret tab was worked out over (the
    regular season), not every week in the data."""
    points = {1: {"a": 10.0, "b": 2.0}, 2: {"a": 10.0, "b": 2.0}}
    rosters = {w: {1: {"a", "b"}} for w in (1, 2)}
    starters = {1: {1: {"b"}}, 2: {1: {"b"}}}
    data = _data_with(rosters, points, starters)
    regular = lineup_regret(data, {}, None, [1])  # week 2 is a playoff week
    [short] = profiles_of(data, (), {}, regular)
    [every] = profiles_of(data, (), {})
    assert (short.weeks, short.bench_points) == (1, 8.0)
    assert (every.weeks, every.bench_points) == (2, 16.0)


def _pickups(team: int, n: int, hits: int) -> list[Move]:
    return [
        Move(MoveKind.WAIVER, 1, (Side(team, frozenset({f"h{team}" if i < hits else f"m{team}"}),
                                       frozenset()),))
        for i in range(n)
    ]  # fmt: skip


def test_sniper_needs_enough_pickups() -> None:
    # Team 1: 3 pickups, all hits; team 2: 4 pickups, 2 hits. Only team 2 qualifies.
    points = {1: {"h1": 9.0, "m1": 0.0, "h2": 9.0, "m2": 0.0, "q": 0.0}}
    rosters = {1: {1: {"h1", "m1"}, 2: {"h2", "m2"}, 3: {"q"}, 4: {"q"}}}
    data = _data_with(rosters, points)
    moves = _pickups(1, 3, 3) + _pickups(2, 4, 2)
    team = {p.team: p for p in profiles_of(data, grade_season(data, moves).grades, {})}
    assert (team[1].pickups, team[1].pickup_hits) == (3, 3)
    assert (team[2].pickups, team[2].pickup_hits) == (4, 2)
    assert BADGE_SNIPER not in team[1].badges
    assert BADGE_SNIPER in team[2].badges


def test_three_trades_make_a_trade_machine_and_net_is_rounded() -> None:
    points = {w: {"a": 20.04, "b": 2.0, "c": 0.0} for w in (1, 2)}
    rosters = {1: {1: {"b"}, 2: {"a"}, 3: {"c"}}, 2: {1: {"a"}, 2: {"b"}, 3: {"c"}}}
    swap = Move(MoveKind.TRADE, 1, (Side(1, frozenset({"a"}), frozenset({"b"})),
                                    Side(2, frozenset({"b"}), frozenset({"a"}))))  # fmt: skip
    data = _data_with(rosters, points)
    # A third trade with team 3 (c for nothing): team 1 has 3 trades, team 2 has 2.
    side_c = Move(
        MoveKind.TRADE,
        1,
        (Side(1, frozenset({"c"}), frozenset()), Side(3, frozenset(), frozenset({"c"}))),
    )
    moves = [swap, swap, side_c]
    team = {p.team: p for p in profiles_of(data, grade_season(data, moves).grades, {})}
    assert (team[1].trades, team[2].trades) == (3, 2)
    assert team[1].trade_net == 36.1  # 2 x 18.04, plus 0 for c
    assert BADGE_TRADER in team[1].badges
    two = {p.team: p for p in profiles_of(data, grade_season(data, [swap, side_c]).grades, {})}
    assert BADGE_TRADER not in two[1].badges


def test_a_drop_who_scored_under_the_minimum_elsewhere_is_no_regret() -> None:
    data = _regret_league()
    # d scores 30.5 after week 2: with points just under the line he is not a regret.
    points = {w: dict(p) for w, p in data.points.items()}
    points[4]["d"] = 4.4  # 10 + 10 + 4.4 = 24.4
    under = SeasonData(data.seats, data.positions, data.rosters, points, data.replacement)
    only_d = Move(MoveKind.WAIVER, 2, (Side(1, frozenset({"b"}), frozenset({"d"})),))
    profile = profiles_of(under, grade_season(under, [only_d]).grades, NAMED)[0]
    assert profile.drop_regret is None


def test_equal_drop_regrets_keep_the_earlier_move() -> None:
    data = _regret_league()
    points = {w: dict(p) for w, p in data.points.items()}
    points[4]["c"] = 10.5  # c and d both score 30.5 after their drop
    level = SeasonData(data.seats, data.positions, data.rosters, points, data.replacement)
    drop_c = Move(MoveKind.WAIVER, 2, (Side(1, frozenset({"b"}), frozenset({"c"})),))
    drop_d = Move(MoveKind.FREE_AGENT, 2, (Side(1, frozenset(), frozenset({"d"})),))
    profile = profiles_of(level, grade_season(level, [drop_c, drop_d]).grades, NAMED)[0]
    assert profile.drop_regret is not None
    assert (profile.drop_regret.player, profile.drop_regret.points) == ("Cy", 30.5)


def test_a_pickup_that_adds_under_a_point_is_still_a_hit() -> None:
    rosters = {1: {1: {"a"}}, 2: {1: {"a", "x"}}}
    points = {1: {"a": 1.0, "x": 0.0}, 2: {"a": 1.0, "x": 1.5}}
    move = Move(MoveKind.WAIVER, 2, (Side(1, frozenset({"x"}), frozenset()),))
    data = _data_with(rosters, points)
    profile = profiles_of(data, grade_season(data, [move]).grades, {})[0]
    assert (profile.pickups, profile.pickup_hits) == (1, 1)  # gained 0.5


def test_a_team_whose_best_lineup_scored_under_a_point_still_has_an_efficiency() -> None:
    data = _data_with({1: {1: {"a", "b"}}}, {1: {"a": 0.5, "b": 0.25}}, {1: {1: {"b"}}})
    assert profiles_of(data, (), {})[0].lineup_efficiency == 0.5


def test_the_card_hands_the_regret_tab_to_the_managers_tab() -> None:
    from ontheclock.transactions.report import card_of

    points = {1: {"a": 10.0, "b": 2.0}, 2: {"a": 10.0, "b": 2.0}}
    data = _data_with({w: {1: {"a", "b"}} for w in (1, 2)}, points, {1: {1: {"b"}}, 2: {1: {"b"}}})
    regular = lineup_regret(data, {}, None, [1])
    card = card_of(grade_season(data, []), {}, 2, data=data, regret=regular)
    assert [(p.weeks, p.bench_points) for p in card.profiles] == [(1, 8.0)]
