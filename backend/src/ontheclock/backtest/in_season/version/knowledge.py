"""What one look knows. Wednesday reads our own form estimate and last week's reports;
Sunday noon reads this week's reports and Sleeper's stored number; the Wednesday
forecast, when a version uses it, replaces the numbers of the Wednesday look."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from ontheclock.backtest.in_season.version.tables import NEVER, Table
from ontheclock.waivers.form import THIS_WEEK_SHARE
from ontheclock.waivers.knowledge import Knowledge, Outlook
from ontheclock.waivers.reports import SeasonReports
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.swapped import swaps

FORECAST_WEEKS = 4
"""The forecast covers this week and the next three."""
KICKOFF_NUMBER_MINUTES = 75
"""A game this soon after Sunday noon has its inactives out, so the number stands."""
SHARE_PLAYS = 0.8
"""Sleeper's number enters later weeks only for a player likely to play this one."""
SCALE_PLAYERS = 30
"""The position's best by PPR estimate, which set the league's scale."""


@dataclass
class AtLook:
    """What is known at one moment, read as the helper's outlook. ``look``: ``wed`` or
    ``sun``. ``own``: no Sleeper number is read."""

    table: Table
    weekly: Knowledge
    number_of: Mapping[int, Mapping[str, float]]
    """Sleeper's stored number for each week in the league's scoring."""
    look: str
    reports: SeasonReports
    own: bool = False

    def __post_init__(self) -> None:
        self.late = self.weekly.before_sunday()
        self.stats = self.weekly.stats
        self._seen: dict[tuple[Any, ...], float] = {}

    def at(self, week: int) -> int:
        moments = self.table.moments[week]
        return moments.wed if self.look == "wed" else moments.sun

    def kickoff(self, player: str, week: int) -> int:
        return self.table.kickoffs[week - 1].get(player, NEVER)

    def started(self, player: str, week: int) -> bool:
        return self.kickoff(player, week) <= self.at(week)

    def form(self, player: str, week: int) -> float:
        return self.weekly.per_game(player, week)

    def number(self, player: str, week: int) -> float | None:
        """Sleeper's number as it could be read at this look; ``None``: use our own."""
        if self.own:
            return None
        held = self.number_of[week].get(player, 0.0)
        if self.kickoff(player, week) <= self.table.moments[week].sun + KICKOFF_NUMBER_MINUTES:
            return held
        i = self.table.index.get(player)
        if i is not None and self.table.tainted[week - 1, i]:
            return None
        if held > 0 and i is not None and self.table.report[week - 1, i] == "Questionable":
            return held * min(1.0, self.late.plays(player, week))
        return held

    def expected(self, player: str, week: int) -> float:
        key = ("e", player, week)
        if (value := self._seen.get(key)) is None:
            if self.started(player, week):
                value = 0.0
            elif self.look == "wed":
                value = self.weekly.plays(player, week) * self.form(player, week)
            else:
                number = self.number(player, week)
                value = (
                    self.late.plays(player, week) * self.form(player, week)
                    if number is None
                    else number
                )
            self._seen[key] = value
        return value

    def per_game(self, player: str, week: int, *, later: bool = False) -> float:
        key = ("g", player, week)
        if (value := self._seen.get(key)) is None:
            value = self.form(player, week)
            if self.look == "sun" and not self.started(player, week):
                number = self.number(player, week)
                if number and self.late.plays(player, week) >= SHARE_PLAYS:
                    position = self.stats.positions.get(player)
                    share = THIS_WEEK_SHARE.get(position, 0.0) if position is not None else 0.0
                    value = (1 - share) * value + share * number
            self._seen[key] = value
        return value

    def outlook(self, player: str, week: int, now: int) -> float:
        if week <= now:
            return self.expected(player, now)
        key = ("o", player, week, now)
        if (value := self._seen.get(key)) is None:
            read = self.late if self.look == "sun" else self.weekly
            chance = read._chance_later(player, week, now)
            value = self._seen[key] = chance * self.per_game(player, now) if chance else 0.0
        return value


