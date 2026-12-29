"""The real score and game clock of each NFL game, from Sleeper's scores feed (issue #1501).

The score is shown only. What is left of a game is read from it too, by
:mod:`ontheclock.lineups.game_ends`. The feed is read once per :data:`KEEP` however many
ask, and an answer is never served older than that: when it can't be read there is no
clock, and the page says what it says without one.

Games in progress and at halftime were seen live on 2026-12-25 and read as expected.
Overtime has not been seen, so it is read from two fields.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from ontheclock import outside
from ontheclock.adapters.read_status import ReadStatus
from ontheclock.domain.nfl import team_code
from ontheclock.lineups.nfl_games import NflGame, parse_games

_LOG = logging.getLogger(__name__)

KEEP = timedelta(seconds=30)
"""How long one read of the feed is used, a failed one too."""
WAIT_SECONDS = 3.0
"""The longest a page waits for the feed."""
SLOWEST_SECONDS = 30.0
"""How long a read the page gave up on may still take to count as a good one."""
MOST_POINTS = 200
"""More than any NFL team has scored; a higher number is a fault in the feed."""
MOST_WEEKS_KEPT = 4
"""Callers ask for the week being played; anything past a few is not worth holding."""
WATCHED = timedelta(minutes=2)
"""Two reads no further apart than this saw a game end between them."""
MOST_WEEKS_OVER = 30
"""The weeks whose ended games are remembered: more than a season has."""
_HALF = frozenset({"H", "HT", "HALF", "HALFTIME"})

Feed = Callable[[int, int], Awaitable[Any]]


@dataclass(frozen=True)
class Clock:
    """One club's game as it stood at ``as_of``."""

    opponent: str
    points: int
    against: int
    state: Literal["on", "over"]
    time: str | None
    """While it is on: "Q3 4:12", "Half" or "OT 6:20"."""
    as_of: datetime
    ball: bool = False
    """The club has the ball, as far as the feed says."""
    red_zone: bool = False
    """It has it inside the other side's 20."""


