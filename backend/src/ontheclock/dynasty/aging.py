"""Age curves: how a player's season points change from one season to the next.

**What is measured.** For every pair of seasons (t, t+1), the players who were
fantasy-relevant in the season *before* (t-1: the top players of their position by
points) are followed, and their points in t+1 are compared with their points in t.
Choosing them on t-1 rather than on t keeps a lucky (or unlucky) season t from making
t+1 look like a fall (or a rise): neither season compared was used to choose them. A
player who stops playing scores 0 in t+1 and stays in, so retirements and lost jobs are
part of the curve, which is what a dynasty team lives with.

**The curve.** By position, the ratio of total points in t+1 to total points in t is
taken per whole year of age (age on September 1 of season t) and a two-piece line is
fitted to the log of those ratios, weighted by the points behind each: one slope up to
the position's peak age and one after it, the peak chosen to fit best. Several seasons
ahead are the one-season multipliers chained, the player a year older each time.

**Time-safety.** :func:`fit_curves` takes the last season it may look at
(``until``); a backtest of a draft before season S fits on seasons up to S-1 only.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

from ontheclock.adapters.sleeper.projections import STAT_ROWS

POSITIONS: tuple[str, ...] = ("QB", "RB", "WR", "TE")
TOP_PER_POSITION: Mapping[str, int] = {"QB": 24, "RB": 48, "WR": 60, "TE": 24}
"""Who counts as fantasy-relevant in a season: about two starters' worth per team in a
12-team league."""
YOUNGEST = 21
OLDEST = 36
"""Ages outside this range are counted as the nearest end (too few players to fit)."""
PEAKS: tuple[float, ...] = tuple(x / 2 for x in range(2 * YOUNGEST, 2 * 33 + 1))
MIN_SIDE = 3
"""A slope on either side of the peak needs at least this many ages behind it."""
MIN_CELL_POINTS = 200.0
"""An age with fewer base points than this in a position is left out of the fit."""
MAX_FILE_BYTES = 50_000_000
SPREAD_GAPS = 5
"""Seasons ahead pooled to measure how far forecasts miss."""
MIN_SPREAD_PAIRS = 30


@dataclass(frozen=True, slots=True)
class PlayerSeason:
    position: str
    points: float
    games: float = 0.0


Seasons = Mapping[int, Mapping[str, PlayerSeason]]
"""Season -> player id -> what the player did."""


@dataclass(frozen=True, slots=True)
class Curve:
    """One position's one-season multiplier: ``exp(level + slope x distance)`` with the
    slope ``rise`` before the peak and ``fall`` after it."""

    peak: float
    level: float
    rise: float
    fall: float

    def one_season(self, age: float) -> float:
        """The multiplier at ``age``; ages outside the fitted range count as its ends,
        so a slope is never carried past the players it was measured on."""
        distance = min(max(age, YOUNGEST), OLDEST) - self.peak
        slope = self.rise if distance < 0 else self.fall
        return math.exp(self.level + slope * distance)

    def ahead(self, age: float, seasons: int) -> float:
        """Multiplier from this season's points to the points ``seasons`` later."""
        if seasons < 0:
            raise ValueError("seasons must be >= 0")
        product = 1.0
        for step in range(seasons):
            product *= self.one_season(age + step)
        return product


FLAT = Curve(peak=27.0, level=0.0, rise=0.0, fall=0.0)


@dataclass(frozen=True, slots=True)
class Pair:
    """One followed player: points in season t, points ``gap`` seasons later."""

    position: str
    age: float
    base: float
    later: float
    player_id: str = ""
    season: int = 0
    """Season t; the later points are from ``season + gap``."""


@dataclass(frozen=True)
class AgeCurves:
    curves: Mapping[str, Curve]
    until: int
    """The last season the fit looked at."""
    pairs: int
    """How many followed players the fit used."""
    cells: Mapping[str, Mapping[int, tuple[float, float, float]]] = field(default_factory=dict)
    """Position -> whole age -> (base points, points a season later, mean age): the
    raw ratios."""
    spread: Mapping[str, float] = field(default_factory=dict)
    """Position -> how far, in points (root mean square), a season 1 to
    :data:`SPREAD_GAPS` years ahead ends from what the curve says, on the seasons the
    fit saw. A position missing here has no spread (the forecast is taken as sure)."""

    def ahead(self, position: str, age: float, seasons: int) -> float:
        return self.curves.get(position, FLAT).ahead(age, seasons)


