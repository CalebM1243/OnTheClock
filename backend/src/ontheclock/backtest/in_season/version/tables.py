"""One season as the replay reads it: who plays when, who is known to be out, when each
look happens, and Sleeper's stored weekly numbers with surprise scratches marked.

Matrices are ``[week - 1, player]`` in single precision, as the tested code had them."""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
from numpy.typing import NDArray

from ontheclock.domain.nfl import normalize_team

WEEKS = 17
NEVER = 10**9
"""The kickoff of a player with no game."""
EASTERN = ZoneInfo("America/New_York")
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
POSITIONS = ("QB", "RB", "WR", "TE", "K", "DEF")
_DEF = POSITIONS.index("DEF")
OUT = ("Out", "Doubtful")
SCRATCH_STARTER = 5.0
"""A scratched player projected this much the week before also taints his teammates."""
# The scoring the scratch clean-up reads projections in (full PPR).
CLEAN_UP_SCORING: Mapping[str, float] = {
    "pass_yd": 0.04, "pass_td": 4, "pass_int": -1, "rush_yd": 0.1, "rush_td": 6, "rec": 1,
    "rec_yd": 0.1, "rec_td": 6, "fum_lost": -2, "pass_2pt": 2, "rush_2pt": 2, "rec_2pt": 2,
    "xpm": 1, "fgm_0_19": 3, "fgm_20_29": 3, "fgm_30_39": 3, "fgm_40_49": 4, "fgm_50p": 5,
    "sack": 1, "int": 2, "fum_rec": 2, "def_td": 6, "st_td": 6, "safe": 2,
    "pts_allow_0": 10, "pts_allow_1_6": 7, "pts_allow_7_13": 4, "pts_allow_14_20": 1,
    "pts_allow_28_34": -1, "pts_allow_35p": -4,
}  # fmt: skip
_POSITION_BONUS = {"bonus_rec_te": "TE", "bonus_rec_rb": "RB", "bonus_rec_wr": "WR"}


