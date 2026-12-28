"""The edges of naming whom a team over its limit can move (issue #2437): a claim that runs
after today's games, and a rookie who could go to the taxi squad or to injured reserve.
Made-up teams."""

from __future__ import annotations

from typing import Any

from ontheclock.domain.enums import Position
from ontheclock.waivers.addable import Add
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.roster_size import _worked_out, over_roster

LINEUP = ["QB", "RB", "WR", "BN"]
MINE = ["q1", "r1", "w1", "w2", "kid"]


def _player(pid: str, position: Position, points: float) -> LivePlayer:
    return LivePlayer(pid, pid, position, "KC", None, points, points)


def _inputs(**changed: Any) -> dict[str, Any]:
    """The arguments the advice is given, for a five-player team in a league with four
    spots."""
    players = {
        "q1": _player("q1", Position.QB, 20.0),
        "r1": _player("r1", Position.RB, 14.0),
        "w1": _player("w1", Position.WR, 12.0),
        "w2": _player("w2", Position.WR, 3.0),
        "kid": _player("kid", Position.WR, 1.0),
        "claim": _player("claim", Position.RB, 15.0),
        "now": _player("now", Position.RB, 11.0),
    }
    return {
        "week": 11, "players": players, "unlisted": None, "roster": MINE, "returning": [],
        "knowledge": None, "helper": None, "started": frozenset(), "add_now_first": False,
        "addable": None, "leave_out": frozenset(), "season_end": 14,
        "rostered": frozenset(MINE), "budget_left": None, "roster_positions": LINEUP,
        "position_limits": {}, "locked": None, "bench_locked": frozenset(),
        "keep": frozenset(), **changed,
    }  # fmt: skip


def test_a_claim_that_runs_after_todays_games_is_worth_nothing_this_week() -> None:
    addable = {"claim": Add.CLAIM, "now": Add.NOW, "w2": Add.NO}
    _, view, _ = _worked_out(_inputs(add_now_first=True, addable=addable))

    def this_week(pid: str) -> float:
        return view.knowledge.outlook(pid, 11, 11)

    assert this_week("claim") == 0.0
    assert this_week("now") == 11.0
    assert this_week("w2") == 3.0  # already ours: his game still counts
    assert view.knowledge.outlook("claim", 12, 11) > 0.0
    _, before, _ = _worked_out(_inputs(addable=addable))
    assert before.knowledge.outlook("claim", 11, 11) == 15.0


def test_a_rookie_going_to_injured_reserve_is_not_named_for_the_taxi_squad_too() -> None:
    over = over_roster(
        _inputs(),
        league={"status": "in_season", "roster_positions": LINEUP, "settings": {"taxi_slots": 2}},
        team={"players": MINE},
        stash=["kid"],
        open_ir=1,
        rookies={"kid"},
        values=None,
        keeps=False,
        kept=(),
        taxi_open=True,
    )
    assert over is not None
    assert [p.player_id for p in over.ir] == ["kid"]
    assert over.taxi == ()
