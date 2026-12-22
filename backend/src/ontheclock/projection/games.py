"""The games-played layer: a probability distribution over games, not one number.

Games missed are most of a season's error and repeat only weakly from year to year, so
the layer predicts a distribution over the share of the team's games a player plays, in
six bins, from as-of data only: position, age, the last two seasons' share of games and
whether last season was a lost one. A multinomial logistic fit, trained on earlier
seasons' veterans, scored by log score and CRPS against three baselines (docs/PROJECTIONS.md):

* ``flat``: the position's pooled distribution over earlier seasons;
* ``history``: the player's own last three seasons' bins mixed with the position's (a weak
  baseline: three observations against two pseudo-seasons of flat, untuned);
* ``lastbin``: the empirical distribution of this season's bin given the position and last
  season's bin, fitted on the same earlier seasons (the strongest of the three).

It changes no point projection; the only consumer is the Monte Carlo spread (#420).
A preseason injury-status feature (#408) would be one more column of the same fit; free
data has no preseason status, so it waits for the dated Sleeper snapshots.
"""

from __future__ import annotations

import dataclasses
import math
import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp

from ontheclock.nflverse.cache import Cache
from ontheclock.projection.actuals import actuals
from ontheclock.projection.asof import AsOfData, SeasonStore, build_asof
from ontheclock.projection.baselines import (
    DEFAULT_QUOTAS,
    POSITIONS,
    population,
    team_games,
)
from ontheclock.projection.stats import Estimate, cluster_mean_ci
from ontheclock.projection.usage import _age, player_seasons

EDGES = (0.2, 0.45, 0.7, 0.9, 1.0)
"""Bin upper edges of games played over team games (the last bin is a full season)."""
BINS = len(EDGES) + 1
RIDGE = 1.0
MIN_TRAIN_ROWS = 200


def bin_of(games: float, team_games_: float) -> int:
    """0..5: the share of the team's games played, by ``EDGES`` (5 = every game)."""
    share = games / team_games_ if team_games_ else 0.0
    for i, edge in enumerate(EDGES):
        if share < edge:
            return i
    return BINS - 1


@dataclass(frozen=True)
class GameRow:
    season: int
    player_id: str
    position: str
    team: str
    age: float | None
    share1: float
    share2: float | None
    bins: tuple[int, ...]
    """Bins of the last three seasons (newest first); missing seasons are left out."""
    actual: int
    """Bin of games played in ``season``."""


def features(row: GameRow) -> list[float]:
    s1 = row.share1
    s2 = s1 if row.share2 is None else row.share2
    age = (row.age if row.age is not None else 26.0) - 26.0
    return [
        1.0,
        s1,
        s2,
        s1 * s1,
        1.0 if s1 < 0.5 else 0.0,
        age / 5.0,
        (age / 5.0) ** 2,
        *(1.0 if row.position == p else 0.0 for p in POSITIONS[1:]),
    ]


class GameModel:
    """Multinomial logistic regression over the six bins (ridge on all but the intercept)."""

    def __init__(self, ridge: float = RIDGE) -> None:
        self.ridge = ridge
        self.weights: np.ndarray | None = None

    def fit(self, rows: Sequence[GameRow]) -> GameModel:
        if len(rows) < MIN_TRAIN_ROWS:
            return self  # too little history: callers fall back to the flat distribution
        x = np.asarray([features(r) for r in rows])
        y = np.asarray([r.actual for r in rows])
        width = x.shape[1]
        onehot = np.eye(BINS)[y]
        penalty = np.full(width, self.ridge)
        penalty[0] = 0.0

        def loss(flat: np.ndarray) -> tuple[float, np.ndarray]:
            w = flat.reshape(width, BINS)
            logits = x @ w
            norm = logsumexp(logits, axis=1)
            nll = float(np.sum(norm - logits[np.arange(len(y)), y]))
            probs = np.exp(logits - norm[:, None])
            grad = x.T @ (probs - onehot)
            nll += 0.5 * float(np.sum(penalty[:, None] * w * w))
            grad = grad + penalty[:, None] * w
            return nll, grad.ravel()

        result = minimize(loss, np.zeros(width * BINS), jac=True, method="L-BFGS-B")
        self.weights = result.x.reshape(width, BINS)
        return self

    def predict(self, row: GameRow) -> np.ndarray | None:
        if self.weights is None:
            return None
        logits = np.asarray(features(row)) @ self.weights
        probs = np.exp(logits - logsumexp(logits))
        return np.asarray(probs)


def flat_distribution(rows: Sequence[GameRow], position: str) -> np.ndarray:
    """The position's pooled distribution over ``rows`` (add-one smoothed)."""
    counts = np.ones(BINS)
    for r in rows:
        if r.position == position:
            counts[r.actual] += 1
    return counts / counts.sum()


