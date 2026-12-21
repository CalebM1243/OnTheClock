"""The team layer: how many passes and runs a team will call per game.

Team volume bounds every player: targets, carries and passing yards all come out of it.
Per game, a team's pass attempts and carries are partly persistent (offensive style,
pace) and partly regress to the league mean; a new head coach is the main reason for a
break. The model is a small ridge regression per target, fitted on earlier seasons only:

    y(season) = a + b1 x(season-1) + b2 x(season-2)

with a missing second season replaced by the first. Compared with two baselines (the
league mean and last year's rate) by :func:`team_backtest`. A head-coach-change term was
tried and dropped: 64 changes in 2013-2025 moved pass attempts by -0.1 a game and the
squared error not at all (docs/PROJECTIONS.md).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from ontheclock.nflverse.cache import Cache
from ontheclock.projection.asof import AsOfData, PlayerWeek, SeasonStore, build_asof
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


def _row(
    table: Mapping[tuple[str, int], TeamSeason], team: str, season: int, target: str
) -> list[float] | None:
    one = table.get((team, season - 1))
    if one is None:
        return None
    two = table.get((team, season - 2))
    x1 = one.value(target)
    x2 = two.value(target) if two else x1
    return [1.0, x1, x2]


class TeamModel:
    """Predicts a team's per-game volume for the projected season from earlier seasons."""

    name = "ridge"

    def __init__(self, *, ridge: float = RIDGE) -> None:
        self.ridge = ridge

    def predict(self, asof: AsOfData) -> dict[str, dict[str, float]]:
        """Team -> target -> predicted per-game value, for every team seen last season."""
        table = team_seasons(asof.history)
        out: dict[str, dict[str, float]] = defaultdict(dict)
        for target in TARGETS:
            coef = self._fit(asof, table, target)
            for team, season in table:
                if season != asof.season - 1:
                    continue
                row = _row(table, team, asof.season, target)
                if row is not None:
                    out[team][target] = float(np.dot(coef, row))
        return dict(out)

    def _fit(
        self, asof: AsOfData, table: Mapping[tuple[str, int], TeamSeason], target: str
    ) -> np.ndarray:
        rows: list[list[float]] = []
        ys: list[float] = []
        for (team, season), ts in table.items():
            if season >= asof.season:
                continue
            row = _row(table, team, season, target)
            if row is not None:
                rows.append(row)
                ys.append(ts.value(target))
        width = 3
        if len(rows) < width + 1:
            # not enough history to fit: persist last year's rate
            coef = np.zeros(width)
            coef[1] = 1.0
            return coef
        x = np.asarray(rows)
        y = np.asarray(ys)
        penalty = self.ridge * np.eye(width)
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


def team_backtest(
    cache: Cache,
    seasons: Sequence[int],
    *,
    first_season: int,
    resamples: int = 2000,
    store: SeasonStore | None = None,
) -> list[TeamComparison]:
    """Score the team layer against the league mean and last year, per target."""
    store = store or SeasonStore(cache)
    layer = TeamModel()
    errors: dict[tuple[str, str], list[tuple[int, str, float]]] = defaultdict(list)
    for season in sorted(seasons):
        asof = build_asof(cache, season, first_season=first_season, store=store)
        truth = team_seasons(store.weeks(season))
        predictions: dict[str, dict[str, dict[str, float]]] = {
            "league_mean": league_mean(asof),
            "last_year": last_year(asof),
            layer.name: layer.predict(asof),
        }
        for name, pred in predictions.items():
            for team, targets in pred.items():
                actual = truth.get((team, season))
                if actual is None:
                    continue
                for target, value in targets.items():
                    errors[(name, target)].append((season, team, value - actual.value(target)))
    out: list[TeamComparison] = []
    for target in TARGETS:
        for model, baseline in (
            ("last_year", "league_mean"),
            ("ridge", "last_year"),
            ("ridge", "league_mean"),
        ):
            a = {(s, t): e for s, t, e in errors[(model, target)]}
            b = {(s, t): e for s, t, e in errors[(baseline, target)]}
            keys = sorted(a.keys() & b.keys())
            if not keys:
                continue
            diffs = [a[k] ** 2 - b[k] ** 2 for k in keys]
            by_season: dict[int, list[float]] = defaultdict(list)
            for k, d in zip(keys, diffs, strict=True):
                by_season[k[0]].append(d)
            out.append(
                TeamComparison(
                    target,
                    model,
                    baseline,
                    cluster_mean_ci(diffs, [k[1] for k in keys], resamples=resamples),
                    sum(1 for v in by_season.values() if sum(v) < 0),
                    len(by_season),
                    float(np.mean([abs(a[k]) for k in keys])),
                    float(np.mean([abs(b[k]) for k in keys])),
                )
            )
    return out
