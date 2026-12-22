"""The rookie layer: a first-year player's per-game stats from his draft slot and his team.

A rookie has no history, so the only priors are what is known in April: where he was
drafted (round and pick), the team's volume the year before, how much of it one incumbent
at his position held, and how many players the team took ahead of him at the position.
Each position and stat is a ridge fitted on earlier classes and compared, per game
played, with baselines fitted on the same classes (docs/PROJECTIONS.md):

* ``model``: the pick curve, a ridge on log pick and its square (the rank-implied rookie);
* ``position_mean``: the position's mean per game over earlier rookies;
* ``round_mean``: the mean by position and round (rounds 1-3, the rest pooled), the usual
  rookie rule of thumb;
* ``team_features``: the ablation: the pick curve plus the incumbent share, the team's
  volume and the players taken ahead (does the team add anything to the draft slot?).

Departures (free agency, trades) are not knowable from free data before the cutoff, so a
"vacated share" is out of reach here; the incumbent share is its closest as-of proxy.
Veterans who changed team are a separate measurement (#419, movers).
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from ontheclock.nflverse.cache import Cache
from ontheclock.projection.asof import AsOfData, SeasonStore, build_asof
from ontheclock.projection.harness import MIN_SEASONS_WON
from ontheclock.projection.stats import Estimate, cluster_mean_ci
from ontheclock.projection.usage import (
    MIN_GAMES,
    STATS_BY_POSITION,
    PlayerSeason,
    player_seasons,
    team_per_game,
)

RIDGE = 3.0
MIN_TRAIN = 30
"""Training rookies a position needs before its fit is used (else the position mean)."""
SCORED_ROUNDS = 3
"""Rounds scored (the harness population); all rounds are used for fitting."""
GROUP_COLUMN = {"QB": "attempts", "RB": "carries", "WR": "targets", "TE": "targets"}
"""The opportunity column that measures a position group's volume."""
FEATURES = ("log_pick", "log_pick_sq", "incumbent_share", "group_volume", "ahead")
PICK_ONLY = FEATURES[:2]
ROUND_ONLY = ("round1", "round2", "round3")
PAIRS = (
    ("model", "position_mean"),
    ("model", "round_mean"),
    ("team_features", "model"),
)
"""(challenger, baseline) pairs compared; the third asks what the team adds."""


def column_of(stat: str) -> str:
    """The player-week column behind a stat name."""
    return "passing_interceptions" if stat == "interceptions" else stat


@dataclass(frozen=True)
class Rookie:
    """One drafted skill player of a class, with what was known in April."""

    season: int
    player_id: str
    position: str
    team: str
    round: int
    pick: int
    incumbent_share: float
    """Largest share of the team's last-season volume (by the position's opportunity
    column) held by one player of the same position; 0 when the team has no data."""
    group_volume: float
    """The team's per-game volume of that column last season (0 when no data)."""
    ahead: int
    """Players of his position the team took earlier in the same draft."""


def features(rookie: Rookie) -> dict[str, float]:
    log_pick = math.log(max(rookie.pick, 1))
    return {
        "log_pick": log_pick,
        "log_pick_sq": log_pick * log_pick,
        "incumbent_share": rookie.incumbent_share,
        "group_volume": rookie.group_volume,
        "ahead": float(rookie.ahead),
        "round1": float(rookie.round == 1),
        "round2": float(rookie.round == 2),
        "round3": float(rookie.round == 3),
    }


def class_of(asof: AsOfData) -> list[Rookie]:
    """The drafted skill players of ``asof.season`` with their as-of team features. Reads
    nothing from the season itself."""
    season = asof.season
    lines = player_seasons(asof.history)
    volume = team_per_game(asof.history)
    picks = [
        p
        for p in sorted(asof.draft, key=lambda p: p.pick)
        if p.season == season and p.player_id and p.position in STATS_BY_POSITION
    ]
    seen: defaultdict[tuple[str, str], int] = defaultdict(int)
    out: list[Rookie] = []
    for p in picks:
        column = GROUP_COLUMN[p.position]
        share = _incumbent_share(lines, p.team, p.position, column, season - 1)
        group = volume.get((p.team, season - 1), {}).get(column, 0.0)
        out.append(
            Rookie(season, p.player_id, p.position, p.team, p.round, p.pick, share, group,
                   seen[(p.team, p.position)])
        )  # fmt: skip
        seen[(p.team, p.position)] += 1
    return out


def _incumbent_share(
    lines: Mapping[tuple[str, int], PlayerSeason],
    team: str,
    position: str,
    column: str,
    year: int,
) -> float:
    mine = [line for (_, y), line in lines.items() if y == year and line.team == team]
    total = sum(line.totals.get(column, 0.0) for line in mine)
    if total <= 0:
        return 0.0
    best = max(
        (line.totals.get(column, 0.0) for line in mine if line.position == position), default=0.0
    )
    return best / total


@dataclass(frozen=True)
class RookieRow:
    rookie: Rookie
    games: int
    per_game: Mapping[str, float]
    """Stat -> the rookie's own-season total over games played."""


