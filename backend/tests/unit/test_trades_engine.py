"""The trade analyzer's engine: lineup value, roster limit, odds and input checks."""

from __future__ import annotations

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.trades.analysis import MAX_TRADE_PLAYERS, TradeError, TradeResult, analyze_trade
from ontheclock.trades.engine import Valuer
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.odds import simulate_odds
from ontheclock.waivers.live import LivePlayer
from tests.trade_helpers import make_league, player

SIMS = 400


def _trade(league: TradeLeague, a_gives: list[str], b_gives: list[str]) -> TradeResult:
    return analyze_trade(league, "1", "2", a_gives, b_gives, sims=SIMS)


def test_a_star_for_a_scrub_moves_the_points_both_ways() -> None:
    result = _trade(make_league(), ["star"], ["spare"])
    a, b = result.sides
    assert a.delta < -50
    assert b.delta > 50
    assert result.weeks_counted == 7  # weeks 8 to 14
    assert a.gives == ("star",)
    assert a.gets == ("spare",)
    assert a.dropped == ()
    assert b.dropped == ()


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
    result = _trade(league, ["star"], [])
    giver, taker = result.sides
    assert taker.naive_delta == pytest.approx(-giver.naive_delta)
    assert taker.delta < 0.65 * taker.naive_delta  # one more RB: only the flex improves
    assert taker.delta > 0


def test_more_players_than_the_roster_holds_means_drops() -> None:
    league = make_league(cap=5)
    # Team 2 (5 players + spare = 6, cap 6 gets 5 here: limit is max(cap, before)).
    result = _trade(league, ["star", "r5"], ["spare"])
    _giver, taker = result.sides
    assert len(taker.gets) == 2
    assert len(taker.gives) == 1
    assert len(taker.dropped) == 1
    assert taker.dropped[0] not in {"star"}  # the star is never the drop


def test_two_for_one_leaves_the_giver_filling_from_the_wire() -> None:
    result = _trade(make_league(), ["star", "r5"], [])
    giver, taker = result.sides
    assert giver.dropped == ()
    assert giver.delta < 0 < taker.delta


def test_a_player_who_is_out_is_worth_little() -> None:
    hurt = LivePlayer("hurt", "HURT", Position.RB, "KC", "Out", 0.0, 25.0)
    league = make_league(
        extra={"hurt": hurt},
        rosters={
            "1": ("q1", "r1", "w1", "hurt"),
            "2": ("q2", "r2", "w2"),
            "3": ("q3", "r3", "w3"),
            "4": ("q4", "r4", "w4"),
        },
    )
    out = _trade(league, ["hurt"], [])
    healthy = _trade(make_league(), ["star"], [])
    # He is out this week and misses a few more at a falling chance: far below the
    # 25 a game on the label, and what the other side gets is small.
    assert out.sides[1].delta < 0.75 * healthy.sides[1].delta
    assert Valuer(league).outlook("hurt")[0] == 0.0


def test_a_bye_next_week_costs_that_week() -> None:
    bye = LivePlayer("bye", "BYE", Position.WR, "KC", None, 12.0, 12.0, plays_next_week=False)
    valuer = Valuer(make_league(extra={"bye": bye}))
    outlook = valuer.outlook("bye")
    assert outlook[0] == 12.0
    assert outlook[1] == 0.0
    assert outlook[2] > 0


def test_superflex_lets_a_second_quarterback_start() -> None:
    seats = (RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.SUPER_FLEX)
    league = make_league(seats=seats, rosters={
        "1": ("q1", "r1", "w1"), "2": ("q2", "r2", "w2"),
        "3": ("q3", "r3", "w3"), "4": ("q4", "r4", "w4"),
    })  # fmt: skip
    superflex = _trade(league, [], ["q2"])  # team 1 takes a second QB
    plain = _trade(make_league(rosters={
        "1": ("q1", "r1", "w1"), "2": ("q2", "r2", "w2"),
        "3": ("q3", "r3", "w3"), "4": ("q4", "r4", "w4"),
    }), [], ["q2"])  # fmt: skip
    assert superflex.sides[0].delta > plain.sides[0].delta + 20


