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

**What was started is finished.** A page needs half a dozen calls. When more people open
pages than the limiter lets through, sharing call by call gives everyone a few and nobody
all of them: each page then runs out of time half read, and the calls it did get were
spent for nothing (load test of 25 December 2026: 300 people in five minutes, 38% of pages
refused with the whole budget used). So a request that has had its first call goes before
requests that have had none, for its first :data:`FINISH_CALLS` calls, and may wait longer
for the rest (``finish_wait_seconds``). One that is refused has then cost nothing. Accounts
still take turns, among the started and among the new, and a request gets ahead only once
its account's own turn has come, so asking for more pages gets nobody more than his turns.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import Awaitable, Callable, Coroutine, Iterator, MutableMapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Concatenate

from ontheclock.adapters.errors import RequestBudgetExceededError
from ontheclock.adapters.ratelimit import Limiter


@dataclass(eq=False)
class Request:
    """One request being worked on: who asked (once known), and the calls it was given."""

    account: str | None = None
    served: int = 0


_REQUEST: ContextVar[Request | None] = ContextVar("ontheclock_request_account", default=None)
SYSTEM = "-"
UNNAMED = "?"
ALERT_WAIT_SECONDS = 30.0
"""How long a phone alert's calls (and the server's own) wait: a missed alert costs more
than a slow page."""
FINISH_CALLS = 10
"""How many of a request's calls go before new requests once it has been given one. A
Lineup or Waivers page is 3 to 7; a page that reads a whole season's history is a hundred,
and takes ordinary turns after these."""


def current_account() -> str | None:
    """Who the request being worked on is from, once known; ``None`` for the server's
    own work, or before the caller is known."""
    request = _REQUEST.get()
    return None if request is None else request.account


def current_turn() -> str | None:
    """Whose turn a Sleeper call takes: the account, or ``None`` for the server's own
    work (no request around it). A request whose caller was never noted is not the
    server's: it takes the shared turn of requests nobody could name."""
    request = _REQUEST.get()
    if request is None:
        return None
    return request.account or UNNAMED


ALERT = "alert:"
"""Key prefix of a phone alert's work for one account (:func:`alert_turn`)."""


@contextmanager
def alert_turn(account: int) -> Iterator[None]:
    """Sleeper calls made inside this are one account's alert work: they take that
    account's turn among the alerts, not the one shared by the server's own calls."""
    token = _REQUEST.set(Request(f"{ALERT}{account}"))
    try:
        yield
    finally:
        _REQUEST.reset(token)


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
    request = _REQUEST.get()
    if request is not None:
        request.account = key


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
        token = _REQUEST.set(Request())
        try:
            await self.app(scope, receive, send)
        finally:
            _REQUEST.reset(token)


def _is_alert(key: str) -> bool:
    return key == SYSTEM or key.startswith(ALERT)


class _Line:
    """Calls waiting, by account, the accounts in turn."""

    def __init__(self) -> None:
        self.queues: dict[str, deque[_Call]] = {}
        self.order: deque[str] = deque()

    def __bool__(self) -> bool:
        return bool(self.order)

    def add(self, call: _Call) -> None:
        queue = self.queues.get(call.key)
        if queue is None:
            queue = self.queues[call.key] = deque()
            self.order.append(call.key)
        queue.append(call)

    def take(self) -> _Call | None:
        """The oldest call still wanted of the account whose turn it is (``None``: all of
        its calls gave up)."""
        key = self.order.popleft()
        queue = self.queues[key]
        found = None
        while queue and found is None:
            call = queue.popleft()
            if not call.future.done():  # one that gave up is skipped
                found = call
        if queue:
            self.order.append(key)
        else:
            del self.queues[key]
        return found

    def pull(self, key: str, request: Request) -> list[_Call]:
        """Take the calls of one of the account's requests out."""
        queue = self.queues.get(key)
        if queue is None:
            return []
        mine = [call for call in queue if call.request is request]
        if mine:
            rest = deque(call for call in queue if call.request is not request)
            if rest:
                self.queues[key] = rest
            else:
                del self.queues[key]
                self.order.remove(key)
        return mine


@dataclass(eq=False)
class _Call:
    key: str
    future: asyncio.Future[None]
    request: Request | None


