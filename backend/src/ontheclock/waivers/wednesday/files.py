"""Reading the public files, and the copies only a live server has to keep.

The downloads are those of the weekly stand-in (:mod:`ontheclock.waivers.own_week.files`)
plus the play by play. Three things are overwritten at their source, so the background
job copies them into small JSON files here: each Wednesday's betting lines, each dated
expert rank list, and the plays naming an injured player. The rank lists are for the
owner's personal use.
"""

from __future__ import annotations

import csv
import json
import logging
import math
import os
import re
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import astuple, dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from ontheclock.domain.nfl import normalize_team
from ontheclock.nflverse.cache import Cache, NflverseError, _readable
from ontheclock.waivers.wednesday.panel import POSITIONS, WEEKS, Game, Ranks

log = logging.getLogger(__name__)

MAX_COPY_BYTES = 30 * 1024 * 1024
"""A saved copy bigger than this is not read."""
DATES_KEPT = 40
"""Dated rank lists kept per kind."""
RANK_AGE = timedelta(days=8)
MIN_LIST = 60
"""A rank list with no more players than this is taken for a broken one."""
_HURT = re.compile(r"([A-Z]{2,3})-(\d+)-[^ ]+ was injured")
_TOUCHES = ("passer_player_id", "rusher_player_id", "receiver_player_id")

Events = list[tuple[int, str, str, list[str]]]


@dataclass(frozen=True)
class Schedule:
    games: Sequence[Game]
    first_day: Mapping[int, date]
    last_day: Mapping[int, date]
    fetched_at: datetime

    def wednesday(self, week: int) -> datetime:
        """07:00 UTC of the Wednesday on or before week 1's first game, plus whole
        weeks: when the tested forecast was made."""
        opener = self.first_day[1]
        first = opener - timedelta(days=(opener.weekday() - 2) % 7)
        return datetime.combine(first + timedelta(weeks=week - 1), time(7), UTC)

    def week_at(self, at: datetime) -> int:
        """The week being decided at ``at``: a new one begins Tuesday 08:00 UTC."""
        start = self.wednesday(1) - timedelta(hours=23)
        return (at - start) // timedelta(weeks=1) + 1

    def over(self, week: int) -> datetime:
        """When ``week``'s last game is surely over: 08:00 UTC the next day."""
        return datetime.combine(self.last_day[week] + timedelta(days=1), time(8), UTC)


def _number(value: str | None) -> float | None:
    try:
        number = float(value or "")
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def read_schedule(cache: Cache, season: int) -> Schedule:
    entry = cache.entry("schedules")
    games: list[Game] = []
    first: dict[int, date] = {}
    last: dict[int, date] = {}
    for r in cache.rows("schedules"):
        if r.get("season") != str(season) or r.get("game_type") != "REG":
            continue
        home, away = normalize_team(r.get("home_team")), normalize_team(r.get("away_team"))
        week = int(r["week"])
        day = date.fromisoformat(r["gameday"][:10])
        if home is None or away is None:
            continue
        first[week] = min(day, first.get(week, day))
        last[week] = max(day, last.get(week, day))
        line = (_number(r.get("spread_line")), _number(r.get("total_line")))
        games.append(Game(week, home, away, *line))
    if entry is None or 1 not in first:
        raise NflverseError(f"the schedule has no {season} games")
    return Schedule(games, first, last, datetime.fromisoformat(entry.fetched_at))


# ------------------------------------------------------------------ saved copies


def read_copy(path: Path) -> dict[str, Any]:
    """A saved JSON copy; empty when there is none or it can't be read."""
    try:
        if path.stat().st_size > MAX_COPY_BYTES:
            raise ValueError("too big")
        held = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(held, dict):
            raise ValueError("not an object")
        return held
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as error:
        log.warning("wednesday forecast: %s unreadable: %s", path.name, error)
        return {}


def write_copy(path: Path, data: object) -> None:
    """Written beside and renamed, so a reader never sees half."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".wed-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, separators=(",", ":"))
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


FILE_NAME = re.compile(r"wednesday-(?:lines|ranks|hurt)-\d{4}\.json")
"""The dated files that are the only record (their sources overwrite them): what the
server lists for the PC's copy (#862)."""


