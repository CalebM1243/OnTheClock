"""A made-up season for the Wednesday forecast: eight teams, their players, the public
files as the cache holds them, and the weekly stats."""

from __future__ import annotations

import asyncio
import csv
import gzip
import io
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.nflverse.cache import Cache, Entry, sha256_of

SEASON = 2027
WEEK = 6
TEAMS = ("BUF", "MIA", "KC", "DEN", "DAL", "PHI", "SF", "SEA")
SQUAD = {"QB": 2, "RB": 4, "WR": 5, "TE": 2}
OPENER = date(2027, 9, 9)
"""Week 1's Thursday."""
BYE = ("BUF", WEEK + 1)
"""One team sits out the week after (and MIA with it)."""


def players() -> list[tuple[str, str, str, int]]:
    """``(sleeper id, team, position, depth)``."""
    out = []
    number = 100
    for team in TEAMS:
        for position, count in SQUAD.items():
            for depth in range(count):
                number += 1
                out.append((str(number), team, position, depth))
    return out


def wednesday(week: int) -> datetime:
    return datetime(2027, 9, 8, 7, tzinfo=UTC) + timedelta(weeks=week - 1)


def pairs(week: int) -> list[tuple[str, str]]:
    games = [(TEAMS[i], TEAMS[i + 1]) for i in range(0, len(TEAMS), 2)]
    return games[1:] if week == BYE[1] else games


def schedule_rows() -> list[dict[str, str]]:
    rows = []
    for week in range(1, 19):
        day = OPENER + timedelta(weeks=week - 1, days=3)
        for n, (home, away) in enumerate(pairs(week)):
            rows.append(
                {
                    "game_id": f"{SEASON}_{week}_{n}",
                    "season": str(SEASON),
                    "game_type": "REG",
                    "week": str(week),
                    "gameday": (OPENER if week == 1 and n == 0 else day).isoformat(),
                    "home_team": home,
                    "away_team": away,
                    "weekday": "Sunday",
                    "spread_line": str(n + 1.5),
                    "total_line": str(40 + week % 5 + n),
                }
            )
    return rows


def roster_rows(weeks: int) -> list[dict[str, str]]:
    return [
        {
            "season": str(SEASON),
            "game_type": "REG",
            "week": str(week),
            "team": team,
            "position": position,
            "gsis_id": "g" + pid,
            "sleeper_id": pid,
            "status": "ACT",
            "jersey_number": str(int(pid) % 100),
        }
        for week in range(1, weeks + 1)
        for pid, team, position, _ in players()
    ]


def injury_rows(weeks: int) -> list[dict[str, str]]:
    return [
        {
            "season": str(SEASON),
            "game_type": "REG",
            "week": str(week),
            "team": TEAMS[0],
            "gsis_id": "g101",
            "report_status": "Questionable",
            "practice_status": "Limited Participation",
        }
        for week in range(1, weeks + 1)
    ]


def _points(position: str, depth: int, week: int, pid: str) -> float:
    base = {"QB": 20.0, "RB": 16.0, "WR": 15.0, "TE": 10.0}[position]
    return round(base / (1 + depth) + (int(pid) * week) % 5, 2)


def week_rows(week: int, scale: float = 1.0) -> list[SleeperStatRow]:
    out = []
    for pid, team, position, depth in players():
        if not any(team in game for game in pairs(week)):
            continue
        points = _points(position, depth, week, pid) * scale
        stats = {
            "pts_std": points,
            "pts_half_ppr": points,
            "pts_ppr": points,
            "gp": 1.0,
            "off_snp": 60.0 - 12 * depth,
            "tm_off_snp": 65.0,
            "rush_att": 14.0 - 3 * depth if position == "RB" else 1.0,
            "rush_yd": points * 4,
            "rec_tgt": 8.0 - depth if position != "QB" else 0.0,
            "rec_air_yd": 60.0 - 10 * depth if position != "QB" else 0.0,
            "rec_rz_tgt": 1.0,
        }
        out.append(
            SleeperStatRow.model_validate(
                {
                    "player_id": pid,
                    "team": team,
                    "week": week,
                    "stats": stats,
                    "player": {"position": position, "team": team},
                }
            )
        )
    return out


