"""One whole Sunday of live scores, kept for tests (issue #2171, docs/CAPTURES.md).

On a day named in ``ONTHECLOCK_LIVE_DAY_DATES``, from 15 minutes before the first kickoff
until the last game is over, Sleeper's scores and the week's stats are read every
6 minutes. Public NFL numbers only: no league, roster or matchup is read.

Each day is one file beside the captures, ``live-day/2027-01-03.jsonl.gz``: a line per
read, each its own gzip member, so a stop in the middle loses at most the last one. A
line holds the scores answer and the stat rows that changed since the line before (all
of them on the first line after a start). It is kept out of the captures' manifest, so a
copy made by an older version still reads the record.

It runs on its own loop, so it never makes another capture late. A day that can't be
kept for lack of room can't be read afterwards, so ``/healthz`` says so from the day
before (:meth:`LiveDay.short_of_room`) and the owner's alert tells them.
"""

from __future__ import annotations

import asyncio
import contextlib
import gzip
import json
import logging
import os
import shutil
import zlib
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from ontheclock.inseason.capture import EASTERN, check_state
from ontheclock.waivers.kickoff_times import parse_times

log = logging.getLogger(__name__)

FOLDER = "live-day"
SUFFIX = ".jsonl.gz"
EVERY_SECONDS = 360.0
BEFORE_KICKOFF = timedelta(minutes=15)
LONGEST_AFTER_KICKOFF = timedelta(hours=6)
"""A game still not over this long after the last kickoff ends the day anyway."""
MAX_DAY_BYTES = 15_000_000
MIN_FREE_TO_START = 180_000_000
MARGIN = 1_000_000
"""More than one read packs to: a day under way needs this much over the floor."""
FETCH_SECONDS = 120.0
MAX_LINE_BYTES = 10_000_000
BAD_LOOKS = 3
"""So many looks in a row (18 minutes) that kept nothing on a named day: the owner is
told, as what isn't read now can't be read later."""
WHY_NOT = {
    "failed": "Sleeper's answer could not be read",
    "no games": "Sleeper lists no games for the day",
    "no room": "there is no room for it",
}


class Reader(Protocol):
    async def get_raw_nfl_state(self) -> Any: ...
    async def get_raw_scores(self, season: int, week: int) -> Any: ...
    async def get_raw_week_stats(self, season: str, week: int, *, fresh: bool = False) -> Any: ...


def days_from(text: str) -> frozenset[date]:
    """The dates of a comma-separated setting; one that isn't a date is left out."""
    found = set()
    for part in filter(None, (p.strip() for p in text.split(","))):
        try:
            found.add(date.fromisoformat(part))
        except ValueError:
            log.warning("live day: %r is not a date", part[:20])
    return frozenset(found)


def read_day(path: Path) -> tuple[list[dict[str, Any]], int]:
    """The lines of a day's file, and how many of its bytes hold them: a last line cut
    off by a stop is left out."""
    try:
        data = path.read_bytes()
    except OSError:
        return [], 0
    lines: list[dict[str, Any]] = []
    good = 0
    while good < len(data):
        unzip = zlib.decompressobj(16 + zlib.MAX_WBITS)
        try:
            text = unzip.decompress(data[good:], MAX_LINE_BYTES)
            line = json.loads(text)
        except (zlib.error, ValueError, RecursionError):
            break
        if not unzip.eof or not isinstance(line, dict):
            break
        lines.append(line)
        good = len(data) - len(unzip.unused_data)
    return lines, good


@dataclass(frozen=True)
class Games:
    """The games of one day, as the scores answer has them."""

    first: datetime
    last: datetime
    over: bool


