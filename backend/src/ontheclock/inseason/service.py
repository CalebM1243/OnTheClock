"""The server's capture loop: one :func:`~ontheclock.inseason.capture.capture_once`
an hour, for as long as the server runs.

The server is the one place that is always on (Caleb's PC is not), and every deploy
restarts this loop by itself, so it needs no step from anyone. It runs at the back of
the queue for Sleeper calls (the server's background limiter), waits while a draft is
under way (the player list is megabytes to parse, on a one-processor server), but never
longer than :attr:`CaptureLoop.max_defer`, and gives every run a time limit.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta

from ontheclock.adapters.sleeper.snapshots import SnapshotError
from ontheclock.inseason.capture import (
    Kickoffs,
    Outcome,
    Prices,
    RankersFetch,
    Reader,
    capture_once,
)
from ontheclock.inseason.health import Health, health
from ontheclock.inseason.store import CaptureStore

log = logging.getLogger(__name__)

HEALTH_CACHE_SECONDS = 60.0


class CaptureLoop:
    def __init__(
        self,
        reader: Reader,
        store: CaptureStore,
        *,
        busy: Callable[[], int] = lambda: 0,
        interval_seconds: float = 3600.0,
        first_delay_seconds: float = 120.0,
        run_timeout_seconds: float = 900.0,
        max_defer: timedelta = timedelta(hours=4),
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        kickoffs: Kickoffs | None = None,
        rankers: RankersFetch | None = None,
        prices: Prices | None = None,
    ) -> None:
        """``busy``: how many drafts are under way (a run waits while there are any)."""
        self.reader = reader
        self.store = store
        self.busy = busy
        self.interval_seconds = interval_seconds
        self.first_delay_seconds = first_delay_seconds
        self.run_timeout_seconds = run_timeout_seconds
        self.max_defer = max_defer
        self.clock = clock
        self.kickoffs = kickoffs
        self.rankers = rankers
        self.prices = prices
        self.last_outcomes: list[Outcome] = []
        self.last_run_at: datetime | None = None
        self._deferred_since: datetime | None = None
        self._health: tuple[float, Health] | None = None
        self._head = ""
        self._lines_at = ""
        self._rankers_at = ""
        self._prices_at = ""

    async def tick(self) -> list[Outcome] | None:
        """One run, or ``None`` if it waits for a draft to end."""
        now = self.clock()
        if self.busy() > 0:
            self._deferred_since = self._deferred_since or now
            if now - self._deferred_since < self.max_defer:
                log.info("captures wait: a draft is under way")
                return None
        self._deferred_since = None
        try:
            async with asyncio.timeout(self.run_timeout_seconds):
                outcomes = await capture_once(
                    self.reader,
                    self.store,
                    clock=self.clock,
                    kickoffs=self.kickoffs,
                    rankers=self.rankers,
                    prices=self.prices,
                )
        except TimeoutError:
            outcomes = [Outcome("all", "", "failed", f"run over {self.run_timeout_seconds:g} s")]
        except (SnapshotError, OSError) as exc:
            outcomes = [Outcome("all", "", "failed", str(exc)[:200])]
        self.last_outcomes = outcomes
        self.last_run_at = self.clock()
        self._health = None
        for outcome in outcomes:
            level = logging.WARNING if outcome.status == "failed" else logging.INFO
            log.log(level, "capture %s", outcome.line())
        return outcomes

    async def run(self) -> None:
        await asyncio.sleep(self.first_delay_seconds)
        while True:
            try:
                await self.tick()
            except Exception:  # a bug must not end the loop for the rest of the season
                log.exception("capture run failed")
            await asyncio.sleep(self.interval_seconds)

    def health(self) -> Health:
        """Cached for a minute: /healthz may be asked often, and this reads the manifest."""
        cached = self._health
        if cached is not None and time.monotonic() - cached[0] < HEALTH_CACHE_SECONDS:
            return cached[1]
        try:
            found = health(self.store, self.clock())
            head = self.store.head()
            saved = max((c.taken_at for c in self.store.entries("player-lines")), default=None)
            lines_at = "" if saved is None else saved.isoformat(timespec="minutes")
            read = max((c.taken_at for c in self.store.entries("espn-rankers")), default=None)
            rankers_at = "" if read is None else read.isoformat(timespec="minutes")
            priced = max((c.taken_at for c in self.store.entries("ffc-adp")), default=None)
            prices_at = "" if priced is None else priced.isoformat(timespec="minutes")
        except (SnapshotError, OSError, ValueError) as exc:
            # The note is public (/healthz): no exception text, which can hold a path.
            # The detail goes to the log; the admin route reports it too.
            log.warning("cannot read the captures: %s", exc)
            found, head = Health("late", "cannot read the captures; see the admin route"), ""
            lines_at = rankers_at = prices_at = ""
        self._health = (time.monotonic(), found)
        self._head, self._lines_at, self._rankers_at = head, lines_at, rankers_at
        self._prices_at = prices_at
        return found

    @property
    def head(self) -> str:
        """The chain head as of the last :meth:`health` (see ``CaptureStore.head``)."""
        self.health()
        return self._head

    @property
    def lines_at(self) -> str:
        """When player lines were last read and kept, unchanged ones too ("" if never),
        as of the last :meth:`health`. A failed read of them doesn't make the health
        ``late``, so this is how one is noticed."""
        self.health()
        return self._lines_at

    @property
    def rankers_at(self) -> str:
        """When ESPN's analysts' own ranks were last read and kept ("" if never), as of
        the last :meth:`health`. A failure of that read doesn't make the health ``late``."""
        self.health()
        return self._rankers_at

    @property
    def prices_at(self) -> str:
        """When draft prices were last read and kept ("" if never), as of the last
        :meth:`health`. A failed read of them doesn't make the health ``late``."""
        self.health()
        return self._prices_at


@contextlib.asynccontextmanager
async def running(loop: CaptureLoop | None) -> AsyncIterator[CaptureLoop | None]:
    """Runs ``loop`` in the background while open (nothing if it is ``None``)."""
    if loop is None:
        yield None
        return
    task = asyncio.create_task(loop.run(), name="inseason-captures")
    try:
        yield loop
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
