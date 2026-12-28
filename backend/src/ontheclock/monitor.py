"""What the server watches about itself, for the alert that tells the owner when it is in
trouble (``.github/workflows/server-health.yml``, docs/MONITORING.md).

Three things, over the last ``window_seconds`` (an hour):

* **errors**: log records at ERROR or worse, from any logger (``uvicorn``'s too, which
  doesn't pass its records to the root): an exception in a request, a websocket, a
  feed or a background task, and the server's own "failed" lines. ``error_alert`` or
  more raise the ``errors`` alert;
* **slow advice**: how long people waited, on the live channels, from a new board to
  the first advice on it (everything on the way included: the odds, a full queue, picks
  coming faster than the advice; ``AdviceService.waited``). When at least
  ``advice_samples`` were timed and the ``advice_quantile`` of them is over
  ``slow_advice_seconds``, the ``slowAdvice`` alert is raised.

* **slow pages** (#2178): a page's answer was slow over the last hour
  (``route_times.RouteTimes.slow``) raises the ``slowPages`` alert.

* **broken pages** (#1345): reports from browsers that a page stopped working.
  ``page_alert`` or more raise the ``pages`` alert. One address can send fewer than
  that in an hour (``api/counts.py``), so one visitor can't raise it alone.

``/healthz`` shows the alerts as short names (``health``: ok or degraded, ``alerts``),
never counts, messages or draft ids: it is public. Everything is bounded: at most
``max_events`` of each kind are kept, and older ones fall out of the window.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

ERRORS = "errors"
SLOW_ADVICE = "slowAdvice"
PLACES_FULL = "placesFull"
PAGES = "pages"
SLOW_PAGES = "slowPages"


@dataclass(frozen=True)
class MonitorLimits:
    window_seconds: float = 3600.0
    error_alert: int = 3
    """Errors in the window that raise the alert: one can be a fluke (a client that
    hung up at a bad moment); three in an hour is something to look at."""
    page_alert: int = 5
    """Broken pages reported in the window that raise the alert."""
    slow_advice_seconds: float = 8.0
    """Between the replay tests' budgets for the first advice (6 s) and for advice on
    the turn's own odds (12 s), on Railway's one CPU."""
    advice_quantile: float = 0.9
    advice_samples: int = 5
    places_full_seconds: float = 900.0
    """A draft refused for want of a place this recently raises ``placesFull``."""
    max_events: int = 10_000

    def __post_init__(self) -> None:
        if min(self.window_seconds, self.slow_advice_seconds, self.places_full_seconds) <= 0:
            raise ValueError("window_seconds and slow_advice_seconds must be > 0")
        if not 0 < self.advice_quantile <= 1:
            raise ValueError("advice_quantile must be in (0, 1]")
        if min(self.error_alert, self.page_alert, self.advice_samples, self.max_events) < 1:
            raise ValueError("error_alert, page_alert, advice_samples and max_events must be >= 1")


@dataclass(frozen=True)
class Health:
    alerts: tuple[str, ...]

    @property
    def status(self) -> str:
        return "degraded" if self.alerts else "ok"


class Monitor:
    """Counts what goes wrong, from any thread (log records can come from the advice
    and prediction workers)."""

    def __init__(
        self, limits: MonitorLimits | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.limits = limits or MonitorLimits()
        self._clock = clock
        self._lock = threading.Lock()
        self._errors: deque[float] = deque(maxlen=self.limits.max_events)
        self._advice: deque[tuple[float, float]] = deque(maxlen=self.limits.max_events)
        self._pages: deque[float] = deque(maxlen=self.limits.max_events)
        self._places_full: float | None = None
        self.pages_slow: Callable[[], bool] = lambda: False
        """Set by the server to what it has timed (``ontheclock.route_times``)."""

    def error(self) -> None:
        with self._lock:
            self._errors.append(self._clock())

    def page_broke(self) -> None:
        with self._lock:
            self._pages.append(self._clock())

    def places_full(self) -> None:
        """A draft was refused because the server follows as many as it allows."""
        with self._lock:
            self._places_full = self._clock()

    def advice(self, seconds: float) -> None:
        """A piece of advice was ready ``seconds`` after it was asked for."""
        if not math.isfinite(seconds) or seconds < 0:
            return
        with self._lock:
            self._advice.append((self._clock(), seconds))

    def health(self) -> Health:
        limits = self.limits
        with self._lock:
            since = self._clock() - limits.window_seconds
            while self._errors and self._errors[0] < since:
                self._errors.popleft()
            while self._advice and self._advice[0][0] < since:
                self._advice.popleft()
            while self._pages and self._pages[0] < since:
                self._pages.popleft()
            errors = len(self._errors)
            broken = len(self._pages)
            full = (
                self._places_full is not None
                and self._clock() - self._places_full < limits.places_full_seconds
            )
            times = sorted(seconds for _at, seconds in self._advice)
        alerts: list[str] = []
        if errors >= limits.error_alert:
            alerts.append(ERRORS)
        if len(times) >= limits.advice_samples:
            index = min(len(times) - 1, math.ceil(limits.advice_quantile * len(times)) - 1)
            if times[index] > limits.slow_advice_seconds:
                alerts.append(SLOW_ADVICE)
        if full:
            alerts.append(PLACES_FULL)
        if broken >= limits.page_alert:
            alerts.append(PAGES)
        if self.pages_slow():
            alerts.append(SLOW_PAGES)
        return Health(tuple(alerts))


WATCHED = ("", "uvicorn")
"""The loggers the error count listens on: the root, and ``uvicorn``. Uvicorn's own
logging setup (what ``uvicorn ...`` in the Dockerfile applies) keeps ``uvicorn`` from
passing records up to the root, and ``uvicorn.error`` is where an unhandled exception in
a route or a websocket is logged ("Exception in ASGI application")."""


class _Counting(logging.Handler):
    def __init__(self, monitor: Monitor) -> None:
        super().__init__(level=logging.ERROR)
        self._monitor = monitor

    def emit(self, record: logging.LogRecord) -> None:
        # A record seen on ``uvicorn`` and again at the root (when it is passed up) is
        # one error.
        # Once per handler: another app's count, still listening, must not use it up.
        counted: set[int] = record.__dict__.setdefault("_otc_counted", set())
        if id(self) in counted:
            return
        counted.add(id(self))
        self._monitor.error()


@contextmanager
def counting_errors(monitor: Monitor) -> Iterator[None]:
    """While inside, every ERROR (or worse) log record anywhere counts as an error. The
    handler is taken off again after, so test apps don't count each other's errors
    once they are done."""
    handler = _Counting(monitor)
    loggers = [logging.getLogger(name or None) for name in WATCHED]
    for logger in loggers:
        logger.addHandler(handler)
    try:
        yield
    finally:
        for logger in loggers:
            logger.removeHandler(handler)
