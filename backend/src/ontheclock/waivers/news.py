"""When waiver news moves fastest, so the live helper reads Sleeper more often then.

The backtest found that acting on news a week late costs the helper about 1.3 points a
week (docs/WAIVERS.md), so the League page refreshes injury and role news quickly in
two windows (US Eastern time) and less often otherwise:

* **Waiver run**: the day before the league's weekly run. Sleeper runs claims at about
  3 AM Eastern on the league's ``waiver_day_of_week`` (Monday = 0): on 40 crawled 2025
  leagues, 80% of claims ran Wednesday 3 AM (day 2) and leagues set to day 1 ran
  Tuesday 3 AM. Leagues with daily waivers also run at 3 AM on other days, so for them
  every evening before a run counts.
* **Game day**: Thursday to Monday from the morning reports to the last kickoff. Friday
  and Saturday have games on Thanksgiving, at Christmas and late in the season. Games
  also fall outside those hours (Wednesdays, a Tuesday, a Monday afternoon), so the
  two hours before any kickoff of the schedule are a game day too: the inactives come
  out about 90 minutes before it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")
RUN_HOUR = 3
"""Sleeper's waiver runs, hour of day in US Eastern time."""
WEEKLY_LEAD = timedelta(hours=24)
"""How long before the weekly run the window opens."""
DAILY_LEAD = timedelta(hours=6)
"""... and before each daily run, in leagues with daily waivers."""
DEFAULT_RUN_DAY = 2
"""Wednesday (Sleeper's default)."""
GAME_DAYS: Mapping[int, tuple[time, time]] = {
    3: (time(11, 0), time(21, 0)),  # Thursday
    4: (time(11, 0), time(21, 0)),  # Friday
    5: (time(11, 0), time(21, 0)),  # Saturday
    6: (time(8, 0), time(21, 0)),  # Sunday
    0: (time(17, 0), time(21, 0)),  # Monday night
}
"""Weekday (Monday = 0) -> Eastern time span with news from injury reports to the last
kickoff."""
QUICK_SECONDS = 5 * 60
"""How old this week's projections may get inside a news window."""
CALM_SECONDS = 30 * 60
"""... and outside one."""
GAME_REACH = timedelta(hours=36)
"""A game day needs a kickoff of the advised week this close, before or after."""
INACTIVES_LEAD = timedelta(hours=2)
"""This long before a kickoff is a game day, whatever the weekday and hour."""


class NewsWindow(StrEnum):
    WAIVER_RUN = "waiver run"
    GAME_DAY = "game day"


def news_window(
    at: datetime,
    *,
    run_day: int | None = None,
    daily: bool = False,
    kickoffs: Iterable[datetime] | None = None,
) -> NewsWindow | None:
    """The news window ``at`` falls in for a league (``at`` must carry a time zone).
    ``run_day``: the league's ``waiver_day_of_week``; ``None`` or out of range reads as
    Wednesday. ``daily``: the league runs waivers every day. ``kickoffs``: the advised
    week's kickoffs; a game day then needs one within :data:`GAME_REACH` of ``at`` (the
    week before the opener has Thursdays with no game), and any of them in the next
    :data:`INACTIVES_LEAD` makes it one. ``None``: no readable schedule,
    so the weekday and hour alone decide."""
    if at.tzinfo is None:
        raise ValueError("at needs a time zone")
    local = at.astimezone(EASTERN)
    day = run_day if run_day is not None and 0 <= run_day <= 6 else DEFAULT_RUN_DAY
    run = _next_run(local, day)
    if run - local <= WEEKLY_LEAD:
        return NewsWindow.WAIVER_RUN
    if daily and _next_daily_run(local) - local <= DAILY_LEAD:
        return NewsWindow.WAIVER_RUN
    games = None if kickoffs is None else list(kickoffs)
    if games is not None and any(timedelta(0) <= k - at <= INACTIVES_LEAD for k in games):
        return NewsWindow.GAME_DAY
    span = GAME_DAYS.get(local.weekday())
    if (
        span is not None
        and span[0] <= local.time() < span[1]
        and (games is None or any(abs(k - at) <= GAME_REACH for k in games))
    ):
        return NewsWindow.GAME_DAY
    return None


def refresh_seconds(window: NewsWindow | None) -> int:
    """How old this week's projections (and the injury news in them) may get."""
    return QUICK_SECONDS if window is not None else CALM_SECONDS


def _next_run(local: datetime, day: int) -> datetime:
    """The first weekly run at or after ``local`` (Eastern)."""
    days = (day - local.weekday()) % 7
    run = _at_run_hour(local + timedelta(days=days))
    return run if run >= local else _at_run_hour(local + timedelta(days=7))


def _next_daily_run(local: datetime) -> datetime:
    run = _at_run_hour(local)
    return run if run >= local else _at_run_hour(local + timedelta(days=1))


def _at_run_hour(day: datetime) -> datetime:
    return datetime.combine(day.date(), time(RUN_HOUR), tzinfo=EASTERN)
