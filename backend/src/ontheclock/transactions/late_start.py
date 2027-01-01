"""A Sleeper league that began late still lists the weeks before its ``start_week``, at
times with scores. The platform counts none of them, so no page may.

The app's readers drop them here; :func:`~ontheclock.transactions.season.season_input`,
which January's test runs, reads what it is given.
"""

from __future__ import annotations

from ontheclock.inseason.seasons import LeagueSeason


def first_week(season: LeagueSeason) -> int:
    """The league's first scored week."""
    return int(season.settings.get("start_week", 1))


def since_start(season: LeagueSeason) -> LeagueSeason:
    """``season`` with no lineup or score before its first week; the moves made then stay."""
    first = first_week(season)
    weeks = tuple(w.model_copy(update={"teams": ()}) if w.week < first else w for w in season.weeks)
    return season.model_copy(update={"weeks": weeks})
