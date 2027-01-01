"""Score corrections (#2220): what changed in a week's stats after it was over.

The NFL changes a few plays on Wednesday or Thursday and Sleeper's stats follow, without a
word. So on Tuesday from 9 AM Central one copy of the finished week is kept, the week is read
again until Friday, and what would change points in usual scoring is written down for the
season. The copy is thrown away after a week.

Only players whose game was over when the copy was taken are compared. A Tuesday with no
server has no copy, and that week then has no list: nothing is guessed later.

The files hold public NFL statistics and no one's data. Under ``kept_dir/corrections``:
``copy-<season>-<week>.json.gz`` (about 90 kB, a week) and ``<season>.json`` (the season's
differences; this season's and last season's are kept).
"""

from __future__ import annotations

import asyncio
import gzip
import json
import logging
import math
import os
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from ontheclock.lineups.nfl_games import NflGame
from ontheclock.lineups.stat_lines import parse_rows

_LOG = logging.getLogger(__name__)

CENTRAL = ZoneInfo("America/Chicago")
TUESDAY, WEDNESDAY, FRIDAY = 1, 2, 4
HOUR = 9
"""The copy is taken on Tuesday from this hour, and compared from this hour on Wednesday."""
COMPARE_EVERY = timedelta(hours=6)
COPY_LIFE = timedelta(days=7)
LAST_WEEK = 18
LOOK_EVERY_SECONDS = 15 * 60.0
FIRST_LOOK_SECONDS = 60.0
POINTS = ("pts_std", "pts_half_ppr", "pts_ppr")
"""Sleeper's points in the three usual scorings: a change in one is a correction."""
NOT_STATS = ("pts_", "rank_", "pos_rank_", "adp_")
"""Totals and ranks, which move because something else did."""
FEWEST_LEFT = 0.9
"""A later read with fewer of the players than this is a half answer, not a week of
corrections."""

State = Callable[[], Awaitable[Any]]
"""Sleeper's ``/state/nfl``."""
Stats = Callable[[int, int], Awaitable[Any]]
"""A season and week's stats, unparsed."""
Games = Callable[[int, int], Awaitable["tuple[datetime, list[NflGame]] | None"]]

Player = dict[str, Any]
"""``n`` name, ``p`` position, ``t`` team, ``s`` stats."""


def _stats(raw: object) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {}
    return {
        name: float(value)
        for name, value in raw.items()
        if isinstance(name, str)
        and isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    }


def players_of(raw: object) -> dict[str, Player]:
    """The feed's rows, by player number, down to what a correction is told from."""
    found: dict[str, Player] = {}
    for player_id, row in parse_rows(raw).items():
        who = row.get("player")
        who = who if isinstance(who, dict) else {}
        name = " ".join(
            part for key in ("first_name", "last_name") if isinstance(part := who.get(key), str)
        )
        position, team = who.get("position"), row.get("team")
        found[player_id] = {
            "n": name or player_id,
            "p": position if isinstance(position, str) else None,
            "t": team if isinstance(team, str) else None,
            "s": _stats(row.get("stats")),
        }
    return found


def _change(player_id: str, player: Player, was: Mapping[str, float]) -> dict[str, Any] | None:
    now: Mapping[str, float] = player["s"]
    if all(abs(now.get(key, 0.0) - was.get(key, 0.0)) < 0.005 for key in POINTS):
        return None
    moved = sorted(
        key
        for key in {*was, *now}
        if not key.startswith(NOT_STATS) and abs(now.get(key, 0.0) - was.get(key, 0.0)) >= 0.005
    )
    return {
        "playerId": player_id,
        "name": player["n"],
        "position": player["p"],
        "team": player["t"],
        "before": {key: was.get(key, 0.0) for key in moved},
        "after": {key: now.get(key, 0.0) for key in moved},
        "points": {key: [was.get(key, 0.0), now.get(key, 0.0)] for key in POINTS},
    }


def differences(
    before: Mapping[str, Player], after: Mapping[str, Player], unfinished: Sequence[str]
) -> list[dict[str, Any]]:
    """What changed points between the copy and a later read, leaving out the teams
    whose game wasn't over at the copy. A player on one side only counts as zero on
    the other (a touchdown given to someone who had no row)."""
    found = []
    for player_id in sorted({*before, *after}):
        old, new = before.get(player_id), after.get(player_id)
        player = new or {**before[player_id], "s": {}}
        if player["t"] in unfinished or (old is not None and old["t"] in unfinished):
            continue
        change = _change(player_id, player, old["s"] if old else {})
        if change is not None:
            found.append(change)
    return found


def points_change(
    starters: Sequence[object],
    scoring: Mapping[str, float],
    changes: Sequence[Mapping[str, Any]],
) -> float:
    """How many points the corrections gave or took from these starters under a league's
    scoring: each stat that moved, times what the league pays for it."""
    started = {s for s in starters if isinstance(s, str)}
    total = 0.0
    for change in changes:
        if change.get("playerId") in started:
            before, after = change.get("before", {}), change.get("after", {})
            total += sum(
                scoring.get(stat, 0.0) * (after.get(stat, 0.0) - value)
                for stat, value in before.items()
            )
    return round(total, 2)


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _read_json(data: bytes) -> dict[str, Any]:
    found = json.loads(data)
    if not isinstance(found, dict):
        raise ValueError("not an object")
    return found


