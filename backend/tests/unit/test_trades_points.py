"""The trade analyzer: players' points, best lineups, the blended value, input checks."""

from __future__ import annotations

from dataclasses import replace

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.trades.analysis import (
    CONFIDENCE_MAX,
    MAX_TRADE_PLAYERS,
    SUM_WEIGHT,
    TradeError,
    TradeResult,
    analyze_trade,
    confidence,
)
from ontheclock.trades.backtest import (
    SideCheck,
    TradeBacktest,
    TradeCheck,
    calibration,
    pearson,
    winner_rate,
)
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers.live import LivePlayer
from tests.trade_helpers import make_league, player


def _trade(league: TradeLeague, a_gives: list[str], b_gives: list[str]) -> TradeResult:
    return analyze_trade(league, "1", "2", a_gives, b_gives)


def test_a_star_for_a_scrub_moves_the_points_both_ways() -> None:
    league = make_league()
    result = _trade(league, ["star"], ["spare"])
    a, b = result.sides
    points = PlayerPoints(league)
    assert result.weeks_counted == 7  # weeks 8 to 14
    # This week at full value, later weeks a little less (games he may yet miss).
    assert 30.0 * 6 < a.points_given == points.of("star") < 30.0 * 7
    assert a.points_got == points.of("spare")
    assert a.points_delta == pytest.approx(points.of("spare") - points.of("star"))
    assert b.points_delta == pytest.approx(-a.points_delta)
    assert (a.gives, a.gets) == (("star",), ("spare",))
    assert (b.gives, b.gets) == (("spare",), ("star",))


def test_unequal_player_counts_add_up_every_player() -> None:
    league = make_league()
    result = _trade(league, ["star", "r5"], [])
    giver, taker = result.sides
    points = PlayerPoints(league)
    assert taker.gets == ("r5", "star")
    assert taker.gives == ()
    assert taker.points_delta == pytest.approx(points.of("star") + points.of("r5"))
    assert giver.points_delta == pytest.approx(-taker.points_delta)


def test_a_player_who_is_out_is_worth_little() -> None:
    hurt = LivePlayer("hurt", "HURT", Position.RB, "KC", "Out", 0.0, 25.0)
    league = make_league(
        extra={"hurt": hurt},
        rosters={"1": ("q1", "hurt"), "2": ("q2",), "3": ("q3",), "4": ("q4",)},
    )
    # Out this week and a falling chance after that: far below 25 a game for 7 weeks.
    out = _trade(league, ["hurt"], [])
    assert 0 < out.sides[1].points_delta < 0.9 * 25.0 * 7
    points = PlayerPoints(league)
    assert points.of("hurt") == pytest.approx(out.sides[1].points_delta)
    assert points.weekly("hurt")[0] == 0.0  # out this week


def test_a_bye_next_week_costs_that_week() -> None:
    bye = LivePlayer("bye", "BYE", Position.WR, "KC", None, 12.0, 12.0, plays_next_week=False)
    points = PlayerPoints(make_league(extra={"bye": bye}))
    healthy = LivePlayer("wr", "WR", Position.WR, "KC", None, 12.0, 12.0)
    plays = PlayerPoints(make_league(extra={"wr": healthy})).of("wr")
    assert points.of("bye") < plays - 11.0  # this week's 12 is gone


def test_playoffs_under_way_count_the_weeks_left() -> None:
    result = _trade(make_league(week=15), ["star"], ["spare"])
    assert result.weeks_counted == 2  # weeks 15 and 16
    assert (9.0 - 30.0) * 2 < result.sides[0].points_delta < (9.0 - 30.0) * 1.5


def test_the_last_regular_week_counts_only_itself() -> None:
    league = make_league(week=14)
    points = PlayerPoints(league)
    assert points.window() == 1  # week 14 only, not the playoff weeks after it
    assert points.of("star") == pytest.approx(30.0)
    assert PlayerPoints(make_league(week=15)).window() == 2  # then the playoffs


def test_the_last_week_of_the_season_can_still_be_analyzed() -> None:
    league = make_league(week=16)
    assert league.last_week == 16
    assert _trade(league, ["star"], ["spare"]).weeks_counted == 1


def test_ten_players_a_side_is_the_most_allowed() -> None:
    names = [f"x{i}" for i in range(MAX_TRADE_PLAYERS)]
    extra = {n: LivePlayer(n, n.upper(), Position.WR, "KC", None, 5.0, 5.0) for n in names}
    rosters = {"1": tuple(names), "2": ("q2",)}
    league = make_league(extra=extra, rosters=rosters)
    assert len(_trade(league, names, ["q2"]).sides[0].gives) == MAX_TRADE_PLAYERS