def age_on(birth: date, season: int) -> float:
    """Age in years on September 1 of ``season`` (about when the season starts)."""
    return (date(season, 9, 1) - birth).days / 365.25


def relevant(season: Mapping[str, PlayerSeason], top: Mapping[str, int]) -> dict[str, str]:
    """Player id -> position for the top scorers of each position."""
    by_position: dict[str, list[tuple[float, str]]] = defaultdict(list)
    for player_id, row in season.items():
        if row.position in top:
            by_position[row.position].append((row.points, player_id))
    chosen: dict[str, str] = {}
    for position, rows in by_position.items():
        rows.sort(key=lambda r: (-r[0], r[1]))
        chosen.update((player_id, position) for _, player_id in rows[: top[position]])
    return chosen


def follow(
    seasons: Seasons,
    births: Mapping[str, date],
    *,
    first: int,
    last: int,
    gap: int = 1,
    top: Mapping[str, int] = TOP_PER_POSITION,
) -> list[Pair]:
    """Players relevant in t-1, their points in t and in t+gap, for t from ``first`` to
    ``last`` (seasons missing on either side are skipped)."""
    if gap < 1:
        raise ValueError("gap must be >= 1")
    pairs: list[Pair] = []
    for t in range(first, last + 1):
        before, now, later = seasons.get(t - 1), seasons.get(t), seasons.get(t + gap)
        if before is None or now is None or later is None:
            continue
        for player_id, position in relevant(before, top).items():
            birth = births.get(player_id)
            row = now.get(player_id)
            if birth is None or row is None or row.points <= 0:
                continue
            after = later.get(player_id)
            pairs.append(
                Pair(
                    position,
                    age_on(birth, t),
                    row.points,
                    0.0 if after is None else after.points,
                    player_id,
                    t,
                )
            )
    return pairs


def _cells(pairs: Sequence[Pair]) -> dict[str, dict[int, tuple[float, float, float]]]:
    cells: dict[str, dict[int, list[float]]] = defaultdict(
        lambda: defaultdict(lambda: [0.0, 0.0, 0.0])
    )
    for pair in pairs:
        age = min(max(int(pair.age), YOUNGEST), OLDEST)
        cell = cells[pair.position][age]
        cell[0] += pair.base
        cell[1] += pair.later
        cell[2] += pair.base * pair.age
    return {
        position: {age: (b, n, a / b) for age, (b, n, a) in sorted(ages.items())}
        for position, ages in cells.items()
    }


def _fit_position(ages: Mapping[int, tuple[float, float, float]]) -> Curve:
    """Weighted least squares of log(ratio) on a two-piece line, best peak by grid.
    Each age is placed at its players' mean age (weighted like the ratio)."""
    points = [
        (mean_age, math.log(later / base), base)
        for base, later, mean_age in ages.values()
        if base >= MIN_CELL_POINTS and later > 0
    ]
    if len(points) < 3:
        total_base = sum(cell[0] for cell in ages.values())
        total_later = sum(cell[1] for cell in ages.values())
        level = math.log(total_later / total_base) if total_base > 0 and total_later > 0 else 0.0
        return Curve(peak=FLAT.peak, level=level, rise=0.0, fall=0.0)
    best: tuple[float, Curve] | None = None
    for peak in PEAKS:
        before = sum(1 for x, _, _ in points if x < peak)
        if 0 < before < MIN_SIDE or 0 < len(points) - before < MIN_SIDE:
            continue  # one age alone would set a whole slope
        curve = _least_squares(points, peak)
        if curve is None:
            continue
        error = sum(w * (y - math.log(curve.one_season(x))) ** 2 for x, y, w in points)
        if best is None or error < best[0] - 1e-12:
            best = (error, curve)
    if best is None:  # every peak left a side without data: one straight line
        curve = _least_squares(points, min(x for x, _, _ in points) - 1) or FLAT
        return curve
    return best[1]


