"""Fit the chance-to-play models of :mod:`ontheclock.waivers.reports`
(``ontheclock backtest chance-fit``).

Each week of 2020-2024, the top players of each position (by the in-season points
estimate at that week) whose team plays (byes left out, from the schedule; so are players
no roster of the season names, whose "on no roster" would only mean a missing id): did he play
that week, and each of the next :data:`HORIZON` weeks his team plays? Ridge-penalised
logistic regression. The error reported is leave-one-season-out (each season predicted
by the others' fit) beside the ``results`` news estimate's on the same rows; the
constants are fitted on every season.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ontheclock.domain.enums import Position
from ontheclock.waivers import reports as rp
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.stats import SeasonStats

SEASONS = (2020, 2021, 2022, 2023, 2024)
TOP: Mapping[Position, int] = {
    Position.QB: 32,
    Position.RB: 70,
    Position.WR: 90,
    Position.TE: 32,
    Position.K: 32,
}
HORIZON = 6
RIDGE = 1.0
MAX_STEPS = 40
MODELS = ("THIS_WEEK", "AHEAD_WEDNESDAY", "AHEAD_KICKOFF")


@dataclass(frozen=True)
class Row:
    features: rp.Features
    played: bool
    baseline: float
    season: int


@dataclass(frozen=True)
class Fit:
    weights: Mapping[str, float]
    rows: int
    brier: float
    """Leave-one-season-out."""
    baseline: float
    seasons_better: int
    seasons: int


def rows_for(season: int, stats: SeasonStats, reports: rp.SeasonReports) -> dict[str, list[Row]]:
    knowledge = Knowledge(stats)
    out: dict[str, list[Row]] = {name: [] for name in MODELS}
    for week in range(1, stats.weeks + 1):
        for position, count in TOP.items():
            here = [
                p
                for p, q in stats.positions.items()
                if q is position
                and stats.has_game(p, week)
                and not reports.on_bye(p, week, week)
                and reports.listed(p)
            ]
            here.sort(key=lambda p: (-knowledge.per_game(p, week), p))
            for player in here[:count]:
                _player_rows(out, season, knowledge, reports, player, week)
    return out


def _player_rows(
    out: dict[str, list[Row]],
    season: int,
    knowledge: Knowledge,
    reports: rp.SeasonReports,
    player: str,
    week: int,
) -> None:
    stats = knowledge.stats
    missed, share = reports.history(stats, player, week)
    out["THIS_WEEK"].append(
        Row(
            rp.this_week_features(reports, player, week, missed, share),
            player in stats.week_points(week),
            knowledge.results_chance(player, week, week),
            season,
        )
    )
    team = stats.team_before(player, week)
    # Wednesday of `week` reads week - 1 with its games played; before kickoff reads
    # `week` with its games still to come. Both count games before `week` here.
    for name, read in (("AHEAD_WEDNESDAY", week - 1), ("AHEAD_KICKOFF", week)):
        if read < 1:
            continue
        known = rp.state(reports, player, read, missed, share)
        for later in range(read + 1, min(stats.weeks, read + HORIZON) + 1):
            if team not in stats.teams_playing[later - 1] or reports.on_bye(player, read, later):
                continue
            out[name].append(
                Row(
                    rp.ahead_features(known, later - read),
                    player in stats.week_points(later),
                    knowledge.results_chance(player, later, week),
                    season,
                )
            )


def _newton(x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.float64]:
    weights = np.zeros(x.shape[1])
    for _ in range(MAX_STEPS):
        p = 1.0 / (1.0 + np.exp(-x @ weights))
        gradient = x.T @ (y - p) - RIDGE * weights
        hessian = (x * (p * (1.0 - p))[:, None]).T @ x + RIDGE * np.eye(len(weights))
        step = np.linalg.solve(hessian, gradient)
        weights += step
        if np.abs(step).max() < 1e-7:
            break
    return weights


def fit(rows: Sequence[Row]) -> Fit:
    if not rows:
        raise ValueError("no rows to fit")
    names = sorted({n for r in rows for n in r.features})
    x = np.array([[r.features.get(n, 0.0) for n in names] for r in rows])
    y = np.array([r.played for r in rows], dtype=float)
    season = np.array([r.season for r in rows])
    baseline = (np.array([r.baseline for r in rows]) - y) ** 2
    seasons = sorted(set(season.tolist()))
    predicted = np.zeros(len(y))
    for held in seasons:
        rest = season != held if len(seasons) > 1 else season == held
        weights = _newton(x[rest], y[rest])
        predicted[season == held] = 1.0 / (1.0 + np.exp(-x[season == held] @ weights))
    error = (predicted - y) ** 2
    better = sum(
        float(error[season == s].mean()) < float(baseline[season == s].mean()) for s in seasons
    )
    weights = _newton(x, y)
    return Fit(
        {n: float(w) for n, w in zip(names, weights, strict=True)},
        len(rows),
        float(error.mean()),
        float(baseline.mean()),
        int(better),
        len(seasons),
    )


def report(fits: Mapping[str, Fit]) -> str:
    lines = []
    for name, f in fits.items():
        lines.append(
            f"# {name}: {f.rows} rows, Brier {f.brier:.4f} left out "
            f"(results news {f.baseline:.4f}), better in {f.seasons_better} of {f.seasons} seasons"
        )
    for name, f in fits.items():
        lines.append(f"{name}: Mapping[str, float] = {{")
        lines += [f'    "{k}": {v:.3f},' for k, v in f.weights.items()]
        lines.append("}")
    return "\n".join(lines)
