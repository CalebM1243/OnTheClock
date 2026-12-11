"""A request-spacing rate limiter for bulk API work (crawling).

Live draft polling is far below any platform limit, but a crawl is not. Sleeper asks for
fewer than 1,000 calls a minute per IP. The limiter spaces requests evenly at
``60 / per_minute`` seconds, so no 60-second window can hold more than
``per_minute + 1`` requests. It plugs into httpx as a request hook, which means retries
are throttled too.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

import httpx

SLEEPER_HARD_LIMIT_PER_MINUTE = 1000
MAX_ALLOWED_PER_MINUTE = 900
"""Upper bound we allow ourselves, leaving margin under Sleeper's 1,000/min."""


class RateLimiter:
    def __init__(
        self,
        per_minute: float,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not 0 < per_minute <= MAX_ALLOWED_PER_MINUTE:
            raise ValueError(
                f"per_minute must be in (0, {MAX_ALLOWED_PER_MINUTE}], got {per_minute}"
            )
        self.per_minute = per_minute
        self.interval = 60.0 / per_minute
        self._monotonic = monotonic
        self._sleep = sleep
        self._next_at: float | None = None
        self._lock = asyncio.Lock()
        self.requests = 0

    async def acquire(self) -> None:
        """Wait until the next request may start."""
        async with self._lock:
            now = self._monotonic()
            if self._next_at is not None and self._next_at > now:
                await self._sleep(self._next_at - now)
                now = max(self._monotonic(), self._next_at)
            self._next_at = now + self.interval
            self.requests += 1

    async def on_request(self, _request: httpx.Request) -> None:
        """httpx ``event_hooks["request"]`` entry."""
        await self.acquire()
