"""Row-count checks on cached nflverse tables.

A fetch only proves a file has the right columns. These checks catch the quieter
failures that would bias a backtest: a season file cut short, a missing season, or a
schedule that lost games.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from ontheclock.nflverse.cache import Cache
from ontheclock.nflverse.tables import TABLES


@dataclass(frozen=True)
class Problem:
    table: str
    season: int | None
    message: str

    def __str__(self) -> str:
        where = self.table if self.season is None else f"{self.table} {self.season}"
        return f"{where}: {self.message}"


def regular_season_games(season: int) -> int:
    """The league played 256 regular-season games from 2002 and 272 from 2021."""
    if season >= 2021:
        return 272
    if season >= 2002:
        return 256
    raise ValueError("no schedule rule before 2002")


def check_cache(cache: Cache, tables: list[str], seasons: list[int]) -> list[Problem]:
    problems: list[Problem] = []
    manifest = cache.manifest()
    for name in tables:
        spec = TABLES[name]
        wanted: list[int | None] = (
            [s for s in seasons if spec.first_season is not None and s >= spec.first_season]
            if spec.per_season
            else [None]
        )
        for season in wanted:
            key = name if season is None else f"{name}/{season}"
            entry = manifest.get(key)
            if entry is None:
                problems.append(Problem(name, season, "not fetched"))
                continue
            floor = spec.min_rows_per_season
            if entry.rows < floor:
                problems.append(
                    Problem(name, season, f"only {entry.rows} rows (a normal file has {floor}+)")
                )
    if "schedules" in tables and "schedules" in manifest:
        problems.extend(_check_schedule(cache, seasons))
    return problems


def _check_schedule(cache: Cache, seasons: list[int]) -> list[Problem]:
    games: Counter[int] = Counter()
    for row in cache.rows("schedules"):
        if row.get("game_type") == "REG" and row["season"].isdecimal():
            games[int(row["season"])] += 1
    out: list[Problem] = []
    for season in seasons:
        if season < 2002:
            continue
        want = regular_season_games(season)
        if games[season] != want:
            out.append(
                Problem("schedules", season, f"{games[season]} regular-season games, not {want}")
            )
    return out
