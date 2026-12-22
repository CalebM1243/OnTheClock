"""The inputs of the forecast as plain records, already cleaned of file layouts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True, slots=True)
class Game:
    """One team's side of a regular-season game."""

    week: int
    team: str
    opponent: str
    day: date
    home: bool
    spread: float | None = None
    """Positive when this team is favoured."""
    total: float | None = None
    dome: bool = False
    wind: float | None = None
    temp: float | None = None
    qb: str | None = None
    """Who started (known after the game only)."""


@dataclass(frozen=True, slots=True)
class Line:
    """A player's stat line in one game."""

    week: int
    player: str
    team: str
    opponent: str
    position: str
    ppr: float
    interceptions: float = 0.0
    attempts: float = 0.0
    carries: float = 0.0
    targets: float = 0.0
    sacks: float = 0.0
    epa: float = 0.0


@dataclass(frozen=True, slots=True)
class Snap:
    week: int
    pfr_id: str
    team: str
    position: str
    snaps: float
    share: float | None


@dataclass(frozen=True, slots=True)
class Roster:
    week: int
    player: str
    team: str
    position: str
    status: str
    pfr_id: str = ""
    sleeper_id: str = ""
    birth_date: date | None = None
    entry_year: int | None = None
    draft_number: float | None = None


@dataclass(frozen=True, slots=True)
class Injury:
    week: int
    player: str
    report: str
    practice: str


@dataclass(frozen=True)
class Season:
    year: int
    lines: Sequence[Line] = ()
    expected: Mapping[tuple[int, str], tuple[float, str]] = field(default_factory=dict)
    """``(week, player) -> (expected points from usage, team)``."""
    snaps: Sequence[Snap] = ()


@dataclass(frozen=True)
class Inputs:
    season: Season
    """The season being forecast."""
    earlier: Sequence[Season]
    """Seasons before it, any order."""
    games: Sequence[Game]
    """Every game of :attr:`season`, played or not."""
    rosters: Sequence[Roster]
    injuries: Sequence[Injury]
    ranks: Mapping[str, float]
    """Preseason rank at the position, by gsis id. Personal use only."""
    sleeper_ids: Mapping[str, str]
    """gsis id -> Sleeper id."""
    positions: Mapping[str, str]
    """gsis id -> position, for players no roster file names."""
    pfr_ids: Mapping[str, str]
    """gsis id -> Pro Football Reference id."""
