"""Weekly team points from the history the extension read in the person's browser."""

from __future__ import annotations

from ontheclock.powerrank.service import LeagueWeeks
from ontheclock.transactions.espn import (
    EspnHistorySnapshot,
    regular_last_week,
    team_names,
)


def weeks_from_espn(snapshot: EspnHistorySnapshot) -> LeagueWeeks:
    """A team's week is the sum of its starters' points; a week with no starters (not
    played yet) is left out. Team names as ESPN shows them (older extensions send none)."""
    weekly: dict[int, dict[int, float]] = {}
    for week in snapshot.weeks:
        scores = {
            t.id: sum(t.points.get(str(p), 0.0) for p in t.starters)
            for t in week.teams
            if t.starters
        }
        if scores:
            weekly[week.week] = scores
    return LeagueWeeks(weekly, team_names(snapshot), regular_last_week(snapshot))