def truth_of(store: SeasonStore, season: int, rookies: Sequence[Rookie]) -> list[RookieRow]:
    """Join a class with its first-season lines (those with at least ``MIN_GAMES`` games).
    The only reader of the class's own season: call it after predicting."""
    lines = player_seasons(store.weeks(season))
    out: list[RookieRow] = []
    for r in rookies:
        line = lines.get((r.player_id, season))
        if line is None or line.games < MIN_GAMES:
            continue
        stats = {s: line.per_game(column_of(s)) for s in STATS_BY_POSITION[r.position]}
        out.append(RookieRow(r, line.games, stats))
    return out


def _design(rookies: Sequence[Rookie], names: Sequence[str]) -> np.ndarray:
    return np.asarray([[features(r)[n] for n in names] for r in rookies], dtype=float)


class RookieModel:
    """Per position and stat: a ridge on ``names`` (standardised), fitted on earlier
    rookies; the position mean where a position has fewer than ``MIN_TRAIN`` of them."""

    def __init__(self, names: Sequence[str] = PICK_ONLY, ridge: float = RIDGE) -> None:
        self.names = tuple(names)
        self.ridge = ridge
        self.mean: dict[tuple[str, str], float] = {}
        self.fits: dict[tuple[str, str], tuple[np.ndarray, np.ndarray, np.ndarray]] = {}

    def fit(self, rows: Sequence[RookieRow]) -> RookieModel:
        by_position: defaultdict[str, list[RookieRow]] = defaultdict(list)
        for row in rows:
            by_position[row.rookie.position].append(row)
        for position, group in by_position.items():
            x = _design([r.rookie for r in group], self.names)
            mu, sd = x.mean(axis=0), x.std(axis=0)
            sd[sd < 1e-9] = 1.0
            z = np.hstack([np.ones((len(group), 1)), (x - mu) / sd])
            penalty = np.eye(z.shape[1]) * self.ridge
            penalty[0, 0] = 0.0
            for stat in STATS_BY_POSITION[position]:
                y = np.asarray([r.per_game[stat] for r in group])
                self.mean[(position, stat)] = float(y.mean())
                if len(group) >= MIN_TRAIN:
                    w = np.linalg.solve(z.T @ z + penalty, z.T @ y)
                    self.fits[(position, stat)] = (w, mu, sd)
        return self

    def predict(self, rookie: Rookie) -> dict[str, float] | None:
        """Stat -> per game (None when no training rookie of the position was seen)."""
        out: dict[str, float] = {}
        for stat in STATS_BY_POSITION[rookie.position]:
            key = (rookie.position, stat)
            if key not in self.mean:
                return None
            fit = self.fits.get(key)
            if fit is None:
                out[stat] = self.mean[key]
                continue
            w, mu, sd = fit
            z = (_design([rookie], self.names)[0] - mu) / sd
            out[stat] = float(w[0] + z @ w[1:])
        return out


def position_mean_model() -> RookieModel:
    """The ``position_mean`` baseline: a ridge with no features is the mean."""
    return RookieModel(names=())


def round_mean_model() -> RookieModel:
    """The ``round_mean`` baseline: round dummies with a negligible ridge are the means."""
    return RookieModel(names=ROUND_ONLY, ridge=1e-6)


def models_fitted_on(train: Sequence[RookieRow]) -> dict[str, RookieModel]:
    return {
        "model": RookieModel().fit(train),
        "position_mean": position_mean_model().fit(train),
        "round_mean": round_mean_model().fit(train),
        "team_features": RookieModel(FEATURES).fit(train),
    }


# ---------------------------------------------------------------- placebo


def shuffled_class(rookies: Sequence[Rookie], rng: random.Random) -> list[Rookie]:
    """The same class with each rookie's draft slot and team features rotated to another
    rookie of the same position (a derangement); the labels stay with the player."""
    groups: defaultdict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(rookies):
        groups[r.position].append(i)
    out = list(rookies)
    for members in groups.values():
        if len(members) < 2:
            continue
        order = list(members)
        rng.shuffle(order)
        for k, i in enumerate(order):
            d = rookies[order[(k + 1) % len(order)]]
            out[i] = Rookie(
                d.season, rookies[i].player_id, d.position, d.team, d.round, d.pick,
                d.incumbent_share, d.group_volume, d.ahead,
            )  # fmt: skip
    return out


# ---------------------------------------------------------------- scoring


@dataclass(frozen=True)
class RookieComparison:
    position: str
    stat: str
    challenger: str
    baseline: str
    round: str
    """``all`` of rounds 1-3 or ``1``, ``2``, ``3``."""
    diff: Estimate
    """Mean of (model squared error - baseline squared error) per game: negative is better."""
    seasons_better: int
    seasons: int
    n: int

    @property
    def wins(self) -> bool:
        return (
            self.diff.high < 0
            and self.seasons > 0
            and self.seasons_better >= math.ceil(MIN_SEASONS_WON * self.seasons)
        )


@dataclass(frozen=True)
class RookieResult:
    comparisons: list[RookieComparison]
    seasons: tuple[int, ...]
    direction: str
    placebo: bool


