"""The chance one lineup outscores another (docs/LINEUP.md). Pure: no I/O.

Each player's score is taken to have the mean ``m`` (his projected points) and a spread
that grows with it, fitted on 2020-2024 weekly expert ranks and real results. A team's
score is the sum of its players'; two teams' margin is taken as a bell curve. Teammate
links were measured and add nothing, so players count as independent.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ontheclock.domain.enums import Position

SPREAD: Mapping[Position, tuple[float, float]] = {
    Position.QB: (50.0, 0.6),
    Position.RB: (3.6, 4.4),
    Position.WR: (6.7, 3.9),
    Position.TE: (0.0, 4.5),
    Position.K: (22.0, 0.0),
    Position.DEF: (11.3, 3.3),
}
"""Position -> (a, b) of a player's variance ``a + b * m``. Others count as WR."""
MIN_VARIANCE = 2.0
Z_LOW = -1.2816
Z_HIGH = 1.2816
"""The 10th and 90th percentile of a normal curve."""
MIN_SHAPE = 0.4
SYMMETRIC = frozenset({Position.QB, Position.K})


@dataclass(frozen=True)
class Spread:
    """A score's expected points and variance (of a player, or of a lineup's sum)."""

    mean: float
    variance: float


def _mean(points: float) -> float:
    return max(points, 0.0) if math.isfinite(points) else 0.0


def player_spread(position: Position | None, points: float) -> Spread:
    """``points`` below 0 (or not a number) count as 0; a player projected 0 doesn't
    play, so he has no spread."""
    mean = _mean(points)
    if mean == 0.0:
        return Spread(0.0, 0.0)
    a, b = SPREAD.get(position or Position.WR, SPREAD[Position.WR])
    return Spread(mean, max(MIN_VARIANCE, a + b * mean))


def doubtful_spread(position: Position | None, points: float, plays: float) -> Spread:
    """A player who plays with chance ``plays`` and is worth ``points`` on average, not
    playing counted as 0."""
    if not 0.0 < plays < 1.0:
        return player_spread(position, points)
    active = player_spread(position, _mean(points) / plays)
    return Spread(
        plays * active.mean, plays * active.variance + plays * (1.0 - plays) * active.mean**2
    )


def total(spreads: Iterable[Spread]) -> Spread:
    items = list(spreads)
    return Spread(math.fsum(s.mean for s in items), math.fsum(s.variance for s in items))


def win_chance(mine: Spread, theirs: Spread) -> float:
    margin = mine.mean - theirs.mean
    variance = mine.variance + theirs.variance
    if variance <= 0.0:
        return 0.5 if margin == 0.0 else float(margin > 0.0)
    return 0.5 * (1.0 + math.erf(margin / math.sqrt(2.0 * variance)))


def likely_range(position: Position | None, points: float) -> tuple[float, float]:
    """The 10th and 90th percentile of a player's score."""
    return spread_range(position, player_spread(position, points))


def spread_range(position: Position | None, spread: Spread) -> tuple[float, float]:
    """The 10th and 90th percentile of a score with this mean and variance. Quarterbacks
    and kickers score close to a bell curve; the others' scores lean low with a long
    upside (a gamma curve, by the Wilson-Hilferty formula)."""
    mean, sd = spread.mean, math.sqrt(spread.variance)
    if mean == 0.0:
        return 0.0, 0.0
    if sd == 0.0:
        return mean, mean
    if position in SYMMETRIC:
        return mean + Z_LOW * sd, mean + Z_HIGH * sd
    shape = max((mean / sd) ** 2, MIN_SHAPE)

    def at(z: float) -> float:
        root = 1.0 - 1.0 / (9.0 * shape) + z / (3.0 * math.sqrt(shape))
        return mean * max(root, 0.0) ** 3

    return at(Z_LOW), at(Z_HIGH)