def test_the_wire_sets_what_a_lost_starter_costs() -> None:
    """A wire as good as the starter makes losing him free."""
    deep = {f"fa{i}": player(f"fa{i}", Position.RB, 15.0) for i in range(3)}
    rich = _trade(make_league(extra=deep), ["r1"], [])
    poor = _trade(make_league(), ["r1"], [])
    assert rich.sides[0].delta > poor.sides[0].delta
    assert rich.sides[0].delta > -20


def test_odds_move_with_the_trade_and_use_the_same_weeks() -> None:
    result = _trade(make_league(), ["star"], ["spare"])
    a, b = result.sides
    assert a.odds_before is not None
    assert a.odds_after is not None
    assert a.odds_after.title < a.odds_before.title
    assert b.odds_after is not None
    assert b.odds_before is not None
    assert b.odds_after.title > b.odds_before.title
    for odds in (a.odds_before, a.odds_after, b.odds_before, b.odds_after):
        assert 0.0 <= odds.playoffs <= 1.0
        assert 0.0 <= odds.title <= odds.playoffs + 1e-9


def test_a_trade_that_changes_nothing_changes_no_odds() -> None:
    league = make_league(
        extra={t: player(t, Position.WR, 7.0) for t in ("twin_a", "twin_b")},
        rosters={
            "1": ("q1", "r1", "w1", "twin_a"),
            "2": ("q2", "r2", "w2", "twin_b"),
            "3": ("q3", "r3", "w3"),
            "4": ("q4", "r4", "w4"),
        },
    )  # fmt: skip
    a, b = _trade(league, ["twin_a"], ["twin_b"]).sides
    # Only the two players' own missed-game draws differ: the odds move a hair at most.
    assert a.delta == pytest.approx(0.0, abs=6.0)
    assert b.delta == pytest.approx(0.0, abs=6.0)
    for side in (a, b):
        assert side.odds_before is not None
        assert side.odds_after is not None
        assert side.odds_after.playoffs == pytest.approx(side.odds_before.playoffs, abs=0.02)
        assert side.odds_after.title == pytest.approx(side.odds_before.title, abs=0.02)


def test_the_odds_add_up() -> None:
    league = make_league()
    valuer = Valuer(league)
    profiles = {t.team_id: valuer.profile(t.active) for t in league.teams}
    odds = simulate_odds(league, profiles, sims=SIMS)
    assert sum(o.playoffs for o in odds.values()) == pytest.approx(2.0)
    assert sum(o.title for o in odds.values()) == pytest.approx(1.0)
    assert simulate_odds(league, profiles, sims=SIMS) == odds  # same seed, same answer


def test_playoffs_under_way_still_have_odds_from_the_record() -> None:
    league = make_league(week=15)  # regular season over: weeks 15 and 16 are the playoffs
    result = _trade(league, ["star"], ["spare"])
    assert result.weeks_counted == 2
    assert result.sides[0].odds_before is not None
    assert result.sides[0].odds_before.playoffs == pytest.approx(1.0)  # 7-0 on top


def test_a_league_without_playoffs_says_so() -> None:
    result = _trade(make_league(playoff_teams=1), ["star"], ["spare"])
    assert result.odds_note is not None
    assert result.sides[0].odds_before is None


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
        analyze_trade(make_league(), team_a, team_b, give_a, give_b, sims=SIMS)


def test_dropping_is_deterministic_on_ties() -> None:
    league = make_league(cap=3)
    valuer = Valuer(league, draws=0)
    kept, dropped = valuer.fit({"r5", "r6", "r7", "q1", "w1"}, 3)
    assert dropped[:2] == sorted(dropped[:2])  # equal scrubs go in id order
    assert len(kept) == 3
    assert {"q1", "w1"} <= kept


def test_missed_games_make_a_backup_worth_something() -> None:
    """In expectation alone a third RB never starts; with missed games he fills in."""
    league = make_league()
    roster = {"q1", "r1", "r2", "w1", "w2"}
    for draws, worth_more in ((0, False), (16, True)):
        valuer = Valuer(league, draws=draws)
        gain = valuer.points(roster | {"r5"}) - valuer.points(roster)
        assert (gain > 0.1) is worth_more


def test_the_draws_are_the_same_every_time() -> None:
    league = make_league()
    first = Valuer(league).profile({"q1", "r1", "star", "w1"})
    again = Valuer(league).profile({"star", "w1", "q1", "r1"})
    assert first == again
