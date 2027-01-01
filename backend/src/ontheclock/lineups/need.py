"""What a side still needs to win once one player is left, and how often he has done it
(issue #2873). Counts of games already played; nothing here is a forecast. Pure."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

_CLOSE = 1e-6


def step(scores: Iterable[float]) -> float:
    """The smallest step a league's scores move in: 0.01 where any score has hundredths,
    else 0.1."""
    hundredths = any(abs(value * 10 - round(value * 10)) > _CLOSE for value in scores)
    return 0.01 if hundredths else 0.1


def at_least(
    mine: float, theirs: float, scored: float, smallest: float, ours: bool
) -> float | None:
    """What the one player left must have scored by the end for his side to be ahead.
    ``ours``: he is on my side. ``None`` when his side is ahead already."""
    behind = theirs - mine if ours else mine - theirs
    if behind < -_CLOSE:
        return None
    return round(scored + max(behind, 0.0) + smallest, 2)


def reached(points: Sequence[float], target: float) -> int:
    """In how many of the games he scored ``target`` or more."""
    return sum(value >= target - _CLOSE for value in points)