class Corrections:
    """Takes the copy, compares, and keeps the season's differences."""

    def __init__(
        self,
        directory: Path,
        state: State,
        stats: Stats,
        games: Games,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._dir = directory
        self._state = state
        self._stats = stats
        self._games = games
        self._now = now

    def season(self, season: int) -> dict[str, Any]:
        """``{"weeks": {"14": {"copiedAt", "comparedAt", "unfinished", "changes"}}}``. A
        week that isn't there had no copy."""
        try:
            found = _read_json((self._dir / f"{season}.json").read_bytes())
        except FileNotFoundError:
            return {"weeks": {}}
        except (OSError, ValueError):
            _LOG.warning("score corrections: the season's file can't be read", exc_info=True)
            return {"weeks": {}}
        return found if isinstance(found.get("weeks"), dict) else {"weeks": {}}

    def latest_season(self) -> int | None:
        """The newest season with a file."""
        found = [int(p.stem) for p in self._dir.glob("[0-9]*.json") if p.stem.isdecimal()]
        return max(found, default=None)

    async def tick(self) -> None:
        """One look at the clock: throw old copies away, and copy or compare if due."""
        now = self._now()
        self._drop_old(now)
        local = now.astimezone(CENTRAL)
        day, late = local.weekday(), local.hour >= HOUR
        if day == TUESDAY and late:
            await self._copy(now)
        elif (day == WEDNESDAY and late) or WEDNESDAY < day <= FRIDAY:
            await self._compare(now)

    def _copies(self) -> list[tuple[int, int, Path]]:
        found = []
        for path in self._dir.glob("copy-*.json.gz"):
            parts = path.name.removesuffix(".json.gz").split("-")
            if len(parts) == 3 and parts[1].isdecimal() and parts[2].isdecimal():
                found.append((int(parts[1]), int(parts[2]), path))
        return sorted(found)

    def _drop_old(self, now: datetime) -> None:
        for season, week, path in self._copies():
            entry = self.season(season)["weeks"].get(str(week))
            taken = datetime.fromisoformat(entry["copiedAt"]) if entry else None
            if taken is None or now - taken >= COPY_LIFE - timedelta(hours=1):
                path.unlink(missing_ok=True)

    async def _finished_week(self, now: datetime) -> tuple[int, int, list[str]] | None:
        """The season, the week that just ended, and the teams whose game in it isn't
        over; ``None`` when there is none or it can't be told yet."""
        state = await self._state()
        if not isinstance(state, dict):
            return None
        season, week = str(state.get("season")), state.get("week")
        if state.get("season_type") == "post":
            weeks = [LAST_WEEK]
        elif state.get("season_type") == "regular" and isinstance(week, int):
            weeks = [week, week - 1]
        else:
            return None
        if not season.isdecimal():
            return None
        for candidate in (w for w in weeks if 1 <= w <= LAST_WEEK):
            read = await self._games(int(season), candidate)
            if read is None:
                return None  # which week it is can't be told: look again later
            games = read[1]
            if any(g.kickoff and now - timedelta(days=6) < g.kickoff <= now for g in games):
                unfinished = sorted(t for g in games if g.state != "over" for t in (g.away, g.home))
                return int(season), candidate, unfinished
        return None

    async def _copy(self, now: datetime) -> None:
        found = await self._finished_week(now)
        if found is None:
            return
        season, week, unfinished = found
        record = self.season(season)
        if str(week) in record["weeks"]:
            return
        players = players_of(await self._stats(season, week))
        if not players:
            return
        packed = gzip.compress(json.dumps(players, separators=(",", ":")).encode())
        _write(self._dir / f"copy-{season}-{week}.json.gz", packed)
        record["weeks"][str(week)] = {
            "copiedAt": now.isoformat(),
            "comparedAt": None,
            "unfinished": unfinished,
            "changes": [],
        }
        self._keep(season, record)

    async def _compare(self, now: datetime) -> None:
        copies = self._copies()
        if not copies:
            return
        season, week, path = copies[-1]
        record = self.season(season)
        entry = record["weeks"].get(str(week))
        if entry is None:
            return
        last = entry.get("comparedAt")
        if last and now - datetime.fromisoformat(last) < COMPARE_EVERY:
            return
        before = _read_json(gzip.decompress(path.read_bytes()))
        after = players_of(await self._stats(season, week))
        if len(after) < len(before) * FEWEST_LEFT:
            _LOG.warning(
                "score corrections: a later read had %d of %d players", len(after), len(before)
            )
            return
        entry["changes"] = differences(before, after, entry.get("unfinished", []))
        entry["comparedAt"] = now.isoformat()
        self._keep(season, record)

    def _keep(self, season: int, record: Mapping[str, Any]) -> None:
        _write(self._dir / f"{season}.json", json.dumps(record, separators=(",", ":")).encode())
        for old in self._dir.glob("[0-9]*.json"):
            # The season before stays: it can't be fetched again.
            if old.stem.isdecimal() and int(old.stem) < season - 1:
                old.unlink(missing_ok=True)

    async def run(self) -> None:
        """Looks now and then for as long as the server runs. A fault is logged and
        tried again at the next look."""
        await asyncio.sleep(FIRST_LOOK_SECONDS)
        while True:
            try:
                await self.tick()
            except Exception:  # Sleeper or the disk: the next look tries again
                _LOG.warning("score corrections: this look failed", exc_info=True)
            await asyncio.sleep(LOOK_EVERY_SECONDS)
