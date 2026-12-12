"""Platform times sent as Unix epoch milliseconds (Sleeper's and ESPN's)."""

from __future__ import annotations

from datetime import UTC, datetime

LATEST_EPOCH_MS = 4_102_444_800_000
"""2100-01-01: a stamp past it is not a time (``datetime`` can't even hold some)."""


def from_epoch_ms(value: int | None) -> datetime | None:
    """A stamp in epoch milliseconds as a UTC time, or ``None`` when it is missing or
    can't be a real time: zero or before (Sleeper's "not set"), or 2100 and after."""
    if value is None or not 0 < value < LATEST_EPOCH_MS:
        return None
    return datetime.fromtimestamp(value / 1000, tz=UTC)