def history_distribution(row: GameRow, flat: np.ndarray, weight: float = 2.0) -> np.ndarray:
    """The player's own last seasons' bins, mixed with the flat distribution as
    ``weight`` pseudo-seasons."""
    counts = flat * weight
    for b in row.bins:
        counts = counts.copy()
        counts[b] += 1.0
    return counts / counts.sum()


def lastbin_tables(rows: Sequence[GameRow]) -> dict[tuple[str, int], np.ndarray]:
    """(position, last season's bin) -> add-one smoothed distribution of this season's bin."""
    counts: dict[tuple[str, int], np.ndarray] = {}
    for r in rows:
        table = counts.setdefault((r.position, r.bins[0]), np.ones(BINS))
        table[r.actual] += 1.0
    return {k: v / v.sum() for k, v in counts.items()}


def lastbin_distribution(
    row: GameRow, tables: Mapping[tuple[str, int], np.ndarray], flat: np.ndarray
) -> np.ndarray:
    """The ``lastbin`` baseline for one row (the flat distribution if the cell is empty)."""
    return tables.get((row.position, row.bins[0]), flat)


def log_score(probs: np.ndarray, actual: int) -> float:
    return float(math.log(max(float(probs[actual]), 1e-9)))


def crps(probs: np.ndarray, actual: int) -> float:
    """Ranked probability score over the ordered bins (lower is better)."""
    cdf = np.cumsum(probs)
    truth = (np.arange(BINS) >= actual).astype(float)
    return float(np.sum((cdf - truth) ** 2))


# ---------------------------------------------------------------- data


def game_rows(
    cache: Cache,
    seasons: Sequence[int],
    *,
    first_season: int,
    quotas: Mapping[str, int] = DEFAULT_QUOTAS,
    store: SeasonStore | None = None,
) -> list[GameRow]:
    """One row per veteran of each season's population (the harness rule): features from
    that season's as-of data, label from the season itself."""
    store = store or SeasonStore(cache)
    rows: list[GameRow] = []
    for season in sorted(seasons):
        asof = build_asof(cache, season, first_season=first_season, store=store)
        rows += _season_rows(asof, actuals_for(store, season), quotas)
    return rows


def actuals_for(store: SeasonStore, season: int) -> dict[str, int]:
    return {pid: line.games for pid, line in actuals(store, season).items()}


def _season_rows(
    asof: AsOfData, played: Mapping[str, int], quotas: Mapping[str, int]
) -> list[GameRow]:
    lines = player_seasons(asof.history)
    season = asof.season
    out: list[GameRow] = []
    for c in population(asof, quotas):
        if c.rookie:
            continue
        one = lines.get((c.player_id, season - 1))
        if one is None:
            continue
        tg1, tg2, tg3 = (team_games(asof, season - k) for k in (1, 2, 3))
        two = lines.get((c.player_id, season - 2))
        three = lines.get((c.player_id, season - 3))
        bins = [bin_of(one.games, tg1)]
        if two is not None:
            bins.append(bin_of(two.games, tg2))
        if three is not None:
            bins.append(bin_of(three.games, tg3))
        out.append(
            GameRow(
                season,
                c.player_id,
                c.position,
                asof.teams[c.player_id].team if c.player_id in asof.teams else one.team,
                _age(asof, c.player_id, season),
                one.games / tg1,
                two.games / tg2 if two is not None else None,
                tuple(bins),
                bin_of(played.get(c.player_id, 0), team_games(asof, season)),
            )
        )
    return out


def shuffled_rows(rows: Sequence[GameRow], rng: random.Random) -> list[GameRow]:
    """The same rows with each player's history (shares, bins, age) rotated to another
    player of the same position and season, a derangement; labels, teams and positions
    stay. Used for the placebo: the model must then lose to the flat distribution."""
    groups: dict[tuple[int, str], list[int]] = defaultdict(list)
    for i, r in enumerate(rows):
        groups[(r.season, r.position)].append(i)
    out = list(rows)
    for members in groups.values():
        if len(members) < 2:
            continue
        order = list(members)
        rng.shuffle(order)
        for k, i in enumerate(order):
            donor = rows[order[(k + 1) % len(order)]]
            out[i] = dataclasses.replace(
                rows[i],
                age=donor.age,
                share1=donor.share1,
                share2=donor.share2,
                bins=donor.bins,
            )
    return out


# ---------------------------------------------------------------- scoring


@dataclass(frozen=True)
class _Score:
    team: str
    position: str
    log_score: float
    crps: float


def _value(score: _Score, metric: str) -> float:
    return score.log_score if metric == "log_score" else score.crps


@dataclass(frozen=True)
class GameComparison:
    metric: str
    """``log_score`` (higher is better) or ``crps`` (lower is better)."""
    model: str
    baseline: str
    position: str | None
    diff: Estimate
    """Mean of (model score - baseline score) for the log score, (baseline - model) for
    the CRPS, so a positive number always means the model is better."""
    seasons_better: int
    seasons: int
    n: int

    @property
    def wins(self) -> bool:
        return self.diff.low > 0


