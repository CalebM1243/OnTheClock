"""How long each page's answer takes on the live server, so the owner hears of a slow one
(#2178; ``/admin/usage`` and the ``slowPages`` alert, docs/MONITORING.md).

Counts only, by route pattern (never the address asked for, and nothing about who asked):
how often, how long in fixed steps, how much of that was waiting for Sleeper or for a place
in our own queue, and apart from those the requests that were refused, were cut off, or came
in the first two minutes after a start. Kept in hours for seven days, in one small file.
Live channels, downloads and the site's own files (scripts, pictures) are not pages.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import os
import posixpath
import threading
import time
from bisect import bisect_left
from collections import deque
from collections.abc import AsyncIterator, Callable, Iterator
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger(__name__)

FILE_NAME = "route_times.json"

STEPS = (0.1, 0.3, 1.0, 3.0, 8.0, 10.0, 30.0)
"""Seconds: an answer is counted under the first step it is no slower than (the last
count is for everything slower still). 8 is the alert's line."""
SLOW_SECONDS = 8.0
MIN_REQUESTS = 20
"""Fewer answers than this say nothing about how slow a page is."""
SLOW_SHARE = 0.1

HOUR = 3600
KEPT_HOURS = 7 * 24
STARTING_SECONDS = 120.0
"""The first answers after a deploy are slower: counted apart."""
MAX_ROUTES = 400
"""Far more than the server has. Past it, a new name is counted as ``other``."""
MAX_FILE_BYTES = 8_000_000
SAVE_SECONDS = 300.0
RECENT = 2000
NOT_FOUND = "not found"
OTHER = "other"

# One row of numbers: a count for each step and one over the last, then these.
_REFUSED = len(STEPS) + 1
_CUT = _REFUSED + 1
_STARTING = _CUT + 1
_SLEEPER = _STARTING + 1
_QUEUE = _SLEEPER + 1
_CELL = _QUEUE + 1

SLEEPER = "sleeper"
QUEUE = "queue"


class _Waited:
    """One request's waiting. Calls made side by side are counted once, not added up."""

    __slots__ = ("open", "seconds", "since")

    def __init__(self) -> None:
        self.seconds = {SLEEPER: 0.0, QUEUE: 0.0}
        self.open = {SLEEPER: 0, QUEUE: 0}
        self.since = {SLEEPER: 0.0, QUEUE: 0.0}


_WAITED: ContextVar[_Waited | None] = ContextVar("ontheclock_waited", default=None)


@contextlib.contextmanager
def waiting(kind: str) -> Iterator[None]:
    """Around a wait (:data:`SLEEPER` or :data:`QUEUE`), so the request it belongs to
    knows how much of its time went there. Does nothing outside a request."""
    waited = _WAITED.get()
    if waited is None:
        yield
        return
    if not waited.open[kind]:
        waited.since[kind] = time.perf_counter()
    waited.open[kind] += 1
    try:
        yield
    finally:
        waited.open[kind] -= 1
        if not waited.open[kind]:
            waited.seconds[kind] += time.perf_counter() - waited.since[kind]


@dataclass(frozen=True)
class Row:
    route: str
    asked: int
    """Answers that were timed."""
    usual: float | None
    """Half were no slower than this step (``inf``: over the last). ``None``: none."""
    slow: float | None
    """Nine in ten were no slower; ``None`` under :data:`MIN_REQUESTS`."""
    over: int
    """Answers slower than :data:`SLOW_SECONDS`."""
    sleeper: float
    """Seconds waited for Sleeper, on average."""
    queue: float
    refused: int
    cut: int
    starting: int


def _step(counts: list[float], share: float) -> float | None:
    total = sum(counts)
    if not total:
        return None
    wanted, seen = math.ceil(share * total), 0.0
    for seconds, count in zip((*STEPS, math.inf), counts, strict=True):
        seen += count
        if seen >= wanted:
            return seconds
    return math.inf


