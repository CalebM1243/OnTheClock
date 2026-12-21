"""The nflverse tables the stat model reads and where each one is published.

nflverse publishes free data as GitHub release assets
(``github.com/nflverse/nflverse-data/releases``). Every table here is a CSV (or gzipped
CSV) with a header row. A table is either one file per season or one file for all
seasons. Candidate names are tried in order, because nflverse renamed some files.

Licences: nflverse states its data is openly licensed (mostly CC-BY 4.0), but terms are
set per table, so check the table's page before publishing anything derived from it;
docs/PROJECTIONS.md lists the status of each.
"""

from __future__ import annotations

from dataclasses import dataclass

BASE_URL = "https://github.com/nflverse/nflverse-data/releases/download"


@dataclass(frozen=True)
class Table:
    name: str
    tag: str
    """The release tag the assets live under."""
    patterns: tuple[str, ...]
    """File name candidates, ``{season}`` filled in for per-season tables."""
    first_season: int | None
    """First season published (``None`` for one file holding every season)."""
    required: tuple[tuple[str, ...], ...]
    """Column sets: a file must contain every column of at least one set, or the fetch
    fails (more than one set because nflverse changed some layouts)."""
    min_rows_per_season: int
    """Fewer rows than this in a normal season means a truncated or wrong file."""
    note: str = ""

    @property
    def per_season(self) -> bool:
        return self.first_season is not None

    def urls(self, season: int | None) -> list[str]:
        if self.per_season and season is None:
            raise ValueError(f"{self.name} is a per-season table: give a season")
        return [f"{BASE_URL}/{self.tag}/{p.format(season=season)}" for p in self.patterns]


TABLES: dict[str, Table] = {
    t.name: t
    for t in (
        Table(
            "player_stats",
            "player_stats",
            ("stats_player_week_{season}.csv", "player_stats_{season}.csv"),
            1999,
            (("player_id", "season", "week", "season_type", "position"),),
            3000,
            "weekly fantasy stat lines per player",
        ),
        Table(
            "pbp",
            "pbp",
            ("play_by_play_{season}.csv.gz",),
            1999,
            (("game_id", "play_id", "posteam", "play_type"),),
            30000,
            "play by play (large: roughly 50 MB gzipped a season)",
        ),
        Table(
            "snap_counts",
            "snap_counts",
            ("snap_counts_{season}.csv",),
            2012,
            (("game_id", "season", "week", "player", "team", "offense_snaps"),),
            15000,
            "offensive, defensive and special teams snaps per player-game",
        ),
        Table(
            "rosters",
            "rosters",
            ("roster_{season}.csv",),
            1999,
            (("season", "team", "position", "gsis_id"),),
            1500,
            "season roster with ids (gsis, sleeper, espn, pfr)",
        ),
        Table(
            "weekly_rosters",
            "weekly_rosters",
            ("roster_weekly_{season}.csv",),
            2002,
            (("season", "team", "position", "gsis_id", "week"),),
            20000,
            "roster by week",
        ),
        Table(
            "depth_charts",
            "depth_charts",
            ("depth_charts_{season}.csv",),
            2001,
            (("season", "club_code", "week", "gsis_id"), ("dt", "team", "gsis_id")),
            1000,
            "weekly through 2024 (week 1 on, no preseason); a timestamped daily scrape "
            "from 2025 with a different set of columns",
        ),
        Table(
            "injuries",
            "injuries",
            ("injuries_{season}.csv",),
            2009,
            (("season", "week", "team", "gsis_id", "report_status"),),
            2000,
            "weekly injury report (week 1 on, no preseason); date_modified missing "
            "in 2009 and 2025",
        ),
        Table(
            "draft_picks",
            "draft_picks",
            ("draft_picks.csv",),
            None,
            (("season", "round", "pick", "team", "gsis_id", "position"),),
            5000,
            "every draft pick (all seasons in one file)",
        ),
        Table(
            "schedules",
            "schedules",
            ("games.csv",),
            None,
            (("game_id", "season", "week", "away_team", "home_team", "gameday"),),
            5000,
            "games with dates and (for past games) lines (all seasons in one file)",
        ),
    )
}
