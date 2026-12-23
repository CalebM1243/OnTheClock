"""A league as the trade analyzer sees it: every team's roster and record, the lineup
slots, and every player's projections, read once from Sleeper or from an ESPN snapshot.

Both platforms are turned into this one shape, so the analysis (:mod:`points`) never
knows which platform it is working on. Records, lineup slots and free agents are kept
for lineup and odds work built on the same league (docs/TRADES.md). Read-only: nothing here ever
proposes or sends a trade.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.knowledge import Outlook
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.season_end import final_week


@dataclass(frozen=True)
class TradeTeam:
    team_id: str
    """The platform's team number (Sleeper: ``roster_id``)."""
    label: str
    """What the page calls the team: the manager's team name when the platform gives
    one, else ``Team N``."""
    players: tuple[str, ...]
    """Everyone on the roster, injured reserve included."""
    reserve: tuple[str, ...] = ()
    """Players of ``players`` in an injured-reserve or taxi slot: not in the lineup."""
    wins: float = 0.0
    """Wins so far, a tie counting half."""
    losses: float = 0.0
    points_for: float = 0.0
    ties: float = 0.0
    """Tied games, already counted half in ``wins`` and ``losses``."""
    mine: bool = False

    @property
    def active(self) -> tuple[str, ...]:
        away = set(self.reserve)
        return tuple(p for p in self.players if p not in away)

    @property
    def record(self) -> str:
        """Wins-losses, then ties when there are any, as the platforms write it."""
        half = 0.5 * self.ties
        shown = f"{_num(self.wins - half)}-{_num(self.losses - half)}"
        return f"{shown}-{_num(self.ties)}" if self.ties else shown


def _num(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:.1f}"


@dataclass(frozen=True)
class TradeLeague:
    week: int
    """The week being played (or about to be): the first week a trade can still help."""
    regular_weeks: int
    """Last week of the regular season."""
    playoff_teams: int
    playoff_weeks: int
    seats: tuple[RosterSlot, ...]
    roster_cap: int
    """Players a team may hold (IR and taxi spots not counted)."""
    players: Mapping[str, LivePlayer]
    teams: tuple[TradeTeam, ...]
    free: frozenset[str]
    """Players on no team (the wire the replacement level is read from)."""
    projections_at: datetime | None = None
    weekly_source: str = "sleeper"
    """Where this week's numbers came from (:mod:`ontheclock.waivers.stand_in`)."""
    """When the projections were read, for the page to show their age."""
    deadline_at: datetime | None = None
    """When trades close (ESPN gives a time)."""
    deadline_week: int | None = None
    """The week whose last game closes trades (Sleeper gives a week)."""
    outlook: Outlook | None = None
    """What each player is expected to score (``None``: ``LiveKnowledge`` of
    ``players``)."""
    tendency: Mapping[str, str] = field(default_factory=dict)
    """Team number -> who tends to trade ("More likely to trade", "Less likely to trade"),
    for the likeliest and least likely third (:mod:`ontheclock.trades.tendency`)."""
    season: int = 0
    """The season the league was read for (0: not known); who tends to trade is kept per
    season."""
    redraft: bool = True
    """``False`` for keeper, dynasty and best-ball leagues (Sleeper says which)."""
    adp: Mapping[str, float] = field(default_factory=dict)
    """Where each player went in drafts of this kind of league before the season
    (used by trade ideas)."""
    unseated: Mapping[str, Position] = field(default_factory=dict)
    """Positions of players ``players`` leaves out (live Sleeper: a bye)."""

    @property
    def last_week(self) -> int:
        """The last week of the fantasy season (the playoffs' final)."""
        return final_week(self.regular_weeks, self.playoff_weeks)

    def team(self, team_id: str) -> TradeTeam | None:
        return next((t for t in self.teams if t.team_id == team_id), None)
