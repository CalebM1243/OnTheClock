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
from typing import Protocol

import httpx

from ontheclock.adapters.errors import RequestBudgetExceededError

SLEEPER_HARD_LIMIT_PER_MINUTE = 1000
MAX_ALLOWED_PER_MINUTE = 900
"""Upper bound we allow ourselves, leaving margin under Sleeper's 1,000/min."""
SHARED_BURST = 60
"""Turns the process-wide limiter saves up for a quiet spell. A 60-second window then
holds at most ``per_minute + SHARED_BURST`` calls, and that sum may not pass
:data:`MAX_ALLOWED_PER_MINUTE`."""


class RateLimiter:
    def __init__(
        self,
        per_minute: float,
        *,
        burst: int = 1,
        max_wait_seconds: float | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        """``max_wait_seconds`` bounds the queue: a request that would have to wait
        longer is refused (:class:`RequestBudgetExceededError`) instead of waiting.
        ``None`` waits as long as it takes, which suits a crawl.

        ``burst`` lets that many requests go at once after a quiet spell, before the
        even spacing sets in; unused turns are saved up to that number and no further.
        A 60-second window then holds at most ``per_minute + burst`` requests. Leave it
        at 1 for the limiter that guards the platform's own limit, and raise it for a
        share of that budget whose requests come in small groups (one lookup is four
        calls) and should not wait on each other."""
        if not 0 < per_minute <= MAX_ALLOWED_PER_MINUTE:
            raise ValueError(
                f"per_minute must be in (0, {MAX_ALLOWED_PER_MINUTE}], got {per_minute}"
            )
        if burst < 1:
            raise ValueError("burst must be >= 1")
        if max_wait_seconds is not None and max_wait_seconds < 0:
            raise ValueError("max_wait_seconds must be >= 0")
        self.per_minute = per_minute
        self.interval = 60.0 / per_minute
        self.burst = burst
        self.max_wait_seconds = max_wait_seconds
        self._monotonic = monotonic
        self._sleep = sleep
        self._tolerance = (burst - 1) * self.interval
        self._next_at: float | None = None
        self.requests = 0
        self.refused = 0

    def queue_wait(self) -> float:
        """How long a request made now would wait for its turn, in seconds."""
        now = self._monotonic()
        due = now if self._next_at is None else self._next_at
        return max(now, due - self._tolerance) - now

    async def acquire(self) -> None:
        """Wait until the next request may start."""
        # The slot is reserved before the first await, so concurrent callers each get
        # their own slot without a lock.
        now = self._monotonic()
        # ``_next_at`` is when the next evenly spaced request would be due. A request
        # may run up to ``_tolerance`` ahead of that (the saved-up turns).
        due = now if self._next_at is None else self._next_at
        start = max(now, due - self._tolerance)
        wait = start - now
        if self.max_wait_seconds is not None and wait > self.max_wait_seconds:
            self.refused += 1
            raise RequestBudgetExceededError(
                f"too many requests queued for the platform (next free slot in {wait:.1f}s)"
            )
        # A quiet spell saves up turns only as far as the tolerance: ``max(start, due)``
        # never lets the schedule fall behind the clock.
        self._next_at = max(start, due) + self.interval
        self.requests += 1
        if wait > 0:
            await self._sleep(wait)

    async def on_request(self, _request: httpx.Request) -> None:
        """httpx ``event_hooks["request"]`` entry."""
        await self.acquire()


class Limiter(Protocol):
    """Anything a platform client can ask "may I send a request now?"."""

    async def acquire(self) -> None:
        """Wait for a turn, or raise :class:`RequestBudgetExceededError`."""
        ...


class LimiterChain:
    """Several limits on the same requests: a request takes a turn at each, in order.

    The server uses it to keep part of the platform budget for live polling. Polling
    goes through the process-wide limiter alone; everything else (one-off lookups,
    reading past drafts) goes through a slower limiter **and then** the process-wide
    one. So the rest can never take more than its share, and the total still holds.

    Put the tighter limit first: a request refused there has not used a slot of the
    shared budget.
    """

    def __init__(self, *limiters: Limiter) -> None:
        if not limiters:
            raise ValueError("a chain needs at least one limiter")
        self.limiters = limiters

    async def acquire(self) -> None:
        for limiter in self.limiters:
            await limiter.acquire()


class Headroom:
    """Refuses a request while ``limiter``'s queue is within ``seconds`` of its own time
    limit, so that whoever comes through the limiter alone later (a live draft's polls)
    still finds a turn inside the limit instead of being refused behind this traffic."""

    def __init__(self, limiter: RateLimiter, seconds: float) -> None:
        self.limiter = limiter
        self.seconds = seconds

    async def acquire(self) -> None:
        cap = self.limiter.max_wait_seconds
        if cap is not None:
            wait = self.limiter.queue_wait()
            if wait > max(0.0, cap - self.seconds):
                self.limiter.refused += 1
                raise RequestBudgetExceededError(
                    f"too many requests queued for the platform (next free slot in {wait:.1f}s)"
                )
        await self.limiter.acquire()


class WhileQuiet:
    """``quiet`` while ``busy()`` is false, ``busy_limiter`` while it is true, decided at
    each request (a draft that starts or ends switches the next call).

    The server follows live Sleeper drafts for 70% of its budget. With no draft followed
    that share would sit unused while pages queue behind their own smaller one, so the
    pages take the whole budget until a draft is followed."""

    def __init__(self, quiet: Limiter, busy_limiter: Limiter, busy: Callable[[], bool]) -> None:
        self.quiet = quiet
        self.busy_limiter = busy_limiter
        self.busy = busy

    async def acquire(self) -> None:
        await (self.busy_limiter if self.busy() else self.quiet).acquire()
