"""Guillotine (Knockout) leagues: the chance a lineup is not the week's lowest score
(docs/LINEUP.md). Pure: no I/O.

Each team's score is the bell curve ``lineups/odds.py`` already uses for win odds. A
team is lowest with the chance that every other living team beats its score, averaged
over 4,000 evenly spaced points of that team's own curve. Nothing is random, so the same
input always gives the same answer, and two teams give the ordinary win chance.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray
from scipy.special import ndtr, ndtri

from ontheclock.lineups.odds import Spread

DRAWS = 4000
_Z = ndtri((np.arange(DRAWS) + 0.5) / DRAWS)
"""Evenly likely points of a standard bell curve."""
_NO_SPREAD = 1e-6
"""The standard deviation of a score that can't vary (nobody set to play), so that equal
ones split the risk evenly."""
MAX_VARIANCE_PER_POINT = 10.0
"""A player's variance here is at most this times his projection. Without it, a player
projected a fraction of a point adds so much spread that starting him could read as worse
than an empty seat. Only players projected a few points or less are affected."""


def capped(spread: Spread) -> Spread:
    return Spread(spread.mean, min(spread.variance, MAX_VARIANCE_PER_POINT * spread.mean))


def _scores(team: Spread) -> NDArray[np.float64]:
    return team.mean + max(math.sqrt(team.variance), _NO_SPREAD) * _Z


def _all_beat(scores: NDArray[np.float64], others: Sequence[Spread]) -> float:
    """The average, over ``scores``, of the chance every team of ``others`` beats it."""
    chance = np.ones_like(scores)
    for other in others:
        chance *= ndtr((other.mean - scores) / max(math.sqrt(other.variance), _NO_SPREAD))
    return float(chance.mean())


def out_chances(teams: Sequence[Spread]) -> list[float]:
    """Each team's chance of being the lowest (they add up to 1); one team alone can't
    be knocked out."""
    if len(teams) < 2:
        return [0.0] * len(teams)
    return [_all_beat(_scores(team), [*teams[:i], *teams[i + 1 :]]) for i, team in enumerate(teams)]


class Survival:
    """My chance of not being the lowest against the other living teams. Answers are
    remembered, since the swap search asks about the same lineups many times."""

    def __init__(self, rivals: Sequence[Spread]) -> None:
        self._rivals = tuple(rivals)
        self._seen: dict[Spread, float] = {}

    def chance(self, mine: Spread) -> float:
        found = self._seen.get(mine)
        if found is None:
            out = _all_beat(_scores(mine), self._rivals) if self._rivals else 0.0
            found = self._seen[mine] = min(1.0, max(0.0, 1.0 - out))
        return found
