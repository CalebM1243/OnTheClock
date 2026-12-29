"""One player who brings a lopsided trade closer to even (issue #2951)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from ontheclock.api.trade_even import TradeEvenRequest, even_out
from ontheclock.api.trades import analysis_out
from ontheclock.domain.enums import Position
from ontheclock.trades import even
from ontheclock.trades.analysis import analyze_trade, trade_sides
from ontheclock.trades.even import MAX_CHECKED, NAMED, THEIR_LIMIT, closer, weekly
from ontheclock.trades.league import TradeLeague
from tests.trade_helpers import make_league, player


def league(extra_on_one: tuple[str, ...] = ("x1", "x2", "x3")) -> TradeLeague:
    """Team 1 holds spare receivers that team 2 would start."""
    extra = {p: player(p, Position.WR, 14.0 - i) for i, p in enumerate(extra_on_one)}
    base = make_league(cap=20)
    rosters = {t.team_id: t.players for t in base.teams}
    rosters["1"] += extra_on_one
    return make_league(cap=20, extra=extra, rosters=rosters)


def test_a_trade_lopsided_for_me_offers_my_players() -> None:
    found = league()
    before = analyze_trade(found, "1", "2", ["w5"], ["r2"])
    assert -weekly(before.sides[1], before.weeks_counted) > THEIR_LIMIT
    named = closer(found, "1", "2", ["w5"], ["r2"], mine="1")
    assert 0 < len(named) <= NAMED
    costs = [-c.result.sides[0].value for c in named]
    assert costs == sorted(costs)
    for c in named:
        assert c.from_team == "1"
        me, them = c.result.sides
        assert c.player_id in me.gives
        assert weekly(me, c.result.weeks_counted) >= 0
        loss = -weekly(them, c.result.weeks_counted)
        assert loss <= THEIR_LIMIT or loss <= -weekly(before.sides[1], before.weeks_counted) / 2


def test_a_trade_lopsided_against_me_asks_for_more() -> None:
    # The same trade, seen by the team it costs.
    named = closer(league(), "1", "2", ["w5"], ["r2"], mine="2")
    assert named
    losses = []
    for c in named:
        assert c.from_team == "1"
        them, me = c.result.sides
        assert weekly(me, c.result.weeks_counted) >= 0
        losses.append(-weekly(them, c.result.weeks_counted))
    assert max(losses) <= THEIR_LIMIT


def test_an_even_trade_names_nobody() -> None:
    assert closer(league(), "1", "2", ["w5"], ["w6"], mine="1") == []


def test_no_candidate_when_everyone_is_kept() -> None:
    found = league()
    mine = found.team("1")
    assert mine is not None
    assert closer(found, "1", "2", ["w5"], ["r2"], mine="1", keep=mine.players) == []


def test_kept_players_are_never_named() -> None:
    found = league()
    first = closer(found, "1", "2", ["w5"], ["r2"], mine="1")
    kept = [c.player_id for c in first]
    again = closer(found, "1", "2", ["w5"], ["r2"], mine="1", keep=kept)
    assert not {c.player_id for c in again} & set(kept)


def test_at_most_twenty_of_many_are_valued(monkeypatch: pytest.MonkeyPatch) -> None:
    found = league(tuple(f"x{i}" for i in range(30)))
    valued: list[object] = []
    real = trade_sides

    def counted(*args: object) -> object:
        valued.append(args)
        return real(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(even, "trade_sides", counted)
    closer(found, "1", "2", ["w5"], ["r2"], mine="1")
    assert len(valued) == MAX_CHECKED


def test_the_time_limit_stops_it() -> None:
    with pytest.raises(TimeoutError):
        closer(league(), "1", "2", ["w5"], ["r2"], mine="1", until=0.0)


def test_a_row_shows_the_numbers_the_check_shows() -> None:
    found = league()
    body = TradeEvenRequest(team_a="1", team_b="2", a_gives=["w5"], b_gives=["r2"], team="1")
    out = even_out(found, body)
    assert out.players
    for row in out.players:
        gives = ["w5", row.player.player_id]
        check = analysis_out(found, analyze_trade(found, "1", "2", gives, ["r2"]))
        assert row.sides == check.sides
        assert out.weeks_counted == check.weeks_counted


def test_nothing_after_the_deadline() -> None:
    found = replace(league(), deadline_week=3)
    body = TradeEvenRequest(team_a="1", team_b="2", a_gives=["w5"], b_gives=["r2"], team="1")
    assert even_out(found, body).players == []
