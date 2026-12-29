"""Keeps the prep board's ADP history filling in by itself (docs/PREP_BOARD.md).

Once an hour the server looks whether it already holds today's copy of the ADP lists
for the season the board shows; if not, it takes one from the projections it already
holds for advice (the :class:`~ontheclock.sessions.advice.ProjectionStore` reads
Sleeper at most every few hours, so this adds no reads of its own beyond that). So the
movers fill in every day whether or not anyone opens the board. The same hourly look also
keeps the day's dynasty values (:mod:`ontheclock.dynasty.value_history`), who changed
clubs (:mod:`ontheclock.club_changes`) and who moved on a depth chart
(:mod:`ontheclock.depth_changes`), and once a week the next season's list
(:mod:`.early_picks`). A failed look is logged and tried again next hour; nothing here can
stop the server.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, date, datetime

from ontheclock.board.adp_history import AdpHistory
from ontheclock.board.early_picks import EarlyPicks
from ontheclock.sessions.advice import AdviceService, Payload

log = logging.getLogger(__name__)

INTERVAL_SECONDS = 3600.0
FIRST_DELAY_SECONDS = 120.0
"""After a start, let the server settle (and a deploy's checks pass) first."""


async def keep_week(store: EarlyPicks, advice: AdviceService, today: date) -> bool:
    """Keep this week's copy of the next season's list if it is missing."""
    season = advice.upcoming_season()
    if store.has_week(season, today):
        return False
    # Its own rows, never last season's standing in (the Board's way while the new
    # season has no projected points).
    payload = await advice.own_rows(season)
    # A copy saved before a restart is not this week's list.
    if payload.saved_copy:
        return False
    kept = await asyncio.to_thread(store.record, payload.season, payload.rows, today)
    if kept:
        log.info("kept this week's early picks for the %s season", payload.season)
    return kept


def _today() -> date:
    return datetime.now(UTC).date()


class AdpSnapshotLoop:
    def __init__(
        self,
        advice: AdviceService,
        history: Callable[[], AdpHistory | None],
        *,
        today: Callable[[], date] = _today,
        interval_seconds: float = INTERVAL_SECONDS,
        first_delay_seconds: float = FIRST_DELAY_SECONDS,
        dynasty: Callable[[date], Awaitable[object]] | None = None,
        clubs: Callable[[date], Awaitable[object]] | None = None,
        early: Callable[[], EarlyPicks | None] | None = None,
        depth: Callable[[date], Awaitable[object]] | None = None,
    ) -> None:
        self._advice = advice
        self._history = history
        self._today = today
        self._dynasty = dynasty
        self._clubs = clubs
        self._early = early
        self._depth = depth
        self.interval_seconds = interval_seconds
        self.first_delay_seconds = first_delay_seconds
        self.kept = 0
        """Copies kept so far (for tests and logs)."""

    async def tick(self) -> bool:
        """Keep today's copy if it is missing; whether one was kept."""
        history = self._history()
        if history is None:
            return False
        today = self._today()
        upcoming = self._advice.upcoming_season()
        inputs = await self._advice.season_inputs(upcoming)
        kept = await self._keep(history, inputs.payload, today)
        if inputs.payload.season != upcoming:
            # Last season's points stand in, but the Board prints the new season's own
            # list (:func:`~ontheclock.sessions.room_list.listed_payload`): its movers too.
            own = await self._advice.own_rows(upcoming)
            kept = await self._keep(history, own, today) or kept
        return kept

    async def _keep(self, history: AdpHistory, payload: Payload, today: date) -> bool:
        # A copy saved before a restart is not today's list.
        if payload.saved_copy or history.has_day(payload.season, today):
            return False
        kept = await asyncio.to_thread(history.record, payload.season, payload.rows, today)
        if kept:
            self.kept += 1
            log.info("kept today's ADP copy for the %s season", payload.season)
        return kept

    async def run(self) -> None:
        await asyncio.sleep(self.first_delay_seconds)
        while True:
            try:
                await self.tick()
            except Exception:  # an outage or a bug must not end the loop
                log.warning(
                    "could not keep today's ADP copy; trying again in an hour", exc_info=True
                )
            try:
                if self._dynasty is not None:
                    await self._dynasty(self._today())
            except Exception:
                log.warning(
                    "could not keep today's dynasty values; trying again in an hour", exc_info=True
                )
            try:
                if self._clubs is not None:
                    await self._clubs(self._today())
            except Exception:
                log.warning(
                    "could not look for club changes; trying again in an hour", exc_info=True
                )
            try:
                if self._depth is not None:
                    await self._depth(self._today())
            except Exception:
                log.warning(
                    "could not look for depth chart moves; trying again in an hour", exc_info=True
                )
            try:
                await self.tick_week()
            except Exception:
                log.warning(
                    "could not keep this week's early picks; trying again in an hour", exc_info=True
                )
            await asyncio.sleep(self.interval_seconds)

    async def tick_week(self) -> bool:
        """Keep this week's early picks if missing; whether a copy was kept."""
        store = None if self._early is None else self._early()
        if store is None:
            return False
        return await keep_week(store, self._advice, self._today())


@contextlib.asynccontextmanager
async def running(loop: AdpSnapshotLoop | None) -> AsyncIterator[None]:
    """Runs ``loop`` in the background while open (nothing if it is ``None``)."""
    if loop is None:
        yield
        return
    task = asyncio.create_task(loop.run(), name="adp-snapshots")
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
