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
import functools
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
FAILED_LOOKS = 24
"""This many hourly looks in a row that failed (a day) and the keeper has stopped."""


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
        self._failed: dict[str, int] = {}

    def failing(self) -> list[str]:
        """The keepers that have failed every look for a day, by name."""
        return sorted(name for name, looks in self._failed.items() if looks >= FAILED_LOOKS)

    async def _look(self, name: str, said: str, keep: Callable[[], Awaitable[object]]) -> None:
        """One keeper's turn: a failure is logged, counted and never ends the loop."""
        try:
            await keep()
        except Exception:
            log.warning("%s; trying again in an hour", said, exc_info=True)
            self._failed[name] = self._failed.get(name, 0) + 1
        else:
            self._failed.pop(name, None)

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
            await self.run_once()
            await asyncio.sleep(self.interval_seconds)

    async def run_once(self) -> None:
        """Every keeper's turn: an outage or a bug in one must not stop the others."""
        # An outage or a bug must not end the loop, so each is tried on its own.
        await self._look("average picks", "could not keep today's ADP copy", self.tick)
        await self._keeper("dynasty values", "could not keep today's dynasty values", self._dynasty)
        await self._keeper("club changes", "could not look for club changes", self._clubs)
        await self._keeper("depth chart moves", "could not look for depth chart moves", self._depth)
        await self._look("early picks", "could not keep this week's early picks", self.tick_week)

    async def _keeper(
        self, name: str, said: str, keep: Callable[[date], Awaitable[object]] | None
    ) -> None:
        if keep is not None:
            await self._look(name, said, functools.partial(self._for_today, keep))

    async def _for_today(self, keep: Callable[[date], Awaitable[object]]) -> None:
        await keep(self._today())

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
