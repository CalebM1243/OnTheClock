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
        shown = shuffled_history(asof, rng, candidates) if placebo else asof
        projections: dict[str, dict[str, Projection]] = {}
        for name, projector in projectors.items():
            # each model gets its own copy of the mutable mappings, so one cannot change
            # what the next one sees
            projected = projector.project(_isolated(shown), candidates)
            _validate(name, projected, candidates)
            projections[name] = projected
        truth = actuals(store, season)  # the real season is read only after every projector ran
        for name, projected in projections.items():
            for c in candidates:
                line = truth.get(c.player_id)
                rows[name].append(_row(season, c, projected[c.player_id], line, asof, scoring))
    return Backtest(
        scoring, tuple(sorted(seasons)), team_mode, placebo, {k: tuple(v) for k, v in rows.items()}
    )


def _isolated(asof: AsOfData) -> AsOfData:
    return dataclasses.replace(
        asof, ids=dict(asof.ids), teams=dict(asof.teams), provenance=dict(asof.provenance)
    )


def _validate(
    name: str, projected: Mapping[str, Projection], candidates: Sequence[Candidate]
) -> None:
    """Reject a projector's output that would silently corrupt the scores."""
    for c in candidates:
        projection = projected.get(c.player_id)
        if projection is None:
            raise ValueError(f"{name} gave no projection for {c.player_id}")
        for scoring in SCORINGS:
            value = projection.points.get(scoring)
            if value is None:
                raise ValueError(f"{name} gave {c.player_id} no {scoring} points")
            if not math.isfinite(value):
                raise ValueError(f"{name} gave {c.player_id} non-finite {scoring} points")
        if not math.isfinite(projection.games) or projection.games < 0:
            raise ValueError(f"{name} gave {c.player_id} invalid games {projection.games}")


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


def shuffled_history(
    asof: AsOfData, rng: random.Random, candidates: Sequence[Candidate] = ()
) -> AsOfData:
    """The same history with player identities rotated within each position, so no
    player keeps their own past. Used only for the placebo run.

    The pool is the players who played in the last three seasons plus the candidates
    (anyone else's history is never looked up), shuffled and then rotated by one so
    that nobody maps to themselves. It breaks the link between a player and their stat
    history only: teams, ages and the draft are left alone on purpose, so a model whose
    gain comes from those channels still shows it under the placebo.
    """
    recent = {asof.season - k for k in (1, 2, 3)}
    by_position: dict[str, set[str]] = defaultdict(set)
    seen: dict[str, str] = {}
    for week in asof.history:
        seen.setdefault(week.player_id, week.position)
        if week.season in recent:
            by_position[week.position].add(week.player_id)
    for c in candidates:
        if c.player_id in seen:
            by_position[seen[c.player_id]].add(c.player_id)
    mapping: dict[str, str] = {}
    for ids in by_position.values():
        order = sorted(ids)
        rng.shuffle(order)
        if len(order) > 1:
            for i, pid in enumerate(order):
                mapping[pid] = order[(i + 1) % len(order)]
    history = tuple(
        dataclasses.replace(w, player_id=mapping[w.player_id]) if w.player_id in mapping else w
        for w in asof.history
    )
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
    rookie: bool | None = None
    """True: rookies only, False: veterans only, None: both."""


def compare(
    bt: Backtest,
    model: str,
    baseline: str,
    *,
    position: str | None = None,
    rookie: bool | None = None,
    resamples: int = 2000,
    seed: int = 0,
) -> Comparison:
    """Paired comparison on the players both were scored on; ``rookie`` keeps only rookies
    (True) or only veterans (False)."""

    def keep(name: str) -> list[Row]:
        return [
            r
            for r in bt.rows[name]
            if position in (None, r.position) and rookie in (None, r.rookie)
        ]

    a, b = keep(model), keep(baseline)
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
        rookie,
    )


def passes(c: Comparison, min_share: float = MIN_SEASONS_WON) -> bool:
    """The pre-registered pass rule: pooled paired error lower with the interval below 0,
    and better in at least ``min_share`` of the test seasons."""
    if math.isnan(c.diff.high):
        return False
    return c.diff.high < 0 and c.seasons_better >= math.ceil(min_share * c.seasons - 1e-9)


@dataclass(frozen=True)
class Bias:
    position: str
    rookie: bool
    n: int
    mean_actual: float
    mean_error: float
    """Mean of predicted minus actual."""

    @property
    def relative(self) -> float:
        return self.mean_error / self.mean_actual if self.mean_actual else math.nan


MIN_BIAS_ROWS = 30
MAX_RELATIVE_BIAS = 0.25
"""A baseline whose mean error is more than this share of the mean actual points, for a
position's rookies (at least ``MIN_BIAS_ROWS`` rows), fails the run. Veterans are shown
but not gated: the population is picked by last year's points, so a model that projects
from last year over-projects them by construction (selection and regression to the
mean). Rookies are picked by draft round, which carries no outcome, so their level must
match."""


def bias_report(bt: Backtest, model: str) -> list[Bias]:
    """Mean error by position and rookie/veteran. A level far from zero means the model
    (or the data feeding it) is systematically off, which MSE alone can hide."""
    groups: dict[tuple[str, bool], list[Row]] = defaultdict(list)
    for r in bt.rows[model]:
        groups[(r.position, r.rookie)].append(r)
    return [
        Bias(
            pos,
            rookie,
            len(rs),
            sum(r.actual for r in rs) / len(rs),
            sum(r.predicted - r.actual for r in rs) / len(rs),
        )
        for (pos, rookie), rs in sorted(groups.items())
    ]


def biased(report: Sequence[Bias]) -> list[Bias]:
    return [
        b
        for b in report
        if b.rookie and b.n >= MIN_BIAS_ROWS and not abs(b.relative) <= MAX_RELATIVE_BIAS
    ]


def strongest(bt: Backtest, names: Sequence[str] | None = None) -> str:
    """The baseline with the lowest pooled MSE on the first half of the test seasons,
    chosen before the rest are looked at (ties go to the first name). It is the bar a
    real model's pass rule is judged against."""
    names = list(names or bt.rows)
    if not names:
        raise ValueError("no models")
    half = set(bt.seasons[: max(1, len(bt.seasons) // 2)])

    def mse(name: str) -> float:
        errors = [(r.predicted - r.actual) ** 2 for r in bt.rows[name] if r.season in half]
        return sum(errors) / len(errors) if errors else math.inf

    return min(names, key=mse)


def passes_against_strongest(bt: Backtest, model: str, *, resamples: int = 2000) -> bool:
    """The pass rule on the pooled row against :func:`strongest` among the *other* models:
    the only comparison a real model's verdict may rest on, so nobody can pick the
    baseline after seeing the result. ``model`` must be scored in ``bt`` too."""
    others = [name for name in bt.rows if name != model]
    if model not in bt.rows or not others:
        raise ValueError("need the model and at least one baseline")
    return passes(compare(bt, model, strongest(bt, others), resamples=resamples))
