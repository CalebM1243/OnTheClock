"""What a suggested move must respect besides its points (docs/WAIVERS.md, "Who is
never dropped" and "Position limits")."""

from __future__ import annotations

from collections.abc import Collection, Mapping

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.replay import SeatView

VALUED = frozenset({Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF})
"""The positions our projections cover. In a league that starts defensive players, one
at any other position, or whose position we don't know, counts as 0 points, which says
nothing about him: he is never offered as a drop, and keeps his roster spot."""
IDP_SLOTS = frozenset({RosterSlot.DL, RosterSlot.LB, RosterSlot.DB, RosterSlot.IDP_FLEX})


def position_of(view: SeatView, player: str) -> Position | None:
    return view.positions.get(player) or view.unseated.get(player)


def may_drop(seats: Collection[RosterSlot], position: Position | None) -> bool:
    """Where no slot starts a defensive player, one is worth nothing to the team, so
    anyone may be dropped."""
    return IDP_SLOTS.isdisjoint(seats) or position in VALUED


def droppable(view: SeatView, player: str) -> bool:
    return may_drop(view.seats, position_of(view, player))


def over_limit(view: SeatView, roster: Collection[str], add: str, drop: str | None) -> int | None:
    """The league's limit at ``add``'s position when ``roster`` would hold more than it
    after adding him and dropping ``drop``; else ``None``."""
    position = position_of(view, add)
    limit = None if position is None else view.position_limits.get(position)
    if limit is None:
        return None
    held = sum(1 for p in roster if p != drop and position_of(view, p) is position)
    return limit if held + 1 > limit else None


def position_limits(settings: Mapping[str, float]) -> dict[Position, int]:
    """A Sleeper league's ``position_limit_*`` settings; 0 or missing is no limit."""
    limits = {}
    for position in Position:
        value = settings.get(f"position_limit_{position.value.lower()}")
        if value is not None and value >= 1:
            limits[position] = int(value)
    return limits