class FairTurns:
    """A :class:`~ontheclock.adapters.ratelimit.Limiter` that takes turns between
    accounts in front of ``inner``.

    Two kinds of caller: people's pages, and alerts (each account's alert work, and the
    server's own calls). Each kind takes turns inside itself, account by account, and
    alerts get every second turn while both wait. Among pages, requests already given a
    call go first (see the module's text). A page's first call that waits longer than
    ``max_wait_seconds`` is refused (:class:`RequestBudgetExceededError`), like one that
    would wait too long at the limiter itself; its next calls wait ``finish_wait_seconds``
    (``None``: the same), an alert's call ``alert_wait_seconds``. ``max_wait_seconds`` or
    ``alert_wait_seconds`` ``None`` waits as long as it takes.
    """

    def __init__(
        self,
        inner: Limiter,
        *,
        max_wait_seconds: float | None = None,
        finish_wait_seconds: float | None = None,
        who: Callable[[], str | None] = current_turn,
        alert_wait_seconds: float | None = ALERT_WAIT_SECONDS,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.inner = inner
        self.max_wait_seconds = max_wait_seconds
        self._finish_wait = finish_wait_seconds
        self._who = who
        self._alert_wait = alert_wait_seconds
        self._monotonic = monotonic
        self._alerts, self._started, self._new = _Line(), _Line(), _Line()
        self._last_alert = False
        self._pump: asyncio.Task[None] | None = None
        self._direct = 0

    def _lines(self) -> tuple[_Line, _Line, _Line]:
        return self._alerts, self._started, self._new

    def waiting(self) -> int:
        return sum(len(queue) for line in self._lines() for queue in line.queues.values())

    async def acquire(self) -> None:
        key = self._who() or SYSTEM
        request = _REQUEST.get()
        if (
            not any(self._lines())
            and not self._direct
            and (self._pump is None or self._pump.done())
        ):
            # Nobody to take turns with: the limiter itself decides, as it always did.
            self._direct += 1
            try:
                await self.inner.acquire()
            finally:
                self._direct -= 1
            if request is not None:
                request.served += 1
            return
        call = _Call(key, asyncio.get_running_loop().create_future(), request)
        self._line_for(call).add(call)
        if self._pump is None or self._pump.done():
            self._pump = asyncio.create_task(self._serve(), name="sleeper-turns")
        try:
            await self._wait(call)
        finally:
            call.future.cancel()  # (nothing if it is over) so a turn isn't spent on it

    async def _wait(self, call: _Call) -> None:
        since = self._monotonic()
        while not call.future.done() and (wait := self._patience(call)) is not None:
            left = wait - (self._monotonic() - since)
            if left <= 0:
                raise RequestBudgetExceededError(
                    f"too many requests queued for the platform (waited {wait:.1f}s)"
                )
            # (Looked at again when the time is up: the request may have been given its
            # first call meanwhile, and then this one may wait longer.)
            await asyncio.wait({call.future}, timeout=left)
        await call.future

    def _patience(self, call: _Call) -> float | None:
        if _is_alert(call.key):
            return self._alert_wait
        if self._finish_wait is not None and call.request is not None and call.request.served:
            return self._finish_wait
        return self.max_wait_seconds

    def _line_for(self, call: _Call) -> _Line:
        if _is_alert(call.key):
            return self._alerts
        request = call.request
        if request is not None and 0 < request.served < FINISH_CALLS:
            return self._started
        return self._new

    def _next(self) -> _Line:
        """The line whose turn it is: alerts and pages alternate while both wait, and of
        the pages the started ones first."""
        pages = self._started or self._new
        use_alerts = bool(self._alerts) and (not pages or not self._last_alert)
        self._last_alert = use_alerts
        return self._alerts if use_alerts else pages

    def _served(self, call: _Call) -> None:
        """Count the call to its request, and move the request's other calls to the line
        they now belong in."""
        request = call.request
        if request is None:
            return
        request.served += 1
        if _is_alert(call.key):
            return
        if request.served == 1:
            others = self._new.pull(call.key, request)
        elif request.served == FINISH_CALLS:
            others = self._started.pull(call.key, request)
        else:
            return
        for other in others:
            self._line_for(other).add(other)

    async def _serve(self) -> None:
        """One call at a time, the accounts in turn, until nobody waits."""
        while any(self._lines()):
            call = self._next().take()
            if call is None:
                continue
            try:
                await self.inner.acquire()
            except Exception as exc:  # this call's, and nobody else's
                if not call.future.done():
                    call.future.set_exception(exc)
                continue
            if not call.future.done():
                call.future.set_result(None)
                self._served(call)