def lines_path(root: Path, season: int) -> Path:
    return root / f"wednesday-lines-{season}.json"


def ranks_path(root: Path, season: int) -> Path:
    return root / f"wednesday-ranks-{season}.json"


def hurt_path(root: Path, season: int) -> Path:
    return root / f"wednesday-hurt-{season}.json"


def _copied_at(copy: object) -> datetime | None:
    """When a saved lines copy was made; ``None`` without one that can be read."""
    try:
        at = datetime.fromisoformat(copy["at"])  # type: ignore[index]
    except (KeyError, TypeError, ValueError):
        return None
    return at if at.tzinfo else None


def keep_lines(root: Path, season: int, schedule: Schedule) -> None:
    """Keep the schedule's lines as this week's Wednesday copy. A newer copy replaces
    one made before Wednesday 07:00, up to 12 hours after it; one made from 07:00 on
    stands. With none, a copy made within a day and a half will do; later, that week
    has none."""
    at = schedule.fetched_at
    week = schedule.week_at(at)
    if not 1 <= week <= WEEKS:
        return
    path = lines_path(root, season)
    held = read_copy(path)
    wednesday = schedule.wednesday(week)
    copied = _copied_at(held.get(str(week)))
    if copied is not None and copied >= wednesday:
        return
    if at > wednesday + timedelta(hours=36 if copied is None else 12):
        return
    games = [astuple(g) for g in schedule.games if g.spread is not None and g.total is not None]
    held[str(week)] = {"at": at.isoformat(), "games": games}
    write_copy(path, held)


def read_lines(root: Path, season: int, week: int) -> dict[int, list[Game]]:
    """The copies of weeks 1 to ``week``; a damaged one is left out."""
    out: dict[int, list[Game]] = {}
    for key, copy in read_copy(lines_path(root, season)).items():
        try:
            if 1 <= int(key) <= week:
                out[int(key)] = [Game(*row) for row in copy["games"]]
        except (ValueError, TypeError, KeyError) as error:
            log.warning("wednesday forecast: lines copy %s ignored: %s", key, error)
    return out


def keep_ranks(root: Path, season: int, rows: Iterable[Mapping[str, str]]) -> None:
    """Add the dated lists in ``rows`` to those kept: per date and kind, FantasyPros id
    -> ``[position, lowest consensus rank]``."""
    found: dict[str, dict[str, dict[str, list[Any]]]] = {}
    for r in rows:
        when, page = r.get("scrape_date") or "", r.get("fp_page") or ""
        kind = r.get("ecr_type")
        if kind not in ("wp", "rp") or "dynasty" in page or not when.startswith(str(season)):
            continue
        position = re.match(r"[A-Z]*", r.get("pos") or "")
        ecr = _number(r.get("ecr"))
        if position is None or position[0] not in POSITIONS or ecr is None:
            continue
        kind = "wk" if kind == "wp" else "ros" if "ros" in page else "pre"
        if kind == "pre" and not "08-15" <= when[5:] <= "09-15":
            continue  # only the last before week 1 is read: later ones must not push it out
        day = found.setdefault(kind, {}).setdefault(when, {})
        ident = r.get("id") or ""
        if ident not in day or ecr < day[ident][1]:
            day[ident] = [position[0], ecr]
    if not found:
        return
    path = ranks_path(root, season)
    held = read_copy(path)
    for kind, days in found.items():
        merged = {**held.get(kind, {}), **days}
        held[kind] = {day: merged[day] for day in sorted(merged)[-DATES_KEPT:]}
    write_copy(path, held)


