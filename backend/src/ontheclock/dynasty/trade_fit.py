"""Fitting the dynasty trade value chart on real dynasty drafts (docs/DYNASTY_TRADES.md).

**The currency.** A player's (or a rookie pick's) value is the points he is expected to
score *above a starter's replacement level* over the next :data:`HORIZON` seasons,
summed. A season below the bar counts 0, so a bench body is worth about nothing and a
two-for-one trade is not won by piling up depth. The bar of a season is the points of
the last starter of the position in a 12-team league (:data:`STARTERS`).

**Players.** Dynasty startup drafts are the market's price list: a player's place on a
season's startup ADP table (QB, RB, WR and TE only) is what dynasty managers paid for
him. For each startup season Y the players at each place are followed through seasons
Y .. Y + HORIZON - 1, and a curve ``scale x exp(-place / decay)`` is fitted to what they
really scored above the bar. So the chart keeps the market's *order* (which beat every
correction tried: docs/BACKTEST.md, "Dynasty drafts") and measures its *spacing*: how
much more the 3rd player is really worth than the 30th.

**Rookie picks.** A pick's value is what the rookies taken at that place in past rookie
drafts (rookie-draft ADP tables) really scored over the same horizon, starting with
their rookie season, fitted with a sum of two decays (the top few picks fall off fast,
the rest slowly).

**Time-safety of the checks.** :func:`held_out_players` fits on seasons before T and
scores season T; :func:`package_check` does the same for made-up trades;
:func:`picks_left_out` leaves one rookie class out at a time.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from scipy.optimize import nnls

from ontheclock.dynasty.aging import POSITIONS, PlayerSeason
from ontheclock.dynasty.trade_value import PickCurve, PlayerCurve
from ontheclock.prediction.adp import AdpTable

HORIZON = 3
"""Seasons a value counts: the dynasty calibration's best horizon (docs/BACKTEST.md)."""
STARTERS: Mapping[bool, Mapping[str, int]] = {
    False: {"QB": 12, "RB": 30, "WR": 36, "TE": 12},
    True: {"QB": 24, "RB": 30, "WR": 36, "TE": 12},
}
"""Superflex -> position -> starters in a 12-team league (flex spots shared by RB/WR)."""
PLAYER_PLACES = 200
"""Places of a startup table followed (past these, players are worth about nothing)."""
PICK_PLACES = 48
"""Rookie-draft places followed: four 12-team rounds."""
DECAYS: tuple[float, ...] = tuple(float(d) for d in range(10, 121))
FAST_DECAYS: tuple[float, ...] = tuple(x / 2 for x in range(4, 31))
"""At least 2 places: a top-pick premium must span two picks. Each place holds one rookie
per class (four classes), so a steeper drop would rest on a handful of players: in
superflex the fit wants one (the 1.01 worth twice the 1.02), but with one class left out
at a time that gains nothing beyond noise (docs/DYNASTY_TRADES.md)."""
SLOW_DECAYS: tuple[float, ...] = tuple(float(d) for d in range(8, 401, 2))
MARGIN_BUCKETS: tuple[float, ...] = (0.0, 0.1, 0.25, 0.5)
"""Lower edges of the trade-margin buckets (bigger side's lead as a share of it)."""


@dataclass(frozen=True, slots=True)
class Followed:
    """One drafted player and what he really did over the horizon."""

    place: int
    """1 = first QB/RB/WR/TE taken."""
    player_id: str
    position: str
    season: int
    """The draft's season (the first season counted)."""
    value: float
    """Points above the bar over the horizon."""


Seasons = Mapping[int, Mapping[str, PlayerSeason]]


def bars(season: Mapping[str, PlayerSeason], superflex: bool) -> dict[str, float]:
    """Position -> points of the last starter that season."""
    out: dict[str, float] = {}
    for position, count in STARTERS[superflex].items():
        points = sorted(
            (row.points for row in season.values() if row.position == position), reverse=True
        )
        out[position] = points[count - 1] if len(points) >= count else 0.0
    return out


def horizon_value(
    player_id: str,
    position: str,
    first: int,
    seasons: Seasons,
    season_bars: Mapping[int, Mapping[str, float]],
    horizon: int = HORIZON,
) -> float | None:
    """Points above the bar over ``horizon`` seasons from ``first``; ``None`` if a
    season is missing from ``seasons`` (the horizon isn't over yet)."""
    total = 0.0
    for season in range(first, first + horizon):
        if season not in seasons:
            return None
        row = seasons[season].get(player_id)
        total += max(0.0, (row.points if row is not None else 0.0) - season_bars[season][position])
    return total


