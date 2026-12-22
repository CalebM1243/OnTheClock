"""The stat model: the layers put together into a season points projection.

For each player of the harness population (veterans and drafted rookies), as of a past
preseason and from earlier seasons only:

* **stats per game**: veterans get the usage layer where it beat the one-parameter blend
  (touchdown rates; docs/PROJECTIONS.md) and the blend of last season's rate and the
  position mean everywhere else; rookies get the draft-slot pick curve;
* **games**: the expected share of the team's games from the games-played distribution
  (veterans: the multinomial fit; rookies: the mean share of earlier classes by round);
* **points**: stats times each scoring's weights, plus a position constant for what no
  layer models (fumbles lost, two-point conversions), times expected games.

A player a layer cannot price falls back to the ``shrunk`` baseline, named in the output
(``Provenance.source``), so the model never leaves a hole and its gain is always against
a bar it also stands on.
"""

from __future__ import annotations

import dataclasses
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from ontheclock.projection.actuals import SCORINGS
from ontheclock.projection.asof import AsOfData
from ontheclock.projection.baselines import (
    DEFAULT_QUOTAS,
    POSITIONS,
    Candidate,
    LastYear,
    Projection,
    Shrunk,
    games_share,
    team_games,
)
from ontheclock.projection.games import (
    BINS,
    GameModel,
    GameRow,
    _season_rows,
    flat_distribution,
)
from ontheclock.projection.rookies import (
    Rookie,
    RookieModel,
    RookieRow,
    column_of,
)
from ontheclock.projection.usage import (
    MIN_GAMES,
    STATS_BY_POSITION,
    VARIANTS,
    PlayerSeason,
    UsageModel,
    _position_means,
    blend_weight,
    player_seasons,
)

NFLVERSE_STANDARD: Mapping[str, float] = {
    "passing_yards": 0.04,
    "passing_tds": 4.0,
    "interceptions": -2.0,
    "rushing_yards": 0.1,
    "rushing_tds": 6.0,
    "receiving_yards": 0.1,
    "receiving_tds": 6.0,
}
"""What nflverse's ``fantasy_points`` pays per unit (the harness's answer key). Receptions
add 1 (ppr) or 0.5 (half) on top."""
RECEPTION_POINTS: Mapping[str, float] = {"ppr": 1.0, "half": 0.5, "std": 0.0}
FULL_STATS = frozenset({("RB", "rushing_tds"), ("WR", "receiving_tds"), ("TE", "receiving_tds")})
"""The (position, stat) pairs where the usage layer beat the one-parameter blend on
2015-2025 (docs/PROJECTIONS.md); every other stat uses the blend."""
FULL = next(v for v in VARIANTS if v.name == "full")
OTHER_YEARS = 3
"""Seasons of history the "other points" constant (fumbles, two-pointers) is fitted on."""
ROOKIE_FIRST_GAMES = MIN_GAMES


@dataclass(frozen=True)
class Provenance:
    """Where each player's number came from (``veteran``, ``rookie`` or ``shrunk``)."""

    source: str


def stat_points(stats: Mapping[str, float], scoring: str) -> float:
    """Points per game of a per-game stat line under one of the three scorings."""
    base = sum(w * stats.get(stat, 0.0) for stat, w in NFLVERSE_STANDARD.items())
    return base + RECEPTION_POINTS[scoring] * stats.get("receptions", 0.0)


def _real_points(ps: PlayerSeason, scoring: str) -> float:
    """A season's real points under a scoring, from nflverse's two totals."""
    std = ps.totals.get("fantasy_points", 0.0)
    ppr = ps.totals.get("fantasy_points_ppr", 0.0)
    return {"std": std, "ppr": ppr, "half": (std + ppr) / 2}[scoring]


def other_points(
    lines: Mapping[tuple[str, int], PlayerSeason], season: int
) -> dict[str, dict[str, float]]:
    """Position -> scoring -> mean points per game that the modelled stats do not explain
    (fumbles lost, two-point conversions), over the last ``OTHER_YEARS`` seasons."""
    sums: defaultdict[tuple[str, str], float] = defaultdict(float)
    games: defaultdict[str, int] = defaultdict(int)
    for (_pid, year), ps in lines.items():
        if not season - OTHER_YEARS <= year < season or ps.games < MIN_GAMES:
            continue
        if ps.position not in POSITIONS:
            continue
        # only what the layers model for this position: a receiver's rushing, say, is part
        # of the residual, since the projection will not carry it
        stats = {
            s: ps.totals.get(column_of(s), 0.0)
            for s in (*NFLVERSE_STANDARD, "receptions")
            if s in STATS_BY_POSITION[ps.position]
        }
        games[ps.position] += ps.games
        for scoring in SCORINGS:
            sums[(ps.position, scoring)] += _real_points(ps, scoring) - stat_points(stats, scoring)
    return {pos: {s: sums[(pos, s)] / games[pos] for s in SCORINGS} for pos in games if games[pos]}


