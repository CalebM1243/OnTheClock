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
from collections.abc import Awaitable, Callable, Coroutine, Iterator, MutableMapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Concatenate

from ontheclock.adapters.errors import RequestBudgetExceededError
from ontheclock.adapters.ratelimit import Limiter

_ACCOUNT: ContextVar[list[str | None] | None] = ContextVar(
    "ontheclock_request_account", default=None
)
SYSTEM = "-"
UNNAMED = "?"
ALERT_WAIT_SECONDS = 30.0
"""How long a phone alert's calls (and the server's own) wait: a missed alert costs more
than a slow page."""


def current_account() -> str | None:
    """Who the request being worked on is from, once known; ``None`` for the server's
    own work, or before the caller is known."""
    box = _ACCOUNT.get()
    return None if box is None else box[0]


def current_turn() -> str | None:
    """Whose turn a Sleeper call takes: the account, or ``None`` for the server's own
    work (no request around it). A request whose caller was never noted is not the
    server's: it takes the shared turn of requests nobody could name."""
    box = _ACCOUNT.get()
    if box is None:
        return None
    return box[0] or UNNAMED


ALERT = "alert:"
"""Key prefix of a phone alert's work for one account (:func:`alert_turn`)."""


@contextmanager
def alert_turn(account: int) -> Iterator[None]:
    """Sleeper calls made inside this are one account's alert work: they take that
    account's turn among the alerts, not the one shared by the server's own calls."""
    token = _ACCOUNT.set([f"{ALERT}{account}"])
    try:
        yield
    finally:
        _ACCOUNT.reset(token)


def for_alerts[**P, R](
    work: Callable[Concatenate[Any, int, P], Awaitable[R]],
) -> Callable[Concatenate[Any, int, P], Coroutine[Any, Any, R]]:
    """Run a method ``(self, account, ...)`` inside :func:`alert_turn`."""

    async def run(self: Any, account: int, /, *args: P.args, **kwargs: P.kwargs) -> R:
        with alert_turn(account):
            return await work(self, account, *args, **kwargs)

    run.__name__ = getattr(work, "__name__", "run")
    return run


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


def _is_alert(key: str) -> bool:
    return key == SYSTEM or key.startswith(ALERT)


class FairTurns:
    """A :class:`~ontheclock.adapters.ratelimit.Limiter` that takes turns between
    accounts in front of ``inner``.

    Two kinds of caller: people's pages, and alerts (each account's alert work, and the
    server's own calls). Each kind takes turns inside itself, account by account, and
    alerts get every second turn while both wait. A page call that waits longer than
    ``max_wait_seconds`` is refused (:class:`RequestBudgetExceededError`), like one that
    would wait too long at the limiter itself; an alert's call waits ``alert_wait_seconds``.
    ``None`` waits as long as it takes.
    """

    def __init__(
        self,
        inner: Limiter,
        *,
        max_wait_seconds: float | None = None,
        who: Callable[[], str | None] = current_turn,
        alert_wait_seconds: float | None = ALERT_WAIT_SECONDS,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.inner = inner
        self.max_wait_seconds = max_wait_seconds
        self._who = who
        self._alert_wait = alert_wait_seconds
        self._monotonic = monotonic
        self._queues: dict[str, deque[asyncio.Future[None]]] = {}
        self._orders: dict[bool, deque[str]] = {True: deque(), False: deque()}
        self._last_alert = False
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
            self._orders[_is_alert(key)].append(key)
        queue.append(future)
        if self._pump is None or self._pump.done():
            self._pump = asyncio.create_task(self._serve(), name="sleeper-turns")
        wait = self._alert_wait if _is_alert(key) else self.max_wait_seconds
        try:
            if wait is None:
                await future
            else:
                await asyncio.wait_for(future, wait)
        except TimeoutError:
            raise RequestBudgetExceededError(
                f"too many requests queued for the platform (waited {wait or 0:.1f}s)"
            ) from None

    def _next(self) -> str:
        """The next account in turn, alternating between alerts and pages while both wait."""
        alerts, pages = self._orders[True], self._orders[False]
        use_alerts = bool(alerts) and (not pages or not self._last_alert)
        self._last_alert = use_alerts
        return (alerts if use_alerts else pages).popleft()

    async def _serve(self) -> None:
        """One call at a time, the accounts in turn, until nobody waits."""
        while self._orders[True] or self._orders[False]:
            key = self._next()
            queue = self._queues[key]
            future = None
            while queue:
                candidate = queue.popleft()
                if not candidate.done():  # one that gave up is skipped
                    future = candidate
                    break
            if queue:
                self._orders[_is_alert(key)].append(key)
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