def follow(
    table: AdpTable,
    season: int,
    seasons: Seasons,
    *,
    superflex: bool,
    places: int,
    horizon: int = HORIZON,
) -> list[Followed]:
    """The table's first ``places`` QB/RB/WR/TE in ADP order, followed. Empty when the
    horizon isn't over for ``season``."""
    if any(s not in seasons for s in range(season, season + horizon)):
        return []
    season_bars = {s: bars(seasons[s], superflex) for s in range(season, season + horizon)}
    entries = [e for e in table.entries if e.position in POSITIONS][:places]
    out: list[Followed] = []
    for place, entry in enumerate(entries, 1):
        position = str(entry.position)
        value = horizon_value(entry.player_id, position, season, seasons, season_bars, horizon)
        if value is not None:
            out.append(Followed(place, entry.player_id, position, season, value))
    return out


def _arrays(rows: Sequence[Followed]) -> tuple[np.ndarray, np.ndarray]:
    return (
        np.array([r.place for r in rows], dtype=float),
        np.array([r.value for r in rows], dtype=float),
    )


def fit_players(rows: Sequence[Followed]) -> PlayerCurve:
    """Least-squares ``scale x exp(-place / decay)``: the scale is solved for each decay
    on a grid (a nonnegative line), so the fit is deterministic and can't wander."""
    if len(rows) < 10:
        raise ValueError("too few followed players to fit a curve")
    places, values = _arrays(rows)
    best: tuple[float, PlayerCurve] | None = None
    for decay in DECAYS:
        shape = np.exp(-places / decay)
        scale = max(0.0, float(shape @ values / (shape @ shape)))
        error = float(np.sum((scale * shape - values) ** 2))
        if best is None or error < best[0]:
            best = (error, PlayerCurve(scale=round(scale, 2), decay=decay))
    if best is None:
        raise ValueError("no curve fitted")
    return best[1]


def decay_pairs() -> list[tuple[float, float]]:
    """(fast, slow) decays to try: the slow one always slower, or the two terms would be
    the same curve and the fit could split one drop between them any way."""
    return [(fast, slow) for fast in FAST_DECAYS for slow in SLOW_DECAYS if slow > fast]


def fit_picks(rows: Sequence[Followed]) -> PickCurve:
    """Least-squares sum of two decays (a fast one for the top picks, a slow one for the
    rest), the two scales nonnegative."""
    if len(rows) < 10:
        raise ValueError("too few followed rookies to fit a curve")
    places, values = _arrays(rows)
    best: tuple[float, PickCurve] | None = None
    for fast, slow in decay_pairs():
        design = np.column_stack([np.exp(-places / fast), np.exp(-places / slow)])
        scales, residual = nnls(design, values)
        if best is None or residual < best[0]:
            best = (
                float(residual),
                PickCurve(
                    fast_scale=round(float(scales[0]), 2),
                    fast_decay=fast,
                    slow_scale=round(float(scales[1]), 2),
                    slow_decay=slow,
                ),
            )
    if best is None:
        raise ValueError("no curve fitted")
    return best[1]


def rmse(curve: Callable[[float], float], rows: Sequence[Followed]) -> float:
    return math.sqrt(sum((curve(r.place) - r.value) ** 2 for r in rows) / len(rows))


@dataclass(frozen=True, slots=True)
class HeldOut:
    season: int
    players: int
    curve_error: float
    """RMSE of the chart fitted on earlier seasons only."""
    flat_error: float
    """RMSE of one flat value (the earlier seasons' mean) for everyone."""


def fair_training(
    by_season: Mapping[int, Sequence[Followed]], test: int, horizon: int = HORIZON
) -> list[Followed]:
    """The followed players a check of ``test`` may fit on: only drafts whose whole
    horizon was played before ``test`` began, so no season the test scores is in the
    fit (a 2022 startup's points run through 2024 and would leak into a 2023 check)."""
    return [r for s, rows in by_season.items() if s + horizon <= test for r in rows]


def fair_tests(seasons: Sequence[int], horizon: int = HORIZON) -> list[int]:
    """The seasons that can be checked fairly: some draft's horizon ended before them."""
    return [t for t in sorted(seasons) if any(s + horizon <= t for s in seasons)]


def held_out_players(by_season: Mapping[int, Sequence[Followed]], test: int) -> HeldOut:
    """Fit on drafts whose horizon ended before ``test`` (:func:`fair_training`),
    score ``test``."""
    train = fair_training(by_season, test)
    rows = list(by_season[test])
    if not train or not rows:
        raise ValueError(f"no draft whose horizon ended before {test}, or none in it")
    curve = fit_players(train)
    mean = sum(r.value for r in train) / len(train)
    return HeldOut(
        season=test,
        players=len(rows),
        curve_error=rmse(curve.at, rows),
        flat_error=rmse(lambda _place: mean, rows),
    )