def _by_year(
    lines: Mapping[tuple[str, int], PlayerSeason],
) -> dict[int, dict[tuple[str, int], PlayerSeason]]:
    out: dict[int, dict[tuple[str, int], PlayerSeason]] = defaultdict(dict)
    for key, ps in lines.items():
        out[key[1]][key] = ps
    return out


def veteran_stats(
    asof: AsOfData,
    lines: Mapping[tuple[str, int], PlayerSeason],
    pids: Sequence[str],
    first_season: int,
) -> dict[str, dict[str, float]]:
    """Per game stats of veterans: the usage layer on its winning stats, the blend of last
    season's rate and the position mean on the rest (players with no usable last season
    are left out)."""
    season = asof.season
    full = UsageModel(FULL).predict(asof, pids)
    means = _position_means(lines, season)
    years = _by_year(lines)
    weights: dict[tuple[str, str], float] = {}
    out: dict[str, dict[str, float]] = {}
    for pid in pids:
        last = lines.get((pid, season - 1))
        if last is None or last.games < MIN_GAMES or last.position not in POSITIONS:
            continue
        stats: dict[str, float] = {}
        for stat in STATS_BY_POSITION[last.position]:
            column = column_of(stat)
            if (last.position, stat) in FULL_STATS and pid in full:
                stats[stat] = full[pid][stat]
                continue
            key = (last.position, column)
            if key not in weights:
                weights[key] = blend_weight(years, last.position, column, season, first_season)
            w = weights[key]
            mean = means.get(key, 0.0)  # a column nobody recorded is zero for everyone
            stats[stat] = w * last.per_game(column) + (1 - w) * mean
        out[pid] = stats
    return out


# ---------------------------------------------------------------- games


def _history_game_rows(
    asof: AsOfData, lines: Mapping[tuple[str, int], PlayerSeason], first_season: int
) -> tuple[list[GameRow], dict[int, float]]:
    """Training rows of every earlier season (each built from history cut before it) and
    the mean share of team games played in each bin."""
    rows: list[GameRow] = []
    share_sum: defaultdict[int, float] = defaultdict(float)
    share_n: defaultdict[int, int] = defaultdict(int)
    for year in range(first_season + 2, asof.season):
        # a season's rows read only the three seasons before it: a view of just those
        # is the same answer from a fraction of the history
        view = dataclasses.replace(
            asof,
            season=year,
            history=tuple(w for w in asof.history if year - 3 <= w.season < year),
        )
        played = {pid: ps.games for (pid, y), ps in lines.items() if y == year}
        made = _season_rows(view, played, DEFAULT_QUOTAS)
        rows += made
        total = team_games(asof, year)
        for r in made:
            share_sum[r.actual] += played.get(r.player_id, 0) / total
            share_n[r.actual] += 1
    return rows, {b: share_sum[b] / share_n[b] for b in share_n if share_n[b]}


def expected_games(
    asof: AsOfData,
    lines: Mapping[tuple[str, int], PlayerSeason],
    first_season: int,
) -> dict[str, float]:
    """Veteran -> expected games this season: the games distribution times the mean share
    of each bin, times the team's games."""
    rows, bin_share = _history_game_rows(asof, lines, first_season)
    model = GameModel().fit(rows)
    flats: dict[str, np.ndarray] = {}
    mean = np.asarray([bin_share.get(b, 0.0) for b in range(BINS)])
    out: dict[str, float] = {}
    for r in _season_rows(asof, {}, DEFAULT_QUOTAS):
        probs = model.predict(r)
        if probs is None:
            flats.setdefault(r.position, flat_distribution(rows, r.position))
            probs = flats[r.position]
        out[r.player_id] = float(probs @ mean) * team_games(asof, asof.season)
    return out


# ---------------------------------------------------------------- rookies


