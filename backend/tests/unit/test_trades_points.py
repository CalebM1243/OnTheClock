"""The trade analyzer: each side's players' expected points added up, and input checks."""

from __future__ import annotations

import pytest

from ontheclock.domain.enums import Position
from ontheclock.trades.analysis import MAX_TRADE_PLAYERS, TradeError, TradeResult, analyze_trade
from ontheclock.trades.backtest import SideCheck, TradeBacktest, TradeCheck, pearson, winner_rate
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers.live import LivePlayer
from tests.trade_helpers import make_league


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
    assert a.delta == pytest.approx(points.of("spare") - points.of("star"))
    assert b.delta == pytest.approx(-a.delta)
    assert (a.gives, a.gets) == (("star",), ("spare",))
    assert (b.gives, b.gets) == (("spare",), ("star",))


def test_unequal_player_counts_add_up_every_player() -> None:
    league = make_league()
    result = _trade(league, ["star", "r5"], [])
    giver, taker = result.sides
    points = PlayerPoints(league)
    assert taker.gets == ("r5", "star")
    assert taker.gives == ()
    assert taker.delta == pytest.approx(points.of("star") + points.of("r5"))
    assert giver.delta == pytest.approx(-taker.delta)


def test_a_player_who_is_out_is_worth_little() -> None:
    hurt = LivePlayer("hurt", "HURT", Position.RB, "KC", "Out", 0.0, 25.0)
    league = make_league(
        extra={"hurt": hurt},
        rosters={"1": ("q1", "hurt"), "2": ("q2",), "3": ("q3",), "4": ("q4",)},
    )
    # Out this week and a falling chance after that: far below 25 a game for 7 weeks.
    out = _trade(league, ["hurt"], [])
    assert 0 < out.sides[1].delta < 0.9 * 25.0 * 7
    points = PlayerPoints(league)
    assert points.of("hurt") == pytest.approx(out.sides[1].delta)


def test_a_bye_next_week_costs_that_week() -> None:
    bye = LivePlayer("bye", "BYE", Position.WR, "KC", None, 12.0, 12.0, plays_next_week=False)
    points = PlayerPoints(make_league(extra={"bye": bye}))
    healthy = LivePlayer("wr", "WR", Position.WR, "KC", None, 12.0, 12.0)
    plays = PlayerPoints(make_league(extra={"wr": healthy})).of("wr")
    assert points.of("bye") < plays - 11.0  # this week's 12 is gone


def test_playoffs_under_way_count_the_weeks_left() -> None:
    result = _trade(make_league(week=15), ["star"], ["spare"])
    assert result.weeks_counted == 2  # weeks 15 and 16
    assert (9.0 - 30.0) * 2 < result.sides[0].delta < (9.0 - 30.0) * 1.5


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
    return SideCheck("league", 5, 9, forecast, real)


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
    assert "winner right 50.0%" in summary
