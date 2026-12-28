"""Whether the sites we depend on work for us, so that the owner hears of one that is down
or has changed before a user does (#1663, docs/MONITORING.md).

The code that reads a site says ``good(name)`` or ``bad(name)``; only a server that is
``listening`` keeps it, so the command line and tests of single readers change nothing.
A source is **failing** from the moment bad reads outnumber good ones in the last half
hour until good ones are at least as many again: one hiccup among many reads is nothing.
How long it must have been failing before the owner is told is the alert script's to say
(``deploy/server_alert.py``): from ``failingSince`` to ``failedAt``, the last bad read, so
one failure that nothing has tried again never alarms.

Kept in one small file beside the accounts, so a deploy doesn't start the hours again. It
holds times only: no address, league or count, so ``/healthz`` may show all of it.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
import threading
from collections import deque
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

SLEEPER = "sleeper"
NUMBERS = "sleeperNumbers"
"""Sleeper's calendar and projections say what they must (:mod:`ontheclock.outside_ask`)."""
OWNED = "sleeperOwned"
"""Sleeper's ownership list, shown on free players and the player view
(:mod:`ontheclock.waivers.ownership`)."""
SCHEDULE = "schedule"
ESPN = "espnProjections"
RAIN = "rain"
YAHOO = "yahoo"
GOOGLE = "googleSignIn"
SCORES = "scores"
"""Sleeper's live scores feed (:mod:`ontheclock.lineups.game_clock`)."""
DEPTH_CHARTS = "depthCharts"
SOURCES = (
    SLEEPER,
    NUMBERS,
    OWNED,
    SCHEDULE,
    ESPN,
    RAIN,
    YAHOO,
    GOOGLE,
    SCORES,
    DEPTH_CHARTS,
)

FILE = "outside.json"
NOT_TRIED = "not tried yet"
WINDOW = timedelta(minutes=30)
KEEP_EVERY = timedelta(minutes=10)
"""How often a time that changes nothing else is written down."""
_FIELDS = ("lastOk", "failingSince", "failedAt")


def _stamp(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Outside:
    def __init__(
        self, folder: Path | None, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._path = None if folder is None else folder / FILE
        self._clock = clock
        self._lock = threading.Lock()
        self._times = self._read()
        self._reads: dict[str, deque[tuple[datetime, bool]]] = {}
        self._written: datetime | None = None

    def _read(self) -> dict[str, dict[str, str]]:
        held: object = {}
        if self._path is not None:
            with contextlib.suppress(OSError, ValueError):
                held = json.loads(self._path.read_text(encoding="utf-8"))
        if not isinstance(held, dict):
            return {}
        return {
            name: {k: v for k, v in held[name].items() if k in _FIELDS and isinstance(v, str)}
            for name in SOURCES
            if isinstance(held.get(name), dict)
        }

    def _write(self, now: datetime) -> None:
        self._written = now
        if self._path is None:
            return
        try:
            fd, name = tempfile.mkstemp(dir=self._path.parent, prefix=".outside-")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(self._times, handle)
                os.replace(name, self._path)
            finally:
                with contextlib.suppress(OSError):
                    Path(name).unlink(missing_ok=True)
        except OSError as exc:
            log.warning("outside reads not kept (%s)", type(exc).__name__)

    def note(self, name: str, ok: bool) -> None:
        with self._lock:
            now = self._clock()
            reads = self._reads.setdefault(name, deque(maxlen=1000))
            reads.append((now, ok))
            while reads[0][0] < now - WINDOW:
                reads.popleft()
            good = sum(was for _at, was in reads)
            times = self._times.setdefault(name, {})
            was_failing = bool(times.get("failingSince"))
            if ok:
                times["lastOk"] = _stamp(now)
                if good * 2 >= len(reads):
                    times.pop("failingSince", None)
                    times.pop("failedAt", None)
            else:
                times["failedAt"] = _stamp(now)
                if good * 2 < len(reads):
                    times.setdefault("failingSince", _stamp(now))
            changed = was_failing != bool(times.get("failingSince"))
            if changed or self._written is None or now - self._written >= KEEP_EVERY:
                self._write(now)

    def failing(self, name: str) -> bool:
        with self._lock:
            return bool(self._times.get(name, {}).get("failingSince"))

    def shown(self) -> dict[str, dict[str, str]]:
        """For ``/healthz``: each source's state (``ok``, ``failed`` or ``not tried
        yet``), when it last worked and, when failing, since when and until when."""
        with self._lock:
            out = {}
            for name in SOURCES:
                times = self._times.get(name)
                state = NOT_TRIED
                if times:
                    state = "failed" if times.get("failingSince") else "ok"
                out[name] = {"state": state, **{k: (times or {}).get(k, "") for k in _FIELDS}}
            return out


_listeners: list[Outside] = []


@contextlib.contextmanager
def listening(keeper: Outside) -> Iterator[None]:
    _listeners.append(keeper)
    try:
        yield
    finally:
        _listeners.remove(keeper)


def good(name: str) -> None:
    for keeper in _listeners:
        keeper.note(name, True)


def bad(name: str) -> None:
    for keeper in _listeners:
        keeper.note(name, False)
