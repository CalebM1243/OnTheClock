"""Fit and test :mod:`ontheclock.waivers.reserve` (``ontheclock backtest reserve-fit``).

A row is one reserve week of a regular (40% or more of his team's offensive snaps in his
games so far this season, or last season if none) and one later week his team plays:
did he take an offensive snap in it? Fitted on :data:`FIT`, scored on :data:`TEST`
against :data:`~ontheclock.waivers.live.RESERVE_RETURN`.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from ontheclock.domain.nfl import normalize_team
from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.waivers import reserve
from ontheclock.waivers.live import RESERVE_RETURN

TABLES = ("injuries", "weekly_rosters", "snap_counts")
FIT = (2022, 2023, 2024)
TEST = (2025, 2026)
POSITIONS = frozenset({"QB", "RB", "WR", "TE"})
SHORT_CODES = frozenset({"R05", "R40"})
"""Roster codes left out of the reserve list, as when the table was measured."""
MIN_SHARE = 0.4
LAST_WEEK_READ = 14
"""Reserve weeks after this have too few later weeks to say much."""
HORIZONS = (4, 17)
RIDGE = 2.0
"""Penalty on every weight but the weeks-ahead ones, which get only :data:`BASE_RIDGE`."""
BASE_RIDGE = 0.1
STEPS = 40
RESAMPLES = 2000
_log = logging.getLogger(__name__)

Array = NDArray[np.float64]
Rows = Iterable[Mapping[str, str]]


@dataclass(frozen=True)
class Row:
    season: int
    player: str
    games: int
    """Games missed in a row, this week's included."""
    ahead: int
    injury: str
    played: bool


def rows_for(
    season: int,
    rosters: Rows,
    snaps: Rows,
    injuries: Rows,
    last_share: Mapping[str, float],
) -> tuple[list[Row], dict[str, float]]:
    """``season``'s rows, and each player's mean snap share for the next season's."""
    listed = [r for r in rosters if r["game_type"] == "REG" and r["position"] in POSITIONS]
    ids = {r["pfr_id"]: r["gsis_id"] for r in reversed(listed) if r["pfr_id"]}
    team_weeks: dict[str | None, set[int]] = {}
    shares: dict[str, dict[int, float]] = {}
    last_week = 0
    for row in snaps:
        if row["game_type"] != "REG":
            continue
        week = int(row["week"])
        last_week = max(last_week, week)
        team_weeks.setdefault(normalize_team(row["team"]), set()).add(week)
        player = ids.get(row["pfr_player_id"])
        if player and float(row["offense_snaps"] or 0) > 0:
            shares.setdefault(player, {})[week] = float(row["offense_pct"] or 0)
    reported: dict[str, dict[int, str]] = {}
    for row in injuries:
        if injury := row["report_primary_injury"] or row["practice_primary_injury"]:
            reported.setdefault(row["gsis_id"], {})[int(row["week"])] = injury

    status = {(r["gsis_id"], int(r["week"])): r for r in listed}
    found: list[Row] = []
    for (player, week), entry in status.items():
        if entry["status"] != "RES" or entry["status_description_abbr"] in SHORT_CODES:
            continue
        if week > LAST_WEEK_READ:
            continue
        mine = shares.get(player, {})
        before = [w for w in mine if w < week]
        share = sum(mine[w] for w in before) / len(before) if before else last_share.get(player, 0)
        if share < MIN_SHARE:
            continue
        team = team_weeks.get(normalize_team(entry["team"]), set())
        since = max(before, default=0)
        games = sum(1 for w in team if since < w <= week)
        if games < 1:
            continue
        known = [v for w, v in sorted(reported.get(player, {}).items()) if w <= week]
        for later in range(week + 1, last_week + 1):
            if later in team:
                found.append(
                    Row(season, player, games, later - week, known[-1] if known else "",
                        later in mine)
                )  # fmt: skip
    means = {p: sum(v.values()) / len(v) for p, v in shares.items()}
    return found, means


def load(root: Path, seasons: Sequence[int] = FIT + TEST) -> list[Row]:
    """The rows of ``seasons`` from the nflverse cache at ``root``."""
    cache = Cache(root)
    wanted = sorted({*seasons, *(s - 1 for s in seasons)})
    fix = (
        f"Run: ontheclock nflverse fetch --out {root} --seasons "
        f"{wanted[0]}-{wanted[-1]} --tables {' '.join(TABLES)}"
    )
    found: list[Row] = []
    share: dict[str, float] = {}
    for season in wanted:
        try:
            rows, share = rows_for(
                season,
                cache.rows("weekly_rosters", season),
                cache.rows("snap_counts", season),
                cache.rows("injuries", season) if season in seasons else [],
                share,
            )
        except NflverseError as error:
            raise NflverseError(f"{error}. {fix}") from error
        if season in seasons:
            found += rows
            _log.info("%s: %d reserve rows", season, len(rows))
    return found


