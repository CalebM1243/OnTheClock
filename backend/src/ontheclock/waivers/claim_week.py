"""Which NFL week a waiver run came before, from the time it ran.

Sleeper files a claim under a week (``leg``) that turns over between Wednesday's and
Thursday's runs, so one offset can't place every claim: Tuesday's and Wednesday's
runs are filed one week behind the games they come before, Thursday's to Monday's under
their own week.
The run's time says which: a run belongs to the week of the next Thursday kickoff, and
the week turns over on Tuesday morning (Eastern), after Monday night's game.

The calendar is the NFL's own rule (week 1's Thursday is the one after Labor Day), so
nothing is downloaded.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from ontheclock.inseason.seasons import Transaction

EASTERN = ZoneInfo("America/New_York")
TUESDAY = 1
WEDNESDAY = 2


@dataclass(frozen=True)
class Placement:
    week: int
    """The week whose games the run comes before."""
    late: bool = False
    """Run on Thursday or later: after the week's main (Wednesday) run."""
    by_time: bool = False
    """False when the claim had no usable time and the filed week plus the offset was
    used."""


def first_thursday(season: int) -> date:
    """The NFL's opening Thursday: the one after Labor Day (first Monday of September)."""
    day = date(season, 9, 1)
    labor_day = day + timedelta(days=(-day.weekday()) % 7)
    return labor_day + timedelta(days=3)


def week_of(season: int, processed_min: int) -> tuple[int, bool]:
    """The week a run at ``processed_min`` (UTC minutes since the epoch) comes before,
    and whether it is a Thursday-or-later run. Weeks before the first are 0 or less."""
    local = datetime.fromtimestamp(processed_min * 60, UTC).astimezone(EASTERN).date()
    start = first_thursday(season) - timedelta(days=2)
    week = (local - start).days // 7 + 1
    weekday = local.weekday()
    return week, weekday not in (TUESDAY, WEDNESDAY)


def place(season: int, move: Transaction, leg_offset: int) -> Placement:
    """Where a claim's run belongs: by its time when it has one that fits its filed
    week (the filed week or the one after), else the filed week plus ``leg_offset``
    (counted as a main run)."""
    filed = move.week + leg_offset
    if move.processed_min is not None:
        week, late = week_of(season, move.processed_min)
        if move.week <= week <= move.week + 1 and week >= 1:
            return Placement(week, late, True)
    return Placement(filed, False, False)
