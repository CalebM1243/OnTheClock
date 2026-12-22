"""Fit what an injury costs from nflverse history (#422 part B).

The question for each class of injury news: of a season's games, what share does a player
with that week-1 status go on to play, compared with players who were active in week 1?

* **Population:** QB, RB, WR and TE on a week-1 roster who averaged :data:`MIN_PPG` PPR
  points a game the season before.
* **Share:** weeks with a stat line over the season's games (16 before 2021, 17 from
  2021). No stat line in the season is no games. The effect multiplies a projection made
  before the news, so that projection already holds any decline that was expected. The
  points scored against last season's points a game are printed beside it, for
  information: they also count what a player had lost before the injury.
* **Classes:** ``injury:out_short`` is week-1 inactive (``INA``, recorded from 2020);
  ``injury:out_long`` is on a reserve list he can return from (``PUP``, or description
  ``R04``, ``R48``, ``P04``).

Each share is shrunk toward 1 with the weight of :data:`PRIOR_N` players, and a class with
fewer than :data:`MIN_N` player-seasons, or an interval that reaches 1, is not priced.
Seasons before :data:`FIRST_SEASON` are refused: their week-1 status was written back from
what happened later.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

import numpy as np

from ontheclock.news.effects import parse_effects
from ontheclock.nflverse.cache import Cache

FIRST_SEASON = 2016
POSITIONS = frozenset({"QB", "RB", "WR", "TE"})
MIN_PPG = 8.0
PRIOR_N = 10
"""The weight, in players, of "no effect" in each share. Fixed in advance, not tuned."""
MIN_N = 15
RESAMPLES = 4000
SEED = 422
RETURNABLE = frozenset({"R04", "R48", "P04"})

Row = Mapping[str, str]


class FitError(ValueError):
    """Data the fit refuses."""


def _inactive(row: Row) -> bool:
    return row["status"] == "INA"


def _can_return(row: Row) -> bool:
    return row["status"] == "PUP" or row["status_description_abbr"] in RETURNABLE


CLASS_ROWS: dict[str, Callable[[Row], bool]] = {
    "injury:out_short": _inactive,
    "injury:out_long": _can_return,
}


def season_games(season: int) -> int:
    return 16 if season < 2021 else 17


@dataclass(frozen=True)
class SeasonLine:
    points: float
    games: int


def season_lines(rows: Iterable[Row], season: int) -> dict[str, SeasonLine]:
    """Regular-season PPR points and games played per skill player. Refuses a season
    that is not finished: its shares would be too low."""
    points: dict[str, float] = {}
    weeks: dict[str, set[int]] = {}
    last = 0
    for row in rows:
        if row["season_type"] != "REG":
            continue
        try:
            week = int(row["week"])
            value = float(row["fantasy_points_ppr"] or 0.0)
        except (KeyError, ValueError):
            raise FitError(f"{season} player_stats: no usable week or PPR points") from None
        if not math.isfinite(value):
            raise FitError(f"{season} player_stats: PPR points are not a number")
        last = max(last, week)
        if row["position"] in POSITIONS and row["player_id"]:
            player = row["player_id"]
            points[player] = points.get(player, 0.0) + value
            weeks.setdefault(player, set()).add(week)
    final = season_games(season) + 1  # one bye week
    if last < final:
        raise FitError(f"{season} player_stats ends at week {last}, not {final}: not a full season")
    return {p: SeasonLine(points[p], len(weeks[p])) for p in points}


@dataclass(frozen=True)
class Sample:
    """One player-season of the population."""

    player_id: str
    season: int
    games: float
    """Games with a stat line over the season's games."""
    points: float
    """PPR points over last season's points a game times the season's games."""
    status: str
    classes: tuple[str, ...]


def samples(
    roster: Iterable[Row],
    previous: Mapping[str, SeasonLine],
    current: Mapping[str, SeasonLine],
    season: int,
) -> list[Sample]:
    """The season's week-1 players who were good enough the season before."""
    found: dict[str, Sample] = {}
    for row in roster:
        try:
            player, status = row["gsis_id"], row["status"]
            if row["week"] != "1" or row["position"] not in POSITIONS:
                continue
            classes = tuple(key for key, member in CLASS_ROWS.items() if member(row))
        except KeyError as error:
            raise FitError(f"{season} weekly_rosters lacks column {error}") from None
        before = previous.get(player)
        if not player or player in found or before is None:
            continue
        if before.points / before.games < MIN_PPG:
            continue
        line = current.get(player)
        full = season_games(season)
        games = (line.games if line else 0) / full
        points = (line.points if line else 0.0) / (before.points / before.games * full)
        found[player] = Sample(player, season, games, points, status, classes)
    return list(found.values())


