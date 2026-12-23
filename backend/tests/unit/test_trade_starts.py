"""Who starts more or less after a trade, week by week (issue #781)."""

from __future__ import annotations

import math
import time
from dataclasses import replace
from typing import Any

import pytest

from ontheclock.api import trades as trades_api
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.trades.analysis import START_CHANGE, analyze_trade, trade_sides
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.points import PlayerPoints
from tests.trade_helpers import SEATS, make_league, player

NO_FLEX = (RosterSlot.QB, RosterSlot.RB, RosterSlot.WR)
TWO_FLEX = (RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.WRRB_FLEX, RosterSlot.REC_FLEX)
TRADES = [(["star"], ["spare"]), (["r1"], ["r2"]), (["w1", "r1"], ["q2"]), ([], ["q2"])]


@pytest.mark.parametrize("seats", [SEATS, NO_FLEX, TWO_FLEX])
@pytest.mark.parametrize(("a_gives", "b_gives"), TRADES)
def test_the_weekly_changes_add_up_to_the_lineup_change(
    seats: tuple[RosterSlot, ...], a_gives: list[str], b_gives: list[str]
) -> None:
    league = make_league(seats=seats)
    result = analyze_trade(league, "1", "2", a_gives, b_gives)
    assert result.weeks_counted == 7
    for side in result.sides:
        assert len(side.weekly) == 7
        assert sum(side.weekly) == pytest.approx(side.lineup_delta, abs=1e-9)


@pytest.mark.parametrize("seats", [SEATS, TWO_FLEX])
def test_the_detail_is_the_same_lineup_the_points_come_from(
    seats: tuple[RosterSlot, ...],
) -> None:
    league = make_league(seats=seats)
    lineups = Lineups(PlayerPoints(league))
    assert (lineups._matrix is None) == (seats is TWO_FLEX)  # both code paths are covered
    roster = league.team("1").players  # type: ignore[union-attr]
    detail = lineups.detail(roster)
    assert sum(detail.weekly) == pytest.approx(lineups.points(roster), abs=1e-9)
    assert all(0 <= n <= 7 for n in detail.starts.values())


def test_nothing_else_about_the_analysis_changes() -> None:
    league = make_league()
    for a_gives, b_gives in TRADES:
        plain = trade_sides(
            Lineups(PlayerPoints(league)),
            league.teams[0],
            league.teams[1],
            frozenset(a_gives),
            frozenset(b_gives),
        )
        full = analyze_trade(league, "1", "2", a_gives, b_gives).sides
        for p, f in zip(plain, full, strict=True):
            assert replace(f, weekly=(), starts=()) == p
            assert p.weekly == ()
            assert p.starts == ()


def test_a_better_back_moves_the_old_one_down() -> None:
    league = make_league(seats=NO_FLEX)
    mine = analyze_trade(league, "1", "2", [], ["r2"]).sides[0]  # r2 (12) replaces r1 (14)? no
    shares = {s.player_id: s for s in mine.starts}
    assert "r2" not in shares or shares["r2"].before == 0
    star = analyze_trade(league, "2", "1", [], ["star"]).sides[0]  # team 2 gets the star
    shares = {s.player_id: s for s in star.starts}
    # he misses some games at random, so a share is a little under 1
    assert shares["star"].before == 0.0
    assert shares["star"].after > 0.9
    assert shares["r2"].before > 0.9
    assert shares["r2"].after < 0.2
    assert len(star.weekly) == 7
    assert all(w > 0 for w in star.weekly)


def test_a_player_given_away_starts_less_and_one_got_starts_more() -> None:
    league = make_league()
    a, b = analyze_trade(league, "1", "2", ["star"], ["spare"]).sides
    gave = {s.player_id: s for s in a.starts}
    assert gave["star"].before > 0.9
    assert gave["star"].after == 0.0
    assert gave.get("spare") is None or gave["spare"].after >= gave["spare"].before
    got = {s.player_id: s for s in b.starts}
    assert got["star"].before == 0.0
    assert got["star"].after > 0.9


def test_small_changes_are_left_out() -> None:
    league = make_league()
    for a_gives, b_gives in TRADES:
        for side in analyze_trade(league, "1", "2", a_gives, b_gives).sides:
            for s in side.starts:
                assert abs(s.after - s.before) >= START_CHANGE - 1e-9
                assert 0 <= s.before <= 1
                assert 0 <= s.after <= 1


def test_a_player_on_bye_does_not_start_that_week() -> None:
    star = replace(player("star", Position.RB, 30.0), bye_week=10)
    league = make_league(extra={"star": star})
    lineups = Lineups(PlayerPoints(league))
    detail = lineups.detail(league.team("1").players)  # type: ignore[union-attr]
    assert 5.0 < detail.starts["star"] <= 6.0  # 7 weeks counted, one on bye
    # in the week of the bye, the lineup is lower than in the others
    assert detail.weekly[2] < min(w for i, w in enumerate(detail.weekly) if i != 2)