@dataclass(frozen=True)
class _Obs:
    season: int
    team: str
    position: str
    round: int
    stat: str
    errors: Mapping[str, float]
    """Model name -> squared error."""


def seasons_better(per_season: Mapping[int, Sequence[float]]) -> int:
    """In how many seasons the mean paired difference is below zero (model better)."""
    return sum(1 for v in per_season.values() if sum(v) / len(v) < 0)


def _compare(
    obs: Sequence[_Obs],
    position: str,
    stat: str,
    pair: tuple[str, str],
    rnd: str,
    resamples: int,
) -> RookieComparison | None:
    challenger, baseline = pair
    sel = [
        o
        for o in obs
        if o.position == position and o.stat == stat and (rnd == "all" or o.round == int(rnd))
    ]
    if not sel:
        return None
    diffs = [o.errors[challenger] - o.errors[baseline] for o in sel]
    per_season: defaultdict[int, list[float]] = defaultdict(list)
    for o, d in zip(sel, diffs, strict=True):
        per_season[o.season].append(d)
    interval = cluster_mean_ci(diffs, [(o.season, o.team) for o in sel], resamples=resamples)
    return RookieComparison(
        position,
        stat,
        challenger,
        baseline,
        rnd,
        interval,
        seasons_better(per_season),
        len(per_season),
        len(sel),
    )


def class_pairs(
    asofs: Mapping[int, AsOfData], seasons: Sequence[int], placebo: bool, seed: int
) -> dict[int, list[Rookie]]:
    """Each season's class (shuffled for the placebo)."""
    rng = random.Random(seed)  # noqa: S311
    classes = {s: class_of(asofs[s]) for s in sorted(seasons)}
    if placebo:
        classes = {s: shuffled_class(c, rng) for s, c in classes.items()}
    return classes


def train_seasons(season: int, available: Sequence[int], direction: str) -> list[int]:
    """Classes a fit may use for ``season``: earlier ones (``forward``, the real test) or
    only later ones (``reverse``, a diagnostic that is not causal)."""
    if direction == "forward":
        return [s for s in available if s < season]
    if direction == "reverse":
        return [s for s in available if s > season]
    raise ValueError(f"direction must be forward or reverse, not {direction!r}")


def predict_class(
    models: Mapping[str, RookieModel], rookies: Sequence[Rookie]
) -> dict[str, dict[str, dict[str, float]]]:
    """Player -> model -> stat -> prediction for the scored rookies of a class (a model
    with no training rookie of the position leaves the player out)."""
    out: dict[str, dict[str, dict[str, float]]] = {}
    for r in rookies:
        if r.round > SCORED_ROUNDS:
            continue
        got = {name: m.predict(r) for name, m in models.items()}
        if all(g is not None for g in got.values()):
            out[r.player_id] = {name: g for name, g in got.items() if g is not None}
    return out


def score_class(
    predictions: Mapping[str, Mapping[str, Mapping[str, float]]], rows: Sequence[RookieRow]
) -> list[_Obs]:
    """Squared errors of every model on the rookies it predicted."""
    out: list[_Obs] = []
    for row in rows:
        r = row.rookie
        by_model = predictions.get(r.player_id)
        if by_model is None:
            continue
        for stat, actual in row.per_game.items():
            errors = {name: (p[stat] - actual) ** 2 for name, p in by_model.items()}
            out.append(_Obs(r.season, r.team, r.position, r.round, stat, errors))
    return out


def rookie_backtest(
    cache: Cache,
    test_seasons: Sequence[int],
    *,
    first_season: int,
    resamples: int = 2000,
    placebo: bool = False,
    direction: str = "forward",
    seed: int = 0,
    store: SeasonStore | None = None,
) -> RookieResult:
    """Fit on other classes, score each test class, compare with the baselines (paired,
    clustered by team within season). The real season is read after the predictions."""
    store = store or SeasonStore(cache)
    every = list(range(first_season + 1, max(test_seasons) + 1))
    asofs = {s: build_asof(cache, s, first_season=first_season, store=store) for s in every}
    classes = class_pairs(asofs, every, placebo, seed)
    truth: dict[int, list[RookieRow]] = {}
    obs: list[_Obs] = []
    for season in sorted(test_seasons):
        used = train_seasons(season, every, direction)
        for s in used:
            if s not in truth:
                truth[s] = truth_of(store, s, classes[s])
        train = [row for s in used for row in truth[s]]
        predictions = predict_class(models_fitted_on(train), classes[season])
        if season not in truth:  # the class's own season, read only after predicting
            truth[season] = truth_of(store, season, classes[season])
        obs += score_class(predictions, truth[season])
    comparisons = [
        c
        for position in STATS_BY_POSITION
        for stat in STATS_BY_POSITION[position]
        for pair in PAIRS
        for rnd in ("all", "1", "2", "3")
        if (c := _compare(obs, position, stat, pair, rnd, resamples)) is not None
    ]
    return RookieResult(comparisons, tuple(sorted(test_seasons)), direction, placebo)
