"""Whether a server-side read of an outside source last worked, for ``/healthz``.

Nobody can read the host's logs, so the two reads that fail silently (NOAA's rain
forecast and ESPN's projections for Sleeper lineups) keep this and show it. Public:
it says only ``ok``, ``failed`` or ``not tried yet`` and when the last good read was.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

NOT_TRIED = "not tried yet"


class ReadStatus:
    def __init__(self, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._clock = clock
        self._last_ok: datetime | None = None
        self._failed: bool | None = None

    def good(self) -> None:
        self._last_ok, self._failed = self._clock(), False

    def bad(self) -> None:
        self._failed = True

    @property
    def state(self) -> str:
        """``ok`` or ``failed`` (the last try), or ``not tried yet``."""
        if self._failed is None:
            return NOT_TRIED
        return "failed" if self._failed else "ok"

    @property
    def last_ok(self) -> str:
        """The time of the last good read (UTC, to the second), or an empty string."""
        return (
            ""
            if self._last_ok is None
            else self._last_ok.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        )
