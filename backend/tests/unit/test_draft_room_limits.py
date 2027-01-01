"""How many more of a limited position a team may still draft (``recommend.limits``)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

from ontheclock.domain.enums import Position
from ontheclock.engine.state import RosterEntry, TeamState
from ontheclock.prediction.live import AvailabilityReport
from ontheclock.recommend.limits import room_left
from tests.factories import make_player

QB, RB = Position.QB, Position.RB


def team(manager_id: str, *players: Position | None, kept: tuple[Position, ...] = ()) -> TeamState:
    entries = [
        RosterEntry(player=make_player(f"{manager_id}-{n}", position), pick_no=n)
        for n, position in enumerate(players, 1)
    ]
    entries += [
        RosterEntry(player=make_player(f"{manager_id}-k{n}", position), is_keeper=True)
        for n, position in enumerate(kept, 1)
    ]
    return TeamState(
        manager_id=manager_id,
        entries=tuple(entries),
        position_counts={},
        open_slots={},
        open_starters=0,
        roster_spots_left=0,
    )


def test_what_is_left_is_the_limit_less_what_the_team_has_drafted() -> None:
    me, other = team("me", QB, RB, RB), team("other", RB)

    assert room_left([me, other], me, {QB: 2, RB: 4}, None) == {QB: 1, RB: 2}


def test_kept_players_and_players_of_no_position_do_not_count() -> None:
    me = team("me", None, kept=(QB, QB))

    assert room_left([me], me, {QB: 2}, None) == {QB: 2}


def test_a_limit_any_team_has_gone_past_is_dropped_for_everyone() -> None:
    me, other = team("me", QB), team("other", QB, QB, QB)

    assert room_left([me, other], me, {QB: 2, RB: 4}, None) == {RB: 4}


def test_a_team_exactly_at_a_limit_keeps_the_limit() -> None:
    me = team("me", QB, QB)

    assert room_left([me], me, {QB: 2}, None) == {QB: 0}


def test_the_predictions_limits_are_used_when_there_is_a_prediction() -> None:
    me = team("me", QB)
    report = cast(AvailabilityReport, SimpleNamespace(position_limits={QB: 3}))

    assert room_left([me], me, {QB: 1}, report) == {QB: 2}


def test_no_limits_means_nothing_is_held_back() -> None:
    me = team("me", QB)

    assert room_left([me], me, {}, None) == {}
