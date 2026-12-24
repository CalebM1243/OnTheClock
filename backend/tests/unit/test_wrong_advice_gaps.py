"""Gaps found by breaking the lineup and waiver advice on purpose (12-23). The knocked-out
test fails on a fault no other test noticed. The waiting-free-agent test pins the order and
uniqueness of the claims; the two faults aimed at it in ``_claims`` change nothing the
advice shows (the stand-in ranking already puts a waiting player last), so it does not
fail on them."""

from __future__ import annotations

from dataclasses import replace

import pytest

from ontheclock.domain.enums import Position
from ontheclock.lineups.live import live_week
from ontheclock.waivers.addable import Add
from ontheclock.waivers.live import SMALL_MOVES_HELPER, LiveAdvice, LivePlayer, advise
from tests.unit.test_lineup_live import GAMES, MONDAY, _full_week


def _rb(pid: str, points: float) -> LivePlayer:
    return LivePlayer(pid, f"Player {pid}", Position.RB, "BUF", None, points, points)


def _claims_with_a_waiting_free_agent(helper: object) -> LiveAdvice:
    """Two starters, two bench players; the best free agent can't be added until
    waivers run, two others can be added now."""
    mine = [_rb("x", 12), _rb("y", 10), _rb("b1", 2), _rb("b2", 3)]
    free = [_rb("W", 30), _rb("N1", 20), _rb("N2", 18)]
    players = {p.player_id: p for p in (*mine, *free)}
    return advise(
        week=4,
        roster_positions=["RB", "RB", "BN", "BN"],
        roster=[p.player_id for p in mine],
        rostered=frozenset(p.player_id for p in mine),
        players=players,
        budget_left=100,
        projections_at=None,
        helper=helper,  # type: ignore[arg-type]
        addable={"W": Add.CLAIM, "N1": Add.NOW, "N2": Add.NOW},
        add_now_first=True,
    )


@pytest.mark.parametrize("helper", [None, SMALL_MOVES_HELPER])
def test_what_can_be_added_now_comes_first_and_nobody_is_added_or_dropped_twice(
    helper: object,
) -> None:
    moves = _claims_with_a_waiting_free_agent(helper).moves
    adds = [m.add.player_id for m in moves]
    drops = [m.drop.player_id for m in moves if m.drop is not None]
    # The best free agent can't be had until waivers run: he comes after both who can.
    assert adds[:2] == ["N1", "N2"]
    assert "W" in adds[2:]
    assert len(set(adds)) == len(adds)  # nobody added twice
    assert len(set(drops)) == len(drops)  # nobody dropped twice
    assert not set(adds) & set(drops)


def test_a_team_knocked_out_gets_no_live_week_even_after_games_have_started() -> None:
    week = replace(_full_week(), out=True)
    assert live_week(week, GAMES, MONDAY) is week
    assert live_week(week, None, MONDAY) is week