def test_an_unknown_player_counts_nothing() -> None:
    league = make_league(rosters={"1": ("ghost", "q1"), "2": ("q2",)})
    assert _trade(league, ["ghost"], ["q2"]).sides[0].points_given == 0.0


def test_after_the_season_there_is_nothing_to_analyze() -> None:
    with pytest.raises(TradeError, match="over"):
        _trade(make_league(week=17), ["star"], ["spare"])


@pytest.mark.parametrize(
    ("team_a", "team_b", "give_a", "give_b", "message"),
    [
        ("1", "1", ["star"], [], "different teams"),
        ("1", "9", ["star"], [], "not in the league"),
        ("1", "2", [], [], "at least one"),
        ("1", "2", ["spare"], [], "not on that team"),
        ("1", "2", [f"p{i}" for i in range(MAX_TRADE_PLAYERS + 1)], [], "at most"),
    ],
)
def test_bad_trades_are_refused(
    team_a: str, team_b: str, give_a: list[str], give_b: list[str], message: str
) -> None:
    with pytest.raises(TradeError, match=message):
        analyze_trade(make_league(), team_a, team_b, give_a, give_b)


def _check(forecast: float, real: float) -> SideCheck:
    return SideCheck("league", 5, 9, forecast, 0.0, real)


def test_the_backtest_scores_the_forecast_against_the_real_result() -> None:
    right = TradeCheck((_check(10, 30), _check(-10, -30)))
    wrong = TradeCheck((_check(10, -20), _check(-10, 20)))
    no_winner = TradeCheck((_check(50, 1), _check(-50, -1)))  # real gap under 5 points
    assert winner_rate([right, wrong, no_winner]) == pytest.approx(0.5)
    assert winner_rate([]) == 0.0
    assert pearson([1, 2, 3], [2, 4, 6]) == pytest.approx(1.0)
    assert pearson([1, 1, 1], [2, 4, 6]) == 0.0
    out = TradeBacktest(trades=[right, wrong, no_winner])
    out.skip("sealed")
    summary = out.summary()
    assert "trades: 3 (6 sides); left out: {'sealed': 1}" in summary
    assert "blend  correlation" in summary
    assert "lineup correlation with real" in summary
    assert "winner right 50.0%" in summary
    assert winner_rate([right], "sum") == 0.0  # sum is 0 on both sides: no winner named
    assert _check(10, 0).blend == 10
    assert SideCheck("l", 1, 1, 2.0, 8.0, 0.0).blend == pytest.approx(2.0 + SUM_WEIGHT * 8.0)


def test_the_value_is_the_lineup_change_alone() -> None:
    result = _trade(make_league(), ["star"], ["spare"])
    a, b = result.sides
    assert a.lineup_delta < -50 < 50 < b.lineup_delta
    for side in (a, b):
        assert side.value == side.lineup_delta
        # the finder's own blend is kept apart and still has the quarter of the sum
        assert side.finder_value == pytest.approx(
            side.lineup_delta + SUM_WEIGHT * side.points_delta
        )
    assert (a.dropped, b.dropped) == ((), ())


def test_the_lineup_counts_not_the_sum() -> None:
    """Team 2 already starts good RBs: a third RB adds far less than his points say."""
    league = make_league(
        extra={"rb3": player("rb3", Position.RB, 20.0)},
        rosters={
            "1": ("q1", "r1", "w1", "star"),
            "2": ("q2", "r2", "r6", "rb3", "w2"),
            "3": ("q3", "r3", "w3"),
            "4": ("q4", "r4", "w4"),
        },
    )
    giver, taker = _trade(league, ["star"], []).sides
    assert taker.points_delta == pytest.approx(-giver.points_delta)
    assert 0 < taker.lineup_delta < 0.65 * taker.points_delta  # only the flex improves


def test_more_players_than_the_roster_holds_means_drops() -> None:
    result = _trade(make_league(cap=5), ["star", "r5"], ["spare"])
    _giver, taker = result.sides
    assert len(taker.gets) == 2
    assert len(taker.dropped) == 1
    assert taker.dropped[0] != "star"  # the star is never the drop


def test_two_for_one_leaves_the_giver_filling_from_the_wire() -> None:
    giver, taker = _trade(make_league(), ["star", "r5"], []).sides
    assert giver.dropped == ()
    assert giver.lineup_delta < 0 < taker.lineup_delta


