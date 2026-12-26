"""What the server keeps so that trouble it can't see in itself still reaches the owner
(#1665, docs/MONITORING.md):

* **starts**: a server that crashes and is started again within seconds looks well, so
  the starts of the last day are kept, with their commit (a deploy is a new commit);
* **memory**: nearly full at several checks in a row, not once;
* **the watcher**: when nobody has checked the server for a day, the owner's phones are
  told, once, then once a week.

Kept in one small file beside the accounts, so it lasts through restarts. It holds times
and commits only. A file that can't be read or written costs nothing but these alarms.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

FILE = "watched.json"
AGENT = "otc-server-alert"
"""The user agent of ``deploy/server_alert.py``'s health check: only its reads count as
somebody watching (the deploy and the captures check read ``/healthz`` too)."""
DAY = timedelta(hours=24)
AGAIN = timedelta(days=7)
MAX_STARTS = 30
MEMORY_HIGH = 0.85
MEMORY_CHECKS = 4
TOLD = {
    "title": "Nobody is checking the server",
    "body": "For a day now. On GitHub, open Actions, server health, Run workflow.",
    "url": "/admin/usage",
    "tag": "watching",
}


def _time(text: object) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        return None
    return found if found.tzinfo else None


class Watched:
    def __init__(
        self,
        folder: Path | None,
        commit: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """``folder``: where the file is kept (``None``: in memory only)."""
        self._path = None if folder is None else folder / FILE
        self._commit, self._clock = commit, clock
        self._lock = threading.Lock()
        self._high = 0
        self._held = self._read()
        self.started_at = clock()
        starts = [*self._starts(), [self.started_at.isoformat(), commit]]
        self._held["starts"] = starts[-MAX_STARTS:]
        # The day without a check is counted from the first start that keeps this file.
        if _time(self._held.get("seen")) is None:
            self._held["seen"] = self.started_at.isoformat()
        self._write()

    def _read(self) -> dict[str, Any]:
        if self._path is None:
            return {}
        try:
            held = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return held if isinstance(held, dict) else {}

    def _write(self) -> None:
        if self._path is None:
            return
        try:
            fd, name = tempfile.mkstemp(dir=self._path.parent, prefix=".watched-")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(self._held, handle)
                os.replace(name, self._path)
            finally:
                with contextlib.suppress(OSError):
                    Path(name).unlink(missing_ok=True)
        except OSError as exc:
            log.warning("what is watched was not kept (%s)", type(exc).__name__)

    def _starts(self) -> list[list[str]]:
        found = self._held.get("starts")
        return [
            entry
            for entry in (found if isinstance(found, list) else [])
            if isinstance(entry, list) and len(entry) == 2 and _time(entry[0]) is not None
        ]

    def starts_today(self) -> int:
        """Starts of this same commit in the last 24 hours, this one included."""
        since = self._clock() - DAY
        with self._lock:
            return sum(
                commit == self._commit and datetime.fromisoformat(at) >= since
                for at, commit in self._starts()
            )

    def checked(self, memory: dict[str, int]) -> None:
        """The watcher asked. ``memory``: the container's, for the count of high ones."""
        used, limit = memory.get("memoryUsedMb"), memory.get("memoryLimitMb")
        high = used is not None and bool(limit) and used > MEMORY_HIGH * float(limit or 0)
        with self._lock:
            self._high = self._high + 1 if high else 0
            self._held["seen"] = self._clock().isoformat()
            self._held.pop("told", None)  # ready to tell again
            self._write()

    @property
    def memory_high(self) -> bool:
        return self._high >= MEMORY_CHECKS

    def due(self) -> datetime:
        """When the owner is next to be told that nobody checks the server."""
        with self._lock:
            told = _time(self._held.get("told"))
            if told is not None:
                return told + AGAIN
            return (_time(self._held.get("seen")) or self.started_at) + DAY

    def told(self) -> None:
        with self._lock:
            self._held["told"] = self._clock().isoformat()
            self._write()
