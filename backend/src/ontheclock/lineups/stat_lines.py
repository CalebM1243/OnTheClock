"""What each player has done in his game so far, in words, from Sleeper's stats of the week
being played: "6 rec, 84 yds, 1 TD" beside his points on Lineup and Both lineups.

Shown only: no projection, chance or advice reads it. Sleeper's weekly stats move while a
game is on (seen live on 2026-12-27, Washington at Minnesota: rows changed within 45 s). The
feed is one call for every player of the week, read once per :data:`KEEP` however many ask.
When it can't be read the last good read stands in for :data:`STALE` at most, then nobody
has a line, and the page says what it says without one.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from ontheclock.lineups.moments import Moments
from ontheclock.waivers.player_games import stat_line

_LOG = logging.getLogger(__name__)

KEEP = timedelta(seconds=30)
"""How long one read of the feed is used, a failed one too: the pace an open page asks at
while its games are on (``clients/src/league/live-pace.ts``)."""
STALE = timedelta(minutes=3)
"""How old a line may get when the feed can't be read. Older than this it could stand
beside points it no longer explains."""
WAIT_SECONDS = 3.0
"""The longest a page waits for the feed."""
MOST_WEEKS_KEPT = 4
"""Callers ask for the week being played; anything past a few is not worth holding."""
MOST_ROWS = 5000
"""A week has about 1,500 rows; many more is a fault in the feed."""

Feed = Callable[[int, int], Awaitable[Any]]


def _numbers(stats: object) -> dict[str, float]:
    if not isinstance(stats, dict):
        return {}
    return {
        name: float(value)
        for name, value in stats.items()
        if isinstance(name, str)
        and isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    }


@dataclass(frozen=True)
class WeekStats:
    """One read of the week's stats."""

    lines: dict[str, str] = field(default_factory=dict)
    """By Sleeper's player number, the line of everyone who has one."""
    rows: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    """By Sleeper's player number, his row as the feed sent it: what an ESPN league's
    running count is worked out from (:mod:`ontheclock.lineups.espn_count`)."""
    at: datetime | None = None
    """When the feed answered; ``None`` when nothing is held."""


def parse_rows(raw: object) -> dict[str, Mapping[str, Any]]:
    """The feed's rows by player number; anything that isn't a player's row is left out."""
    rows = raw if isinstance(raw, list) else []
    if len(rows) > MOST_ROWS:
        raise ValueError(f"{len(rows)} rows in a week's stats")
    return {
        row["player_id"]: row
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("player_id"), str) and row["player_id"]
    }


def parse_lines(raw: object) -> dict[str, str]:
    """By Sleeper's player number, the line of everyone who has one. A row that isn't a
    player's stats, or says nothing a line is made of, is left out."""
    rows = raw if isinstance(raw, list) else []
    if len(rows) > MOST_ROWS:
        raise ValueError(f"{len(rows)} rows in a week's stats")
    lines: dict[str, str] = {}
    for row in rows:
        player_id = row.get("player_id") if isinstance(row, dict) else None
        if not isinstance(player_id, str) or not player_id:
            continue
        line = stat_line(_numbers(row.get("stats")), short=True)
        if line is not None:
            lines[player_id] = line
    return lines


def numbers_of(rows: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, float]]:
    """Each player's totals, the numbers only."""
    return {p: _numbers(row.get("stats")) for p, row in rows.items()}


class StatLines:
    """The shared read of the week's stats, as lines."""

    def __init__(self, feed: Feed, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._feed = feed
        self._now = now
        # When it was asked for, when what is held was read, and what is held.
        self._kept: dict[tuple[int, int], tuple[datetime, datetime, WeekStats]] = {}
        self._lock = asyncio.Lock()
        self.moments = Moments()
        """What changed from one read to the next."""

    async def week(self, season: int, week: int) -> dict[str, str]:
        """By player number; empty when the feed can't be read and nothing recent is held."""
        return (await self.stats(season, week)).lines

    async def stats(self, season: int, week: int) -> WeekStats:
        """The same read with its rows; empty as :meth:`week` is."""
        async with self._lock:
            now = self._now()
            kept = self._kept.get((season, week))
            if kept is not None and now - kept[0] < KEEP:
                return kept[2]
            try:
                raw = await asyncio.wait_for(self._feed(season, week), WAIT_SECONDS)
                read_at, lines = now, WeekStats(parse_lines(raw), parse_rows(raw), now)
                self.moments.observe(season, week, numbers_of(lines.rows), now)
            except Exception:  # an extra line on a row: nothing here may cost the answer
                _LOG.warning("stat lines: the week's stats couldn't be read", exc_info=True)
                held = kept is not None and now - kept[1] < STALE
                read_at, lines = (
                    (kept[1], kept[2]) if kept is not None and held else (now, WeekStats())
                )
            if (season, week) not in self._kept and len(self._kept) >= MOST_WEEKS_KEPT:
                self._kept.clear()
            self._kept[(season, week)] = (now, read_at, lines)
            return lines