def load_samples(cache: Cache, first: int, last: int) -> list[Sample]:
    """Every season's population from a fetched cache (``weekly_rosters`` for ``first``
    to ``last``, ``player_stats`` from the season before ``first``)."""
    if first < FIRST_SEASON:
        raise FitError(f"week-1 status is not usable before {FIRST_SEASON}")
    if last < first:
        raise FitError("the last season is before the first")
    previous = season_lines(cache.rows("player_stats", first - 1), first - 1)
    out: list[Sample] = []
    for season in range(first, last + 1):
        current = season_lines(cache.rows("player_stats", season), season)
        out += samples(cache.rows("weekly_rosters", season), previous, current, season)
        previous = current
    return out


@dataclass(frozen=True)
class ClassFit:
    key: str
    n: int
    mean: float | None
    """Share of games relative to players active in week 1, before shrinkage."""
    low: float | None
    high: float | None
    share: float | None
    """The priced share, or None."""
    refused: str | None
    points_mean: float | None = None
    """Points kept against last season's points a game, relative to active players: for
    information, it is not what is priced."""
    seasons: str = ""
    """The first and last season the class's players come from."""
    eras: str = ""
    """The games share and count before 17-game seasons and from them, for information."""


def shrink(mean: float, n: int) -> float:
    return (n * mean + PRIOR_N * 1.0) / (n + PRIOR_N)


def interval(values: Mapping[str, list[float]]) -> tuple[float, float]:
    """95% bootstrap of the mean, resampling players (all of a player's seasons move
    together), with a fixed seed."""
    sums = np.array([sum(v) for v in values.values()])
    counts = np.array([len(v) for v in values.values()])
    rng = np.random.default_rng(SEED)
    picks = rng.integers(0, len(sums), size=(RESAMPLES, len(sums)))
    means = sums[picks].sum(axis=1) / counts[picks].sum(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return float(low), float(high)


def _eras(chosen: list[Sample], active_games: float) -> str:
    parts = []
    for label, group in (
        ("to 2020", [s for s in chosen if s.season <= 2020]),
        ("from 2021", [s for s in chosen if s.season > 2020]),
    ):
        if group:
            mean = sum(s.games for s in group) / len(group) / active_games
            parts.append(f"{label}: {mean:.2f} (n={len(group)})")
    return ", ".join(parts)


def fit_class(key: str, chosen: list[Sample], active: tuple[float, float]) -> ClassFit:
    """``active`` is the active players' mean (points, games) share."""
    n = len(chosen)
    if n == 0:
        return ClassFit(key, 0, None, None, None, None, "no players")
    by_player: dict[str, list[float]] = {}
    for sample in chosen:
        by_player.setdefault(sample.player_id, []).append(sample.games / active[1])
    mean = sum(s.games for s in chosen) / n / active[1]
    points_mean = sum(s.points for s in chosen) / n / active[0]
    years = [s.season for s in chosen]
    low, high = interval(by_player)
    refused = None
    if n < MIN_N:
        refused = f"fewer than {MIN_N} players"
    elif high >= 1.0:
        refused = "the interval reaches 1"
    share = None if refused else shrink(mean, n)
    seasons = f"{min(years)}-{max(years)}"
    eras = _eras(chosen, active[1])
    return ClassFit(key, n, mean, low, high, share, refused, points_mean, seasons, eras)


def fit(population: list[Sample]) -> list[ClassFit]:
    active = [s for s in population if s.status == "ACT"]
    points = sum(s.points for s in active)
    games = sum(s.games for s in active)
    if points <= 0 or games <= 0:
        raise FitError("no active week-1 players to compare with")
    means = (points / len(active), games / len(active))
    return [
        fit_class(key, [s for s in population if key in s.classes], means) for key in CLASS_ROWS
    ]


def effect_map_text(fits: list[ClassFit], first: int, last: int) -> str:
    """The effect map JSON of the priced classes, with what it was fitted on."""
    priced = [f for f in fits if f.share is not None]
    notes = "; ".join(
        f"{f.key} {f.seasons} n={f.n} {f.mean:.2f} [{f.low:.2f},{f.high:.2f}]" for f in priced
    )
    fitted_on = (
        f"nflverse week-1 status {first}-{last}, {MIN_PPG:g}+ PPR/game the season before; "
        f"games share vs active, shrunk to 1 with weight {PRIOR_N}: {notes or 'none priced'}. "
        f"Uses {last} outcomes: do not score these on {last} as unseen."
    )
    if any(f.key == "injury:out_long" for f in priced):
        fitted_on += " out_long is probably priced too mildly: the 2027 test checks it first."
    text = (
        json.dumps(
            {
                "version": 1,
                "fitted_on": fitted_on,
                "effects": {f.key: {"games_share": round(f.share or 0.0, 3)} for f in priced},
            },
            indent=2,
        )
        + "\n"
    )
    parse_effects(text)  # never write a map the loader would refuse
    return text