def minutes(at: datetime) -> int:
    """Whole minutes since the Unix epoch, as a transaction's ``processed_min``."""
    return int((at - _EPOCH).total_seconds() // 60)


@dataclass(frozen=True)
class Moments:
    """One week's looks and games, in minutes since the epoch."""

    wed: int
    """Wednesday noon Eastern."""
    sun: int
    """Sunday noon Eastern."""
    first: int
    last: int
    """The week's first and last kickoff."""


@dataclass(frozen=True)
class Table:
    """Every player of the season's payloads against every week."""

    ids: tuple[str, ...]
    index: Mapping[str, int]
    position: NDArray[np.int8]
    """Into :data:`POSITIONS`."""
    team: NDArray[np.object_]
    """``""``: on no roster."""
    plays: NDArray[np.bool_]
    """His team has a game that week."""
    known_out: NDArray[np.bool_]
    """Known before kickoff not to play: no game, reserve, or Out or Doubtful."""
    report: NDArray[np.object_]
    """The injury report's status, ``""`` when not listed."""
    tainted: NDArray[np.bool_]
    """Sleeper's stored number may have been changed after Sunday noon: the player was a
    surprise scratch, or a teammate of one who mattered."""
    stats: tuple[Mapping[str, Mapping[str, float]], ...]
    """Real stats by week and player."""
    kickoffs: tuple[Mapping[str, int], ...]
    """``[week - 1]``: player -> his game's kickoff, :data:`NEVER` without one."""
    moments: Mapping[int, Moments]
    games: tuple[Mapping[str, int], ...]
    """``[week - 1]``: team -> kickoff."""

    def points(self, week: int, player: str, scoring: Mapping[str, float]) -> float:
        """His real stats that week paid by ``scoring``."""
        held = self.stats[week - 1].get(player)
        if not held:
            return 0.0
        total = sum(held.get(k, 0.0) * v for k, v in scoring.items() if k not in _POSITION_BONUS)
        at = POSITIONS[self.position[self.index[player]]]
        return total + sum(
            scoring.get(key, 0.0) * held.get("rec", 0.0)
            for key, position in _POSITION_BONUS.items()
            if position == at
        )


def read_payload_rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise SystemExit(f"missing {path}")
    rows = json.loads(path.read_bytes())
    if not isinstance(rows, list):
        raise SystemExit(f"{path} is not a list of rows")
    return rows


def _stat_line(stats: Mapping[str, Any]) -> dict[str, float]:
    return {
        k: float(np.float32(v))
        for k, v in stats.items()
        if isinstance(v, int | float)
        and v
        and not k.startswith("pos_")
        and k[:4] not in ("pts_", "rank", "adp_")
    }


def _read_weeks(
    folder: Path, year: str, position: dict[str, str]
) -> list[dict[str, dict[str, float]]]:
    out = []
    for week in range(1, WEEKS + 1):
        found: dict[str, dict[str, float]] = {}
        for row in read_payload_rows(folder / f"{year}-w{week:02d}.json"):
            player = row.get("player") or {}
            listed = player.get("fantasy_positions") or [player.get("position")]
            at = [p for p in listed if p in POSITIONS]
            if player.get("position") == "FB":
                at = ["RB"]
            if not at:
                continue
            name = str(row["player_id"])
            position.setdefault(name, at[0])
            if line := _stat_line(row.get("stats") or {}):
                found[name] = line
        out.append(found)
    return out


def _schedule(games: Path, year: str) -> list[dict[str, str]]:
    with games.open(newline="", encoding="utf-8") as handle:
        return [
            r
            for r in csv.DictReader(handle)
            if r["season"] == year and r["game_type"] == "REG" and int(r["week"]) <= WEEKS
        ]


def _clock(
    schedule: Sequence[Mapping[str, str]],
) -> tuple[list[dict[str, int]], dict[int, Moments]]:
    kickoffs: list[dict[str, int]] = [{} for _ in range(WEEKS)]
    sunday: dict[int, date] = {}
    for row in schedule:
        day = date.fromisoformat(row["gameday"])
        at = datetime.combine(day, time.fromisoformat(row["gametime"] or "13:00"), EASTERN)
        week = int(row["week"])
        for side in ("home_team", "away_team"):
            kickoffs[week - 1][normalize_team(row[side]) or ""] = minutes(at)
        if day.weekday() == 6:
            sunday.setdefault(week, day)
    missing = [w for w in range(1, WEEKS + 1) if w not in sunday]
    if missing:
        raise SystemExit(f"--games has no Sunday game in weeks {missing}")

    def noon(week: int, days: int) -> int:
        return minutes(datetime.combine(sunday[week] + timedelta(days=days), time(12), EASTERN))

    return kickoffs, {
        w: Moments(
            noon(w, -4), noon(w, 0), min(kickoffs[w - 1].values()), max(kickoffs[w - 1].values())
        )
        for w in range(1, WEEKS + 1)
    }


def _csv(root: Path, table: str, name: str) -> list[dict[str, str]]:
    path = root / table / name
    if not path.is_file():
        raise SystemExit(f"missing {path}: run `ontheclock nflverse fetch`")
    with path.open(newline="", encoding="utf-8") as handle:
        return [
            r for r in csv.DictReader(handle) if r["game_type"] == "REG" and int(r["week"]) <= WEEKS
        ]


def build(
    year: str, weekly_stats: Path, weekly_projections: Path, nflverse: Path, games: Path
) -> Table:
    position: dict[str, str] = {}
    projected = _read_weeks(weekly_projections, year, position)
    real = _read_weeks(weekly_stats, year, position)
    ids = tuple(sorted(position))
    index = {p: i for i, p in enumerate(ids)}
    at = np.array([POSITIONS.index(position[p]) for p in ids], dtype=np.int8)
    n = len(ids)
    played = np.zeros((WEEKS, n), bool)
    projection = np.zeros((WEEKS, n), np.float32)
    for w in range(WEEKS):
        for player, line in real[w].items():
            played[w, index[player]] = line.get("gp", 0.0) > 0
        for player, line in projected[w].items():
            points = sum(line.get(k, 0.0) * v for k, v in CLEAN_UP_SCORING.items())
            projection[w, index[player]] = points

    schedule = _schedule(games, year)
    kickoffs, moments = _clock(schedule)
    day_of = [set(found) for found in kickoffs]
    team, reserve, inactive, gsis = _rosters(nflverse, year, ids, at, day_of)
    report = np.full((WEEKS, n), "", object)
    for row in _csv(nflverse, "injuries", f"injuries_{year}.csv"):
        player = gsis.get(row["gsis_id"], "")
        if player in index:
            report[int(row["week"]) - 1, index[player]] = row["report_status"] or "listed"

    plays = np.array([[bool(t) and t in day_of[w] for t in team[w]] for w in range(WEEKS)])
    listed_out = np.isin(report, OUT)
    known_out = ~plays | reserve | listed_out
    tainted = _tainted(projection, plays, known_out, played, report, inactive, reserve, at, team)
    by_week = tuple(
        {p: kickoffs[w].get(team[w, i], NEVER) if team[w, i] else NEVER for i, p in enumerate(ids)}
        for w in range(WEEKS)
    )
    return Table(
        ids, index, at, team, plays, known_out, report, tainted,
        tuple(real), by_week, moments, tuple(kickoffs),
    )  # fmt: skip


def _rosters(
    nflverse: Path,
    year: str,
    ids: tuple[str, ...],
    at: NDArray[np.int8],
    day_of: Sequence[set[str]],
) -> tuple[NDArray[np.object_], NDArray[np.bool_], NDArray[np.bool_], dict[str, str]]:
    """By week and player: his team, on reserve, inactive; and gsis id -> player."""
    n = len(ids)
    index = {p: i for i, p in enumerate(ids)}
    team = np.full((WEEKS, n), "", object)
    reserve = np.zeros((WEEKS, n), bool)
    inactive = np.zeros((WEEKS, n), bool)
    gsis: dict[str, str] = {}
    rank = {"ACT": 0, "INA": 1, "RES": 2}
    best: dict[tuple[int, int], int] = {}
    for row in _csv(nflverse, "weekly_rosters", f"roster_weekly_{year}.csv"):
        player = str(row.get("sleeper_id") or "").split(".")[0]
        if not player:
            continue
        gsis[row["gsis_id"]] = player
        if player not in index:
            continue
        if row["status"] == "INA":
            inactive[int(row["week"]) - 1, index[player]] = True
        i, w = index[player], int(row["week"]) - 1
        k = rank.get(row["status"], 3)
        if best.get((w, i), 9) > k:
            best[w, i] = k
            team[w, i] = normalize_team(row["team"]) or ""
            reserve[w, i] = k == 2
    for i, player in enumerate(ids):
        if at[i] == _DEF:
            team[:, i] = normalize_team(player) or ""
    for w in range(1, WEEKS):  # a bye: last week's team and status stand
        for i in range(n):
            held = team[w - 1, i]
            if held and not team[w, i] and held not in day_of[w]:
                team[w, i] = held
                reserve[w, i] = reserve[w - 1, i]
    return team, reserve, inactive, gsis


def _tainted(
    projection: NDArray[np.float32],
    plays: NDArray[np.bool_],
    known_out: NDArray[np.bool_],
    played: NDArray[np.bool_],
    report: NDArray[np.object_],
    inactive: NDArray[np.bool_],
    reserve: NDArray[np.bool_],
    position: NDArray[np.int8],
    team: NDArray[np.object_],
) -> NDArray[np.bool_]:
    """The clean-up of scratches: a number of 0 at kickoff for a player nobody had ruled
    out, who then didn't play, was written after the fact."""
    skill = position < 4
    last = np.zeros_like(projection)
    for w in range(1, len(last)):
        last[w] = np.where(projection[w - 1] > 0, projection[w - 1], last[w - 1])
    listed = report != ""
    scratched = (
        (projection <= 0)
        & plays
        & ~known_out
        & ~played
        & skill
        & (listed | (inactive & (position != 0)))
    )
    out: NDArray[np.bool_] = scratched.copy()
    for w, i in np.argwhere(scratched & (last >= SCRATCH_STARTER)):
        out[w] |= np.array([t == team[w, i] for t in team[w]]) & skill
    return out
