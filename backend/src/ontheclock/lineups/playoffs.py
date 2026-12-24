"""What a playoff week means for one team (issue #1317): the round, a bye, or out.

Only the words change, never the advice. Where the bracket can't be trusted to say it
(two-week rounds, a week it wasn't read for), there is no label."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from typing import Literal

from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.lineups.league import LineupWeek, Playoffs
from ontheclock.playoffodds.service import OddsService
from ontheclock.playoffodds.store import KeptOdds
from ontheclock.playoffodds.title import BracketReport

log = logging.getLogger(__name__)
WAIT_SECONDS = 6.0
"""The longest a lineup answer waits for the bracket; the read carries on for next time."""


def playoffs_of(bracket: BracketReport | None, team: int, week: int) -> Playoffs | None:
    """``team``'s week ``week`` in ``bracket``; ``None`` when no label would be sure."""
    if bracket is None or bracket.two_week or bracket.week != week or bracket.round == "done":
        return None
    mine = next((t for t in bracket.teams if t.team == team), None)
    if mine is None:
        return None
    state: Literal["in", "bye", "out"] = "out"
    if mine.state == "in":
        state = "bye" if mine.opponent is None else "in"
    return Playoffs(bracket.round, state, bracket.round == "final")


def with_espn_playoffs(week: LineupWeek, kept: KeptOdds | None) -> LineupWeek:
    """An ESPN week with its label, from the bracket of the history the extension last
    sent; unchanged when there is none for this season."""
    if kept is None or kept.season != week.season or not week.mine.team_id.isdecimal():
        return week
    found = playoffs_of(kept.report.bracket, int(week.mine.team_id), week.week)
    return week if found is None else replace(week, playoffs=found)


class Brackets:
    """Sleeper leagues' brackets, read the way Playoff odds reads them (without the
    lineups, which only move the title chances) and kept as long."""

    def __init__(self, client: SleeperClient) -> None:
        self._odds = OddsService(client, sims=1)
        self._running: set[asyncio.Task[BracketReport | None]] = set()

    async def read(self, league_id: str) -> BracketReport | None:
        task = asyncio.create_task(self._read(league_id))
        self._running.add(task)
        task.add_done_callback(self._running.discard)
        try:
            return await asyncio.wait_for(asyncio.shield(task), WAIT_SECONDS)
        except TimeoutError:
            return None

    async def _read(self, league_id: str) -> BracketReport | None:
        try:
            report, _ = await self._odds.report(league_id, None)
        except Exception as exc:
            log.info("no bracket for a lineup (%s)", type(exc).__name__)
            return None
        return report.bracket
