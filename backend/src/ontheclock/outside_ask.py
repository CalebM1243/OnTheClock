"""The server asks Sleeper for itself, so that it knows of trouble when nobody visits
(#1663): every three hours the NFL calendar and one projections page, through the shared
limiter, and every ten minutes while something is failing. See :mod:`ontheclock.outside`.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from ontheclock import outside
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    RequestBudgetExceededError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.inseason.capture import check_state
from ontheclock.inseason.store import CaptureError
from ontheclock.waivers.ownership import parse_shares

log = logging.getLogger(__name__)

EVERY = timedelta(hours=3)
WHILE_FAILING = timedelta(minutes=10)
MIN_PLAYERS = 200
"""Fewer players with points than this is not a week's projections."""


def _projected(rows: Any) -> bool:
    if not isinstance(rows, list):
        return False
    points = (
        row["stats"].get("pts_ppr")
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("stats"), dict)
    )
    return sum(isinstance(p, int | float) for p in points) >= MIN_PLAYERS


async def ask(client: SleeperClient, now: datetime) -> None:
    """One look. What the client can't read it notes itself (``sleeper``); whether what
    came says what it must is noted here (``sleeperNumbers``)."""
    try:
        state, _ = check_state(await client.get_raw_nfl_state())
        rows: Any = None
        in_season = state.season_type == "regular" and state.week >= 1
        if now.month in (9, 10, 11, 12, 1) and in_season:
            rows = await client.get_raw_week_projections(state.season, min(state.week, 18))
        if rows is None and now.month in (5, 6, 7, 8, 9):
            rows = await client.get_raw_season_projections(state.season)
    except RequestBudgetExceededError:  # we did not ask: nothing is known
        raise
    except (NotFoundError, CaptureError, PlatformUnavailableError, UnexpectedPayloadError) as exc:
        # Also when it can't be reached: the pages' own good reads of leagues, from another
        # address of Sleeper's, would outnumber these few under ``sleeper``.
        log.warning("Sleeper's calendar or projections not as expected (%s)", type(exc).__name__)
        outside.bad(outside.NUMBERS)
        return
    if in_season:
        await _ask_owned(client, state.season, min(state.week, 18))
    # From February to April, and after the regular season, an empty list is normal.
    if rows is None or _projected(rows):
        outside.good(outside.NUMBERS)
    else:
        log.warning("Sleeper's projections hold too few players")
        outside.bad(outside.NUMBERS)


async def _ask_owned(client: SleeperClient, season: str, week: int) -> None:
    """The ownership list the pages show, in season, when it must be there."""
    try:
        shares = parse_shares(await client.get_raw_ownership(season, week))
    except RequestBudgetExceededError:
        raise
    except (NotFoundError, PlatformUnavailableError, UnexpectedPayloadError, ValueError) as exc:
        log.warning("Sleeper's ownership list not as expected (%s)", type(exc).__name__)
        outside.bad(outside.OWNED)
        return
    if len(shares) >= MIN_PLAYERS:
        outside.good(outside.OWNED)
    else:
        log.warning("Sleeper's ownership list holds too few players")
        outside.bad(outside.OWNED)


async def keep_asking(
    keeper: outside.Outside,
    client: Callable[[], SleeperClient | None],
    *,
    after: float = 0.0,
    sleep: Callable[[float], Any] = asyncio.sleep,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> None:
    asked: datetime | None = None
    await sleep(after)  # never holds a start up
    while True:
        now = clock()
        trouble = keeper.failing(outside.SLEEPER) or keeper.failing(outside.NUMBERS)
        sleeper = client()
        due = asked is None or now - asked >= (WHILE_FAILING if trouble else EVERY)
        if sleeper is not None and due:
            asked = now
            try:
                await ask(sleeper, now)
            except Exception as exc:  # already noted by the client: look again later
                log.warning("Sleeper not asked (%s)", type(exc).__name__)
        await sleep(WHILE_FAILING.total_seconds())
