"""Correcting simulated availability odds against what really happened.

The simulation says "this player is still there at your next pick in 4% of runs". On
real drafts that came true about 10% of the time: low odds ran too low, high odds were
right. One cause is built into any simulation of independent picks. A room sometimes
just does not want a player (news the ADP has not caught up with, an injury, a bad
week), and he lasts far longer than the average room would let him. The pick models
learn the *average* chance a player is taken; averaged chances compounded over many
picks understate how often someone survives all of them.

The correction here does not try to model that. It is a lookup, fitted on drafts the
models never saw (and that are not the held-out test drafts either): for every level of
simulated odds, how often the player really was still there. It is forced to be
monotone (higher simulated odds never mean a lower corrected chance), so it cannot
reorder players, and it is stored with the model so that live odds get the same
correction that was tested.

What it cannot fix: it corrects the level of the odds, not who the model thinks is
likely to go. Two players the simulation gives the same odds get the same corrected
odds, with one exception.

**Players already far past their usual pick.** Being passed over is itself evidence
that this room does not want the player: on real drafts (2026-12-11, 13,870 points)
players 18 or more picks past their expected pick when the window opened were still
there 72% of the time where the corrected odds said 67%, while every other group was
within a point. So the lookup may carry further maps for players at least so many
picks late (:data:`LATE_FROM`), each fitted only on such players. A player gets the
map of the latest band he has reached, if that band had enough points to fit one,
else the next one down, else the general map. Within a band the map is still
monotone; between bands players can change order, which is the point.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Any, TypeGuard

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import isotonic_regression

Array = NDArray[np.float64]

MIN_POINTS = 2000
"""Fewer scored (player, window) points than this and no correction is fitted."""
MIN_LATE_POINTS = 1200
"""Fewer points than this in a band of late players and the band gets no map of its
own. Lower than :data:`MIN_POINTS` because late players are rare: 150 real drafts
gave the band from 36 picks late just under 2,000 points, so at 2,000 the band
with the largest miss (8 points) got no map at all. Not lower still, because a map
fitted on few points is itself wrong by several points: in simulation a band that
needs no map of its own gets one about 5.4 points off (root mean square) at 600
points, 3.7 at 1,200 and 3.0 at 2,000, flat below odds of 0.47, 0.38 and 0.33. A
band's own map is only worth having where its miss is larger than that."""
MIN_BIN = 200
"""Points behind each knot. With 200 the observed share in a bin is good to about
+-0.035 (one standard error), before the monotone fit pools neighbours."""
MAX_KNOTS = 64
LATE_FROM = (18.0, 36.0)
"""Where the bands of late players start: (first pick the window simulates) - (the
player's expected pick). 18 is where the real-draft miss began; 36 splits the band so
that the report shows whether the miss keeps growing."""
MAX_LATE_MAPS = 8
MAX_LATE = 10_000.0
_JUST_BELOW_ONE = 1.0 - 1e-9


