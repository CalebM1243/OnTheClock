"""A league's week as the lineup advice sees it, the same for Sleeper and ESPN."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from ontheclock.domain.enums import RosterSlot
from ontheclock.waivers.live import LivePlayer

EMPTY = "0"
"""Sleeper's id for a starting slot left empty."""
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


@dataclass(frozen=True)
class Knockout:
    """A guillotine league: no opponent, the week's lowest score is out."""

    rivals: tuple[LineupTeam, ...]
    """The other teams still in."""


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
    out: bool = False
    """The person's team has been knocked out, so there is no lineup to set."""
    knockout: Knockout | None = None
    """A guillotine league with my team still in: who else is."""
