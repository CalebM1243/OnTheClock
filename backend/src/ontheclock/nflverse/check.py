"""Row-count checks on cached nflverse tables.

A fetch only proves a file has the right columns. These checks catch the quieter
failures that would bias a backtest: a season file cut short, a missing season, or a
schedule that lost games.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from ontheclock.nflverse.cache import Cache, Entry, NflverseError, sha256_of
from ontheclock.nflverse.tables import TABLES


@dataclass(frozen=True)
class Problem:
    table: str
    season: int | None
    message: str

    def __str__(self) -> str:
        where = self.table if self.season is None else f"{self.table} {self.season}"
        return f"{where}: {self.message}"


UNPLAYED_GAMES = {2022: 1}
"""Games on the schedule that were never played: Bills-Bengals in week 17 of 2022 was
cancelled, and the file lists only games played (271)."""


def regular_season_games(season: int) -> int:
    """The league played 256 regular-season games from 2002 and 272 from 2021, less any
    game that was never played."""
    return _scheduled_games(season) - UNPLAYED_GAMES.get(season, 0)


def _scheduled_games(season: int) -> int:
    if season >= 2021:
        return 272
    if season >= 2002:
        return 256
    raise ValueError("no schedule rule before 2002")


def check_cache(
    cache: Cache, tables: list[str], seasons: list[int], *, deep: bool = False
) -> list[Problem]:
    """Problems with the cached files: not fetched, file missing, size not the manifest's,
    fewer rows than a normal season, and (``deep``) a hash that no longer matches."""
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
            problems.extend(_check_file(cache, entry, deep))
            floor = spec.min_rows_per_season
            if entry.rows < floor:
                problems.append(
                    Problem(name, season, f"only {entry.rows} rows (a normal file has {floor}+)")
                )
    if "schedules" in tables and "schedules" in manifest:
        try:
            problems.extend(_check_schedule(cache, seasons))
        except NflverseError as error:
            problems.append(Problem("schedules", None, str(error)))
    return problems


def _check_file(cache: Cache, entry: Entry, deep: bool) -> list[Problem]:
    path = cache.file_of(entry)
    season = entry.season
    if not path.is_file():
        return [Problem(entry.table, season, f"{path.name} is missing")]
    size = path.stat().st_size
    if size != entry.bytes:
        return [
            Problem(
                entry.table, season, f"{path.name} is {size} bytes, manifest says {entry.bytes}"
            )
        ]
    if deep and sha256_of(path) != entry.sha256:
        return [Problem(entry.table, season, f"{path.name} does not match its hash")]
    return []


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