def test_superflex_lets_a_second_quarterback_start() -> None:
    rosters: dict[str, tuple[str, ...]] = {
        "1": ("q1", "r1", "w1"), "2": ("q2", "r2", "w2"),
        "3": ("q3", "r3", "w3"), "4": ("q4", "r4", "w4"),
    }  # fmt: skip
    seats = (RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.SUPER_FLEX)
    superflex = _trade(make_league(seats=seats, rosters=rosters), [], ["q2"])
    plain = _trade(make_league(rosters=rosters), [], ["q2"])
    assert superflex.sides[0].lineup_delta > plain.sides[0].lineup_delta + 20


def test_the_wire_sets_what_a_lost_starter_costs() -> None:
    """A wire as good as the starter makes losing him nearly free."""
    deep = {f"fa{i}": player(f"fa{i}", Position.RB, 15.0) for i in range(3)}
    rich = _trade(make_league(extra=deep), ["r1"], [])
    poor = _trade(make_league(), ["r1"], [])
    assert rich.sides[0].lineup_delta > poor.sides[0].lineup_delta
    assert rich.sides[0].lineup_delta > -20


def test_dropping_is_deterministic_on_ties() -> None:
    lineups = Lineups(PlayerPoints(make_league(cap=3)), draws=0)
    kept, dropped = lineups.fit({"r5", "r6", "r7", "q1", "w1"}, 3)
    assert dropped[:2] == sorted(dropped[:2])  # equal scrubs go in id order
    assert len(kept) == 3
    assert {"q1", "w1"} <= kept


def test_missed_games_make_a_backup_worth_something() -> None:
    """In expectation alone a third RB never starts; with missed games he fills in."""
    league = make_league()
    roster = {"q1", "r1", "r2", "w1", "w2"}
    for draws, worth_more in ((0, False), (16, True)):
        lineups = Lineups(PlayerPoints(league), draws=draws)
        gain = lineups.points(roster | {"r5"}) - lineups.points(roster)
        assert (gain > 0.1) is worth_more


def test_the_draws_are_the_same_every_time() -> None:
    league = make_league()
    first = Lineups(PlayerPoints(league)).points({"q1", "r1", "star", "w1"})
    again = Lineups(PlayerPoints(league)).points({"star", "w1", "q1", "r1"})
    assert first == again


@pytest.mark.parametrize(
    ("gap", "weeks", "players", "rate"),
    [
        (0.0, 9, 2, 0.5),
        (75.0, 6, 2, 0.785),  # e^(0.1466 * 75 / (6 * sqrt 2)) to 1
        (-75.0, 6, 2, 0.785),  # which side is ahead makes no difference
        (75.0, 12, 2, 0.657),  # twice the weeks
        (75.0, 6, 8, 0.657),  # four times the players
        (20.0, 1, 2, 0.738),  # one week was never checked: read as two
        (30.0, 6, 0, 0.675),  # no players reads as one
        (5000.0, 2, 2, CONFIDENCE_MAX),
    ],
)
def test_confidence(gap: float, weeks: int, players: int, rate: float) -> None:
    assert confidence(gap, weeks, players) == pytest.approx(rate, abs=5e-4)


def test_a_result_names_the_favoured_side_and_its_confidence() -> None:
    result = _trade(make_league(), ["star"], ["spare"])
    a, b = result.sides
    assert result.favoured is b
    assert result.gap == pytest.approx(b.value - a.value)
    assert result.confidence == confidence(result.gap, result.weeks_counted, 2)
    bigger = _trade(make_league(), ["star", "w1"], ["spare"])
    assert bigger.confidence == confidence(bigger.gap, bigger.weeks_counted, 3)


def test_the_first_side_is_favoured_on_an_exact_tie() -> None:
    a, b = _trade(make_league(), ["star"], ["spare"]).sides
    tie = TradeResult(9, 6, (a, replace(a, team_id=b.team_id)))
    assert tie.gap == 0.0
    assert tie.favoured is tie.sides[0]
    assert tie.confidence == 0.5


