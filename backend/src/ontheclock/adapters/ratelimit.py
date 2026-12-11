"""A request-spacing rate limiter for everything we send to a platform.

Sleeper asks for fewer than 1,000 calls a minute per IP, and blocks an IP that goes over.
A crawl would exceed that on its own; the server could too, with enough drafts watched
at once or someone hammering the API. So every Sleeper call of a process goes through
one limiter. It spaces requests evenly at
``60 / per_minute`` seconds, so no 60-second window can hold more than
``per_minute + 1`` requests. It plugs into httpx as a request hook, which means retries
are throttled too.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

import httpx

from ontheclock.adapters.errors import RequestBudgetExceededError

SLEEPER_HARD_LIMIT_PER_MINUTE = 1000
MAX_ALLOWED_PER_MINUTE = 900
"""Upper bound we allow ourselves, leaving margin under Sleeper's 1,000/min."""


class RateLimiter:
    def __init__(
        self,
        per_minute: float,
        *,
        max_wait_seconds: float | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        """``max_wait_seconds`` bounds the queue: a request that would have to wait
        longer is refused (:class:`RequestBudgetExceededError`) instead of waiting.
        ``None`` waits as long as it takes, which suits a crawl."""
        if not 0 < per_minute <= MAX_ALLOWED_PER_MINUTE:
            raise ValueError(
                f"per_minute must be in (0, {MAX_ALLOWED_PER_MINUTE}], got {per_minute}"
            )
        if max_wait_seconds is not None and max_wait_seconds < 0:
            raise ValueError("max_wait_seconds must be >= 0")
        self.per_minute = per_minute
        self.interval = 60.0 / per_minute
        self.max_wait_seconds = max_wait_seconds
        self._monotonic = monotonic
        self._sleep = sleep
        self._next_at: float | None = None
        self.requests = 0
        self.refused = 0

    async def acquire(self) -> None:
        """Wait until the next request may start."""
        # The slot is reserved before the first await, so concurrent callers each get
        # their own slot without a lock.
        now = self._monotonic()
        start = now if self._next_at is None else max(now, self._next_at)
        wait = start - now
        if self.max_wait_seconds is not None and wait > self.max_wait_seconds:
            self.refused += 1
            raise RequestBudgetExceededError(
                f"too many requests queued for the platform (next free slot in {wait:.1f}s)"
            )
        self._next_at = start + self.interval
        self.requests += 1
        if wait > 0:
            await self._sleep(wait)

    async def on_request(self, _request: httpx.Request) -> None:
        """httpx ``event_hooks["request"]`` entry."""
        await self.acquire()
