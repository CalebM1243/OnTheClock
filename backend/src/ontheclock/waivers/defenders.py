"""What Sleeper says about defensive players this week: who they are, their club and injury
status. The advice never sees them (they are kept beside its players, not among them); the
Waivers and Trades pages say who they are (issue #1538)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ontheclock.adapters.sleeper.projections import SleeperStatRow


@dataclass(frozen=True)
class Defender:
    name: str
    position: str | None
    team: str | None
    injury: str | None


def defenders_in(rows: Sequence[SleeperStatRow]) -> dict[str, Defender]:
    """Each row's player by id. The row's numbers are dropped."""
    found: dict[str, Defender] = {}
    for row in rows:
        player = row.player
        if player is None:
            continue
        name = f"{player.first_name or ''} {player.last_name or ''}".strip()
        team = row.team or player.team
        found[row.player_id] = Defender(
            name or row.player_id,
            player.position,
            team,
            player.injury_status or None,
        )
    return found
