"""Transaction grading on tiny synthetic leagues whose answers are known by hand."""

from __future__ import annotations

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.transactions.grade import (
    Move,
    MoveKind,
    SeasonData,
    Side,
    grade_live,
    grade_move,
    grade_season,
    lineup_points,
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
    grade = grade_live(three_for_one(), trade(1))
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
    a, b = grade_live(d, move).sides
    # Team 1 week 2 real: bad1 2 -> counts as replacement 4 (one slot) + 4 = 8;
    # without the move: star 20 + replacement 4 = 24 -> -16. Team 2 mirror +16.
    assert a.gain == -16.0
    assert b.gain == 16.0
    assert grade_live(d, move).winner == 2


def test_waiver_pickup_gain_and_moves_before_effect_ignored() -> None:
    rosters = {
        1: {1: {"mid", "other"}},
        2: {1: {"star", "other"}},
        3: {1: {"star", "other"}},
    }
    pts = {w: {"star": 15.0, "mid": 6.0, "other": 9.0} for w in (1, 2, 3)}
    move = Move(MoveKind.WAIVER, 1, (Side(1, frozenset({"star"}), frozenset({"mid"})),))
    side = grade_live(data(rosters, pts), move).sides[0]
    assert side.first_week == 2
    assert side.gain == 2 * (15.0 - 6.0)


def test_move_that_never_reaches_the_roster_is_zero() -> None:
    rosters = {1: {1: {"mid", "other"}}, 2: {1: {"mid", "other"}}}
    move = Move(MoveKind.WAIVER, 1, (Side(1, frozenset({"star"}), frozenset()),))
    side = grade_live(data(rosters, {1: {}, 2: {}}), move).sides[0]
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
    grade = grade_live(data(rosters, pts), move)
    assert grade.winner is None
    assert grade.swing == 0.0
    pickup = Move(MoveKind.FREE_AGENT, 1, (Side(2, frozenset({"mid"}), frozenset()),))
    report = grade_season(data(rosters, pts), [move, pickup])
    assert report.teams[0].team in (1, 2)
    assert sum(t.moves for t in report.teams) == 3


def _flat(rosters: dict[int, dict[int, set[str]]], pts: dict[str, float]) -> SeasonData:
    return data(rosters, {w: dict(pts) for w in rosters})


def test_a_side_that_only_gives_is_dated_by_the_players_leaving() -> None:
    rosters = {1: {1: {"star", "other"}}, 2: {1: {"other"}}, 3: {1: {"other"}}}
    move = Move(MoveKind.WAIVER, 2, (Side(1, frozenset(), frozenset({"star"})),))
    side = grade_live(_flat(rosters, {"star": 15.0, "other": 9.0}), move).sides[0]
    # He left for weeks 2 and 3: 9 + replacement 4 against 15 + 9 -> -11 a week.
    assert (side.first_week, side.weeks, side.gain) == (2, 2, -22.0)


def test_a_move_filed_a_week_after_it_took_effect_is_still_found() -> None:
    rosters = {
        1: {1: {"mid", "other"}},
        2: {1: {"star", "other"}},
        3: {1: {"star", "other"}},
    }
    pts = {"star": 15.0, "mid": 6.0, "other": 9.0}
    move = Move(MoveKind.WAIVER, 3, (Side(1, frozenset({"star"}), frozenset({"mid"})),))
    side = grade_live(_flat(rosters, pts), move).sides[0]
    assert side.first_week == 2


def test_an_earlier_holding_before_the_filing_week_is_not_the_move() -> None:
    # He was already here in week 1 and again in week 3: only a change after the
    # week before the filing counts, so a move filed in week 3 finds week 3.
    rosters = {
        1: {1: {"star", "other"}},
        2: {1: {"mid", "other"}},
        3: {1: {"mid", "star"}},
    }
    pts = {"star": 15.0, "mid": 6.0, "other": 9.0}
    move = Move(MoveKind.FREE_AGENT, 4, (Side(1, frozenset({"star"}), frozenset()),))
    assert grade_live(_flat(rosters, pts), move).sides[0].first_week == 3


def _trade_with_gains(a: float, b: float) -> SeasonData:
    # Team 1's gain is a, team 2's is b (one week, one slot): 1 gets x for y.
    return SeasonData(
        (RosterSlot.RB,),
        {"x": Position.RB, "y": Position.RB},
        {
            1: {1: frozenset({"x"}), 2: frozenset({"y"})},
            2: {1: frozenset({"x"}), 2: frozenset({"y"})},
        },
        {1: {"x": 0.0, "y": 0.0}, 2: {"x": 10.0 + a, "y": 10.0 - b}},
        {1: {}, 2: {}},
    )


def _xy_trade() -> Move:
    return Move(
        MoveKind.TRADE,
        1,
        (Side(1, frozenset({"x"}), frozenset({"y"})), Side(2, frozenset({"y"}), frozenset({"x"}))),
    )


def test_trade_winner_boundaries() -> None:
    # Team 1 starts x (10 + a) instead of y (10 - b); team 2 starts y instead of x.
    big = grade_live(_trade_with_gains(0.5, 0.5), _xy_trade())
    assert (big.winner, big.swing) == (1, 2.0)
    even = grade_live(_trade_with_gains(0.25, 0.25), _xy_trade())
    assert even.swing == 1.0
    assert even.winner == 1  # a swing of exactly 1.0 is not "below" the even line
    below = grade_live(_trade_with_gains(0.2, 0.2), _xy_trade())
    assert below.winner is None


def test_the_second_team_can_win_a_trade() -> None:
    d = SeasonData(
        (RosterSlot.RB,),
        {"x": Position.RB, "y": Position.RB},
        {
            1: {1: frozenset({"x"}), 2: frozenset({"y"})},
            2: {1: frozenset({"y"}), 2: frozenset({"x"})},
        },
        {1: {}, 2: {"x": 20.0, "y": 5.0}},
        {1: {}, 2: {}},
    )
    swapped = Move(
        MoveKind.TRADE,
        1,
        (Side(1, frozenset({"y"}), frozenset({"x"})), Side(2, frozenset({"x"}), frozenset({"y"}))),
    )
    grade = grade_live(d, swapped)
    assert grade.winner == 2
    assert grade.swing == 30.0


def test_totals_keep_trades_and_waivers_apart() -> None:
    d = three_for_one()
    pickup = Move(MoveKind.WAIVER, 1, (Side(1, frozenset({"star"}), frozenset({"bad1"})),))
    report = grade_season(d, [trade(1), pickup])
    totals = {t.team: t for t in report.teams}
    assert totals[1].trades == 28.0
    assert totals[2].trades == -28.0
    assert totals[2].waivers == 0.0
    assert totals[1].moves == 2
    assert totals[1].total == totals[1].trades + totals[1].waivers
    assert report.teams[0].team == 1  # best total first


def test_a_flex_seat_gets_its_own_replacement_player() -> None:
    from ontheclock.transactions.grade import hindsight_lineup_points as _lineup_points

    seats = (RosterSlot.RB, RosterSlot.WR, RosterSlot.FLEX)
    d = SeasonData(seats, {}, {1: {}}, {1: {}}, {1: {Position.RB: 4.0}})
    # The RB seat and the FLEX seat can both take a replacement RB; the WR seat can't.
    assert _lineup_points(d, 1, frozenset()) == 8.0


def test_the_trail_is_the_running_gain_after_each_week_counted() -> None:
    grade = grade_live(three_for_one(), trade(1))
    a = grade.sides[0]
    assert len(a.trail) == a.weeks
    assert a.trail[-1] == a.gain
    assert a.trail == tuple(sorted(a.trail))  # this side gains every week


def test_the_trail_names_its_weeks_and_skips_a_week_the_team_is_missing() -> None:
    pts = {"star": 20.0, "bad1": 6.0, "bad2": 5.0, "bad3": 5.0, "other": 8.0}
    after = ({"star", "other"}, {"bad1", "bad2", "bad3", "other"})
    season = data(
        {
            1: {1: {"bad1", "bad2", "bad3", "other"}, 2: {"star", "other"}},
            2: {1: after[0], 2: after[1]},
            3: {2: after[1]},  # team 1 has no roster this week: not counted
            4: {1: after[0], 2: after[1]},
        },
        {w: dict(pts) for w in (1, 2, 3, 4)},
    )
    a = grade_live(season, trade(1)).sides[0]
    assert a.trail_weeks == (2, 4)
    assert a.trail == (14.0, 28.0)


def test_a_drop_is_dated_by_the_week_he_leaves_not_the_weeks_he_stays() -> None:
    # Filed in week 2, but he is still on the roster in week 2 and gone from week 3.
    rosters = {1: {1: {"star", "other"}}, 2: {1: {"star", "other"}}, 3: {1: {"other"}}}
    move = Move(MoveKind.WAIVER, 2, (Side(1, frozenset(), frozenset({"star"})),))
    side = grade_live(_flat(rosters, {"star": 15.0, "other": 9.0}), move).sides[0]
    assert (side.first_week, side.weeks, side.gain) == (3, 1, -11.0)


def test_a_player_added_twice_is_dated_from_the_week_before_the_filing_only() -> None:
    # Here in week 2, gone in week 3, back in week 4: a move filed in week 4 is the
    # week-4 add (the week-2 stint was an earlier move).
    rosters = {
        1: {1: {"other"}},
        2: {1: {"star", "other"}},
        3: {1: {"other"}},
        4: {1: {"star", "other"}},
    }
    move = Move(MoveKind.FREE_AGENT, 4, (Side(1, frozenset({"star"}), frozenset()),))
    side = grade_live(_flat(rosters, {"star": 15.0, "other": 9.0}), move).sides[0]
    assert (side.first_week, side.weeks) == (4, 1)


def test_a_three_team_trade_has_no_winner_and_sums_its_gains() -> None:
    d = three_for_one()
    three = Move(
        MoveKind.TRADE,
        1,
        (
            Side(1, frozenset({"star"}), frozenset({"bad1", "bad2", "bad3"})),
            Side(2, frozenset({"bad1", "bad2", "bad3"}), frozenset({"star"})),
            Side(3, frozenset(), frozenset()),
        ),
    )
    grade = grade_live(d, three)
    assert [s.gain for s in grade.sides] == [28.0, -28.0, 0.0]
    assert grade.winner is None
    assert grade.swing == 0.0


def _season(
    rosters: dict[int, dict[int, set[str]]], points: dict[int, dict[str, float]], repl: float = 1.0
) -> SeasonData:
    return data(rosters, points, repl)


def test_a_bench_players_one_huge_week_is_credited_in_hindsight_only() -> None:
    """Team 1 gives star for two bench players. One of them booms for 60 in the last
    week, but his season average is below the starters', so nobody would have started
    him."""
    base = {"star": 20.0, "bad1": 5.0, "bad2": 5.0, "other": 18.0, "mid": 17.0}
    pts = {w: dict(base) for w in range(1, 7)}
    pts[6]["bad2"] = 60.0
    rosters = {
        w: {
            1: {"star", "other", "mid"} if w == 1 else {"bad1", "bad2", "other", "mid"},
            2: {"bad1", "bad2"} if w == 1 else {"star"},
        }
        for w in range(1, 7)
    }
    d = _season(rosters, pts)
    move = Move(
        MoveKind.TRADE,
        1,
        (
            Side(1, frozenset({"bad1", "bad2"}), frozenset({"star"})),
            Side(2, frozenset({"star"}), frozenset({"bad1", "bad2"})),
        ),
    )
    old = grade_move(d, move, hindsight=True).sides[0]
    new = grade_live(d, move).sides[0]
    # by hindsight team 1's week-6 lineup holds the 60; by averages it never does
    assert old.gain - new.gain > 30


def test_a_star_on_bye_is_not_started_and_his_zero_is_not_in_his_average() -> None:
    d = _season(
        {1: {1: {"star", "mid"}}, 2: {1: {"star", "mid"}}},
        {1: {"star": 20.0, "mid": 10.0}, 2: {"star": 0.0, "mid": 10.0}},
        repl=1.0,
    )
    # week 2: star has no real points (bye), so only mid and a replacement start
    assert lineup_points(d, 2, frozenset({"star", "mid"})) == 10.0 + 1.0
    # his average counts the one week he played: 20, not 10
    assert lineup_points(d, 1, frozenset({"star", "mid"})) == 20.0 + 10.0
    from ontheclock.transactions.grade import season_averages

    assert season_averages(d)[0]["star"] == 20.0


def test_the_roster_without_the_trade_is_cut_to_the_real_size() -> None:
    """Team 1 turns three players into one star. Without the trade it would hold five
    players against the real three; the extra two (lowest averages) are cut, so a deep
    bench of players who never start adds nothing to the never-happened roster."""
    pts = {
        w: {"star": 20.0, "bad1": 9.0, "bad2": 8.0, "bad3": 3.0, "mid": 3.0, "other": 3.0}
        for w in (1, 2)
    }
    rosters = {
        1: {1: {"bad1", "bad2", "bad3", "mid", "other"}},
        2: {1: {"star", "bad1", "bad2"}},
    }
    d = _season(rosters, pts, repl=2.0)
    move = Move(
        MoveKind.WAIVER, 1, (Side(1, frozenset({"star"}), frozenset({"bad3", "mid", "other"})),)
    )
    grade = grade_live(d, move).sides[0]
    # real: star 20 + a 9 = 29. Never happened: cut to 3 players (star not in it:
    # bad1, bad2, one of the 3s) -> 9 + 8 = 17. Gain +12 for the one week counted.
    assert grade.gain == 12.0
    assert lineup_points(d, 2, frozenset({"bad1", "bad2", "bad3", "mid", "other"}), size=3) == 17.0


def test_the_cut_roster_loses_a_player_who_would_have_started_on_a_good_week() -> None:
    """Team 1 turns three bench players into a star. Their old starter ("other") is on
    bye in week 2. Without the cut the three would fill the seats; cut to the real two
    players, the lowest averages go and a replacement starts instead."""
    base = {"star": 20.0, "other": 8.0, "bad1": 6.0, "bad2": 5.0, "bad3": 5.0}
    pts = {1: dict(base), 2: {**base, "other": 0.0}}
    rosters = {
        1: {1: {"other", "bad1", "bad2", "bad3"}},
        2: {1: {"star", "other"}},
    }
    d = data(rosters, pts, repl=4.0)
    move = Move(
        MoveKind.TRADE,
        2,
        (
            Side(1, frozenset({"star"}), frozenset({"bad1", "bad2", "bad3"})),
            Side(2, frozenset({"bad1", "bad2", "bad3"}), frozenset({"star"})),
        ),
    )
    # real week 2: star 20 + a replacement 4. Without the trade, cut to 2 players
    # (other 8, bad1 6): other is on bye, so bad1 6 + replacement 4 = 10. Gain 14.
    assert grade_live(d, move).sides[0].gain == 14.0


def test_a_replacement_player_competes_at_his_season_level_and_is_paid_that_weeks() -> None:
    d = data(
        {1: {1: {"star"}}, 2: {1: {"star"}}},
        {1: {"star": 13.0}, 2: {"star": 1.0}},
        repl=2.0,
    )
    d = SeasonData(
        d.seats, d.positions, d.rosters, d.points, {1: {Position.RB: 2.0}, 2: {Position.RB: 10.0}}
    )
    # star averages 7, the position's level over the two weeks is (2 + 10) / 2 = 6: he
    # starts beside one replacement player, who is paid week 2's level, 10.
    assert lineup_points(d, 2, frozenset({"star"})) == 1.0 + 10.0
    assert lineup_points(d, 1, frozenset({"star"})) == 13.0 + 2.0


def _named(rosters: dict[int, dict[int, list[str]]], pts: dict[str, float]) -> SeasonData:
    teams = {w: {t: frozenset(p) for t, p in r.items()} for w, r in rosters.items()}
    names = {p for week in teams.values() for roster in week.values() for p in roster} | set(pts)
    positions = dict.fromkeys(names, Position.RB)
    points = {w: dict(pts) for w in rosters}
    return SeasonData((RosterSlot.RB,), positions, teams, points, {w: {} for w in rosters}, teams)


def _swap(a_gets: list[str], b_gets: list[str], week: int = 1, picks: int = 0) -> Move:
    a, b = frozenset(a_gets), frozenset(b_gets)
    return Move(MoveKind.TRADE, week, (Side(1, a, b), Side(2, b, a)), picks=picks)


def _added(week: int, gets: list[str], gives: list[str]) -> Move:
    return Move(MoveKind.FREE_AGENT, week, (Side(1, frozenset(gets), frozenset(gives)),))


def test_a_star_given_for_draft_picks_before_week_1_counts_against_the_giver() -> None:
    season = _named({w: {1: ["own"], 2: ["star"]} for w in (1, 2)}, {"own": 8.0, "star": 20.0})
    gave, got = grade_live(season, _swap([], ["star"], picks=2)).sides
    assert got.gain == 40.0
    assert (gave.gain, gave.weeks) == (-24.0, 2)


def test_a_player_given_away_counts_though_the_players_got_were_cut_before_a_game() -> None:
    season = _named(
        {1: {1: ["star", "own"], 2: ["extra"]}, 2: {1: ["own"], 2: ["star"]}},
        {"own": 8.0, "star": 20.0, "extra": 3.0},
    )
    gave, _ = grade_live(season, _swap(["extra"], ["star"])).sides
    assert gave.gain == -12.0


def test_an_add_cut_before_a_game_does_not_take_a_later_adds_points() -> None:
    rosters = {w: {1: ["old"]} for w in (1, 2, 3)} | {w: {1: ["def"]} for w in (4, 5)}
    season = _named(rosters, {"old": 3.0, "def": 10.0})
    report = grade_season(season, [_added(2, ["def"], []), _added(4, ["def"], ["old"])])
    first, second = (g.sides[0].gain for g in report.grades)
    assert (first, second) == (0.0, 14.0)


def test_a_reversed_trade_grades_nothing() -> None:
    season = _named({w: {1: ["own"], 2: ["star"]} for w in (1, 2, 3)}, {"own": 8.0, "star": 20.0})
    sides = grade_live(season, _swap(["star"], ["own"], week=2)).sides
    assert [(s.gain, s.first_week) for s in sides] == [(0.0, None), (0.0, None)]


@pytest.mark.parametrize("filed", [2, 3, 4])
def test_a_move_filed_a_week_early_or_late_is_found(filed: int) -> None:
    rosters = {1: {1: ["own"]}, 2: {1: ["own"]}} | {w: {1: ["star"]} for w in (3, 4, 5)}
    season = _named(rosters, {"own": 8.0, "star": 20.0})
    side = grade_live(season, _added(filed, ["star"], ["own"])).sides[0]
    assert side.first_week == 3


def test_a_move_just_before_a_week_missing_from_the_data_is_found() -> None:
    rosters = {1: {1: ["own"]}, 2: {1: ["own"]}, 5: {1: ["star"]}}
    season = _named(rosters, {"own": 8.0, "star": 20.0})
    assert grade_live(season, _added(3, ["star"], ["own"])).sides[0].first_week == 5
