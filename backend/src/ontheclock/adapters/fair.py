"""Taking turns between accounts at a shared limiter.

The Sleeper limiter hands out slots in the order calls arrive, so an account that asks
without pause (a script walking league numbers, say) puts every other account's calls
behind its own: one ordinary call went from under 0.1 s to 4 s with five such accounts
(security pass of 24 December 2026). :class:`FairTurns` queues calls per account and lets
each account's oldest call through in turn, one at a time, so an account with one call
waits for at most one call of each other account that is waiting.

Who is asking comes from :func:`current_account`, set for the length of a request by
:class:`AccountScope` (ASGI) and filled in by :func:`note_account` once the caller is
known. Calls made with no account (the server's own jobs) share one turn.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import Awaitable, Callable, MutableMapping
from contextvars import ContextVar
from typing import Any

from ontheclock.adapters.errors import RequestBudgetExceededError
from ontheclock.adapters.ratelimit import Limiter

_ACCOUNT: ContextVar[list[str | None] | None] = ContextVar(
    "ontheclock_request_account", default=None
)
SYSTEM = "-"


def current_account() -> str | None:
    """Who the request being worked on is from, once known; ``None`` for the server's
    own work, or before the caller is known."""
    box = _ACCOUNT.get()
    return None if box is None else box[0]


def note_account(key: str) -> None:
    """Called when a request's caller is known. Reaches work that runs on threads or in
    tasks started for the request, because they share the one box."""
    box = _ACCOUNT.get()
    if box is not None:
        box[0] = key


class AccountScope:
    """ASGI middleware: gives every request its own box for :func:`note_account`."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(
        self,
        scope: MutableMapping[str, Any],
        receive: Callable[[], Awaitable[MutableMapping[str, Any]]],
        send: Callable[[MutableMapping[str, Any]], Awaitable[None]],
    ) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        token = _ACCOUNT.set([None])
        try:
            await self.app(scope, receive, send)
        finally:
            _ACCOUNT.reset(token)


class FairTurns:
    """A :class:`~ontheclock.adapters.ratelimit.Limiter` that takes turns between
    accounts in front of ``inner``.

    A call that waits longer than ``max_wait_seconds`` here is refused
    (:class:`RequestBudgetExceededError`), like one that would wait too long at the
    limiter itself; ``None`` waits as long as it takes.
    """

    def __init__(
        self,
        inner: Limiter,
        *,
        max_wait_seconds: float | None = None,
        who: Callable[[], str | None] = current_account,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.inner = inner
        self.max_wait_seconds = max_wait_seconds
        self._who = who
        self._monotonic = monotonic
        self._queues: dict[str, deque[asyncio.Future[None]]] = {}
        self._order: deque[str] = deque()
        self._pump: asyncio.Task[None] | None = None
        self._direct = 0

    def waiting(self) -> int:
        return sum(len(queue) for queue in self._queues.values())

    async def acquire(self) -> None:
        key = self._who() or SYSTEM
        if not self._queues and not self._direct and (self._pump is None or self._pump.done()):
            # Nobody to take turns with: the limiter itself decides, as it always did.
            self._direct += 1
            try:
                await self.inner.acquire()
            finally:
                self._direct -= 1
            return
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        queue = self._queues.get(key)
        if queue is None:
            queue = self._queues[key] = deque()
            self._order.append(key)
        queue.append(future)
        if self._pump is None or self._pump.done():
            self._pump = asyncio.create_task(self._serve(), name="sleeper-turns")
        try:
            if self.max_wait_seconds is None:
                await future
            else:
                await asyncio.wait_for(future, self.max_wait_seconds)
        except TimeoutError:
            raise RequestBudgetExceededError(
                f"too many requests queued for the platform (waited {self.max_wait_seconds:.1f}s)"
            ) from None

    async def _serve(self) -> None:
        """One call at a time, the accounts in turn, until nobody waits."""
        while self._order:
            key = self._order.popleft()
            queue = self._queues[key]
            future = None
            while queue:
                candidate = queue.popleft()
                if not candidate.done():  # one that gave up is skipped
                    future = candidate
                    break
            if queue:
                self._order.append(key)
            else:
                del self._queues[key]
            if future is None:
                continue
            try:
                await self.inner.acquire()
            except Exception as exc:  # this call's, and nobody else's
                if not future.done():
                    future.set_exception(exc)
                continue
            if not future.done():
                future.set_result(None)
