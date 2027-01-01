"""What waiting costs at each position: the best player still there at one turn, against
the best to expect at the turn after.

Display only: nothing here changes the advice, a value or an order.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable

from ontheclock.domain.enums import Position
from ontheclock.domain.models import DomainModel
from ontheclock.recommend.picks import expected_best

LAST_PICKS = 3
"""Kickers and defenses get a row only when the team has this many picks or fewer."""


class PositionWait(DomainModel):
    position: Position
    now: float
    """Points of the best one to expect at the turn the table starts from: the best
    still there when the team is on the clock."""
    later: float
    """Points of the best one to expect at the turn after that."""
    have: int = 0
    """How many of the position the team holds."""
    spots: int = 0
    """Starting spots for this position alone (a flex spot is not counted)."""
    full: bool = False
    """True when no open starting spot can take another one."""


def position_waits(
    players: Iterable[tuple[Position | None, float, float, float]],
    positions: Collection[Position],
) -> list[tuple[Position, float, float]]:
    """``(position, now, later)`` for each of ``positions`` that has a player left.

    ``players``: position, points, the chance he is there at the first turn and the
    chance he is there at the one after. Each column is the expected best of those
    still there (:func:`~ontheclock.recommend.picks.expected_best`)."""
    first: dict[Position, list[tuple[float, float]]] = {}
    second: dict[Position, list[tuple[float, float]]] = {}
    for position, points, sooner, later in players:
        if position is not None and position in positions:
            first.setdefault(position, []).append((points, sooner))
            second.setdefault(position, []).append((points, later))
    return [
        (position, expected_best(pairs)[0], expected_best(second[position])[0])
        for position, pairs in first.items()
    ]
