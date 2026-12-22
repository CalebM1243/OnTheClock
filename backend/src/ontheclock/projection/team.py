"""The team layer: how many passes and runs a team will call per game.

Team volume bounds every player: targets, carries and passing yards all come out of it.
Per game, a team's pass attempts and carries are partly persistent (offensive style,
pace) and partly regress to the league mean; a new head coach is the main reason for a
break. The model is a small ridge regression per target, fitted on earlier seasons only:

    y(season) = a + b1 x(season-1) + b2 x(season-2)

with a missing second season replaced by the first. The one pre-stated variant,
``ridge_level``, predicts deviations from the league level instead, so a league-wide
shift in pass volume moves the forecast:

    y(season) - L(season-1) = b1 (x(season-1) - L(season-1)) + b2 (x(season-2) - L(season-2))

where ``L`` is the league mean of a season. Compared with two baselines (the league mean
and last year's rate) by :func:`team_backtest`, with a bias report and a placebo that
shuffles which team owns which history. A head-coach-change term was tried and dropped:
64 changes in 2013-2025 moved pass attempts by -0.1 a game and the squared error not at
all (docs/PROJECTIONS.md).
"""

from __future__ import annotations

import dataclasses
import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from ontheclock.nflverse.cache import Cache
from ontheclock.projection.asof import AsOfData, PlayerWeek, SeasonStore, build_asof
from ontheclock.projection.harness import Bias
from ontheclock.projection.stats import Estimate, cluster_mean_ci

TARGETS = ("pass_attempts", "carries")
RIDGE = 1.0


@dataclass(frozen=True)
class TeamSeason:
    team: str
    season: int
    games: int
    pass_attempts: float
    """Per game (sacks not included)."""
    carries: float
    """Per game, by every player (a quarterback scramble counts)."""

    def value(self, target: str) -> float:
        return float(getattr(self, target))


def team_seasons(weeks: Sequence[PlayerWeek]) -> dict[tuple[str, int], TeamSeason]:
    """Per-game team volume from player rows. A team's games are the distinct weeks any
    of its players has a row (a bye week has none)."""
    attempts: defaultdict[tuple[str, int], float] = defaultdict(float)
    carries: defaultdict[tuple[str, int], float] = defaultdict(float)
    played: defaultdict[tuple[str, int], set[int]] = defaultdict(set)
    for w in weeks:
        if not w.team:
            continue
        key = (w.team, w.season)
        attempts[key] += w.stats.get("attempts", 0.0)
        carries[key] += w.stats.get("carries", 0.0)
        played[key].add(w.week)
    return {
        key: TeamSeason(
            key[0], key[1], len(weeks_), attempts[key] / len(weeks_), carries[key] / len(weeks_)
        )
        for key, weeks_ in played.items()
    }


def _league_means(table: Mapping[tuple[str, int], TeamSeason]) -> dict[tuple[int, str], float]:
    values: defaultdict[tuple[int, str], list[float]] = defaultdict(list)
    for (_, season), ts in table.items():
        for target in TARGETS:
            values[(season, target)].append(ts.value(target))
    return {key: float(np.mean(v)) for key, v in values.items()}


