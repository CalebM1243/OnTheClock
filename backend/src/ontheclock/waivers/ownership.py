"""In how many leagues a player is owned and started, from Sleeper's research feed (#2004).

Shown only: no advice, order or alert reads it. The feed is one call for every player of a
week, not part of Sleeper's published API, and the numbers are of Sleeper leagues. One read
is kept for :data:`KEEP` however many ask; when the feed can't be read the last good read
stands in for :data:`STALE` at most, then nobody has a number and the pages say what they
say without one.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from ontheclock.adapters.errors import NotFoundError

_LOG = logging.getLogger(__name__)

KEEP = timedelta(hours=6)
"""How long one good read of a week is used."""
RETRY = timedelta(minutes=10)
"""How long after a read that failed, or found no list, before the feed is asked again."""
STALE = timedelta(days=3)
"""How old a read may get when the feed can't be read again."""
WAIT_SECONDS = 3.0
"""The longest a page waits for the feed."""
MOST_WEEKS_KEPT = 4
"""This week and the one before; anything past a few is not worth holding."""
MOST_PLAYERS = 5000
"""A week has about 800; many more is a fault in the feed."""

Feed = Callable[[str, int], Awaitable[Any]]


@dataclass(frozen=True)
class Share:
    """One player's share of leagues, in percent."""

    owned: float
    started: float | None = None


def _percent(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) and 0 <= value <= 100 else None


def parse_shares(raw: object) -> dict[str, Share]:
    """By Sleeper's player number (a defense: its club), the shares of everyone listed with
    an owned percent. Anything else in the payload is left out."""
    if not isinstance(raw, dict):
        return {}
    if len(raw) > MOST_PLAYERS:
        raise ValueError(f"{len(raw)} players in a week's ownership")
    shares: dict[str, Share] = {}
    for player_id, row in raw.items():
        owned = _percent(row.get("owned")) if isinstance(row, dict) else None
        if isinstance(player_id, str) and player_id and owned is not None and owned > 0:
            shares[player_id] = Share(owned, _percent(row.get("started")))
    return shares


@dataclass(frozen=True)
class _Kept:
    asked: datetime
    read: datetime
    """When ``shares`` came from the feed."""
    good: bool
    shares: Mapping[str, Share]


class Ownership:
    """The shared read of a week's ownership."""

    def __init__(self, feed: Feed, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._feed = feed
        self._now = now
        self._kept: dict[tuple[str, int], _Kept] = {}
        self._lock = asyncio.Lock()

    async def week(self, season: str, week: int) -> Mapping[str, Share]:
        """By player number; empty when there is no list and nothing recent is held."""
        async with self._lock:
            now = self._now()
            kept = self._kept.get((season, week))
            if kept is not None and now - kept.asked < (KEEP if kept.good else RETRY):
                return kept.shares
            found = await self._read(season, week)
            if found:
                new = _Kept(now, now, True, found)
            elif kept is not None and kept.shares and now - kept.read < STALE:
                new = _Kept(now, kept.read, False, kept.shares)
            else:
                new = _Kept(now, now, False, {})
            if (season, week) not in self._kept and len(self._kept) >= MOST_WEEKS_KEPT:
                del self._kept[next(iter(self._kept))]
            self._kept[(season, week)] = new
            return new.shares

    async def _read(self, season: str, week: int) -> dict[str, Share]:
        try:
            return parse_shares(await asyncio.wait_for(self._feed(season, week), WAIT_SECONDS))
        except NotFoundError:
            return {}  # no list for that week yet
        except Exception:  # an extra number on a row: nothing here may cost the answer
            _LOG.warning("ownership: the week's list couldn't be read", exc_info=True)
            return {}
