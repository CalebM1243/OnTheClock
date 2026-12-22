"""The nflverse tables the stat model reads and where each one is published.

nflverse publishes free data as GitHub release assets
(``github.com/nflverse/nflverse-data/releases``). Every table here is a CSV (or gzipped
CSV) with a header row. A table is either one file per season or one file for all
seasons. Candidate names are tried in order, because nflverse renamed some files (player stats
moved from the ``player_stats`` release to ``stats_player`` and stop at 2024 in the old one).

Licences: the nflverse-data repository is under CC BY 4.0 (its LICENSE.md, read 2026-12-22),
which covers a dated private copy for research; it was not checked upstream of nflverse
(the trades file carries Pro Football Reference ids), so nothing derived from a table is
republished without checking that table's page first (docs/PROJECTIONS.md, Licences).
"""

from __future__ import annotations

from dataclasses import dataclass

BASE_URL = "https://github.com/nflverse/nflverse-data/releases/download"


@dataclass(frozen=True)
class Table:
    name: str
    patterns: tuple[str, ...]
    """Candidates as ``<release tag>/<file name>``, ``{season}`` filled in for
    per-season tables."""
    first_season: int | None
    """First season published (``None`` for one file holding every season)."""
    required: tuple[tuple[str, ...], ...]
    """Column sets: a file must contain every column of at least one set, or the fetch
    fails (more than one set because nflverse changed some layouts)."""
    min_rows_per_season: int
    """Fewer rows than this in a normal season means a truncated or wrong file."""
    note: str = ""
    base: str = BASE_URL
    """Where ``patterns`` hang from; a few tables are not nflverse releases."""

    @property
    def per_season(self) -> bool:
        return self.first_season is not None

    def urls(self, season: int | None) -> list[str]:
        if self.per_season and season is None:
            raise ValueError(f"{self.name} is a per-season table: give a season")
        return [f"{self.base}/{p.format(season=season)}" for p in self.patterns]


TABLES: dict[str, Table] = {
    t.name: t
    for t in (
        Table(
            "player_stats",
            (
                "stats_player/stats_player_week_{season}.csv",
                "player_stats/player_stats_{season}.csv",
            ),
            1999,
            (("player_id", "season", "week", "season_type", "position"),),
            14000,
            "weekly fantasy stat lines per player",
        ),
        Table(
            "pbp",
            ("pbp/play_by_play_{season}.csv.gz",),
            1999,
            (("game_id", "play_id", "posteam", "play_type"),),
            35000,
            "play by play (large: roughly 50 MB gzipped a season)",
        ),
        Table(
            "snap_counts",
            ("snap_counts/snap_counts_{season}.csv",),
            2013,
            (("game_id", "season", "week", "player", "team", "offense_snaps"),),
            20000,
            "offensive, defensive and special teams snaps per player-game (the 2012 file is empty)",
        ),
        Table(
            "rosters",
            ("rosters/roster_{season}.csv",),
            1999,
            (("season", "team", "position", "gsis_id"),),
            1800,
            "season roster with ids (gsis, sleeper, espn, pfr)",
        ),
        Table(
            "weekly_rosters",
            ("weekly_rosters/roster_weekly_{season}.csv",),
            2002,
            (("season", "team", "position", "gsis_id", "week"),),
            25000,
            "roster by week",
        ),
        Table(
            "depth_charts",
            ("depth_charts/depth_charts_{season}.csv",),
            2001,
            (("season", "club_code", "week", "gsis_id"), ("dt", "team", "gsis_id")),
            25000,
            "weekly through 2024 (week 1 on, no preseason); a timestamped daily scrape "
            "from 2025 with a different set of columns",
        ),
        Table(
            "injuries",
            ("injuries/injuries_{season}.csv",),
            2009,
            (("season", "week", "team", "gsis_id", "report_status"),),
            3500,
            "weekly injury report (week 1 on, no preseason); date_modified missing "
            "in 2009 and 2025",
        ),
        Table(
            "draft_picks",
            ("draft_picks/draft_picks.csv",),
            None,
            (("season", "round", "pick", "team", "gsis_id", "position"),),
            10000,
            "every draft pick (all seasons in one file)",
        ),
        Table(
            "trades",
            ("trades/trades.csv",),
            None,
            (("trade_id", "season", "trade_date", "gave", "received"),),
            1000,
            "every trade since 2002, one row per asset moved (all seasons in one file)",
        ),
        Table(
            "schedules",
            ("schedules/games.csv",),
            None,
            (("game_id", "season", "week", "away_team", "home_team", "gameday"),),
            7000,
            "games with dates and (for past games) lines (all seasons in one file)",
        ),
    )
}


DYNASTYPROCESS_URL = "https://raw.githubusercontent.com/dynastyprocess/data/master/files"

EXTRA_TABLES: dict[str, Table] = {
    t.name: t
    for t in (
        Table(
            "ep_weekly",
            ("latest-data/ep_weekly_{season}.csv",),
            2006,
            (("season", "week", "player_id", "posteam", "total_fantasy_points_exp"),),
            4000,
            "ffopportunity's expected fantasy points from usage",
            "https://github.com/ffverse/ffopportunity/releases/download",
        ),
        Table(
            "player_ids",
            ("db_playerids.csv",),
            None,
            (("gsis_id", "sleeper_id", "fantasypros_id", "pfr_id"),),
            5000,
            "DynastyProcess player ids across sites",
            DYNASTYPROCESS_URL,
        ),
        Table(
            "expert_ranks",
            ("db_fpecr_latest.csv",),
            None,
            (("id", "pos", "ecr", "ecr_type", "page_type", "fp_page", "scrape_date"),),
            1000,
            "the latest FantasyPros ranks (DynastyProcess). Only the preseason copy is "
            "used. Personal use only: never committed, never sent in a response",
            DYNASTYPROCESS_URL,
        ),
    )
}
"""Read only by name: ``fetch`` without ``--tables`` leaves these out (only the weekly
stand-in forecast needs them)."""
