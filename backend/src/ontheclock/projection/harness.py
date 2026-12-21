"""The backtest harness: rolling-origin, paired, clustered, with a placebo.

For each test season ``Y`` the harness builds the as-of dataset for ``Y`` (nothing from
``Y`` on), picks the population from that dataset alone, hands every projector the same
dataset and candidates, and only then reads the real season to score the projections.
A projector can't see ``Y`` unless it reaches around the harness to the cache; it is
given :class:`~ontheclock.projection.asof.AsOfData` and nothing else.

Comparisons are paired by player-season (squared error of the model minus squared error
of the baseline, so negative means the model is better) with a bootstrap that resamples
whole (season, team) clusters. :func:`passes` is the pre-registered pass rule from
issue #415.
"""

from __future__ import annotations

import dataclasses
import math
import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ontheclock.nflverse.cache import Cache
from ontheclock.projection.actuals import SCORINGS, SeasonLine, actuals
from ontheclock.projection.asof import AsOfData, SeasonStore, TeamMode, build_asof
from ontheclock.projection.baselines import (
    DEFAULT_QUOTAS,
    POSITIONS,
    Candidate,
    Projection,
    Projector,
    population,
)
from ontheclock.projection.stats import Estimate, cluster_mean_ci, spearman

MIN_SEASONS_WON = 8 / 11
"""The pass rule needs the model better in at least this share of test seasons."""


@dataclass(frozen=True)
class Row:
    season: int
    player_id: str
    position: str
    team: str
    rookie: bool
    predicted: float
    actual: float
    predicted_games: float
    actual_games: int


@dataclass(frozen=True)
class Backtest:
    scoring: str
    seasons: tuple[int, ...]
    team_mode: TeamMode
    placebo: bool
    rows: Mapping[str, tuple[Row, ...]]
    """Model name -> one row per scored player-season, in the same order for every model."""


def run_backtest(
    cache: Cache,
    seasons: Sequence[int],
    projectors: Mapping[str, Projector],
    *,
    first_season: int,
    scoring: str = "ppr",
    team_mode: TeamMode = TeamMode.PRIOR_TEAM,
    placebo: bool = False,
    quotas: Mapping[str, int] = DEFAULT_QUOTAS,
    store: SeasonStore | None = None,
    seed: int = 0,
) -> Backtest:
    """Score every projector on every test season.

    ``placebo`` shows each projector a dataset whose history is shuffled between players
    of the same position (the population and the real results are unchanged). A model that
    does no better than the plain baseline on real history should still lose to itself
    on shuffled history; if the shuffled run scores as well as the real one, the harness
    or the model is leaking.
    """
    if scoring not in SCORINGS:
        raise ValueError(f"unknown scoring {scoring!r}; use one of {SCORINGS}")
    if not projectors:
        raise ValueError("no projectors")
    store = store or SeasonStore(cache)
    rows: dict[str, list[Row]] = {name: [] for name in projectors}
    for season in sorted(seasons):
        asof = build_asof(
            cache, season, team_mode=team_mode, first_season=first_season, store=store
        )
        candidates = population(asof, quotas)
        rng = random.Random(f"{seed}/{season}")  # noqa: S311 (a reproducible shuffle)
        shown = shuffled_history(asof, rng) if placebo else asof
        truth = actuals(store, season)  # read only after the as-of dataset is fixed
        for name, projector in projectors.items():
            projected = projector.project(shown, candidates)
            missing = [c.player_id for c in candidates if c.player_id not in projected]
            if missing:
                raise ValueError(f"{name} gave no projection for {len(missing)} players")
            for c in candidates:
                line = truth.get(c.player_id)
                rows[name].append(_row(season, c, projected[c.player_id], line, asof, scoring))
    return Backtest(
        scoring, tuple(sorted(seasons)), team_mode, placebo, {k: tuple(v) for k, v in rows.items()}
    )


def _row(
    season: int,
    c: Candidate,
    projection: Projection,
    line: SeasonLine | None,
    asof: AsOfData,
    scoring: str,
) -> Row:
    team = asof.teams[c.player_id].team if c.player_id in asof.teams else ""
    return Row(
        season=season,
        player_id=c.player_id,
        position=c.position,
        team=line.team if line and line.team else team,
        rookie=c.rookie,
        predicted=projection.points[scoring],
        actual=line.points(scoring) if line else 0.0,
        predicted_games=projection.games,
        actual_games=line.games if line else 0,
    )


