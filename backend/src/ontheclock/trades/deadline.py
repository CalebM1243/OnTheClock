"""The day a league's own site gives for its last trades, carried in the league's settings
beside Sleeper's ``trade_deadline`` (a week). Only a Yahoo league has one: it is read in
Sleeper's shape (``adapters/yahoo/season.py``)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

CLOSES_AT = "trades_close_at"
EASTERN = ZoneInfo("America/New_York")
END_OF_DAY = time(23, 59)


def end_of(day: date) -> dict[str, float]:
    """The setting for trades that close on ``day``. No site says the hour, so it is the end
    of that day in the East: the same day for a reader anywhere in the country."""
    if not 2000 <= day.year <= 2100:
        return {}
    return {CLOSES_AT: datetime.combine(day, END_OF_DAY, EASTERN).timestamp()}


def closes_at(settings: Mapping[str, Any]) -> datetime | None:
    """When trades close, where the league's site gives a day; ``None`` otherwise."""
    at = settings.get(CLOSES_AT)
    return datetime.fromtimestamp(at, UTC) if isinstance(at, float) else None
