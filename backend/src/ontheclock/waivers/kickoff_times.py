"""Kickoff times as Sleeper has them, laid over the schedule file's
(:class:`~ontheclock.waivers.matchup.GameLines`).

The NFL moves games late in the season, days ahead. The schedule file can trail such a
move: on 23 Dec 2026, the day after week 17's were announced, it still had two Saturday
games on Sunday and two Sunday games at the wrong hour, while all 60 other games of
weeks 15 to 18 matched Sleeper's times. A late time in the file leaves a player open
after his game has started, and sends his alert after it.

Sleeper's scores feed is what its own apps show; it is not part of the published API.
When it can't be read, the times last read stand for a while, else the file's.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from ontheclock.domain.nfl import team_code

EASTERN = ZoneInfo("America/New_York")
EARLIEST_HOUR = 9
"""No NFL game kicks off before this hour Eastern (London is 9:30): an earlier time is
a placeholder for "not set yet"."""
FURTHEST_MOVE = timedelta(days=3)
"""A flex stays within its week's days: a time further off is not believed."""
MAX_GAMES = 40

Matchup = tuple[str, str]
"""``(away, home)`` team codes."""
KickoffTimes = Callable[[int, int], Awaitable[Mapping[Matchup, datetime]]]
"""``(season, week)`` -> the week's kickoffs. Raises when they can't be read."""


class Times(dict[Matchup, datetime]):
    """A week's kickoffs, with the games Sleeper has as postponed. Such a game keeps its old
    time until it has a new one (PIT at TEN, week 4 of 2020), so the time alone would pass
    it off as played."""

    postponed: frozenset[Matchup] = frozenset()


def _postponed(game: dict[str, object], data: dict[str, object]) -> bool:
    words = {str(game.get("status") or "").lower(), str(data.get("status") or "").lower()}
    played = data.get("is_over") is True or data.get("is_in_progress") is True
    return "postponed" in words and data.get("canceled") is not True and not played


class ScoresReader(Protocol):
    async def get_raw_scores(self, season: int, week: int) -> Any: ...


def parse_times(raw: object) -> Times:
    """The kickoffs in Sleeper's list of a week's games; games it can't place or has no
    real time for are left out. Raises ``ValueError`` when it isn't such a list, or
    fewer than half its games can be read (a changed feed, not a week's news)."""
    if not isinstance(raw, list) or not 0 < len(raw) <= MAX_GAMES:
        raise ValueError("not a list of one week's games")
    found = Times()
    postponed: set[Matchup] = set()
    for game in raw:
        data = game.get("metadata") if isinstance(game, dict) else None
        if not isinstance(data, dict):
            continue
        away, home = data.get("away_team"), data.get("home_team")
        when = data.get("date_time")
        if not (isinstance(away, str) and isinstance(home, str) and isinstance(when, str)):
            continue
        away_code, home_code = team_code(away), team_code(home)
        try:
            kickoff = datetime.fromisoformat(when)
        except ValueError:
            continue
        if away_code is None or home_code is None or kickoff.tzinfo is None:
            continue
        kickoff = kickoff.astimezone(EASTERN)
        if kickoff.hour >= EARLIEST_HOUR:
            found[(away_code, home_code)] = kickoff
            if _postponed(game, data):
                postponed.add((away_code, home_code))
    if 2 * len(found) < len(raw):
        raise ValueError(f"only {len(found)} of {len(raw)} games could be read")
    found.postponed = frozenset(postponed)
    return found


def sleeper_kickoffs(client: ScoresReader) -> KickoffTimes:
    async def times(season: int, week: int) -> Mapping[Matchup, datetime]:
        return parse_times(await client.get_raw_scores(season, week))

    return times
