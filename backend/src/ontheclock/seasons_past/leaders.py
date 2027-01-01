"""The best seasons, scored as asked, from the files :mod:`.build` made. The points are the
player view's own (:func:`~ontheclock.adapters.sleeper.projections.played_scorer`), so a
season reads the same in both. Shown only; no advice reads it."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Literal

from ontheclock.adapters.sleeper.projections import league_table, played_scorer
from ontheclock.domain.models import ScoringSettings
from ontheclock.seasons_past.build import DATA, IDS, standard_points
from ontheclock.waivers.player_games import stat_line

SHOWN = 30
BEST = 50
MIN_GAMES = 10
"""A points-a-game list counts only seasons of this many games."""

Position = Literal["QB", "RB", "WR", "TE", "K"]
Per = Literal["total", "game"]


def age_on(born: date, season: int) -> int:
    """His age on 1 September of ``season``."""
    return season - born.year - ((born.month, born.day) > (9, 1))


@dataclass(frozen=True, slots=True)
class Season:
    player_id: str
    name: str
    position: str
    team: str | None
    year: int
    games: int
    stats: Mapping[str, float]
    born: date | None = None

    @property
    def age(self) -> int | None:
        """On 1 September of that season."""
        return None if self.born is None else age_on(self.born, self.year)


@dataclass(frozen=True, slots=True)
class Placed:
    season: Season
    points: float
    per_game: float
    rank: int | None
    """``None``: too few games for a points-a-game list."""


def _seasons_of(path: Path) -> list[Season]:
    held = json.loads(path.read_text(encoding="utf-8"))
    keys, year = held["keys"], held["year"]
    found = []
    for player_id, name, position, team, games, values, born in held["players"]:
        stats = {key: value for key, value in zip(keys, values, strict=False) if value}
        stats["gp"] = games
        stats["pts_std"] = standard_points(stats)
        if position != "QB" and "rec" in stats:
            stats[f"bonus_rec_{position.lower()}"] = stats["rec"]
        day = None if born is None else date.fromisoformat(born)
        found.append(Season(player_id, name, position, team, year, games, stats, day))
    return found


@cache
def every_season(folder: Path = DATA) -> Mapping[int, tuple[Season, ...]]:
    """By year. Read once: the files only change with the server."""
    paths = sorted(folder.glob("[0-9][0-9][0-9][0-9].json"))
    return {int(path.stem): tuple(_seasons_of(path)) for path in paths}


@cache
def sleeper_ids(path: Path = IDS) -> Mapping[str, str]:
    """nflverse's player number to Sleeper's, for the players of the files who have one."""
    found: dict[str, str] = json.loads(path.read_text(encoding="utf-8"))
    return found


def unpaid(scoring: ScoringSettings) -> bool:
    """Whether the league pays a bonus these totals don't count (a long game's, say)."""
    counted = {"bonus_rec_rb", "bonus_rec_wr", "bonus_rec_te"}
    table = league_table(scoring)
    return any(k.startswith("bonus_") and v and k not in counted for k, v in table.items())


def _scorer(scoring: ScoringSettings) -> Callable[[Season], tuple[float, float]]:
    score = played_scorer(league_table(scoring))

    def points(season: Season) -> tuple[float, float]:
        total = round(score(season.stats), 2)
        return total, total / season.games

    return points


def _placed(seasons: list[Season], scoring: ScoringSettings, per: Per) -> list[Placed]:
    """``seasons`` best first. Level players share a place."""
    score = _scorer(scoring)
    scored = [(score(s), s) for s in seasons if per == "total" or s.games >= MIN_GAMES]
    at = 0 if per == "total" else 1
    scored.sort(key=lambda found: (-found[0][at], found[1].year, found[1].name))
    out: list[Placed] = []
    for index, ((total, average), season) in enumerate(scored):
        level = out and round(total if per == "total" else average, 1) == (
            out[-1].points if per == "total" else out[-1].per_game
        )
        rank = out[-1].rank if level else index + 1
        out.append(Placed(season, round(total, 1), round(average, 1), rank))
    return out


def of_season(year: int, position: Position, scoring: ScoringSettings, per: Per) -> list[Placed]:
    seasons = [s for s in every_season().get(year, ()) if s.position == position]
    return _placed(seasons, scoring, per)[:SHOWN]


def best_ever(position: Position, scoring: ScoringSettings, per: Per) -> list[Placed]:
    seasons = [s for held in every_season().values() for s in held if s.position == position]
    return _placed(seasons, scoring, per)[:BEST]


def of_player(player_id: str, scoring: ScoringSettings, per: Per) -> list[Placed]:
    """His seasons among the best of his position, newest first, each with its place."""
    score = _scorer(scoring)
    found: list[Placed] = []
    seasons = every_season()
    for held in (seasons[year] for year in sorted(seasons, reverse=True)):
        mine = next((s for s in held if s.player_id == player_id), None)
        if mine is None:
            continue
        rivals = [s for s in held if s.position == mine.position]
        place = next(
            (p for p in _placed(rivals, scoring, per) if p.season.player_id == player_id), None
        )
        total, average = score(mine)
        rank = None if place is None else place.rank
        found.append(Placed(mine, round(total, 1), round(average, 1), rank))
    return found


def totals(scoring: ScoringSettings) -> dict[str, list[tuple[Season, float]]]:
    """Everyone's seasons with their points, oldest first, by player. For work on all the
    players at once: :func:`of_player` ranks each of a player's seasons anew."""
    score = _scorer(scoring)
    found: dict[str, list[tuple[Season, float]]] = {}
    for _, seasons in sorted(every_season().items()):
        for season in seasons:
            found.setdefault(season.player_id, []).append((season, round(score(season)[0], 1)))
    return found


def line_of(season: Season) -> str | None:
    return stat_line(season.stats, short=True)