class TeamModel:
    """Predicts a team's per-game volume for the projected season from earlier seasons.

    ``level=True`` is the league-level variant described in the module docstring."""

    def __init__(self, *, ridge: float = RIDGE, level: bool = False) -> None:
        self.ridge = ridge
        self.level = level
        self.name = "ridge_level" if level else "ridge"

    def _features(
        self,
        table: Mapping[tuple[str, int], TeamSeason],
        means: Mapping[tuple[int, str], float],
        team: str,
        season: int,
        target: str,
    ) -> tuple[list[float], float] | None:
        """Features of ``team`` for ``season`` from earlier seasons, and the base the
        target is measured from (0 for the plain model, last season's league mean)."""
        one = table.get((team, season - 1))
        if one is None:
            return None
        two = table.get((team, season - 2))
        x1 = one.value(target)
        x2 = two.value(target) if two else x1
        if not self.level:
            return [1.0, x1, x2], 0.0
        l1 = means[(season - 1, target)]
        l2 = means.get((season - 2, target), l1) if two else l1
        return [x1 - l1, x2 - l2], l1

    def predict(self, asof: AsOfData) -> dict[str, dict[str, float]]:
        """Team -> target -> predicted per-game value, for every team seen last season."""
        table = team_seasons(asof.history)
        means = _league_means(table)
        out: dict[str, dict[str, float]] = defaultdict(dict)
        for target in TARGETS:
            coef = self._fit(asof, table, means, target)
            for team, season in table:
                if season != asof.season - 1:
                    continue
                found = self._features(table, means, team, asof.season, target)
                if found is not None:
                    row, base = found
                    out[team][target] = base + float(np.dot(coef, row))
        return dict(out)

    def _fit(
        self,
        asof: AsOfData,
        table: Mapping[tuple[str, int], TeamSeason],
        means: Mapping[tuple[int, str], float],
        target: str,
    ) -> np.ndarray:
        rows: list[list[float]] = []
        ys: list[float] = []
        for (team, season), ts in table.items():
            if season >= asof.season:
                continue
            found = self._features(table, means, team, season, target)
            if found is not None:
                rows.append(found[0])
                ys.append(ts.value(target) - found[1])
        width = 2 if self.level else 3
        if len(rows) < width + 1:
            # not enough history to fit: persist last year's rate
            coef = np.zeros(width)
            coef[0 if self.level else 1] = 1.0
            return coef
        x = np.asarray(rows)
        y = np.asarray(ys)
        penalty = self.ridge * np.eye(width)
        if not self.level:
            penalty[0, 0] = 0.0  # the intercept is not shrunk
        return np.asarray(np.linalg.solve(x.T @ x + penalty, x.T @ y))


def league_mean(asof: AsOfData) -> dict[str, dict[str, float]]:
    table = team_seasons(asof.history)
    last = [ts for (_, season), ts in table.items() if season == asof.season - 1]
    means = {t: float(np.mean([ts.value(t) for ts in last])) for t in TARGETS} if last else {}
    return {ts.team: dict(means) for ts in last}


def last_year(asof: AsOfData) -> dict[str, dict[str, float]]:
    table = team_seasons(asof.history)
    return {
        ts.team: {t: ts.value(t) for t in TARGETS}
        for (_, season), ts in table.items()
        if season == asof.season - 1
    }


def shuffled_teams(asof: AsOfData, rng: random.Random) -> AsOfData:
    """The same history with team identities rotated among the teams that played last
    season (a derangement), so no team keeps its own past. Used for the placebo: a
    model that reads team history must then lose to the league mean."""
    teams = sorted({w.team for w in asof.history if w.season == asof.season - 1 and w.team})
    order = list(teams)
    rng.shuffle(order)
    mapping = (
        {t: order[(i + 1) % len(order)] for i, t in enumerate(order)} if len(order) > 1 else {}
    )
    history = tuple(
        dataclasses.replace(w, team=mapping[w.team]) if w.team in mapping else w
        for w in asof.history
    )
    return dataclasses.replace(asof, history=history)


@dataclass(frozen=True)
class TeamComparison:
    target: str
    model: str
    baseline: str
    diff: Estimate
    """Mean squared error of the model minus the baseline's (negative = model better)."""
    seasons_better: int
    seasons: int
    model_mae: float
    baseline_mae: float


Errors = Mapping[tuple[int, str], float]
"""(season, team) -> predicted minus actual."""


