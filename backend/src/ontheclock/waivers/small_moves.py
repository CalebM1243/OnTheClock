"""Smaller waiver moves for the owner's Sleeper leagues (issue #724).

The Waivers tab asks a move to be worth 6 points (:data:`~ontheclock.waivers.live.HELPER`).
A version with a floor of 2 and up to 4 moves a look passed one run on unused leagues, but
only together with the Wednesday forecast (:class:`WednesdayOutlook`) and a second look on
Sunday, so the lower floor is used only where that version was tested (:func:`week_window`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import StrEnum
from functools import cached_property
from typing import Protocol

from ontheclock.domain.enums import Position
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.live import LiveOutlook, LivePlayer
from ontheclock.waivers.matchup import WeekLines

GAME_LENGTH = timedelta(hours=4)
"""How long after its kickoff the week's last game counts as going on."""
FORECAST_POSITIONS = frozenset({Position.QB, Position.RB, Position.WR, Position.TE})
"""Kickers and defenses keep today's numbers."""

# The forecast's numbers in a league's scoring, frozen as tested (swarm-1222, ``FW``).
LEVEL_PLAYERS = 30
"""A position's usual scoring factor is read from its best this many players in PPR."""
LEVEL_WEEK = 2
"""... by their form deciding this week, as the tested code read it."""
MIN_PPR_FORM = 2.0
"""Below this PPR form a player's own factor is noise: the position's is used."""
SCALE_BOUNDS = (0.5, 2.0)
"""A player's factor stays within these multiples of his position's."""
RATIO_BOUNDS = (0.33, 3.0)
MIN_APP_TOTAL = 0.5
"""Later weeks are not moved when the app's own total for the forecast's weeks is this
small: the ratio would mean nothing."""


class Forecast(Protocol):
    """What :mod:`ontheclock.waivers.wednesday` (issue #723) answers for one week. By
    Sleeper player id, one entry per week from the week being decided, in PPR; ``None``
    where there is no number (a bye, or past the last week)."""

    @property
    def points(self) -> Mapping[str, Sequence[float | None]]: ...

    @property
    def app(self) -> Mapping[str, Sequence[float | None]]:
        """The app's own PPR number for the same weeks, without Sleeper's weekly one."""
        ...


class ForecastReader(Protocol):
    async def week(self, season: str, week: int) -> Forecast | None:
        """Never fetches and never raises; ``None``: no forecast for that week (week 1,
        a file missing, or last week's stats are not all in yet)."""
        ...


class Window(StrEnum):
    """Where in the week an ask falls."""

    BEFORE_KICKOFF = "before_kickoff"
    """No game of this week has started: the forecast's time."""
    GAMES_ON = "games_on"
    """From the first kickoff until the last game ends."""
    OTHER = "other"
    """After the last game, or the schedule isn't known: everything as before."""


def week_window(games: WeekLines | None, now: datetime) -> Window:
    if games is None or not games.games:
        return Window.OTHER
    kickoffs = [g.kickoff for g in games.games.values()]
    if now < min(kickoffs):
        return Window.BEFORE_KICKOFF
    return Window.GAMES_ON if now < max(kickoffs) + GAME_LENGTH else Window.OTHER


@dataclass(frozen=True)
class WednesdayOutlook:
    """``inner`` (today's numbers) with the Wednesday forecast for this week and the next
    three, turned into the league's scoring; later weeks and points per game move by as
    much as the forecast moved the app's own total. A player without a forecast, or whom
    Sleeper's tag now rules out (the forecast knows last week's report only), keeps
    today's numbers."""

    inner: LiveOutlook
    week: int
    players: Mapping[str, LivePlayer]
    forecast: Forecast
    league: Knowledge
    """Form points per game in the league's scoring ..."""
    ppr: Knowledge
    """... and in PPR, from the same games."""
    skipped: frozenset[str] = frozenset()
    """Players who keep today's numbers (see :meth:`healthy`)."""
    _factors: dict[Position, float] = field(default_factory=dict, repr=False, compare=False)

    @cached_property
    def used(self) -> frozenset[str]:
        """The players whose numbers come from the forecast."""
        return frozenset(
            pid
            for pid, points in self.forecast.points.items()
            if (player := self.players.get(pid)) is not None
            and player.position in FORECAST_POSITIONS
            and player.chance > 0.0
            and pid not in self.skipped
            and any(x is not None for x in points)
        )

    @cached_property
    def ruled_out(self) -> frozenset[str]:
        """Players with a forecast that today's tag overrides."""
        return frozenset(
            pid
            for pid in self.forecast.points
            if (player := self.players.get(pid)) is not None and player.chance == 0.0
        )

    def _level(self, position: Position) -> float:
        """The position's factor from PPR to the league's scoring."""
        if (known := self._factors.get(position)) is None:
            best = sorted(
                (p for p, at in self.ppr.stats.positions.items() if at is position),
                key=lambda p: -self.ppr.per_game(p, LEVEL_WEEK),
            )[:LEVEL_PLAYERS]
            ppr = sum(self.ppr.per_game(p, LEVEL_WEEK) for p in best)
            league = sum(self.league.per_game(p, LEVEL_WEEK) for p in best)
            known = self._factors[position] = league / ppr if ppr > 0 else 1.0
        return known

    def _scale(self, player_id: str) -> float:
        position = self.players[player_id].position
        assert position is not None  # :attr:`used` has only players with one
        level = self._level(position)
        ppr = self.ppr.per_game(player_id, self.week)
        if ppr < MIN_PPR_FORM:
            return level
        own = self.league.per_game(player_id, self.week) / ppr
        low, high = SCALE_BOUNDS
        return min(high * level, max(low * level, own))

    def _ratio(self, player_id: str) -> float:
        if player_id not in self.used:
            return 1.0
        app = self.forecast.app.get(player_id, ())
        pairs = [
            (mine, theirs)
            for mine, theirs in zip(self.forecast.points[player_id], app, strict=False)
            if mine is not None and theirs is not None
        ]
        total = sum(theirs for _, theirs in pairs)
        if total <= MIN_APP_TOTAL:
            return 1.0
        low, high = RATIO_BOUNDS
        return min(high, max(low, sum(mine for mine, _ in pairs) / total))

    def per_game(self, player_id: str, week: int) -> float:
        return self.inner.per_game(player_id, week) * self._ratio(player_id)

    def expected(self, player_id: str, week: int) -> float:
        """This week's points (``week`` is read as the week being decided)."""
        return self.outlook(player_id, self.week, self.week)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        week = max(week, now)
        if now != self.week or player_id not in self.used:
            return self.inner.outlook(player_id, week, now)
        points = self.forecast.points[player_id]
        ahead = week - now
        if ahead < len(points):
            value = points[ahead]
            if value is None:
                return self.inner.outlook(player_id, week, now)
            return value * self._scale(player_id)
        return self.inner.outlook(player_id, week, now) * self._ratio(player_id)

    def healthy(self, players: Mapping[str, LivePlayer], player_id: str) -> WednesdayOutlook:
        return replace(
            self,
            inner=self.inner.healthy(players, player_id),
            players=players,
            skipped=self.skipped | {player_id},
        )
