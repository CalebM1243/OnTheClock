"""The over-the-roster-limit part of the lineup and waiver answers (issue #1634)."""

from __future__ import annotations

from ontheclock.domain.models import DomainModel
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.roster_size import OverRoster


class OverPlayerOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None


class OverRosterOut(DomainModel):
    count: int
    """How many players too many."""
    drop: list[OverPlayerOut]
    """Whom to drop; fewer than ``count`` when they can't be named."""
    ir: list[OverPlayerOut]
    """Who may go to injured reserve instead."""
    taxi: list[OverPlayerOut]
    """Who may go to the taxi squad instead."""
    pickups_only: bool
    """The lineup sets itself (best ball, guillotine): say only that pickups are locked."""


def _player(p: LivePlayer) -> OverPlayerOut:
    position = None if p.position is None else p.position.value
    return OverPlayerOut(player_id=p.player_id, name=p.name, position=position, team=p.team)


def over_roster_out(over: OverRoster | None) -> OverRosterOut | None:
    if over is None:
        return None
    return OverRosterOut(
        count=over.count,
        drop=[_player(p) for p in over.drop],
        ir=[_player(p) for p in over.ir],
        taxi=[_player(p) for p in over.taxi],
        pickups_only=over.pickups_only,
    )