def games_on(scores: Any, day: date) -> Games | None:
    """The day's games (Eastern dates), or ``None`` if there are none. A game moved to
    another day isn't among them; a canceled one counts as over."""
    kickoffs = [k for k in parse_times(scores).values() if k.date() == day]
    if not kickoffs:
        return None
    over = []
    for game in scores:
        data = game.get("metadata") if isinstance(game, dict) else None
        if not isinstance(data, dict):
            continue
        when = data.get("date_time")
        if not isinstance(when, str) or not _on(when, day):
            continue
        over.append(
            data.get("is_over") is True
            or data.get("canceled") is True
            or game.get("status") in ("complete", "canceled")
        )
    return Games(min(kickoffs), max(kickoffs), bool(over) and all(over))


def _on(when: str, day: date) -> bool:
    try:
        found = datetime.fromisoformat(when)
    except ValueError:
        return False
    return found.tzinfo is not None and found.astimezone(EASTERN).date() == day


def _rows(stats: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(stats, list):
        raise ValueError("the stats are not a list")
    return {
        row["player_id"]: row
        for row in stats
        if isinstance(row, dict)
        and isinstance(row.get("player_id"), str)
        and isinstance(row.get("stats"), dict)
    }


class LiveDay:
    def __init__(
        self,
        reader: Reader,
        folder: Path,
        days: frozenset[date],
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        min_free_bytes: int = 100_000_000,
        max_day_bytes: int = MAX_DAY_BYTES,
    ) -> None:
        self.reader = reader
        self.folder = folder
        self.days = days
        self.clock = clock
        self.min_free_bytes = min_free_bytes
        self.max_day_bytes = max_day_bytes
        self._held: dict[date, dict[str, Any]] = {}
        """Each player's numbers as last written by this process."""
        self._done: set[date] = set()
        self._did = "not looked yet"
        self._kept: tuple[date, int, str] | None = None
        """The day last written to, how many reads its file holds and when the last was."""
        self._bad: tuple[date, int] | None = None
        """The named day being looked at and its looks in a row that kept nothing."""
        self._cut: date | None = None
        """A day whose file hit its size before the games were over."""

    def status(self) -> dict[str, str | int] | None:
        """The next day to be kept (today's included) and how it is going, so it can be
        watched without a key; ``None`` once no named day is left."""
        today = self.clock().astimezone(EASTERN).date()
        day = self._due(self.clock()) or min((d for d in self.days if d >= today), default=None)
        if day is None:
            return None
        _, reads, at = self._kept if self._kept and self._kept[0] == day else (day, 0, "")
        return {"day": day.isoformat(), "did": self._did, "reads": reads, "lastReadAt": at}

    def failing(self) -> tuple[date, str] | None:
        """The day due now that is not being saved, and why. Said from its midnight
        (Eastern), before the first kickoff, so there is time to act."""
        now = self.clock()
        today = now.astimezone(EASTERN).date()
        if self._cut == today:
            return self._cut, "its file reached its size limit"
        if self._bad is None or self._bad[1] < BAD_LOOKS or self._bad[0] != self._due(now):
            return None
        return self._bad[0], WHY_NOT.get(self._did, WHY_NOT["failed"])

    async def look(self) -> str:
        """A :meth:`tick` that never raises, counted for :meth:`failing`."""
        day = self._due(self.clock())
        try:
            did = await self.tick()
        except Exception:  # one bad answer must not end the day
            did = "failed"
            log.exception("live day: a read failed")
        self._did = did
        if did == "full":
            self._cut = day
        if day is None or did not in WHY_NOT:
            self._bad = None
        else:
            before = self._bad[1] if self._bad is not None and self._bad[0] == day else 0
            self._bad = (day, before + 1)
        if did not in ("off", "waiting"):
            log.info("live day: %s", did)
        return did

    def path(self, day: date) -> Path:
        return self.folder / f"{day.isoformat()}{SUFFIX}"

    def _due(self, now: datetime) -> date | None:
        """The named day to look at: today (Eastern), or yesterday's late game."""
        local = now.astimezone(EASTERN)
        days = [local.date()]
        if local.hour < 4:
            days.append(local.date() - timedelta(days=1))
        return next((d for d in days if d in self.days and d not in self._done), None)

    def free(self) -> int:
        folder = self.folder
        while not folder.exists() and folder != folder.parent:
            folder = folder.parent
        return shutil.disk_usage(folder).free

    def short_of_room(self) -> tuple[date, int] | None:
        """The day kept today or tomorrow that there isn't room for, with the MB free."""
        today = self.clock().astimezone(EASTERN).date()
        for day in (today, today + timedelta(days=1)):
            if day not in self.days or day in self._done:
                continue
            begun = self.path(day).exists()
            need = self.min_free_bytes + MARGIN if begun else MIN_FREE_TO_START
            free = self.free()
            if free < need:
                return day, free // 1_000_000
        return None

    async def tick(self) -> str:
        """One look. Says what was done: "off", "no room", "no games", "waiting",
        "kept", "last" or "full"."""
        now = self.clock()
        day = self._due(now)
        if day is None:
            return "off"
        path = self.path(day)
        lines, good = await asyncio.to_thread(read_day, path)
        if lines and lines[-1].get("last"):
            self._done.add(day)
            return "off"
        if not lines and await asyncio.to_thread(self.free) < MIN_FREE_TO_START:
            return "no room"
        state, _ = check_state(await self._get(self.reader.get_raw_nfl_state()))
        if state.season_type != "regular":
            return "no games"
        season, week = int(state.season), state.week
        if lines:  # the day's own week, should Sleeper move on before it ends
            season, week = int(lines[0]["season"]), int(lines[0]["week"])
        scores = await self._get(self.reader.get_raw_scores(season, week))
        games = games_on(scores, day)
        if games is None:
            return "no games"
        if now < games.first - BEFORE_KICKOFF:
            return "waiting"
        stats = await self._get(self.reader.get_raw_week_stats(str(season), week, fresh=True))
        last = games.over or now > games.last + LONGEST_AFTER_KICKOFF
        line: dict[str, Any] = {
            "takenAt": self.clock().isoformat(),
            "season": season,
            "week": week,
            "scores": scores,
            "last": last,
        }
        did = await asyncio.to_thread(self._keep, day, line, _rows(stats), bool(lines), good)
        if did in ("kept", "last"):
            self._kept = (day, len(lines) + 1, line["takenAt"])
        return did

    async def _get(self, call: Any) -> Any:
        return await asyncio.wait_for(call, FETCH_SECONDS)

    def _keep(
        self,
        day: date,
        line: dict[str, Any],
        rows: Mapping[str, dict[str, Any]],
        begun: bool,
        good: int,
    ) -> str:
        held = self._held.get(day)
        whole = held is None
        line["whole"] = whole
        # A start in the middle of the day: the reads of the time between are missing.
        line["gap"] = whole and begun
        line["stats"] = [
            row for pid, row in rows.items() if held is None or held.get(pid) != row["stats"]
        ]
        line["gone"] = [] if held is None else [pid for pid in held if pid not in rows]
        packed = gzip.compress(json.dumps(line, separators=(",", ":")).encode("utf-8"))
        path = self.path(day)
        if good + len(packed) > self.max_day_bytes:
            self._done.add(day)
            log.warning("live day %s: at its %d MB, stopped", day, self.max_day_bytes // 1_000_000)
            return "full"
        if self.free() - len(packed) < self.min_free_bytes:
            return "no room"
        self.folder.mkdir(parents=True, exist_ok=True)
        with path.open("ab") as handle:
            handle.truncate(good)  # a line cut off by a stop
            handle.write(packed)
            handle.flush()
            os.fsync(handle.fileno())
        self._held[day] = {pid: row["stats"] for pid, row in rows.items()}
        if line["last"]:
            self._done.add(day)
            return "last"
        return "kept"

    async def run(self) -> None:
        while True:
            await self.look()
            await asyncio.sleep(EVERY_SECONDS)


@contextlib.asynccontextmanager
async def running(loop: LiveDay | None) -> AsyncIterator[None]:
    task = None
    if loop is not None and loop.days:
        task = asyncio.create_task(loop.run(), name="live-day")
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