def _matrix(rows: Sequence[Row], names: Sequence[str], body: bool) -> Array:
    matrix = np.zeros((len(rows), len(names)))
    column = {name: i for i, name in enumerate(names)}
    for i, row in enumerate(rows):
        part = reserve.group(row.injury) if body else "other"
        for name, value in reserve.features(row.ahead, row.games, part).items():
            matrix[i, column[name]] = value
    return matrix


def feature_names(body: bool) -> list[str]:
    names = [f"ahead_{a}" for a in range(1, reserve.AHEAD_CAP + 1)]
    for name, _, _ in reserve.GAMES_BUCKETS:
        names += [f"missed_{name}", f"missed_{name}_soon"]
    return [*names, "soft", "knee"] if body else names


def fit(rows: Sequence[Row], body: bool = True) -> dict[str, float]:
    """Ridge-penalised logistic regression, by Newton's method."""
    if not rows:
        raise ValueError("no rows to fit")
    names = feature_names(body)
    x = _matrix(rows, names, body)
    y = np.array([r.played for r in rows], dtype=float)
    penalty = np.array(
        [BASE_RIDGE if n.startswith("ahead_") else BASE_RIDGE + RIDGE for n in names]
    )
    weights = np.zeros(len(names))
    for _ in range(STEPS):
        p = 1.0 / (1.0 + np.exp(-x @ weights))
        gradient = x.T @ (y - p) - penalty * weights
        hessian = (x * (p * (1 - p))[:, None]).T @ x + np.diag(penalty)
        weights += np.linalg.solve(hessian, gradient)
    return {n: float(w) for n, w in zip(names, weights, strict=True)}


@dataclass(frozen=True)
class Score:
    rows: int
    players: int
    today: float
    """Brier score of the one table."""
    changes: tuple[tuple[str, float, float, float], ...]
    """``(name, change in Brier, 2.5%, 97.5%)``, ranges from resampled player-seasons."""


def score(test: Sequence[Row], train: Sequence[Row]) -> Score:
    if not test:
        raise ValueError("no rows to score")
    y = np.array([r.played for r in test], dtype=float)
    table = np.array([RESERVE_RETURN[min(r.ahead, len(RESERVE_RETURN)) - 1] for r in test])
    today = (table - y) ** 2
    keys = [f"{r.player} {r.season}" for r in test]
    players, who = np.unique(keys, return_inverse=True)
    drawn = np.random.default_rng(0).multinomial(
        len(players), np.ones(len(players)) / len(players), RESAMPLES
    )
    counts = drawn @ np.bincount(who)
    changes = []
    for name, body in (("games missed", False), ("games missed and injury", True)):
        weights = fit(train, body)
        x = _matrix(test, list(weights), body)
        p = 1.0 / (1.0 + np.exp(-x @ np.array(list(weights.values()))))
        change = (p - y) ** 2 - today
        spread = drawn @ np.bincount(who, change) / counts
        low, high = np.quantile(spread, (0.025, 0.975))
        changes.append((name, float(change.mean()), float(low), float(high)))
    return Score(len(test), len(players), float(today.mean()), tuple(changes))


def report(rows: Sequence[Row]) -> str:
    """The test on :data:`TEST` and the constants fitted on :data:`FIT`."""
    lines = []
    for horizon in HORIZONS:
        within = [r for r in rows if r.ahead <= horizon]
        found = score(
            [r for r in within if r.season in TEST], [r for r in within if r.season in FIT]
        )
        lines.append(
            f"# weeks ahead up to {horizon}: {found.rows} rows, {found.players} player-seasons, "
            f"Brier one table {found.today:.4f}"
        )
        lines += [f"#   {n} {c:+.4f} [{lo:+.4f}, {hi:+.4f}]" for n, c, lo, hi in found.changes]
    lines.append("WEIGHTS: Mapping[str, float] = {")
    weights = fit([r for r in rows if r.season in FIT])
    lines += [f'    "{k}": {v:.3f},' for k, v in weights.items()]
    lines.append("}")
    return "\n".join(lines)