def rookie_training(
    asof: AsOfData, lines: Mapping[tuple[str, int], PlayerSeason], first_season: int
) -> tuple[list[RookieRow], dict[int, float]]:
    """First-year rows of the classes inside the history (a pick-only ``Rookie``) and the
    mean share of team games played in the first year by round (rounds 1-3)."""
    rows: list[RookieRow] = []
    share: defaultdict[int, list[float]] = defaultdict(list)
    for p in asof.draft:
        if not first_season <= p.season < asof.season or not p.player_id:
            continue
        if p.position not in POSITIONS:
            continue
        line = lines.get((p.player_id, p.season))
        if p.round <= 3:
            share[p.round].append((line.games if line else 0) / team_games(asof, p.season))
        if line is None or line.games < ROOKIE_FIRST_GAMES:
            continue
        rookie = Rookie(p.season, p.player_id, p.position, p.team, p.round, p.pick, 0.0, 0.0, 0)
        stats = {s: line.per_game(column_of(s)) for s in STATS_BY_POSITION[p.position]}
        rows.append(RookieRow(rookie, line.games, stats))
    return rows, {r: float(np.mean(v)) for r, v in share.items() if v}


# ---------------------------------------------------------------- the model


class StatModel:
    """The assembled stat model as a harness projector."""

    name = "stat_model"

    def __init__(self) -> None:
        self.provenance: dict[str, Provenance] = {}

    def project(self, asof: AsOfData, candidates: Sequence[Candidate]) -> dict[str, Projection]:
        seasons = asof.seasons()
        first = seasons[0] if seasons else asof.season
        lines = player_seasons(asof.history)
        fallback = Shrunk().project(asof, candidates)
        other = other_points(lines, asof.season)
        vets = [c.player_id for c in candidates if not c.rookie]
        stats = veteran_stats(asof, lines, vets, first)
        games = expected_games(asof, lines, first)
        trained, round_share = rookie_training(asof, lines, first)
        model = RookieModel().fit(trained)
        self.provenance = {}
        out: dict[str, Projection] = {}
        for c in candidates:
            per_game: Mapping[str, float] | None
            expected: float | None
            if c.rookie:
                per_game, expected = self._rookie(asof, c, model, round_share)
                source = "rookie"
            else:
                per_game, expected = stats.get(c.player_id), games.get(c.player_id)
                source = "veteran"
            if per_game is None or expected is None or c.position not in other:
                out[c.player_id] = fallback[c.player_id]
                self.provenance[c.player_id] = Provenance("shrunk")
                continue
            extra = other[c.position]
            out[c.player_id] = Projection(
                {s: expected * (stat_points(per_game, s) + extra[s]) for s in SCORINGS},
                expected,
            )
            self.provenance[c.player_id] = Provenance(source)
        return out

    @staticmethod
    def _rookie(
        asof: AsOfData, c: Candidate, model: RookieModel, round_share: Mapping[int, float]
    ) -> tuple[dict[str, float] | None, float | None]:
        pick = next(
            (p for p in asof.draft if p.player_id == c.player_id and p.season == asof.season), None
        )
        if pick is None or pick.round not in round_share:
            return None, None
        rookie = Rookie(
            asof.season, c.player_id, c.position, pick.team, pick.round, pick.pick, 0.0, 0.0, 0
        )
        stats = model.predict(rookie)
        return stats, round_share[pick.round] * team_games(asof, asof.season)


class PositionMean:
    """Reference for the placebo: every veteran gets the position's mean points per game of
    last season's players (4 games or more) times the position's usual share of games;
    rookies get the ``last_year`` baseline's rookie mean. It uses no player history at all,
    so on shuffled history it is what a model that learns to ignore history should match."""

    name = "position_mean"

    def project(self, asof: AsOfData, candidates: Sequence[Candidate]) -> dict[str, Projection]:
        lines = player_seasons(asof.history)
        season = asof.season
        pts: defaultdict[tuple[str, str], float] = defaultdict(float)
        games: defaultdict[str, int] = defaultdict(int)
        for (_pid, year), ps in lines.items():
            if year != season - 1 or ps.games < MIN_GAMES or ps.position not in POSITIONS:
                continue
            games[ps.position] += ps.games
            for scoring in SCORINGS:
                pts[(ps.position, scoring)] += _real_points(ps, scoring)
        rookies = LastYear().project(asof, [c for c in candidates if c.rookie])
        out: dict[str, Projection] = dict(rookies)
        for c in candidates:
            if c.rookie:
                continue
            total = games_share(asof, c.position) * team_games(asof, season)
            rate = {
                s: pts[(c.position, s)] / games[c.position] if games[c.position] else 0.0
                for s in SCORINGS
            }
            out[c.player_id] = Projection({s: rate[s] * total for s in SCORINGS}, total)
        return out
