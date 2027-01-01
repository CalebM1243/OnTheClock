"""A league's week as the lineup advice sees it, the same for Sleeper and ESPN."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from ontheclock.domain.enums import RosterSlot
from ontheclock.waivers.defenders import Defender
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.roster_size import OverRoster

EMPTY = "0"
"""Sleeper's id for a starting slot left empty."""
LONG_MATCHUP = (
    "This matchup lasts more than one week, and the projections cover one, so there are "
    "no win odds."
)
"""``no_odds`` of a league whose games run over two weeks."""
MAX_PLAYERS_SHOWN = 60
"""Most active players a roster is read for."""


@dataclass(frozen=True)
class LineupTeam:
    team_id: str
    label: str
    active: tuple[str, ...]
    """Players who can start (injured reserve and taxi left out)."""
    starters: tuple[str, ...] | None
    """Whom the team has set to start, ``0`` for an empty slot; ``None`` when not known."""
    in_slot_order: bool = False
    """Whether ``starters`` lists one entry per seat, in the seats' order (Sleeper)."""
    ir: tuple[str, ...] = ()
    """Players in an injured-reserve slot (no taxi squad)."""
    taxi: tuple[str, ...] = ()
    """Players on the taxi squad (Sleeper), for showing only: the advice never reads it."""


@dataclass(frozen=True)
class Knockout:
    """A guillotine league: no opponent, the week's lowest score is out."""

    rivals: tuple[LineupTeam, ...]
    """The other teams still in."""
    last_week: bool = False
    """This is the league's last week: it decides the league, not just who goes out."""
    all_known: bool = True
    """No team starts a player the advice left out (a defensive player on ESPN)."""


@dataclass(frozen=True)
class WeekTeam:
    """One team of the league this week, whoever it plays."""

    team_id: str
    name: str
    points: float | None
    """Its score so far."""
    starters: tuple[str, ...] | None


@dataclass(frozen=True)
class WeekGames:
    """The league's games this week (:mod:`ontheclock.lineups.around`)."""

    games: tuple[tuple[WeekTeam, WeekTeam], ...] = ()
    ranked: tuple[WeekTeam, ...] = ()
    """Teams with a score but no known opponent."""
    idle: tuple[WeekTeam, ...] = ()
    """Teams without a game this week."""
    read_at: datetime | None = None
    """When the scores were read; ``None``: just now."""


@dataclass(frozen=True)
class Live:
    """What the games played so far say (``lineups/live.py``)."""

    started: frozenset[str]
    """Players whose game has kicked off, or whom the platform has locked."""
    share: Mapping[str, float] = field(default_factory=dict)
    """Share of the game still to play, for those whose scores count."""
    points: Mapping[str, float] = field(default_factory=dict)
    """What they have scored."""
    scores: bool = False
    """Whether real scores are counted."""
    note: str | None = None
    """Why they aren't."""
    unscored: frozenset[str] = frozenset()
    """Starters whose game kicked off after the scores were read: their scores aren't
    known, so they aren't counted."""
    ended: frozenset[str] = frozenset()
    """Starters whose game was on when the scores were read and is over now: their score
    stops mid-game."""
    finished: frozenset[str] = frozenset()
    """Players whose game is over by the clock now (not by the read)."""
    pending: frozenset[str] = frozenset()
    """Starters whose game is still to come or on, by the clock now."""
    as_of: datetime | None = None
    """When the scores were read, if that is before some game that has started."""


@dataclass(frozen=True)
class Playoffs:
    round: str
    """``quarterfinals``, ``semifinals``, ``final`` or ``round N``."""
    state: Literal["in", "bye", "out"]
    """``out``: knocked out, or never made the bracket."""
    last_week: bool
    """The league's final is this week: nothing comes after it."""


@dataclass(frozen=True)
class LineupWeek:
    week: int
    seats: tuple[RosterSlot, ...]
    players: Mapping[str, LivePlayer]
    mine: LineupTeam
    opponent: LineupTeam | None
    no_odds: str | None = None
    """Why there are no win odds (no opponent, a two-week matchup), else ``None``."""
    projections_at: datetime | None = None
    weekly_source: str = "sleeper"
    """Where this week's numbers came from (:mod:`ontheclock.waivers.stand_in`)."""
    out: bool = False
    """The person's team has been knocked out, so there is no lineup to set."""
    out_week: int | None = None
    """The week it went out; ``None`` while in, or when the platform didn't say."""
    knockout: Knockout | None = None
    """A guillotine league with my team still in: who else is."""
    season: int = 0
    scored: Mapping[str, float] | None = None
    """What each player has scored this week; ``None`` when the platform didn't say."""
    scored_at: datetime | None = None
    """When ``scored`` was read; ``None``: just now."""
    locked: frozenset[str] = frozenset()
    """Players the platform itself says can't be moved."""
    live: Live | None = None
    """Filled in once the schedule has been looked at."""
    averaged: bool = False
    """Sleeper leagues: some player's number is the average of Sleeper's and ESPN's."""
    league_name: str = ""
    """The league's own name where the platform gives one (Sleeper)."""
    max_subs: int | None = None
    """Sleeper leagues with auto-subs on (best ball and guillotine leagues left out): the
    most subs a team may name; ``None`` everywhere else (:mod:`ontheclock.lineups.subs`)."""
    best_ball: bool = False
    """Sleeper best ball: the platform counts each team's best lineup by itself, so the set
    lineup means nothing and no player is locked (issue #1227)."""
    median_game: bool = False
    """Sleeper: every team also plays the week's median."""
    long_matchup: bool = False
    """A playoff matchup that lasts two weeks."""
    first_of_two: bool | None = None
    """With :attr:`long_matchup`: whether this is its first week; ``None`` if not known."""
    rain_pending: bool = False
    """The rain forecast for a game of this week is still being read and none is held, so
    this answer has no rain in it yet; a later ask will."""
    rain_in: Mapping[str, str] = field(default_factory=dict)
    """NFL team -> the city of its game where rain is forecast and the rain rule counts
    its players for less (:mod:`ontheclock.lineups.rain`); empty when it doesn't."""
    playoffs: Playoffs | None = None
    """From the first playoff week: the round, a bye or out (``lineups/playoffs.py``)."""
    defenders: Mapping[str, Defender] = field(default_factory=dict)
    """Sleeper leagues that start defenders: who they are and whether they play
    (:mod:`ontheclock.waivers.defenders`). Not in ``players``: the advice doesn't see them."""
    around: WeekGames | None = None
    """Every team's score this week, for "Around the league"."""
    over: OverRoster | None = None
    """Sleeper: the team holds more players than the league allows."""
    scoring: Mapping[str, float] = field(default_factory=dict)
    """Sleeper leagues: what each stat pays (``scoring_settings``)."""
    teams: tuple[LineupTeam, ...] = ()
    """Every team of the league, for another game's lineups
    (:func:`ontheclock.lineups.side_by_side.of_team`); empty where only mine is read."""