@dataclass(frozen=True)
class GameResult:
    comparisons: list[GameComparison]
    scores: dict[str, dict[str, float]]
    """Model -> metric -> pooled mean."""
    reliability: list[tuple[int, float, float, int]]
    """Per bin: (bin, mean predicted probability, observed frequency, rows) for ``model``."""
    seasons: tuple[int, ...]


NAMES = ("model", "flat", "history", "lastbin")
BASELINES = ("flat", "history", "lastbin")


def seasons_better(per_season: Mapping[int, Sequence[float]]) -> int:
    """In how many seasons the mean paired difference is above zero."""
    return sum(1 for v in per_season.values() if sum(v) / len(v) > 0)


def _compare(
    scored: Mapping[str, Mapping[tuple[int, str], _Score]],
    baseline: str,
    metric: str,
    sign: float,
    pos: str | None,
    resamples: int,
) -> GameComparison | None:
    model = scored["model"]
    keys = [
        k
        for k in sorted(model.keys() & scored[baseline].keys())
        if pos is None or model[k].position == pos
    ]
    if not keys:
        return None
    diffs = [sign * (_value(model[k], metric) - _value(scored[baseline][k], metric)) for k in keys]
    per_season: dict[int, list[float]] = defaultdict(list)
    for k, d in zip(keys, diffs, strict=True):
        per_season[k[0]].append(d)
    interval = cluster_mean_ci(diffs, [(k[0], model[k].team) for k in keys], resamples=resamples)
    return GameComparison(
        metric,
        "model",
        baseline,
        pos,
        interval,
        seasons_better(per_season),
        len(per_season),
        len(keys),
    )


def games_backtest(
    cache: Cache,
    test_seasons: Sequence[int],
    *,
    first_season: int,
    resamples: int = 2000,
    placebo: bool = False,
    seed: int = 0,
    store: SeasonStore | None = None,
) -> GameResult:
    """Fit on every earlier season's rows, score each test season, compare with the
    baselines (paired, clustered by team)."""
    store = store or SeasonStore(cache)
    lo = first_season + 2
    all_rows = game_rows(
        cache, range(lo, max(test_seasons) + 1), first_season=first_season, store=store
    )
    if placebo:
        all_rows = shuffled_rows(all_rows, random.Random(seed))  # noqa: S311
    by_season: dict[int, list[GameRow]] = defaultdict(list)
    for r in all_rows:
        by_season[r.season].append(r)
    return score_rows(by_season, test_seasons, resamples=resamples)


def training_rows(by_season: Mapping[int, Sequence[GameRow]], season: int) -> list[GameRow]:
    """Rows of the seasons strictly before ``season``: the only rows a fit may see."""
    return [r for s, rs in by_season.items() if s < season for r in rs]


def score_rows(
    by_season: Mapping[int, Sequence[GameRow]],
    test_seasons: Sequence[int],
    *,
    resamples: int = 2000,
) -> GameResult:
    """Fit on every earlier season's rows, score each test season, compare with the
    baselines (paired, clustered by team)."""
    scored: dict[str, dict[tuple[int, str], _Score]] = {n: {} for n in NAMES}
    cal: list[list[float]] = [[0.0, 0.0, 0.0] for _ in range(BINS)]
    for season in sorted(test_seasons):
        train = training_rows(by_season, season)
        model = GameModel().fit(train)
        flats = {p: flat_distribution(train, p) for p in POSITIONS}
        tables = lastbin_tables(train)
        for r in by_season.get(season, ()):
            flat = flats[r.position]
            predicted = model.predict(r)
            dists: dict[str, np.ndarray] = {
                "flat": flat,
                "history": history_distribution(r, flat),
                "lastbin": lastbin_distribution(r, tables, flat),
                "model": flat if predicted is None else predicted,
            }
            for name, probs in dists.items():
                scored[name][(season, r.player_id)] = _Score(
                    r.team, r.position, log_score(probs, r.actual), crps(probs, r.actual)
                )
            probs = dists["model"]
            for b in range(BINS):
                cal[b][0] += float(probs[b])
                cal[b][1] += 1.0 if r.actual == b else 0.0
                cal[b][2] += 1.0
    comparisons = [
        c
        for baseline in BASELINES
        for metric, sign in (("log_score", 1.0), ("crps", -1.0))
        for pos in (None, *POSITIONS)
        if (c := _compare(scored, baseline, metric, sign, pos, resamples)) is not None
    ]
    pooled = {
        n: {
            "log_score": float(np.mean([v.log_score for v in scored[n].values()])),
            "crps": float(np.mean([v.crps for v in scored[n].values()])),
        }
        for n in NAMES
        if scored[n]
    }
    reliability = [(b, c[0] / c[2], c[1] / c[2], int(c[2])) for b, c in enumerate(cal) if c[2] > 0]
    return GameResult(comparisons, pooled, reliability, tuple(sorted(test_seasons)))
