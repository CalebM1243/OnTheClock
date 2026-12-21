"""Made-up nflverse tables of the real shape, fetched through the real cache."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

import respx

from ontheclock.nflverse.cache import Cache
from ontheclock.nflverse.tables import BASE_URL

STATS_HEADER = (
    "player_id,player_name,player_display_name,position,season,week,season_type,team,"
    "opponent_team,attempts,passing_yards,carries,rushing_yards,rushing_tds,targets,"
    "receptions,receiving_yards,receiving_tds,fantasy_points_ppr,fantasy_points"
)
SCHEDULE_HEADER = (
    "game_id,season,game_type,week,gameday,away_team,away_score,home_team,home_score,"
    "spread_line,result"
)
ROSTER_HEADER = "season,team,position,gsis_id,full_name,birth_date,sleeper_id,espn_id"
WEEKLY_HEADER = "season,team,position,gsis_id,week,status"
DRAFT_HEADER = "season,round,pick,team,gsis_id,position,pfr_player_name"


def stat_row(
    pid: str,
    season: int,
    week: int,
    team: str = "AAA",
    *,
    kind: str = "REG",
    position: str = "RB",
    carries: str = "10",
    yards: str = "40",
    ppr: str = "12.5",
    std: str = "10.5",
) -> str:
    return (
        f"{pid},{pid} N,{pid} Name,{position},{season},{week},{kind},{team},BBB,"
        f",,{carries},{yards},1,3,2,15,0,{ppr},{std}"
    )


def game_row(
    season: int, week: int, away: str, home: str, scores: tuple[str, str] = ("17", "20")
) -> str:
    return (
        f"{season}_{week:02d}_{away}_{home},{season},REG,{week},{season}-09-10,{away},"
        f"{scores[0]},{home},{scores[1]},-3.5,3"
    )


@contextmanager
def cache_of(
    tmp_path: Path,
    *,
    stats: Mapping[int, Sequence[str]],
    games: Sequence[str] = (),
    draft: Sequence[str] = (),
    rosters: Mapping[int, Sequence[str]] | None = None,
    weekly: Mapping[int, Sequence[str]] | None = None,
) -> Iterator[Cache]:
    with respx.mock(assert_all_called=False) as router:
        for season, rows in stats.items():
            body = "\n".join([STATS_HEADER, *rows]) + "\n"
            router.get(f"{BASE_URL}/stats_player/stats_player_week_{season}.csv").respond(
                200, text=body
            )
        router.get(f"{BASE_URL}/schedules/games.csv").respond(
            200, text="\n".join([SCHEDULE_HEADER, *games]) + "\n"
        )
        router.get(f"{BASE_URL}/draft_picks/draft_picks.csv").respond(
            200, text="\n".join([DRAFT_HEADER, *draft]) + "\n"
        )
        for season, rows in (rosters or {}).items():
            router.get(f"{BASE_URL}/rosters/roster_{season}.csv").respond(
                200, text="\n".join([ROSTER_HEADER, *rows]) + "\n"
            )
        for season, rows in (weekly or {}).items():
            router.get(f"{BASE_URL}/weekly_rosters/roster_weekly_{season}.csv").respond(
                200, text="\n".join([WEEKLY_HEADER, *rows]) + "\n"
            )
        cache = Cache(tmp_path, sleep=lambda _s: None)
        for season in stats:
            cache.fetch("player_stats", season)
        cache.fetch("schedules")
        cache.fetch("draft_picks")
        for season in rosters or {}:
            cache.fetch("rosters", season)
        for season in weekly or {}:
            cache.fetch("weekly_rosters", season)
        yield cache
