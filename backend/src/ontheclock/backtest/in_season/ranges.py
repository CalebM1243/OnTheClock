"""Estimates and their spread when leagues and, separately, players are resampled: the
same few hundred players decide every league of a season, so leagues alone give ranges
far too narrow."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

DRAWS = 2000
SEED = 0
POWER_SDS = 2.8
"""An effect this many spreads large shows four times in five, at 95%."""
Z = 1.96

Floats = NDArray[np.float64]


@dataclass(frozen=True)
class Estimate:
    value: float
    low: float
    high: float
    spread: float
    """Standard deviation of the draws."""

    @property
    def smallest_effect(self) -> float:
        return POWER_SDS * self.spread

    def chance_above(self, line: float) -> float:
        """Chance a season like this one puts the whole range above ``line``."""
        if not self.spread:
            return float(self.value > line)
        return _normal((self.value - line) / self.spread - Z)

    def text(self, digits: int = 2) -> str:
        return (
            f"{self.value:+.{digits}f} [{self.low:+.{digits}f}, {self.high:+.{digits}f}]"
            f" spread {self.spread:.{digits}f}"
        )


NOTHING = Estimate(math.nan, math.nan, math.nan, math.nan)
"""No rows to estimate from."""


def _normal(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def estimate(value: float, draws: Floats | None) -> Estimate:
    if math.isnan(value):
        return NOTHING
    if draws is None:
        return Estimate(value, value, value, 0.0)
    low, high = np.percentile(draws, [2.5, 97.5])
    return Estimate(value, float(low), float(high), float(np.std(draws)))


PRODUCT, MEAN = "product", "mean"
"""How a row's players weigh it in a draw: each player's weight multiplied in, or the mean
of them. The product is right where the same players come up again and again (real trades,
about four a league). Where nearly every row has its own league and its own pair of players
(question 2: one idea a league), it counts the same one-off luck three times over and prints
a spread about twice the real one (issue #1867); the mean prints about 1.05 times it."""


def resampled(
    leagues: Sequence[str],
    players: Sequence[tuple[str, ...]],
    statistic: Callable[[Floats], float],
    *,
    weigh: str = PRODUCT,
) -> Estimate:
    """``statistic`` of rows weighted by 1, and over draws that weigh each row by how
    often its league came up times a random weight of each of its ``players``
    (``weigh``: :data:`PRODUCT`, or :data:`MEAN` for the mean of the players' weights).
    Both read the same random numbers, so the default is as it was, draw for draw."""
    if weigh not in (PRODUCT, MEAN):
        raise ValueError(f"weigh: {weigh!r}")
    if not leagues:
        return NOTHING
    _, league = np.unique(np.array(leagues), return_inverse=True)
    names, flat = np.unique(np.array([p for row in players for p in row]), return_inverse=True)
    columns = flat.reshape(len(leagues), -1)
    count = int(league.max()) + 1
    rng = np.random.default_rng(SEED)
    draws = np.empty(DRAWS)
    for i in range(DRAWS):
        weight = rng.multinomial(count, np.full(count, 1.0 / count))[league].astype(float)
        player = rng.exponential(size=len(names))
        of_row = player[columns]
        weight *= of_row.prod(axis=1) if weigh == PRODUCT else of_row.mean(axis=1)
        draws[i] = statistic(weight)
    return estimate(statistic(np.ones(len(leagues))), draws[np.isfinite(draws)])


def mean(values: Floats) -> Callable[[Floats], float]:
    return lambda w: _ratio(w @ values, w.sum())


def slope(forecast: Floats, real: Floats) -> Callable[[Floats], float]:
    """Least squares through 0: how much of each forecast point came true."""
    return lambda w: _ratio((w * forecast) @ real, (w * forecast) @ forecast)


def strength(z: Floats, right: Floats) -> Callable[[Floats], float]:
    """The one number ``b`` for which "the favoured side wins with chance
    ``1 / (1 + exp(-b z))``" fits best: 1 is honest, below 1 too sure."""

    def fit(w: Floats) -> float:
        b = 1.0
        for _ in range(25):
            p = 1.0 / (1.0 + np.exp(-b * z))
            curve = (w * p * (1.0 - p) * z) @ z
            if not curve > 0:
                return math.nan
            step = float((w * (right - p)) @ z / curve)
            b = min(50.0, max(-50.0, b + step))
            if abs(step) < 1e-6:
                break
        return b

    return fit


def _ratio(top: Any, bottom: Any) -> float:
    return float(top / bottom) if bottom else math.nan