@dataclass(frozen=True, slots=True)
class PackageCheck:
    """Made-up trades of 1-2 players for 1-3 players from one held-out season."""

    season: int
    trades: int
    disagreements: int
    """Trades where the chart and a straight-line chart (value falls the same amount
    per place) favor different sides."""
    chart_right: int
    """Of those, how often the side the chart favored really scored more."""
    margins: tuple[tuple[float, int, int], ...]
    """(margin bucket's lower edge, trades in it, trades the chart got right), the
    margin being the favored side's lead as a share of its value."""


@dataclass(frozen=True, slots=True)
class ScoredTrade:
    right: bool
    """The side the chart favors really scored more (a chart tie favors ``theirs``)."""
    edge: float
    """The margin bucket (:data:`MARGIN_BUCKETS`) of the chart's lead."""
    disagrees: bool
    """A straight-line chart (value falls the same amount per place) favors the other
    side; a straight-line tie is no disagreement."""


def score_trade(
    chart: Callable[[float], float], mine: Sequence[Followed], theirs: Sequence[Followed]
) -> ScoredTrade | None:
    """One made-up trade; ``None`` when both sides really scored the same (no answer)."""
    real_mine = sum(r.value for r in mine)
    real_theirs = sum(r.value for r in theirs)
    if real_mine == real_theirs:
        return None
    chart_mine = sum(chart(r.place) for r in mine)
    chart_theirs = sum(chart(r.place) for r in theirs)
    chart_says = chart_mine > chart_theirs
    truth = real_mine > real_theirs
    bigger = max(chart_mine, chart_theirs)
    margin = abs(chart_mine - chart_theirs) / bigger if bigger > 0 else 0.0
    edge = max(e for e in MARGIN_BUCKETS if margin >= e)
    line_mine = sum(151 - r.place for r in mine)
    line_theirs = sum(151 - r.place for r in theirs)
    disagrees = line_mine != line_theirs and (line_mine > line_theirs) != chart_says
    return ScoredTrade(right=chart_says == truth, edge=edge, disagrees=disagrees)


def package_check(
    by_season: Mapping[int, Sequence[Followed]], test: int, *, trades: int = 20_000, seed: int = 7
) -> PackageCheck:
    train = fair_training(by_season, test)
    pool = [r for r in by_season[test] if r.place <= 150]
    if not train or len(pool) < 10:
        raise ValueError(f"not enough players to check season {test}")
    curve = fit_players(train)
    rng = random.Random(seed)  # noqa: S311 - a seeded sample of made-up trades, not a secret
    disagree = right = made = 0
    buckets = {edge: [0, 0] for edge in MARGIN_BUCKETS}
    for _ in range(trades):
        mine = rng.sample(pool, rng.choice((1, 2)))
        rest = [r for r in pool if r not in mine]
        theirs = rng.sample(rest, rng.choice((1, 2, 3)))
        scored = score_trade(curve.at, mine, theirs)
        if scored is None:
            continue
        made += 1
        buckets[scored.edge][0] += 1
        buckets[scored.edge][1] += scored.right
        if scored.disagrees:
            disagree += 1
            right += scored.right
    return PackageCheck(
        season=test,
        trades=made,
        disagreements=disagree,
        chart_right=right,
        margins=tuple((edge, n, ok) for edge, (n, ok) in buckets.items()),
    )


@dataclass(frozen=True, slots=True)
class PickCheck:
    season: int
    """The rookie class left out."""
    predicted: tuple[float, ...]
    """Mean value per 12-pick round, from the other classes' fit."""
    real: tuple[float, ...]


def picks_left_out(by_class: Mapping[int, Sequence[Followed]]) -> list[PickCheck]:
    checks: list[PickCheck] = []
    for left_out, rows in sorted(by_class.items()):
        train = [r for s, other in by_class.items() if s != left_out for r in other]
        if len(train) < 10 or not rows:
            continue
        curve = fit_picks(train)
        rounds = range(PICK_PLACES // 12)
        predicted = tuple(
            sum(curve.at(p) for p in range(12 * k + 1, 12 * k + 13)) / 12 for k in rounds
        )
        real = []
        for k in rounds:
            chunk = [r.value for r in rows if 12 * k < r.place <= 12 * k + 12]
            real.append(sum(chunk) / len(chunk) if chunk else 0.0)
        checks.append(PickCheck(left_out, predicted, tuple(real)))
    return checks
