"""The edges of the free-player list (issue #2433): its order, the smallest gain that
counts, the floor a move has to clear, an IR move under a position limit, and a league
valued by the guillotine rule. Made-up teams."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import replace

import pytest

from ontheclock.domain.enums import Position
from ontheclock.waivers.free_list import GAIN_STEP, FreePlayer, _by_gain, free_players
from ontheclock.waivers.helper import TIE
from ontheclock.waivers.swap import Context, swap
from tests.unit.test_waiver_swap import _context, _player

ROSTER = ["q1", "q2", "r1", "r2", "r3", "w1", "w2"]
POINTS = {"q1": 20.0, "q2": 1.0, "r1": 15.0, "r2": 14.0, "r3": 2.0, "w1": 12.0, "w2": 11.0}


def _ids(rows: tuple[FreePlayer, ...]) -> list[str]:
    return [row.player.player_id for row in rows]


def test_the_gain_orders_the_list_before_the_position_does() -> None:
    # A receiver who helps more than a quarterback does, and two who help nobody: the
    # receiver scores less than the quarterback, and the runner fewer than the end.
    ctx = _context(
        ROSTER,
        ["qfree", "wfree", "rlow", "tlow"],
        points={**POINTS, "qfree": 22.0, "wfree": 19.0, "rlow": 1.0, "tlow": 6.0},
    )
    rows = free_players(ctx).players
    gains = {row.player.player_id: row.gain or 0.0 for row in rows}
    assert gains["wfree"] > gains["qfree"] > GAIN_STEP
    assert gains["rlow"] < GAIN_STEP
    assert gains["tlow"] < GAIN_STEP
    assert _ids(rows) == ["wfree", "qfree", "rlow", "tlow"]


def test_the_smallest_gain_that_counts_is_help() -> None:
    def row(pid: str, points: float, gain: float) -> FreePlayer:
        return FreePlayer(_player(pid, points), points, points, None, gain=gain)

    helps, scores = row("t1", 1.0, GAIN_STEP), row("r9", 30.0, 0.0)
    assert sorted([scores, helps], key=_by_gain) == [helps, scores]


def _floor_where(wanted: Callable[[float], float]) -> FreePlayer:
    """rfree's row when the page's floor is ``wanted(his gain)``."""
    ctx = _context(ROSTER, ["rfree"], points={**POINTS, "rfree": 16.0})
    (row,) = free_players(ctx).players
    assert row.gain is not None
    helper = ctx.helper
    assert helper is not None
    moved = replace(ctx, helper=replace(helper, min_gain=wanted(row.gain)))
    (again,) = free_players(moved).players
    assert again.gain == row.gain
    return again


def test_a_gain_that_is_the_floor_clears_it() -> None:
    assert _floor_where(lambda gain: gain).clears_floor is True


def test_a_gain_a_rounding_step_under_the_floor_still_clears_it() -> None:
    def a_tie_above(gain: float) -> float:
        floor = gain + TIE
        while floor - TIE != gain:
            floor = math.nextafter(floor, math.inf if floor - TIE < gain else -math.inf)
        return floor

    assert _floor_where(a_tie_above).clears_floor is True
    assert _floor_where(lambda gain: gain + 0.001).clears_floor is False


def test_a_player_going_to_ir_no_longer_counts_against_the_limit() -> None:
    # Three running backs is the league's most, and one of the three can go to IR.
    ctx = _context(
        ROSTER,
        ["rfree"],
        points={**POINTS, "r3": 0.0, "rfree": 16.0},
        injuries={"r3": "IR"},
        stash=["r3"],
        open_ir=1,
        position_limits={Position.RB: 3},
    )
    (row,) = free_players(ctx).players
    assert row.to_ir is not None
    assert row.to_ir.player_id == "r3"
    assert row.gain is not None
    assert swap(ctx, row.player).allowed


def _knockout() -> Context:
    ctx = _context(ROSTER, ["rfree"], points={**POINTS, "rfree": 16.0})
    return replace(ctx, helper=None)


def test_a_knockout_leagues_row_has_the_swap_answers_price() -> None:
    ctx = _knockout()
    (row,) = free_players(ctx).players
    asked = swap(ctx, row.player)
    assert asked.allowed
    assert row.gain == pytest.approx(asked.gain)
    assert row.drop == asked.drop


def test_a_knockout_league_prices_no_move_that_is_not_allowed() -> None:
    ctx = _knockout()
    stuck = replace(ctx, view=replace(ctx.view, frozen=frozenset(ROSTER)))
    asked = swap(stuck, stuck.players["rfree"])
    assert not asked.allowed
    assert asked.gain is not None  # the answer has a number, which the list must not show
    (row,) = free_players(stuck).players
    assert (row.gain, row.drop) == (None, None)