def _least_squares(points: Sequence[tuple[float, float, float]], peak: float) -> Curve | None:
    """Solve for level, rise, fall with ``peak`` fixed (3x3 normal equations). A side
    of the peak with no data gets a slope of 0."""
    rows = [(1.0, min(0.0, x - peak), max(0.0, x - peak), y, w) for x, y, w in points]
    used = [0] + [k for k in (1, 2) if any(abs(r[k]) > 0 for r in rows)]
    a = [[sum(r[4] * r[i] * r[j] for r in rows) for j in used] for i in used]
    b = [sum(r[4] * r[i] * r[3] for r in rows) for i in used]
    solution = _solve(a, b)
    if solution is None:
        return None
    coef = dict(zip(used, solution, strict=True))
    return Curve(peak=peak, level=coef[0], rise=coef.get(1, 0.0), fall=coef.get(2, 0.0))


def _solve(a: list[list[float]], b: list[float]) -> list[float] | None:
    """Gaussian elimination with partial pivoting; ``None`` if singular."""
    n = len(b)
    m = [[*row, b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[pivot][col]) < 1e-9:
            return None
        m[col], m[pivot] = m[pivot], m[col]
        for r in range(n):
            if r != col:
                factor = m[r][col] / m[col][col]
                for c in range(col, n + 1):
                    m[r][c] -= factor * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


def fit_curves(
    seasons: Seasons,
    births: Mapping[str, date],
    *,
    until: int,
    top: Mapping[str, int] = TOP_PER_POSITION,
) -> AgeCurves:
    """Curves from every season up to ``until`` and nothing after it."""
    usable = {season: rows for season, rows in seasons.items() if season <= until}
    if not usable:
        raise ValueError(f"no season at or before {until}")
    pairs = follow(usable, births, first=min(usable) + 1, last=until - 1, top=top)
    cells = _cells(pairs)
    curves = {position: _fit_position(cells.get(position, {})) for position in POSITIONS}
    fitted = AgeCurves(curves=curves, until=until, pairs=len(pairs), cells=cells)
    return replace(fitted, spread=fit_spread(fitted, usable, births, top=top))


def fit_spread(
    curves: AgeCurves,
    seasons: Seasons,
    births: Mapping[str, date],
    *,
    top: Mapping[str, int] = TOP_PER_POSITION,
) -> dict[str, float]:
    """Each position's root mean squared error of the curves' forecasts 1 to
    :data:`SPREAD_GAPS` seasons ahead, over seasons up to ``curves.until`` only.

    The error stays about the same size however far ahead (in 2012-2024: QB about 110
    points, RB and WR 80, TE 63), because the points themselves shrink as the gap grows.
    A position with fewer than :data:`MIN_SPREAD_PAIRS` followed players has none."""
    usable = {season: rows for season, rows in seasons.items() if season <= curves.until}
    if not usable:
        return {}
    squares: dict[str, list[float]] = defaultdict(list)
    for gap in range(1, SPREAD_GAPS + 1):
        last = curves.until - gap
        for pair in follow(usable, births, first=min(usable) + 1, last=last, gap=gap, top=top):
            forecast = pair.base * curves.ahead(pair.position, pair.age, gap)
            squares[pair.position].append((pair.later - forecast) ** 2)
    return {
        position: math.sqrt(sum(values) / len(values))
        for position, values in squares.items()
        if len(values) >= MIN_SPREAD_PAIRS
    }


@dataclass(frozen=True, slots=True)
class HeldOut:
    gap: int
    players: int
    """Followed (player, season) pairs; one player can be followed from several
    seasons."""
    distinct_players: int
    curve_error: float
    """Root mean squared error of predicted points ``gap`` seasons later, with the
    curves."""
    flat_error: float
    """The same with one multiplier per position and no age (the fitted level of a
    curve whose slopes are 0)."""
    gain: float
    """Mean over pairs of (flat squared error - curve squared error): above 0 when
    the curves predict better."""
    gain_se: float
    """Standard error of ``gain``, clustered by player: one player followed from
    several seasons has errors that move together, so his pairs are not counted as
    independent."""


def held_out(
    curves: AgeCurves,
    flat: AgeCurves,
    seasons: Seasons,
    births: Mapping[str, date],
    *,
    gap: int,
    top: Mapping[str, int] = TOP_PER_POSITION,
) -> HeldOut:
    """How well ``curves`` predict seasons after the ones they were fitted on, next to
    ``flat`` (fitted on the same seasons with :func:`fit_flat`)."""
    pairs = held_out_pairs(curves, seasons, births, gap=gap, top=top)
    if not pairs:
        raise ValueError("no held-out seasons to check")

    def errors(model: AgeCurves) -> list[float]:
        return [(p.base * model.ahead(p.position, p.age, gap) - p.later) ** 2 for p in pairs]

    with_age, without = errors(curves), errors(flat)
    gains = [b - a for a, b in zip(with_age, without, strict=True)]
    n = len(gains)
    mean = sum(gains) / n
    return HeldOut(
        gap=gap,
        players=n,
        distinct_players=len({p.player_id for p in pairs}),
        curve_error=math.sqrt(sum(with_age) / n),
        flat_error=math.sqrt(sum(without) / n),
        gain=mean,
        gain_se=clustered_se(gains, [p.player_id for p in pairs]),
    )


def clustered_se(values: Sequence[float], clusters: Sequence[str]) -> float:
    """Standard error of the mean of ``values`` when values of the same cluster may
    move together: deviations are summed within a cluster before squaring (with the
    usual small-sample factor C / (C - 1))."""
    if len(values) != len(clusters) or not values:
        raise ValueError("need one cluster per value, and at least one value")
    n = len(values)
    mean = sum(values) / n
    by_cluster: dict[str, float] = defaultdict(float)
    for value, cluster in zip(values, clusters, strict=True):
        by_cluster[cluster] += value - mean
    count = len(by_cluster)
    if count < 2:
        return math.inf
    return math.sqrt(sum(d * d for d in by_cluster.values()) * count / (count - 1)) / n


def held_out_pairs(
    curves: AgeCurves,
    seasons: Seasons,
    births: Mapping[str, date],
    *,
    gap: int,
    top: Mapping[str, int] = TOP_PER_POSITION,
) -> list[Pair]:
    """Every pair whose later season comes after ``curves.until``: the fit never saw
    the points being predicted."""
    first = curves.until + 1 - gap
    return follow(seasons, births, first=first, last=max(seasons) - gap, gap=gap, top=top)


def fit_flat(
    seasons: Seasons,
    births: Mapping[str, date],
    *,
    until: int,
    top: Mapping[str, int] = TOP_PER_POSITION,
) -> AgeCurves:
    """The no-age baseline: each position's total ratio, the same at every age."""
    fitted = fit_curves(seasons, births, until=until, top=top)
    flat: dict[str, Curve] = {}
    for position in POSITIONS:
        ages = fitted.cells.get(position, {})
        base = sum(cell[0] for cell in ages.values())
        later = sum(cell[1] for cell in ages.values())
        level = math.log(later / base) if base > 0 and later > 0 else 0.0
        flat[position] = Curve(peak=FLAT.peak, level=level, rise=0.0, fall=0.0)
    return AgeCurves(curves=flat, until=until, pairs=fitted.pairs, cells=fitted.cells)


# --------------------------------------------------------------------- loading


def load_season(
    path: Path, *, points_key: str = "pts_ppr", scale: float = 1.0
) -> dict[str, PlayerSeason]:
    """One Sleeper season-stats payload (``sleeper stats`` saves them). ``scale``
    stretches a season still being played to a full one (17 / weeks played)."""
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"{path} is too large to be a season of stats")
    rows = STAT_ROWS.validate_python(json.loads(path.read_text(encoding="utf-8")))
    season: dict[str, PlayerSeason] = {}
    for row in rows:
        position = row.player.position if row.player is not None else None
        if position not in POSITIONS:
            continue
        season[row.player_id] = PlayerSeason(
            position=position,
            points=row.stats.get(points_key, 0.0) * scale,
            games=row.stats.get("gp", 0.0),
        )
    return season


def load_births(path: Path) -> dict[str, date]:
    """Player id -> birth date from Sleeper's player list (``/players/nfl``)."""
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"{path} is too large to be a player list")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path} is not Sleeper's player list")
    births: dict[str, date] = {}
    for player_id, player in raw.items():
        text = player.get("birth_date") if isinstance(player, dict) else None
        if isinstance(text, str):
            try:
                births[str(player_id)] = date.fromisoformat(text)
            except ValueError:
                continue
    return births