Predictions = Mapping[tuple[str, int, int], float]
"""``(player, week decided, weeks ahead) -> PPR points``."""


class Forecasted:
    """The Wednesday forecast over the engine's own Wednesday knowledge, scaled from
    PPR to the league's scoring. Weeks past the fourth keep today's estimate, moved by
    the forecast's ratio to the app's number."""

    def __init__(self, base: AtLook, points: Predictions, app: Predictions, ppr: Knowledge) -> None:
        self.base, self.points, self.ppr = base, points, ppr
        self.stats = base.stats
        self.look = base.look
        self._totals = _totals(points)
        self._app = _totals(app)
        self._seen: dict[tuple[str, int, int], float] = {}
        self._scale: dict[tuple[str, int], float] = {}
        self._level: dict[Any, float] = {}

    def scale(self, player: str, week: int) -> float:
        """This league's points for one PPR point of his."""
        if (value := self._scale.get((player, week))) is None:
            position = self.stats.positions[player]
            if (level := self._level.get(position)) is None:
                alike = [p for p, q in self.stats.positions.items() if q is position]
                best = sorted(alike, key=lambda p: -self.ppr.per_game(p, 2))[:SCALE_PLAYERS]
                level = self._level[position] = sum(self.base.per_game(p, 2) for p in best) / max(
                    1e-9, sum(self.ppr.per_game(p, 2) for p in best)
                )
            mine, full = self.base.per_game(player, week), self.ppr.per_game(player, week)
            value = min(2.0 * level, max(0.5 * level, mine / full)) if full >= 2 else level
            self._scale[player, week] = value
        return value

    def ratio(self, player: str, week: int) -> float:
        total, app = self._totals.get((player, week)), self._app.get((player, week), 0.0)
        return 1.0 if total is None or app <= 0.5 else min(3.0, max(0.33, total / app))

    def outlook(self, player: str, week: int, now: int) -> float:
        week = max(week, now)
        if (value := self._seen.get((player, week, now))) is None:
            ahead = week - now
            found = self.points.get((player, now, ahead)) if ahead < FORECAST_WEEKS else None
            if found is not None:
                value = found * self.scale(player, now)
            else:
                value = self.base.outlook(player, week, now) * (
                    self.ratio(player, now) if ahead >= FORECAST_WEEKS else 1.0
                )
            self._seen[player, week, now] = value
        return value

    def expected(self, player: str, week: int) -> float:
        return self.outlook(player, week, week)

    def per_game(self, player: str, week: int, *, later: bool = False) -> float:
        return self.base.per_game(player, week) * self.ratio(player, week)


def _totals(values: Predictions) -> dict[tuple[str, int], float]:
    out: dict[tuple[str, int], float] = {}
    for (player, week, _ahead), value in values.items():
        out[player, week] = out.get((player, week), 0.0) + value
    return out


class Dealt:
    """The dummy: every player's numbers are someone else's of his position (one of the
    six nearest by preseason projection). A game already started still reads as 0."""

    def __init__(self, base: Outlook, started: Callable[[str, int], bool], stats: SeasonStats):
        self.base, self._started = base, started
        self.look = getattr(base, "look", "wed")
        self.stats = stats
        self._swaps = swaps(stats)

    def _as(self, player: str) -> str:
        return self._swaps.get(player, player)

    def expected(self, player: str, week: int) -> float:
        return 0.0 if self._started(player, week) else self.base.expected(self._as(player), week)

    def per_game(self, player: str, week: int, *, later: bool = False) -> float:
        return self.base.per_game(self._as(player), week)

    def outlook(self, player: str, week: int, now: int) -> float:
        if week <= now:
            return self.expected(player, now)
        return self.base.outlook(self._as(player), week, now)