class RouteTimes:
    """The counts. Safe from any thread."""

    def __init__(
        self,
        path: Path | None = None,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """``path``: the file they are kept in (``None``: memory only)."""
        self._path = path
        self._clock = clock
        self._lock = threading.Lock()
        self._started = clock()
        self._hours: dict[int, dict[str, list[float]]] = {}
        self._names: set[str] = set()
        self._recent: dict[str, deque[tuple[float, bool]]] = {}
        self._changed = False
        self._load()

    def note(
        self,
        route: str,
        seconds: float,
        *,
        sleeper: float = 0.0,
        queue: float = 0.0,
        refused: bool = False,
        cut: bool = False,
    ) -> None:
        now = self._clock()
        with self._lock:
            if route not in self._names:
                if len(self._names) >= MAX_ROUTES:
                    route = OTHER
                self._names.add(route)
            hour = int(now // HOUR)
            rows = self._hours.get(hour)
            if rows is None:
                rows = self._hours[hour] = {}
                self._prune(hour)
            cell = rows.get(route)
            if cell is None:
                cell = rows[route] = [0] * _CELL
            self._changed = True
            if cut:
                cell[_CUT] += 1
            elif refused:
                cell[_REFUSED] += 1
            elif now - self._started < STARTING_SECONDS:
                cell[_STARTING] += 1
            else:
                cell[bisect_left(STEPS, seconds)] += 1
                cell[_SLEEPER] += sleeper
                cell[_QUEUE] += queue
                recent = self._recent.get(route)
                if recent is None:
                    recent = self._recent[route] = deque(maxlen=RECENT)
                recent.append((now, seconds > SLOW_SECONDS))

    def slow(self) -> bool:
        """Whether a page has been slow for the last hour: at least
        :data:`MIN_REQUESTS` answers, more than one in ten over :data:`SLOW_SECONDS`."""
        since = self._clock() - HOUR
        with self._lock:
            for route, recent in self._recent.items():
                while recent and recent[0][0] < since:
                    recent.popleft()
                if route == NOT_FOUND or len(recent) < MIN_REQUESTS:
                    continue
                if sum(late for _at, late in recent) > SLOW_SHARE * len(recent):
                    return True
        return False

    def table(self, hours: int) -> list[Row]:
        """Each route's numbers over the last ``hours``, slowest first."""
        first = int(self._clock() // HOUR) - hours
        sums: dict[str, list[float]] = {}
        with self._lock:
            for hour, rows in self._hours.items():
                if hour <= first:
                    continue
                for route, cell in rows.items():
                    total = sums.setdefault(route, [0] * _CELL)
                    for index, value in enumerate(cell):
                        total[index] += value
        found = [self._row(route, total) for route, total in sums.items()]
        found.sort(
            key=lambda row: (
                -(row.slow or 0.0),
                -(row.over / row.asked if row.asked else 0.0),
                -row.asked,
                row.route,
            )
        )
        return found

    @staticmethod
    def _row(route: str, total: list[float]) -> Row:
        counts = total[: len(STEPS) + 1]
        asked = int(sum(counts))
        return Row(
            route=route,
            asked=asked,
            usual=_step(counts, 0.5),
            slow=_step(counts, 0.9) if asked >= MIN_REQUESTS else None,
            over=int(sum(counts[STEPS.index(SLOW_SECONDS) + 1 :])),
            sleeper=total[_SLEEPER] / asked if asked else 0.0,
            queue=total[_QUEUE] / asked if asked else 0.0,
            refused=int(total[_REFUSED]),
            cut=int(total[_CUT]),
            starting=int(total[_STARTING]),
        )

    def _prune(self, hour: int) -> None:
        for old in [kept for kept in self._hours if kept <= hour - KEPT_HOURS]:
            del self._hours[old]

    def _load(self) -> None:
        """A missing or damaged file starts the counts afresh: they are not worth more."""
        if self._path is None:
            return
        try:
            with self._path.open("rb") as file:
                raw = file.read(MAX_FILE_BYTES + 1)
            if len(raw) > MAX_FILE_BYTES:
                raise ValueError("too long")
            hours = {
                int(hour): {str(route): _cell(cell) for route, cell in rows.items()}
                for hour, rows in json.loads(raw)["hours"].items()
            }
        except FileNotFoundError:
            return
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
            log.warning(
                "the page times could not be read (%s); starting afresh", type(exc).__name__
            )
            return
        self._hours = hours
        self._names = {route for rows in hours.values() for route in rows}
        self._prune(int(self._clock() // HOUR))

    def save(self) -> None:
        """Write the file, whole or not at all. Never raises."""
        if self._path is None:
            return
        with self._lock:
            if not self._changed:
                return
            self._prune(int(self._clock() // HOUR))
            text = json.dumps({"hours": self._hours}, separators=(",", ":"))
            self._changed = False
        beside = self._path.with_name(self._path.name + ".new")
        try:
            beside.write_text(text, encoding="utf-8")
            os.replace(beside, self._path)
        except OSError as exc:
            log.warning("the page times could not be saved (%s)", type(exc).__name__)


def _cell(value: Any) -> list[float]:
    if not isinstance(value, list) or len(value) != _CELL:
        raise ValueError("a row of the wrong shape")
    if not all(isinstance(n, int | float) and math.isfinite(n) and n >= 0 for n in value):
        raise ValueError("a number that can't be")
    return value


@contextlib.asynccontextmanager
async def keeping(times: RouteTimes) -> AsyncIterator[None]:
    """Save now and then while the server runs, and once more as it stops."""

    async def now_and_then() -> None:
        while True:
            await asyncio.sleep(SAVE_SECONDS)
            await asyncio.to_thread(times.save)

    task = asyncio.create_task(now_and_then(), name="page-times")
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await asyncio.to_thread(times.save)


class TimeRoutes:
    """Middleware, outermost: times each page's answer until its last byte is handed on.
    ``times`` is read from ``app.state.route_times``, made when the server starts."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        owner = scope.get("app")
        times: RouteTimes | None = getattr(getattr(owner, "state", None), "route_times", None)
        if scope["type"] != "http" or times is None:
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        status, sent, download, cut = 0, False, False, False

        async def heard() -> Message:
            nonlocal cut
            message = await receive()
            if message["type"] == "http.disconnect" and not sent:
                cut = True
            return message

        async def noting(message: Message) -> None:
            nonlocal status, sent, download
            if message["type"] == "http.response.start":
                status = message["status"]
                download = _is_download(message)
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                sent = True

        waited = _Waited()
        token = _WAITED.set(waited)
        start = time.perf_counter()
        try:
            await self.app(scope, heard, noting)
        except asyncio.CancelledError:
            cut = True
            raise
        finally:
            _WAITED.reset(token)
            seconds = time.perf_counter() - start
            route = None if download else route_name(scope, path, status)
            if route is not None:
                times.note(
                    route,
                    seconds,
                    sleeper=waited.seconds[SLEEPER],
                    queue=waited.seconds[QUEUE],
                    refused=status >= 400 or status == 0,
                    cut=cut and not sent,
                )


def _is_download(message: Message) -> bool:
    for name, value in message.get("headers", ()):
        if name.lower() == b"content-disposition":
            return bool(value.startswith(b"attachment"))
        if name.lower() == b"content-type" and value.startswith(
            (b"application/gzip", b"application/x-ndjson", b"application/zip")
        ):
            return True
    return False


def route_name(scope: Scope, path: str, status: int) -> str | None:
    """What a request is counted as: its route's pattern, a page of the built site by its
    own address, :data:`NOT_FOUND`, or ``None`` for what is not a page (a script, a
    picture). Never an address a caller can make up."""
    route = scope.get("route")
    pattern = getattr(route, "path_format", None)
    if isinstance(pattern, str) and not hasattr(route, "routes"):
        method = scope["method"]
        return pattern if method in ("GET", "HEAD") else f"{method} {pattern}"
    if status == 404 or status == 405:
        return NOT_FOUND
    if status in (200, 304) and (path.endswith("/") or path.endswith(".html")):
        # A page of the built site: the file exists. ``//`` and ``/./`` name it too.
        plain = posixpath.normpath("/" + path.lstrip("/"))
        return plain if plain.endswith(".html") else plain.rstrip("/") + "/"
    return None