def _points(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MOST_POINTS:
        return value
    return None


def _remaining(value: object) -> str | None:
    """``"04:12"`` as ``"4:12"``."""
    if not isinstance(value, str):
        return None
    minutes, colon, seconds = value.strip().partition(":")
    if not (colon and minutes.isdecimal() and len(seconds) == 2 and seconds.isdecimal()):
        return None
    if int(minutes) > 15 or int(seconds) > 59:
        return None
    return f"{int(minutes)}:{seconds}"


def _time(game: Mapping[str, object]) -> str | None:
    """Where a game in progress stands; ``None`` when the fields don't say."""
    quarter = str(game.get("quarter") or "").strip().upper()
    number = game.get("quarter_num")
    left = _remaining(game.get("time_remaining"))
    if quarter in _HALF or (number == 2 and left == "0:00"):
        return "Half"
    if game.get("is_overtime") is True:
        return None if left is None else f"OT {left}"
    if left is None or not isinstance(number, int) or isinstance(number, bool):
        return None
    if number == 5:
        return f"OT {left}"
    if quarter and not quarter.isdecimal():
        return None  # a word not seen on a live day, such as one for overtime
    return f"Q{number} {left}" if 1 <= number <= 4 else None


GAME_MINUTES = 60.0
QUARTER_MINUTES = 15.0


def minutes_left(clock: Clock) -> float | None:
    """Minutes of play left in a club's game, from :attr:`Clock.time`: 19.2 at "Q3 4:12",
    30 at "Half", what the clock shows in overtime, 0 once it is over. ``None`` when the
    time is not one :func:`_time` writes."""
    if clock.state == "over":
        return 0.0
    if clock.time == "Half":
        return GAME_MINUTES / 2
    period, _, shown = (clock.time or "").partition(" ")
    minutes, colon, seconds = shown.partition(":")
    if not (colon and minutes.isdecimal() and seconds.isdecimal()):
        return None
    left = int(minutes) + int(seconds) / 60.0
    if period == "OT":
        return left
    if len(period) == 2 and period[0] == "Q" and period[1] in "1234":
        return (4 - int(period[1])) * QUARTER_MINUTES + left
    return None


def parse_clocks(raw: object, as_of: datetime) -> dict[str, Clock]:
    """By team code, every game that is on or over. A game that hasn't started, was called
    off, or has a field missing or odd is left out."""
    clocks: dict[str, Clock] = {}
    for row in raw if isinstance(raw, list) else []:
        game = row.get("metadata") if isinstance(row, dict) else None
        if not isinstance(game, dict) or game.get("canceled") is True:
            continue
        over = game.get("is_over") is True
        if not over and game.get("is_in_progress") is not True:
            continue
        time = None if over else _time(game)
        away, home = (team_code(_text(game.get(k))) for k in ("away_team", "home_team"))
        scored = [_points(game.get(k)) for k in ("away_score", "home_score")]
        if away is None or home is None or scored[0] is None or scored[1] is None:
            continue
        if not over and time is None:
            continue
        state: Literal["on", "over"] = "over" if over else "on"
        # Seen in one live game only: any other value is "not known". Nobody has it at the
        # half or once it is over.
        playing = not over and time != "Half"
        ball = team_code(_text(game.get("possession"))) if playing else None
        near = team_code(_text(game.get("red_zone"))) if playing else None
        points = (scored[0], scored[1])
        for club, other, (mine, theirs) in ((away, home, points), (home, away, points[::-1])):
            clocks[club] = Clock(
                other,
                mine,
                theirs,
                state,
                time,
                as_of,
                ball=club == ball,
                red_zone=club == ball and club == near,
            )
    return clocks


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


@dataclass(frozen=True)
class _Read:
    """One read of the feed."""

    clocks: dict[str, Clock]
    games: list[NflGame] | None
    """``None``: the feed couldn't be read."""


@dataclass(frozen=True)
class Told:
    """What the feed says about how far a week's games are, by team code."""

    clocks: Mapping[str, Clock] = field(default_factory=dict)
    """As :meth:`GameClock.week`."""
    over: Mapping[str, datetime] = field(default_factory=dict)
    """When each finished game was first seen to be over. Kept while the feed can't be
    read, so that a finished game doesn't come back."""
    postponed: frozenset[str] = frozenset()


time_of = _time
"""Where a game in progress stands, for the other readers of the scores feed."""


class GameClock:
    """The shared read of the feed."""

    def __init__(self, feed: Feed, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._feed = feed
        self._now = now
        self._kept: dict[tuple[int, int], tuple[datetime, _Read]] = {}
        self._over: dict[tuple[int, int], dict[str, datetime]] = {}
        self._lock = asyncio.Lock()
        self.status = ReadStatus(now, source=outside.SCORES)
        self._asking: set[asyncio.Task[object]] = set()

    async def week(self, season: int, week: int) -> dict[str, Clock]:
        """By team code; empty when the feed can't be read."""
        return (await self._read(season, week)).clocks

    async def games(self, season: int, week: int) -> tuple[datetime, list[NflGame]] | None:
        """Every game of the week and when it was read, from the same read as the clocks;
        ``None`` when the feed can't be read or names no game."""
        await self._read(season, week)
        at, read = self._kept[(season, week)]
        return (at, read.games) if read.games else None

    async def told(self, season: int, week: int) -> Told:
        """How far each game is, from the same read as the clocks."""
        read = await self._read(season, week)
        off = {t for g in read.games or () if g.state == "postponed" for t in (g.away, g.home)}
        return Told(read.clocks, dict(self._over.get((season, week), {})), frozenset(off))

    def _note_over(self, week: tuple[int, int], clocks: Mapping[str, Clock], now: datetime) -> None:
        """A game already over at the first look, or the first in a while, may have ended
        long before: it counts as over since :data:`WATCHED` ago."""
        kept = self._kept.get(week)
        watched = kept is not None and now - kept[0] < WATCHED
        since = now if watched else now - WATCHED
        over = self._over.setdefault(week, {})
        for team, clock in clocks.items():
            if clock.state == "over":
                over.setdefault(team, since)
            else:  # said to be over by mistake
                over.pop(team, None)
        while len(self._over) > MOST_WEEKS_OVER:
            del self._over[next(iter(self._over))]

    async def _read(self, season: int, week: int) -> _Read:
        async with self._lock:
            now = self._now()
            kept = self._kept.get((season, week))
            if kept is not None and now - kept[0] < KEEP:
                return kept[1]
            try:
                raw = await self._ask(season, week)
                read = _Read(parse_clocks(raw, now), parse_games(raw, _time))
            except Exception:  # an extra line on a page: nothing here may cost the answer
                _LOG.warning("game clock: the scores feed couldn't be read", exc_info=True)
                read = _Read({}, None)
            self._note_over((season, week), read.clocks, now)
            if len(self._kept) >= MOST_WEEKS_KEPT:
                self._kept.clear()
            self._kept[(season, week)] = (now, read)
            return read

    async def _ask(self, season: int, week: int) -> object:
        """The feed's answer within the page's wait. The read itself goes on past it, so
        that a slow answer is noted as good and only a lost one as bad."""
        asked = asyncio.ensure_future(asyncio.wait_for(self._feed(season, week), SLOWEST_SECONDS))
        self._asking.add(asked)
        asked.add_done_callback(self._note)
        return await asyncio.wait_for(asyncio.shield(asked), WAIT_SECONDS)

    def _note(self, asked: asyncio.Task[object]) -> None:
        """Every regular week has games: an answer that names none is a bad one."""
        self._asking.discard(asked)
        if asked.cancelled():
            return
        if asked.exception() is None and parse_games(asked.result(), _time):
            self.status.good()
        else:
            self.status.bad()