def compare_errors(
    target: str, model: str, baseline: str, a: Errors, b: Errors, *, resamples: int = 2000
) -> TeamComparison | None:
    """Paired squared-error comparison over the (season, team) pairs both models cover."""
    keys = sorted(a.keys() & b.keys())
    if not keys:
        return None
    diffs = [a[k] ** 2 - b[k] ** 2 for k in keys]
    by_season: dict[int, list[float]] = defaultdict(list)
    for k, d in zip(keys, diffs, strict=True):
        by_season[k[0]].append(d)
    return TeamComparison(
        target,
        model,
        baseline,
        cluster_mean_ci(diffs, [k[1] for k in keys], resamples=resamples),
        sum(1 for v in by_season.values() if sum(v) / len(v) < 0),
        len(by_season),
        float(np.mean([abs(a[k]) for k in keys])),
        float(np.mean([abs(b[k]) for k in keys])),
    )


@dataclass(frozen=True)
class SeasonBias:
    model: str
    target: str
    season: int
    mean_error: float
    """Mean of predicted minus actual per game, over the teams scored."""


@dataclass(frozen=True)
class TeamResult:
    comparisons: list[TeamComparison]
    season_bias: list[SeasonBias]
    pooled_bias: list[Bias]
    """One per model and target; ``position`` holds ``model/target``."""


PAIRS = (
    ("last_year", "league_mean"),
    ("ridge", "last_year"),
    ("ridge", "league_mean"),
    ("ridge_level", "last_year"),
    ("ridge_level", "league_mean"),
    ("ridge_level", "ridge"),
)


def team_backtest(
    cache: Cache,
    seasons: Sequence[int],
    *,
    first_season: int,
    resamples: int = 2000,
    placebo: bool = False,
    seed: int = 0,
    store: SeasonStore | None = None,
) -> TeamResult:
    """Score the team layer against the league mean and last year, per target, with the
    signed error per season. ``placebo`` shuffles which team owns which history."""
    store = store or SeasonStore(cache)
    layers = [TeamModel(), TeamModel(level=True)]
    errors: dict[tuple[str, str], dict[tuple[int, str], float]] = defaultdict(dict)
    actuals_: dict[tuple[str, int], float] = defaultdict(float)
    counts: dict[tuple[str, int], int] = defaultdict(int)
    for season in sorted(seasons):
        asof = build_asof(cache, season, first_season=first_season, store=store)
        shown = shuffled_teams(asof, random.Random(f"{seed}/{season}")) if placebo else asof  # noqa: S311
        truth = team_seasons(store.weeks(season))
        predictions: dict[str, dict[str, dict[str, float]]] = {
            "league_mean": league_mean(shown),
            "last_year": last_year(shown),
        }
        for layer in layers:
            predictions[layer.name] = layer.predict(shown)
        for name, pred in predictions.items():
            for team, targets in pred.items():
                actual = truth.get((team, season))
                if actual is None:
                    continue
                for target, value in targets.items():
                    errors[(name, target)][(season, team)] = value - actual.value(target)
                    if name == "league_mean":
                        actuals_[(target, season)] += actual.value(target)
                        counts[(target, season)] += 1
    comparisons: list[TeamComparison] = []
    for target in TARGETS:
        for model, baseline in PAIRS:
            found = compare_errors(
                target,
                model,
                baseline,
                errors[(model, target)],
                errors[(baseline, target)],
                resamples=resamples,
            )
            if found is not None:
                comparisons.append(found)
    season_bias: list[SeasonBias] = []
    pooled: list[Bias] = []
    for (name, target), errs in sorted(errors.items()):
        per_season: dict[int, list[float]] = defaultdict(list)
        for (season, _), e in errs.items():
            per_season[season].append(e)
        season_bias += [
            SeasonBias(name, target, s, float(np.mean(v))) for s, v in sorted(per_season.items())
        ]
        n_actual = sum(counts[(target, s)] for s in per_season)
        mean_actual = sum(actuals_[(target, s)] for s in per_season) / n_actual if n_actual else 0.0
        pooled.append(
            Bias(
                f"{name}/{target}",
                False,
                len(errs),
                mean_actual,
                float(np.mean(list(errs.values()))),
            )
        )
    return TeamResult(comparisons, season_bias, pooled)
