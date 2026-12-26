"""What a waiver move's row says beside its gain: how many weeks the gain counts, and the
empty starting spot it fills (issue #1473). A module of its own: January's test loads
:mod:`ontheclock.waivers.live`, whose classes stay as they are."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, fields

from ontheclock.domain.enums import Position
from ontheclock.waivers.live import LiveMove
from ontheclock.waivers.replay import SeatView


@dataclass(frozen=True)
class CountedMove(LiveMove):
    weeks: int = 1
    """How many weeks ``gain`` counts, this one among them."""
    fills: Position | None = None
    """The position with a starting spot of its own that nobody on the roster plays, until
    this move."""


def counted(moves: Sequence[LiveMove], view: SeatView, horizon: int) -> tuple[CountedMove, ...]:
    """``moves``, each made after those above it, with their weeks and the spot they fill."""
    weeks = max(1, len(view.remaining[:horizon]))
    own = {seat.value for seat in view.seats}
    roster = set(view.roster)
    out: list[CountedMove] = []
    for move in moves:
        position = move.add.position
        empty = (
            position is not None
            and position.value in own
            # One of an unknown position may play there.
            and not {view.positions.get(p) for p in roster} & {None, position}
        )
        same = {f.name: getattr(move, f.name) for f in fields(LiveMove)}
        out.append(CountedMove(**same, weeks=weeks, fills=position if empty else None))
        roster.add(move.add.player_id)
        roster -= {p.player_id for p in (move.drop, move.to_ir) if p is not None}
    return tuple(out)