@dataclass(frozen=True)
class AvailabilityCalibration:
    """A monotone map from simulated to corrected odds, as knots joined by lines.

    Below the first knot the map is flat (simulated odds of 0 mean "as rare as the
    rarest we measured", not "never"). A fitted map always sends an exact 1.0 to 1.0.
    """

    simulated: tuple[float, ...]
    """Knot positions: simulated odds, strictly increasing, within 0..1."""
    observed: tuple[float, ...]
    """What really happened at each knot: never decreasing, within 0..1."""
    points: int = 0
    """How many scored (player, window) points the fit used."""
    drafts: int = 0
    """How many drafts they came from."""
    late: tuple[tuple[float, AvailabilityCalibration], ...] = ()
    """Maps for players already late: ``(picks late from, map)`` in rising order. A
    late map has none of its own."""

    def __post_init__(self) -> None:
        x, y = self.simulated, self.observed
        if len(x) != len(y) or not 2 <= len(x) <= MAX_KNOTS:
            raise ValueError(f"a calibration needs 2 to {MAX_KNOTS} matching knots")
        if not all(_is_share(v) for v in (*x, *y)):
            raise ValueError("calibration knots must be numbers from 0 to 1")
        if any(b <= a for a, b in pairwise(x)):
            raise ValueError("calibration knots must be strictly increasing")
        if any(b < a for a, b in pairwise(y)):
            raise ValueError("a calibration must never decrease")
        if not all(_is_count(v) for v in (self.points, self.drafts)):
            raise ValueError("points and drafts must be whole numbers >= 0")
        if len(self.late) > MAX_LATE_MAPS:
            raise ValueError(f"a calibration has at most {MAX_LATE_MAPS} maps for late players")
        starts = [start for start, _ in self.late]
        if not all(_is_late(start) for start in starts):
            raise ValueError(f"a late map must start from 0 to {MAX_LATE:g} picks late")
        if any(b <= a for a, b in pairwise(starts)):
            raise ValueError("late maps must be in rising order of where they start")
        if any(inner.late for _, inner in self.late):
            raise ValueError("a map for late players cannot hold late maps of its own")

    def apply(self, p: Array, late: Array | None = None) -> Array:
        """Corrected odds for simulated odds ``p`` (any shape).

        ``late``, of ``p``'s shape, is how many picks past his expected pick each
        player is when the window opens. Without it, or without late maps, every
        player gets the general map."""
        clipped = np.clip(np.asarray(p, dtype=np.float64), 0.0, 1.0)
        out = np.asarray(np.interp(clipped, self.simulated, self.observed))
        if late is None or not self.late:
            return out
        how_late = np.asarray(late, dtype=np.float64)
        if how_late.shape != clipped.shape:
            raise ValueError("late must have the shape of the odds")
        out = np.array(out, dtype=np.float64)
        for start, inner in self.late:  # rising, so the latest band reached wins
            reached = how_late >= start  # False for NaN: an unknown delay is not late
            if np.any(reached):
                out[reached] = np.interp(clipped[reached], inner.simulated, inner.observed)
        return out

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "simulated": list(self.simulated),
            "observed": list(self.observed),
            "points": self.points,
            "drafts": self.drafts,
        }
        if self.late:
            out["late"] = [{"from": start, **inner.to_dict()} for start, inner in self.late]
        return out

    @classmethod
    def from_dict(cls, data: object) -> AvailabilityCalibration:
        """From a model file. Anything that is not a valid calibration raises
        ``ValueError``: wrong odds are worse than no odds, so a damaged file must not
        load as "no correction"."""
        if not isinstance(data, Mapping):
            raise ValueError("a calibration must be an object")
        x, y = data.get("simulated"), data.get("observed")
        if not isinstance(x, list) or not isinstance(y, list):
            raise ValueError("a calibration needs lists of knots")
        if not all(_is_share(v) for v in (*x, *y)):
            raise ValueError("calibration knots must be numbers from 0 to 1")
        points, drafts = data.get("points", 0), data.get("drafts", 0)
        if not _is_count(points) or not _is_count(drafts):
            raise ValueError("points and drafts must be whole numbers >= 0")
        listed = data.get("late", [])
        if not isinstance(listed, list) or len(listed) > MAX_LATE_MAPS:
            raise ValueError(f"late maps must be a list of at most {MAX_LATE_MAPS}")
        late: list[tuple[float, AvailabilityCalibration]] = []
        for one in listed:
            if not isinstance(one, Mapping) or "late" in one:
                raise ValueError("a late map must be an object without late maps of its own")
            start = one.get("from")
            if not _is_late(start):
                raise ValueError(f"a late map must start from 0 to {MAX_LATE:g} picks late")
            late.append((float(start), cls.from_dict(one)))
        return cls(
            simulated=tuple(float(v) for v in x),
            observed=tuple(float(v) for v in y),
            points=points,
            drafts=drafts,
            late=tuple(late),
        )


def _is_share(value: object) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0.0 <= value <= 1.0
    )


def _is_late(value: object) -> TypeGuard[float]:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0.0 <= value <= MAX_LATE
    )


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


Bins = Sequence[tuple[float, float, int]]


def fit_calibration(
    bins: Bins,
    *,
    drafts: int = 0,
    min_points: int = MIN_POINTS,
    min_bin: int = MIN_BIN,
    late_bins: Mapping[float, Bins] | None = None,
    min_late_points: int = MIN_LATE_POINTS,
) -> AvailabilityCalibration | None:
    """Fit the general map from ``bins`` (every scored point) and, from
    ``late_bins``, one more for each band of late players that has
    ``min_late_points`` of its own. ``late_bins`` maps where a band starts to the
    bins of the points in that band alone (see :func:`fit_map` for what bins are). ``None`` when the
    general map cannot be fitted: late maps do not stand without it."""
    general = fit_map(bins, drafts=drafts, min_points=min_points, min_bin=min_bin)
    if general is None or not late_bins:
        return general
    late = [
        (float(start), fitted)
        for start in sorted(late_bins)
        if (
            fitted := fit_map(
                late_bins[start], drafts=drafts, min_points=min_late_points, min_bin=min_bin
            )
        )
        is not None
    ]
    return replace(general, late=tuple(late))