def test_the_page_data_names_byes_in_the_trade_and_says_whether_they_are_known() -> None:
    star = replace(player("star", Position.RB, 30.0), bye_week=10)
    league = make_league(extra={"star": star})
    out = trades_api.analysis_out(league, analyze_trade(league, "1", "2", ["star"], ["spare"]))
    assert out.byes_known is True
    for side in out.sides:
        assert [w.week for w in side.weekly] == list(range(8, 15))
        assert [w.week for w in side.weekly if w.bye] == [10]
        assert [w.bye for w in side.weekly if w.bye] == [["STAR"]]
        assert sum(w.change for w in side.weekly) == pytest.approx(side.lineup_delta, abs=0.05)
    unknown = make_league()
    assert not any(p.bye_week for p in unknown.players.values())
    out = trades_api.analysis_out(unknown, analyze_trade(unknown, "1", "2", ["star"], ["spare"]))
    assert out.byes_known is False
    assert all(not w.bye for s in out.sides for w in s.weekly)


def test_the_starts_come_with_names_and_the_biggest_change_first() -> None:
    league = make_league(seats=NO_FLEX)
    out = trades_api.analysis_out(league, analyze_trade(league, "2", "1", ["r2"], ["star"]))
    side = out.sides[0]
    sizes = [abs(s.after - s.before) for s in side.starts]
    assert sizes == sorted(sizes, reverse=True)
    assert {s.player.name for s in side.starts} >= {"STAR", "R2"}


def test_a_change_that_rounds_to_no_week_is_left_out() -> None:
    # 3 weeks counted: a share that moves by 0.1 is 0.3 of a week, which shows as the same
    # number twice ("3 of 3 weeks, was 3"), so it is not listed.
    league = make_league(week=12, regular_weeks=14)
    for a_gives, b_gives in TRADES:
        result = analyze_trade(league, "1", "2", a_gives, b_gives)
        assert result.weeks_counted == 3
        for side in result.sides:
            assert len(side.weekly) == 3
            for s in side.starts:
                assert math.floor(s.after * 3 + 0.5) != math.floor(s.before * 3 + 0.5)


def test_the_detail_gives_the_totals_the_points_would() -> None:
    for seats in (SEATS, TWO_FLEX):
        league = make_league(seats=seats)
        roster = league.team("1").players  # type: ignore[union-attr]
        plain = Lineups(PlayerPoints(league)).points(roster)
        lineups = Lineups(PlayerPoints(league))
        lineups.detail(roster)
        assert lineups.points(roster) == plain  # the very same number, not worked out again
        assert frozenset(roster) in lineups._totals


@pytest.mark.parametrize("seats", [SEATS, TWO_FLEX])
def test_the_detail_adds_no_lineup_pass(
    seats: tuple[RosterSlot, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cost is the same two lineup passes either way: the detail's totals are the
    ones the number is made of, so nothing is worked out twice (deterministic, unlike a
    clock on a one-millisecond analysis)."""
    from ontheclock.trades.lookalike import lineup_fill, lineup_totals
    from ontheclock.waivers.replay import best_lineup

    league = make_league(seats=seats)
    passes = {"fill": 0, "totals": 0, "best": 0}
    real_fill, real_totals, real_best = (
        lineup_fill,
        lineup_totals,
        best_lineup,
    )

    def fill(*a: Any, **k: Any) -> Any:
        passes["fill"] += 1
        return real_fill(*a, **k)

    def totals(*a: Any, **k: Any) -> Any:
        passes["totals"] += 1
        return real_totals(*a, **k)

    def best(*a: Any, **k: Any) -> Any:
        passes["best"] += 1
        return real_best(*a, **k)

    monkeypatch.setattr("ontheclock.trades.lineup.lineup_fill", fill)
    monkeypatch.setattr("ontheclock.trades.lineup.lineup_totals", totals)
    monkeypatch.setattr("ontheclock.trades.lineup.best_lineup", best)

    def count(detail: bool) -> int:
        for key in passes:
            passes[key] = 0
        for a_gives, b_gives in TRADES[:2]:  # one for one: nobody has to be dropped
            trade_sides(
                Lineups(PlayerPoints(league)),
                league.teams[0],
                league.teams[1],
                frozenset(a_gives),
                frozenset(b_gives),
                detail=detail,
            )
        return sum(passes.values())

    plain = count(False)
    assert plain > 0
    assert count(True) == plain


def test_a_full_league_analysis_costs_at_most_a_fifth_more_with_the_detail() -> None:
    from tests.unit.test_trade_finder import season_league

    league, _ = season_league(teams=12)
    mine, theirs = league.teams[0], league.teams[1]
    gives, gets = frozenset(mine.players[:1]), frozenset(theirs.players[:2])

    def run(detail: bool) -> float:
        best = float("inf")
        for _ in range(15):
            started = time.perf_counter()
            trade_sides(Lineups(PlayerPoints(league)), mine, theirs, gives, gets, detail=detail)
            best = min(best, time.perf_counter() - started)
        return best

    assert run(True) <= run(False) * 1.2
