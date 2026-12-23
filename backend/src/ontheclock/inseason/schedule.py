"""The week's kickoff times for the captures, from the schedule file the server already
reads for betting lines (:class:`~ontheclock.waivers.matchup.GameLines`)."""

from __future__ import annotations

from datetime import datetime

from ontheclock.inseason.capture import Kickoffs
from ontheclock.waivers.matchup import GameLines


def kickoffs_from(lines: GameLines) -> Kickoffs:
    async def kickoffs(season: int, week: int) -> list[datetime]:
        found = await lines.week(season, week)
        return [] if found is None else [game.kickoff for game in found.games.values()]

    return kickoffs