def fit_map(
    bins: Bins,
    *,
    drafts: int = 0,
    min_points: int = MIN_POINTS,
    min_bin: int = MIN_BIN,
) -> AvailabilityCalibration | None:
    """Fit one map from binned results.

    ``bins`` are ``(mean simulated odds, share really available, count)`` in order of
    simulated odds (empty bins are skipped), as :func:`ontheclock.prediction.evaluate.
    evaluate` collects them. Neighbouring bins are merged until each holds ``min_bin``
    points, then the observed shares are made monotone by weighted isotonic regression
    (the least-squares monotone fit).

    Returns ``None``, meaning "leave the odds alone", with fewer than ``min_points``
    points or fewer than two usable bins: a correction fitted on a handful of drafts
    would be noise.
    """
    if min_points < 1 or min_bin < 1:
        raise ValueError("min_points and min_bin must be >= 1")
    rows = [(float(x), float(y), int(n)) for x, y, n in bins if n > 0]
    if any(not (_is_share(x) and _is_share(y)) for x, y, _ in rows):
        raise ValueError("binned odds must be from 0 to 1")
    if any(b[0] < a[0] for a, b in pairwise(rows)):
        raise ValueError("bins must be in order of simulated odds")
    total = sum(n for _, _, n in rows)
    if total < min_points:
        return None

    # Merge neighbours until every group has enough points. A short tail joins the
    # group before it.
    groups: list[list[float]] = []  # [sum of x, sum of y, count]
    for x, y, n in rows:
        if groups and groups[-1][2] < min_bin:
            groups[-1][0] += x * n
            groups[-1][1] += y * n
            groups[-1][2] += n
        else:
            groups.append([x * n, y * n, float(n)])
    if len(groups) > 1 and groups[-1][2] < min_bin:
        tail = groups.pop()
        for i in range(3):
            groups[-1][i] += tail[i]
    while len(groups) > MAX_KNOTS - 1:  # leave room for the knot at 1.0
        smallest = min(range(len(groups) - 1), key=lambda i: groups[i][2] + groups[i + 1][2])
        for i in range(3):
            groups[smallest][i] += groups[smallest + 1][i]
        del groups[smallest + 1]

    weights = np.array([g[2] for g in groups])
    xs = np.array([g[0] for g in groups]) / weights
    ys = np.array([g[1] for g in groups]) / weights
    fitted = np.clip(isotonic_regression(ys, weights=weights, increasing=True).x, 0.0, 1.0)

    knots: list[tuple[float, float]] = []
    for x, y in zip(xs.tolist(), fitted.tolist(), strict=True):
        x = min(x, _JUST_BELOW_ONE)
        if knots and x <= knots[-1][0]:  # two groups with the same mean odds
            continue
        knots.append((x, y))
    # Never taken in any run stays "available": most of the board is players nobody
    # is near taking, and the fit (made on the best players left) must not shave
    # every one of them.
    knots.append((1.0, 1.0))
    return AvailabilityCalibration(
        simulated=tuple(x for x, _ in knots),
        observed=tuple(y for _, y in knots),
        points=total,
        drafts=drafts,
    )


def late_bands(
    late_bins: Mapping[float, Bins], fitted: AvailabilityCalibration | None
) -> list[dict[str, float | int | bool]]:
    """For a report: each band of late players, how many points it had to fit on and
    whether it got a map. A band without one is corrected by the band before it (or
    the general map), which is how a miss can stay after a correction "for late
    players" was fitted, and nobody sees why unless this is printed."""
    have = {start for start, _ in fitted.late} if fitted is not None else set()
    return [
        {
            "from": float(start),
            "points": sum(int(n) for _, _, n in late_bins[start]),
            "fitted": float(start) in have,
        }
        for start in sorted(late_bins)
    ]


__all__ = [
    "LATE_FROM",
    "MIN_BIN",
    "MIN_LATE_POINTS",
    "MIN_POINTS",
    "AvailabilityCalibration",
    "fit_calibration",
    "fit_map",
    "late_bands",
]
