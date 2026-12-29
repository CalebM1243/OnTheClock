"""Injury news is read quickly before every kickoff, whatever the weekday or hour."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from ontheclock.waivers.news import QUICK_SECONDS, news_window, refresh_seconds

EASTERN = ZoneInfo("America/New_York")


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=EASTERN)


@pytest.mark.parametrize(
    "kickoff",
    [
        at("2026-09-09T20:20"),  # the 2026 opener, a Wednesday
        at("2026-11-25T20:00"),  # Thanksgiving Eve, a Wednesday
        at("2024-12-25T13:00"),  # Christmas on a Wednesday
        at("2023-12-25T13:00"),  # Christmas on a Monday, early afternoon
        at("2021-12-21T19:00"),  # two games moved to a Tuesday
        at("2025-11-27T13:00"),  # Thanksgiving: right today
    ],
    ids=lambda k: f"{k:%a-%Y}",
)
@pytest.mark.parametrize("minutes", [90, 60, 5])
def test_the_inactive_list_is_never_half_an_hour_old(kickoff: datetime, minutes: int) -> None:
    now = kickoff - timedelta(minutes=minutes)
    window = news_window(now, kickoffs=[kickoff])
    assert refresh_seconds(window) == QUICK_SECONDS