def season_rows() -> list[SleeperStatRow]:
    return [
        SleeperStatRow.model_validate(
            {
                "player_id": pid,
                "stats": {
                    "pts_std": 250.0 / (1 + depth),
                    "pts_half_ppr": 250.0 / (1 + depth),
                    "pts_ppr": 250.0 / (1 + depth),
                    "rush_yd": 1000.0 / (1 + depth),
                },
                "player": {"position": position, "team": team},
            }
        )
        for pid, team, position, depth in players()
    ]


def id_rows() -> list[dict[str, str]]:
    return [
        {"gsis_id": "g" + p[0], "sleeper_id": p[0], "fantasypros_id": "f" + p[0], "pfr_id": ""}
        for p in players()
    ]


def rank_rows(day: date, kind: str, page: str) -> list[dict[str, str]]:
    listed = sorted(players(), key=lambda p: (p[3], int(p[0])))
    return [
        {
            "id": "f" + pid,
            "pos": position,
            "ecr": str(n + 1),
            "ecr_type": kind,
            "page_type": "x",
            "fp_page": page,
            "scrape_date": day.isoformat(),
        }
        for n, (pid, _, position, _) in enumerate(listed)
    ]


def all_rank_rows(week: int = WEEK) -> list[dict[str, str]]:
    friday = wednesday(week).date() - timedelta(days=5)
    return [
        *rank_rows(date(2027, 9, 3), "rp", "/nfl/rankings/ppr-cheatsheets.php"),
        *rank_rows(friday, "wp", "/nfl/rankings/ppr-rb.php"),
        *rank_rows(friday, "rp", "/nfl/rankings/ros-ppr-rb.php"),
    ]


def csv_bytes(rows: Sequence[Mapping[str, str]]) -> bytes:
    text = io.StringIO()
    writer = csv.DictWriter(text, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode()


def pbp_rows(week: int = WEEK - 1) -> list[dict[str, str]]:
    """BUF's first back is named injured and seen again; its first receiver is not."""
    blank = {
        "week": str(week),
        "season_type": "REG",
        "game_id": "g1",
        "posteam": "BUF",
        "play_type": "run",
        "passer_player_id": "",
        "rusher_player_id": "",
        "receiver_player_id": "",
    }
    return [
        blank | {"play_id": "1", "desc": "BUF-3-R.Back was injured during the play."},
        blank | {"play_id": "2", "desc": "BUF-7-W.Out was injured during the play."},
        blank | {"play_id": "3", "desc": "up the middle", "rusher_player_id": "g103"},
    ]


def pbp_gz() -> bytes:
    return gzip.compress(csv_bytes(pbp_rows()))


def install(cache: Cache, table: str, season: int | None, data: bytes, when: datetime) -> Path:
    """Put a file in the cache as a fetch would have."""
    name = f"{table}.csv.gz" if data[:2] == b"\x1f\x8b" else f"{table}_{season}.csv"
    path = cache.root / table / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    entries = cache.manifest()
    key = table if season is None else f"{table}/{season}"
    entries[key] = Entry(
        table, season, name, "made up", when.isoformat(), sha256_of(path), len(data), 1
    )
    cache._write_manifest(entries)
    return path


def install_all(root: Path, week: int = WEEK) -> Cache:
    cache = Cache(root)
    when = wednesday(week)
    install(cache, "schedules", None, csv_bytes(schedule_rows()), when)
    install(cache, "weekly_rosters", SEASON, csv_bytes(roster_rows(week - 1)), when)
    install(cache, "injuries", SEASON, csv_bytes(injury_rows(week - 1)), when)
    install(cache, "player_ids", None, csv_bytes(id_rows()), when)
    install(cache, "expert_ranks", None, csv_bytes(all_rank_rows(week)), when)
    return cache


class Client:
    """Sleeper, as much of it as the forecast reads."""

    def __init__(self) -> None:
        self.hang: set[str] = set()
        self.weeks_played = 17
        self.season_reads = 0

    async def get_week_stats(
        self, season: str, week: int, *, fresh: bool = False
    ) -> list[SleeperStatRow]:
        if "weeks" in self.hang:
            await asyncio.sleep(60)
        return week_rows(week)

    async def get_season_projections(self, season: str) -> list[SleeperStatRow]:
        self.season_reads += 1
        if "season" in self.hang:
            await asyncio.sleep(60)
        return season_rows()


def read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))
