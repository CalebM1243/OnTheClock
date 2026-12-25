"""What Sleeper says about defensive players this week: who they are, their club and injury
status. The advice never sees them (they are kept beside its players, not among them); the
Waivers, Trades and Lineup pages say who they are, and Lineup says when one a person starts
can't play (issues #1538, #1655). An ESPN league, whose defenders have ESPN's numbers, gets
their status (#1692)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ontheclock.adapters.sleeper.projections import SleeperStatRow

SITS_OUT = frozenset({"Out", "IR", "PUP", "Sus"})
"""The statuses of a player who sits this week's game out, as Sleeper names them."""


@dataclass(frozen=True)
class Defender:
    name: str
    position: str | None
    team: str | None
    injury: str | None
    bye_week: int | None = None
    news_updated: float | None = None
    """When Sleeper last had news about him (epoch ms)."""
    projected: bool = False
    """Whether Sleeper expects him to play a part this week."""


def defenders_in(
    rows: Sequence[SleeperStatRow], byes: Mapping[str, int] | None
) -> dict[str, Defender]:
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
            (byes or {}).get(team or ""),
            player.news_updated,
            any(key == "pts_std" or key.startswith("idp") for key in row.stats),
        )
    return found
