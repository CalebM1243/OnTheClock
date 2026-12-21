"""Paired comparison statistics: a clustered bootstrap and a win count.

Players on one team in one season share a coach, offense and luck, so their errors are
not independent; resampling whole (season, team) clusters keeps that dependence and gives
honest intervals.
"""

from __future__ import annotations

import math
from collections.abc import Hashable, Sequence
from dataclasses import dataclass

import numpy as np

MAX_RESAMPLES = 100_000
_CHUNK_CELLS = 4_000_000


@dataclass(frozen=True)
class Estimate:
    mean: float
    low: float
    high: float
    n: int
    clusters: int

    @property
    def excludes_zero(self) -> bool:
        return self.low > 0 or self.high < 0


def cluster_mean_ci(
    values: Sequence[float],
    clusters: Sequence[Hashable],
    *,
    resamples: int = 2000,
    seed: int = 0,
    level: float = 0.95,
) -> Estimate:
    """The mean of ``values`` with a percentile bootstrap interval that resamples whole
    clusters (the interval is NaN with fewer than two clusters)."""
    if len(values) != len(clusters):
        raise ValueError("values and clusters must be the same length")
    if not values:
        raise ValueError("no values")
    if not 0 < level < 1:
        raise ValueError("level must be in (0, 1)")
    if not 1 <= resamples <= MAX_RESAMPLES:
        raise ValueError(f"resamples must be between 1 and {MAX_RESAMPLES}")
    index: dict[Hashable, int] = {}
    ids = np.fromiter((index.setdefault(c, len(index)) for c in clusters), dtype=np.int64)
    data = np.asarray(values, dtype=np.float64)
    sums = np.bincount(ids, weights=data, minlength=len(index))
    counts = np.bincount(ids, minlength=len(index)).astype(np.float64)
    mean = float(data.mean())
    if len(index) < 2:
        return Estimate(mean, math.nan, math.nan, len(values), len(index))
    rng = np.random.default_rng(seed)
    step = max(1, _CHUNK_CELLS // len(index))  # bounded memory whatever the resamples
    parts = []
    for start in range(0, resamples, step):
        draw = rng.integers(0, len(index), size=(min(step, resamples - start), len(index)))
        parts.append(sums[draw].sum(axis=1) / counts[draw].sum(axis=1))
    means = np.concatenate(parts)
    tail = (1 - level) / 2 * 100
    low, high = np.percentile(means, [tail, 100 - tail])
    return Estimate(mean, float(low), float(high), len(values), len(index))


def spearman(a: Sequence[float], b: Sequence[float]) -> float:
    """Rank correlation with average ranks for ties (NaN when either side is constant)."""
    if len(a) != len(b):
        raise ValueError("a and b must be the same length")
    if len(a) < 2:
        return math.nan
    ra, rb = _ranks(np.asarray(a, dtype=np.float64)), _ranks(np.asarray(b, dtype=np.float64))
    if ra.std() == 0 or rb.std() == 0:
        return math.nan
    return float(np.corrcoef(ra, rb)[0, 1])


def _ranks(x: np.ndarray) -> np.ndarray:
    order = np.argsort(x, kind="stable")
    ranks = np.empty(len(x), dtype=np.float64)
    ranks[order] = np.arange(len(x), dtype=np.float64)
    # average the ranks of tied values
    sorted_x = x[order]
    start = 0
    for end in range(1, len(x) + 1):
        if end == len(x) or sorted_x[end] != sorted_x[start]:
            ranks[order[start:end]] = (start + end - 1) / 2
            start = end
    return ranks
