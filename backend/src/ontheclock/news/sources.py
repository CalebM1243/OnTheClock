"""The sources the evidence collectors may read, each with its terms.

A source is listed only when its terms were read and allow this use (a dated copy kept
for research, never republished); the line says what they say and when it was checked.
Sleeper's payload is not here: it is licensed news and is not copied out. A site whose
terms were not checked, or forbid fetching by a script, is not added.

All the sources so far are nflverse tables: free, openly licensed, and structured, which
makes them the part of the news layer that can be audited (a depth chart, a trade, a
signing and a draft pick are facts with a date). Free text from team and league sites is
added the same way once its terms are read.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from ontheclock.nflverse.tables import TABLES, Table

GITHUB_HOSTS = frozenset({"github.com", "release-assets.githubusercontent.com"})
"""nflverse files are GitHub release assets, which GitHub serves from its asset host."""

NFLVERSE_TERMS = (
    "nflverse-data is released under CC BY 4.0 (its LICENSE.md): copying and use are "
    "allowed with attribution to nflverse, so a dated private copy for research is fine."
)
NFLVERSE_CHECKED = date(2026, 12, 22)


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    table: Table
    hosts: frozenset[str]
    terms: str
    terms_checked: date | None
    max_bytes: int
    min_gap: timedelta
    team_columns: tuple[str, ...]
    """Columns that hold a team code, for the coverage count."""
    date_column: str | None = None
    """A column holding the day a row happened, when the table has one."""
    season_column: str | None = None
    """A column holding the season, for a table that holds every season in one file."""

    def evidence_id(self, season: int | None) -> str:
        return self.id if season is None else f"{self.id}.{season}"

    def urls(self, season: int | None) -> list[str]:
        return self.table.urls(season)

    @property
    def runnable(self) -> bool:
        """Only a source whose terms were checked is ever fetched."""
        return self.terms_checked is not None


def _nflverse(
    name: str,
    title: str,
    team_columns: tuple[str, ...],
    *,
    date_column: str | None = None,
    season_column: str | None = None,
    max_bytes: int = 60_000_000,
) -> Source:
    return Source(
        id=f"nflverse.{name}",
        title=title,
        table=TABLES[name],
        hosts=GITHUB_HOSTS,
        terms=NFLVERSE_TERMS,
        terms_checked=NFLVERSE_CHECKED,
        max_bytes=max_bytes,
        min_gap=timedelta(hours=20),
        team_columns=team_columns,
        date_column=date_column,
        season_column=season_column,
    )


SOURCES: dict[str, Source] = {
    s.id: s
    for s in (
        _nflverse(
            "trades", "trades, one row per asset", ("gave", "received"), date_column="trade_date"
        ),
        _nflverse("draft_picks", "draft picks", ("team",), season_column="season"),
        _nflverse("depth_charts", "depth charts", ("club_code", "team"), date_column="dt"),
        _nflverse("injuries", "weekly injury reports", ("team",), date_column="date_modified"),
        _nflverse("rosters", "season rosters", ("team",)),
    )
}


def pick(ids: list[str] | None) -> list[Source]:
    """The sources named (all of them if none), refusing an unknown or unchecked one."""
    chosen = ids or sorted(SOURCES)
    out: list[Source] = []
    for name in chosen:
        source = SOURCES.get(name)
        if source is None:
            raise ValueError(f"unknown source {name!r}; known: {', '.join(sorted(SOURCES))}")
        if not source.runnable:
            raise ValueError(f"{name} has no terms check on record and will not be fetched")
        out.append(source)
    return out
