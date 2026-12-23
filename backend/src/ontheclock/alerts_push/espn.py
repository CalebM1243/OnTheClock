"""An ESPN league for an alert (docs/ALERTS.md).

The server can't read a private ESPN league by itself and keeps no ESPN sign-in, so this
is **the last read the extension sent**, worked out as the Lineup tab does it, with
Sleeper's newer injury news and numbers. Every
alert says how old that read is, and without a read from this NFL week the person is
told the lineup wasn't checked.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ontheclock.alerts_push.store import League
from ontheclock.lineups.league import LineupWeek
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.espn_news import News
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.matchup import Slate

from .loop import MAX_AGE_SECONDS, READ_SECONDS, STALE, Read

log = logging.getLogger(__name__)

FRESH_ENOUGH = timedelta(minutes=15)
"""A read this new needs no newer injury news to count as checked."""
EASTERN = "America/New_York"

KeptReader = Callable[[int, str], Awaitable[Kept | None]]
"""``(account, league id)``: the league as last read, restored after a restart."""
NewsReader = Callable[[int, int, float], Awaitable[News | None]]
"""``(season, week, max age in seconds)``: Sleeper's injury news."""
WeekOf = Callable[
    [EspnWaiverSnapshot, datetime, News | None], Awaitable[tuple[LineupWeek, datetime | None]]
]
"""``(snapshot, read at, news)``: the week the Lineup tab works from, and when the injury
news in it was read."""


def visit_note(read_at: datetime, zone: str) -> str:
    """ "As of your ESPN visit Sat 9:10 PM.", in the person's time zone when known."""
    try:
        local, label = read_at.astimezone(ZoneInfo(zone)), ""
    except (ZoneInfoNotFoundError, ValueError):
        local, label = read_at.astimezone(ZoneInfo(EASTERN)), " ET"
    return f"As of your ESPN visit {local:%a} {local.hour % 12 or 12}:{local:%M %p}{label}."


class EspnReader:
    def __init__(
        self,
        kept: KeptReader,
        news: NewsReader,
        week_of: WeekOf,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._kept = kept
        self._news = news
        self._week_of = week_of
        self._clock = clock

    async def __call__(self, account: int, league: League, slate: Slate) -> Read:
        try:
            async with asyncio.timeout(READ_SECONDS):
                return await self._read(account, league, slate)
        except Exception as exc:
            log.warning("phone alerts: an ESPN league wasn't read (%s)", type(exc).__name__)
            return Read(failed=True)

    async def _read(self, account: int, league: League, slate: Slate) -> Read:
        kept = await self._kept(account, league.league_id)
        if kept is None or (kept.season, kept.period) != (slate.season, slate.week):
            return Read(missing=True)
        if not kept.upload:
            return Read(missing=True)
        snapshot = EspnWaiverSnapshot.model_validate_json(kept.sent())
        news = await self._news(snapshot.season, snapshot.period, MAX_AGE_SECONDS)
        if news is not None and news.moved_on:
            return Read(missing=True)
        week, injuries_at = await self._week_of(snapshot, kept.read_at, news)
        now = self._clock()
        current = injuries_at is not None and now - injuries_at <= STALE
        if not current and now - kept.read_at > FRESH_ENOUGH:
            # Neither the read nor the injury news is current: nothing was checked.
            return Read(failed=True)
        if week.mine.starters is None and not week.out:
            # Without the set lineup there is nothing to compare: not "all fine".
            return Read(missing=True, outdated=True)
        return Read(week, note=visit_note(kept.read_at, league.zone))
