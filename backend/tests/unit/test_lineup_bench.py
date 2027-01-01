"""The bench and injured reserve of a lineup answer (issue #2948)."""

from __future__ import annotations

from dataclasses import replace

from ontheclock.api.lineup import LineupOut, lineup_out
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.lineups.league import LineupWeek
from tests.conftest import FakeSleeperAPI
from tests.unit.test_lineup_api import _matchups, _read
from tests.unit.test_lineups import pl, week
from tests.unit.test_trades_api import league

__all__ = ["league"]  # the Sleeper fixture, used by name

QB, RB, WR = Position.QB, Position.RB, Position.WR
SEATS = (RosterSlot.QB, RosterSlot.WR, RosterSlot.FLEX)
ROSTER = [pl("q1", QB, 20), pl("q2", QB, 15), pl("w1", WR, 10), pl("w2", WR, 0), pl("r1", RB, 12)]
THEIRS = [pl("t1", QB, 18)]


def played() -> LineupWeek:
    return week(SEATS, ROSTER, ["q1", "w1", "r1"], THEIRS)


def ids(out: LineupOut) -> list[str]:
    seated = [s.player.player_id for s in out.best if s.player]
    return seated + [p.player_id for p in [*out.bench, *out.reserve]]


def test_everyone_on_the_team_is_there_once_and_the_bench_is_highest_first() -> None:
    out = lineup_out(played())
    assert sorted(ids(out)) == ["q1", "q2", "r1", "w1", "w2"]
    assert [p.player_id for p in out.bench] == ["q2", "w2"]
    assert out.reserve == []
    assert "reserve" not in out.model_dump()  # left out when empty


def test_injured_reserve_and_the_taxi_squad_are_apart_and_taxi_is_said() -> None:
    base = played()
    players = {**base.players, "i1": pl("i1", RB, 0, "IR"), "x1": pl("x1", WR, 3)}
    mine = replace(base.mine, ir=("i1",), taxi=("x1",))
    out = lineup_out(replace(base, players=players, mine=mine))
    assert [(p.player_id, p.taxi) for p in out.reserve] == [("x1", True), ("i1", False)]
    assert sorted(ids(out)) == ["i1", "q1", "q2", "r1", "w1", "w2", "x1"]


def test_superflex_best_ball_and_no_opponent_hold_everyone_once() -> None:
    superflex = (RosterSlot.QB, RosterSlot.WR, RosterSlot.SUPER_FLEX)
    for made in (
        week(superflex, ROSTER, ["q1", "w1", "q2"], THEIRS),
        replace(played(), best_ball=True),
        week(SEATS, ROSTER, ["q1", "w1", "r1"]),
        week(SEATS, ROSTER, None),
    ):
        assert sorted(ids(lineup_out(made))) == ["q1", "q2", "r1", "w1", "w2"]


def test_a_team_that_is_out_has_no_seats_and_no_bench() -> None:
    out = lineup_out(replace(played(), out=True, out_week=8))
    assert (out.bench, out.reserve) == ([], [])


def test_the_sleeper_route_sends_them(league: FakeSleeperAPI) -> None:
    body = _read(league, _matchups(["q1", "r1", "w1", "0"], ["q2", "r2", "0", "0"])).json()
    seated = [s["player"]["playerId"] for s in body["best"] if s["player"]]
    bench = [p["playerId"] for p in body.get("bench", [])]
    assert sorted(seated + bench) == ["q1", "r1", "w1"]