def shuffled_history(asof: AsOfData, rng: random.Random) -> AsOfData:
    """The same history with player identities permuted within each position, so every
    player's past belongs to someone else. Used only for the placebo run."""
    by_position: dict[str, list[str]] = defaultdict(list)
    seen: dict[str, str] = {}
    for week in asof.history:
        if week.player_id not in seen:
            seen[week.player_id] = week.position
            by_position[week.position].append(week.player_id)
    mapping: dict[str, str] = {}
    for ids in by_position.values():
        targets = sorted(ids)
        rng.shuffle(targets)
        mapping.update(zip(sorted(ids), targets, strict=True))
    history = tuple(dataclasses.replace(w, player_id=mapping[w.player_id]) for w in asof.history)
    return dataclasses.replace(asof, history=history)


# ----------------------------------------------------------------- scoring


@dataclass(frozen=True)
class Summary:
    n: int
    mse: float
    mae: float
    spearman: float
    top_hit: float
    """Of the top N predicted (N = size of the position's top tier), the share who really
    finished in the top N."""


TOP_TIER = {"QB": 12, "RB": 24, "WR": 24, "TE": 12}


def summarize(bt: Backtest, model: str, position: str | None = None) -> Summary:
    rows = [r for r in bt.rows[model] if position in (None, r.position)]
    if not rows:
        raise ValueError(f"no rows for {model} / {position}")
    err = [r.predicted - r.actual for r in rows]
    hits: list[float] = []
    for season in bt.seasons:
        for pos in [position] if position else POSITIONS:
            group = [r for r in rows if r.season == season and r.position == pos]
            n = min(TOP_TIER.get(pos or "", 12), len(group))
            if n == 0:
                continue
            predicted = {r.player_id for r in sorted(group, key=lambda r: -r.predicted)[:n]}
            actual = {r.player_id for r in sorted(group, key=lambda r: -r.actual)[:n]}
            hits.append(len(predicted & actual) / n)
    return Summary(
        n=len(rows),
        mse=sum(e * e for e in err) / len(err),
        mae=sum(abs(e) for e in err) / len(err),
        spearman=spearman([r.predicted for r in rows], [r.actual for r in rows]),
        top_hit=sum(hits) / len(hits) if hits else math.nan,
    )


@dataclass(frozen=True)
class Comparison:
    model: str
    baseline: str
    position: str | None
    diff: Estimate
    """Mean of (model error squared - baseline error squared): negative = model better."""
    seasons_better: int
    seasons: int


def compare(
    bt: Backtest,
    model: str,
    baseline: str,
    *,
    position: str | None = None,
    resamples: int = 2000,
    seed: int = 0,
) -> Comparison:
    a = [r for r in bt.rows[model] if position in (None, r.position)]
    b = [r for r in bt.rows[baseline] if position in (None, r.position)]
    if [(r.season, r.player_id) for r in a] != [(r.season, r.player_id) for r in b]:
        raise ValueError("model and baseline were not scored on the same players")
    diffs = [
        (x.predicted - x.actual) ** 2 - (y.predicted - y.actual) ** 2
        for x, y in zip(a, b, strict=True)
    ]
    clusters = [(r.season, r.team or r.player_id) for r in a]
    per_season: dict[int, list[float]] = defaultdict(list)
    for r, d in zip(a, diffs, strict=True):
        per_season[r.season].append(d)
    better = sum(1 for ds in per_season.values() if sum(ds) / len(ds) < 0)
    return Comparison(
        model,
        baseline,
        position,
        cluster_mean_ci(diffs, clusters, resamples=resamples, seed=seed),
        better,
        len(per_season),
    )


def passes(c: Comparison, min_share: float = MIN_SEASONS_WON) -> bool:
    """The pre-registered pass rule: pooled paired error lower with the interval below 0,
    and better in at least ``min_share`` of the test seasons."""
    if math.isnan(c.diff.high):
        return False
    return c.diff.high < 0 and c.seasons_better >= math.ceil(min_share * c.seasons - 1e-9)
