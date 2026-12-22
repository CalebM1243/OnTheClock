"""How many of the 32 teams a source says something about in a window.

A dry run over a past offseason, to see which sources are thin before any season depends
on them. It scores nothing: it counts the teams that appear in rows dated inside the
window (or, for a table with no dates, in the season's rows).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from ontheclock.domain.nfl import NFL_TEAMS, team_code
from ontheclock.news.sources import Source


@dataclass(frozen=True)
class Coverage:
    source: str
    items: int
    teams: frozenset[str]

    @property
    def missing(self) -> list[str]:
        return sorted(NFL_TEAMS - self.teams)


def coverage(
    source: Source,
    rows: Iterable[Mapping[str, str]],
    start: date,
    end: date,
    season: int | None = None,
) -> Coverage:
    """Rows dated in ``[start, end]`` (a row with no usable date is skipped when the
    source has a date column; a source with none counts every row given) and, when the
    source has a season column and a season is given, of that season."""
    items = 0
    teams: set[str] = set()
    for row in rows:
        if (
            source.season_column is not None
            and season is not None
            and row.get(source.season_column) != str(season)
        ):
            continue
        if source.date_column is not None:
            try:
                day = date.fromisoformat(row.get(source.date_column, "")[:10])
            except ValueError:
                continue
            if not start <= day <= end:
                continue
        found = {c for col in source.team_columns if (c := team_code(row.get(col, "")))}
        if not found:
            continue
        items += 1
        teams |= found
    return Coverage(source.id, items, frozenset(teams))