def test_the_backtest_checks_the_confidence_shown() -> None:
    def trade(blend_gap: float, real_gap: float) -> TradeCheck:
        return TradeCheck((_check(blend_gap, real_gap), _check(0.0, 0.0)))

    trades = [trade(3, 10), trade(3, -10), trade(30, 10), trade(30, 20), trade(30, -9),
              trade(150, 50), trade(150, 2)]  # fmt: skip
    # Nine weeks, two players: gaps of 3, 30 and 150 show 51%, 59% and 85%.
    assert [round(t.confidence, 2) for t in trades[1::2]] == [0.51, 0.59, 0.85]
    groups = {floor: (n, rate) for floor, n, rate in calibration(trades)}
    assert groups[0.5] == (2, 0.5)
    assert groups[0.55][0] == 3
    assert groups[0.55][1] == pytest.approx(2 / 3)
    assert groups[0.8] == (1, 1.0)  # the 2-point real gap is no clear winner
    assert groups[0.6] == (0, 0.0)
    # An exact tie shows 50%, the first group's own floor, and names no winner.
    assert calibration([trade(0, 10), trade(0, -10)])[0] == (0.5, 2, 0.0)
    summary = TradeBacktest(trades).summary()
    assert "lineup favoured side right, by confidence shown: 50%+: 50% of 2" in summary


def _by_week(points: PlayerPoints, *ids: str) -> float:
    return sum(sum(points.weekly(p)[i] for p in ids) for i in range(points.window()))


def test_the_wire_is_the_best_free_agents() -> None:
    """Ten 15-point free RBs and five 1-point ones: the replacement RB is the ten best."""
    good = {f"fa{i}": player(f"fa{i}", Position.RB, 15.0) for i in range(10)}
    poor = {f"fb{i}": player(f"fb{i}", Position.RB, 1.0) for i in range(5)}
    points = PlayerPoints(make_league(extra=good | poor))
    lineups = Lineups(points, draws=0)
    # QB and WR from the roster; RB and FLEX from the wire at the 15-point level.
    expected = _by_week(points, "q1", "w1") + 2 * _by_week(points, "fa0")
    assert lineups.points({"q1", "w1"}) == pytest.approx(expected)


def test_no_draws_is_the_plain_expected_points_lineup() -> None:
    points = PlayerPoints(make_league())
    lineups = Lineups(points, draws=0)
    roster = {"q1", "r1", "w1", "r5", "w5"}
    # QB q1, RB r1, WR w1, FLEX r5 (6 a game beats w5's 5 and the wire's 4).
    assert lineups.points(roster) == pytest.approx(_by_week(points, "q1", "r1", "w1", "r5"))


def test_a_player_worth_nothing_or_less_is_never_drawn_up() -> None:
    out = LivePlayer("out", "OUT", Position.RB, "KC", "Out", 0.0, 25.0)
    minus = LivePlayer("minus", "MINUS", Position.DEF, "KC", None, -2.0, -2.0)
    lineups = Lineups(PlayerPoints(make_league(extra={"out": out, "minus": minus})))
    assert [lineups._worth("out", 0, d) for d in range(lineups.draws)] == [0.0] * 16
    assert [lineups._worth("minus", 0, d) for d in range(lineups.draws)] == [-2.0] * 16


def test_a_player_projected_above_his_rate_counts_his_projection_every_draw() -> None:
    hot = LivePlayer("hot", "HOT", Position.WR, "KC", None, 20.0, 12.0)  # week 20, rate 12
    lineups = Lineups(PlayerPoints(make_league(extra={"hot": hot})))
    assert [lineups._worth("hot", 0, d) for d in range(lineups.draws)] == [20.0] * 16


def test_a_two_for_one_whose_extra_player_never_starts_costs_the_giver_nothing_for_him() -> None:
    extra = {"scrub": player("scrub", Position.RB, 0.5)}
    league = make_league(extra=extra)
    teams = tuple(
        replace(t, players=(*t.players, "scrub")) if t.team_id == "1" else t for t in league.teams
    )
    league = replace(league, teams=teams)
    one = _trade(league, ["star"], ["spare"]).sides[0]
    two = _trade(league, ["star", "scrub"], ["spare"]).sides[0]
    assert two.points_given > one.points_given  # he has points of his own...
    assert two.value == pytest.approx(one.value)  # ...that the number doesn't charge
    assert two.finder_value < one.finder_value  # the finder's old blend still did


def test_the_backtest_card_figure_is_the_hindsight_one(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from ontheclock.trades import backtest as bt

    seen: list[bool] = []

    def fake(_data: object, _move: object, hindsight: bool = False) -> SimpleNamespace:
        seen.append(hindsight)
        return SimpleNamespace(sides=[SimpleNamespace(first_week=None)])

    monkeypatch.setattr(bt, "grade_move", fake)
    out = bt._check_trade(None, None, 14, 10, None, None, None)  # type: ignore[arg-type]
    assert out == "trade not seen in both rosters"
    assert seen == [True]
