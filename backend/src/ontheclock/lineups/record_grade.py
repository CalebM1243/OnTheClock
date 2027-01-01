"""How the swaps the lineup advice told a person to make turned out (issue #2142).

Every advised swap is graded, made or not: counting only those taken would be a lie. A
starter who couldn't play is advice too, but an easy call, so those are totalled apart
from the close ones. A player whose score isn't known leaves his swap ungraded, and said so.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from ontheclock.lineups.record import Advised

Verdict = Literal["right", "wrong", "level", "unknown"]


@dataclass(frozen=True)
class Graded:
    advised: Advised
    made: bool
    start_points: float | None
    sit_points: float | None
    """0 when the slot was empty."""
    difference: float | None
    verdict: Verdict


@dataclass(frozen=True)
class Totals:
    advised: int = 0
    right: int = 0
    wrong: int = 0
    level: int = 0
    unknown: int = 0
    made: int = 0
    points: float = 0.0
    """What the advised swaps gained together, made or not."""
    out_replaced: int = 0
    """Swaps for a starter who couldn't play: not in the counts above."""
    out_points: float = 0.0


def grade(
    swaps: Sequence[Advised], points: Mapping[str, float], starters: Collection[str]
) -> tuple[Graded, ...]:
    """``points`` and ``starters``: the finished week's."""
    lineup = tuple(starters)
    return tuple(_graded(swap, points, lineup) for swap in swaps)


def _graded(swap: Advised, points: Mapping[str, float], starters: tuple[str, ...]) -> Graded:
    start = points.get(swap.start.player_id)
    sit = 0.0 if swap.sit is None else points.get(swap.sit.player_id)
    difference = None if start is None or sit is None else round(start - sit, 2)
    verdict: Verdict = "unknown"
    if difference is not None:
        verdict = "right" if difference > 0 else "wrong" if difference < 0 else "level"
    return Graded(swap, swap.made(starters), start, sit, difference, verdict)


def totals(graded: Sequence[Graded]) -> Totals:
    close = [g for g in graded if not g.advised.out]
    out = [g for g in graded if g.advised.out]
    return Totals(
        advised=len(close),
        right=sum(g.verdict == "right" for g in close),
        wrong=sum(g.verdict == "wrong" for g in close),
        level=sum(g.verdict == "level" for g in close),
        unknown=sum(g.verdict == "unknown" for g in close),
        made=sum(g.made for g in close),
        points=round(sum(g.difference or 0.0 for g in close), 2),
        out_replaced=len(out),
        out_points=round(sum(g.difference or 0.0 for g in out), 2),
    )