def _ranked(players: Mapping[str, Any], sleeper: Mapping[str, str]) -> dict[str, int]:
    """Rank at the position, among the players Sleeper knows. A tie (common far down a
    list) goes to the lower Sleeper id as text. The tested ranks broke ties in no
    reproducible order."""
    listed = sorted(
        (float(ecr), str(position), sleeper[ident])
        for ident, (position, ecr) in players.items()
        if ident in sleeper
    )
    counts: dict[str, int] = dict.fromkeys(POSITIONS, 0)
    out: dict[str, int] = {}
    for _, position, player in listed:
        counts[position] += 1
        out[player] = counts[position]
    return out


def read_ranks(root: Path, season: int, schedule: Schedule, week: int) -> Ranks:
    """Week ``week``'s lists: the preseason one (the last from August 15 to week 1's
    Wednesday), and the newest weekly and rest-of-season ones of the eight days before
    this Wednesday, Wednesday itself excluded."""
    held = read_copy(ranks_path(root, season))
    sleeper = read_copy(root / f"wednesday-ids-{season}.json")
    wednesday = schedule.wednesday(week).date()
    first = schedule.wednesday(1).date()

    def latest(kind: str, low: date, high: date) -> dict[str, int]:
        try:
            days = held.get(kind, {})
            for day in sorted(days, reverse=True):
                if low <= date.fromisoformat(day) < high:
                    ranked = _ranked(days[day], sleeper)
                    if len(ranked) > MIN_LIST:
                        return ranked
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            log.warning("wednesday forecast: %s ranks ignored: %s", kind, error)
        return {}

    return Ranks(
        preseason=latest("pre", date(season, 8, 15), first + timedelta(days=1)),
        weekly=latest("wk", wednesday - RANK_AGE, wednesday),
        rest_of_season=latest("ros", wednesday - RANK_AGE, wednesday),
    )


def keep_ids(root: Path, season: int, rows: Iterable[Mapping[str, str]]) -> None:
    """FantasyPros id -> Sleeper id."""
    out: dict[str, str] = {}
    for r in rows:
        fantasypros = (r.get("fantasypros_id") or "").strip()
        sleeper = (r.get("sleeper_id") or "").strip()
        if fantasypros not in ("", "NA") and sleeper not in ("", "NA"):
            out.setdefault(fantasypros, sleeper.split(".")[0])
    write_copy(root / f"wednesday-ids-{season}.json", out)


def hurt_events(path: Path) -> Events:
    """From a season's play by play: each player a play says was injured, with who
    touched the ball later in that game."""
    named: list[tuple[int, str, int, str, str]] = []  # week, game, play, team, jersey
    last: dict[tuple[str, str], int] = {}
    with _readable(path) as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
        try:
            week, kind, game, play, desc, *touches = (
                header.index(c)
                for c in ("week", "season_type", "game_id", "play_id", "desc", *_TOUCHES)
            )
        except ValueError as error:
            raise NflverseError(f"{path.name} lacks a column: {error}") from error
        for row in reader:
            if len(row) != len(header) or row[kind] != "REG":
                continue
            number = _number(row[play])
            if number is None:
                continue
            for column in touches:
                if (player := row[column]) not in ("", "NA"):
                    key = (row[game], player)
                    last[key] = max(last.get(key, 0), int(number))
            if "was injured" in row[desc]:
                for team, jersey in _HURT.findall(row[desc]):
                    if (code := normalize_team(team)) is not None:
                        named.append((int(row[week]), row[game], int(number), code, jersey))
    by_game: dict[str, list[tuple[str, int]]] = {}
    for (game_id, player), number in last.items():
        by_game.setdefault(game_id, []).append((player, number))
    return [
        (at, team, jersey, [p for p, n in by_game.get(game_id, []) if n > number])
        for at, game_id, number, team, jersey in sorted(named, key=lambda x: (x[1], x[2]))
    ]


def read_hurt(root: Path, season: int, week: int) -> Events:
    """The events of weeks before ``week``; none when there is no copy."""
    try:
        return [
            (int(w), str(t), str(j), [str(p) for p in later])
            for w, t, j, later in read_copy(hurt_path(root, season)).get("events", [])
            if int(w) < week
        ]
    except (ValueError, TypeError) as error:
        log.warning("wednesday forecast: injured plays ignored: %s", error)
        return []
