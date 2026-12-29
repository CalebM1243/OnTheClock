"""Sleeper's reads behind the milestones page, held so that visitors cost nothing: the
player list for half a day, a finished week for six hours. The week being played comes
from the shared read of :class:`ontheclock.lineups.stat_lines.StatLines`.

A week that can't be read makes every total wrong, so it fails the whole answer unless an
older copy of that week is held.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any

from ontheclock.domain.nfl import team_code
from ontheclock.lineups.milestone_stats import Game, parse_week
from ontheclock.lineups.milestones import Person

_LOG = logging.getLogger(__name__)

PLAYERS_SECONDS = 12 * 3600.0
WEEK_SECONDS = 6 * 3600.0
WAIT_SECONDS = 10.0
AT_ONCE = 4
POSITIONS = frozenset({"QB", "RB", "WR", "TE", "FB"})
PLAYER_FIELDS = frozenset(
    {
        "position",
        "team",
        "full_name",
        "years_exp",
        "injury_status",
        "birth_date",
    }
)
"""What :func:`parse_people` reads of each player."""

WeekFeed = Callable[[int, int], Awaitable[Any]]
PlayersFeed = Callable[[], Awaitable[Any]]


def _born(raw: object) -> date | None:
    try:
        return date.fromisoformat(raw) if isinstance(raw, str) else None
    except ValueError:
        return None


def _person(player: object) -> Person | None:
    if not isinstance(player, dict) or player.get("position") not in POSITIONS:
        return None
    team = player.get("team")
    team = team_code(team) if isinstance(team, str) else None
    name, years, injury = (player.get(k) for k in ("full_name", "years_exp", "injury_status"))
    if team is None or not isinstance(name, str) or not name:
        return None
    return Person(
        name=name,
        position=player["position"],
        team=team,
        born=_born(player.get("birth_date")),
        years=years if isinstance(years, int) and years >= 0 else None,
        injury=injury if isinstance(injury, str) and injury else None,
    )


def parse_people(raw: object) -> dict[str, Person]:
    """Everyone at a skill position on a club."""
    players = raw.items() if isinstance(raw, dict) else ()
    return {
        player_id: person
        for player_id, player in players
        if (person := _person(player)) is not None
    }


class Reads:
    def __init__(
        self,
        week: WeekFeed,
        players: PlayersFeed,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._week = week
        self._players = players
        self._monotonic = monotonic
        self._people: tuple[float, dict[str, Person]] | None = None
        self._weeks: dict[tuple[int, int], tuple[float, dict[str, Game]]] = {}

    async def people(self) -> dict[str, Person]:
        held = self._people
        if held and self._monotonic() - held[0] < PLAYERS_SECONDS:
            return held[1]
        try:
            raw = await asyncio.wait_for(self._players(), WAIT_SECONDS)
            people = await asyncio.to_thread(parse_people, raw)
            if not people:
                raise ValueError("no players in the list")
        except Exception:
            if held is None:
                raise
            _LOG.warning("milestones: the player list couldn't be read", exc_info=True)
            return held[1]
        self._people = (self._monotonic(), people)
        return people

    async def before(self, season: int, week: int) -> list[dict[str, Game]]:
        """Every week of ``season`` before ``week``, in order."""
        gate = asyncio.Semaphore(AT_ONCE)

        async def one(number: int) -> dict[str, Game]:
            async with gate:
                return await self._finished(season, number)

        for key in [key for key in self._weeks if key[0] != season]:
            del self._weeks[key]
        return list(await asyncio.gather(*(one(number) for number in range(1, week))))

    async def _finished(self, season: int, week: int) -> dict[str, Game]:
        held = self._weeks.get((season, week))
        if held and self._monotonic() - held[0] < WEEK_SECONDS:
            return held[1]
        try:
            raw = await asyncio.wait_for(self._week(season, week), WAIT_SECONDS)
            games = await asyncio.to_thread(parse_week, raw)
            if not games:
                raise ValueError("no games in a finished week")
        except Exception:
            if held is None:
                raise
            _LOG.warning("milestones: a week couldn't be read again", exc_info=True)
            return held[1]
        self._weeks[(season, week)] = (self._monotonic(), games)
        return games
