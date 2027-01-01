"""Alerts that go by the East's clock, for people who are asleep then (docs/ALERTS.md). Pure.

The Saturday lineup message and the evening waiver message are timed in Eastern, so in
Europe they would arrive after 1 AM. For a zone where the window falls between 10 PM and
8 AM, it is the half hour from 9 PM the person's time before it. The kickoff message is
never held back.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

NIGHT_FROM, NIGHT_TO = 22, 8
INSTEAD = time(21, 0)
SPAN = timedelta(minutes=30)


def waking(start: datetime, end: datetime, zone: str) -> tuple[datetime, datetime]:
    """``start`` to ``end``, or, when either is in ``zone``'s night, the half hour from
    :data:`INSTEAD` before. An unknown zone keeps the window: Eastern, as before."""
    try:
        here = ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError, KeyError, OSError):
        return start, end
    local, last = start.astimezone(here), end.astimezone(here)
    if all(NIGHT_TO <= t.hour < NIGHT_FROM for t in (local, last)):
        return start, end
    day = local.date() if local.hour >= NIGHT_TO else local.date() - timedelta(days=1)
    instead = datetime.combine(day, INSTEAD, tzinfo=here)
    return instead, instead + SPAN
