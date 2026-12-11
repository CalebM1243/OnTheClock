"""Which players to research: the top of a draft board.

The list comes from a Sleeper season-projections payload (see
:mod:`ontheclock.adapters.sleeper.projections`), which carries every player's name,
position, team and average draft position. Research is ordered by draft position, so
a run that stops early has covered the players who matter most.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable

from pydantic import ValidationError

from ontheclock.adapters.sleeper.projections import SleeperStatRow, position_of
from ontheclock.domain.enums import Position
from ontheclock.research.plan import RESEARCHED_POSITIONS, ResearchPlayer
from ontheclock.research.store import TEAM

NO_ADP = 999.0
"""Sleeper's value for "not drafted"."""
ADP_KEYS = ("adp_ppr", "adp_half_ppr", "adp_std", "adp_2qb")


def players_from_rows(
    rows: Iterable[SleeperStatRow],
    *,
    top: int,
    adp_key: str = "adp_ppr",
    positions: Collection[Position] = RESEARCHED_POSITIONS,
) -> list[ResearchPlayer]:
    """The ``top`` players by average draft position among ``positions``, best first.
    Players nobody drafts, and rows that do not describe a player, are left out."""
    if top < 1:
        raise ValueError("top must be >= 1")
    if adp_key not in ADP_KEYS:
        raise ValueError(f"adp_key must be one of {', '.join(ADP_KEYS)}")
    ranked: list[tuple[float, str, ResearchPlayer]] = []
    seen: set[str] = set()
    for row in rows:
        adp = row.stats.get(adp_key)
        described = row.player
        position = position_of(row)
        if adp is None or not 0 < adp < NO_ADP or position not in positions:
            continue
        if described is None or position is None or row.player_id in seen:
            continue
        name = _one_line(described.first_name, described.last_name)
        team = described.team
        if not name:
            continue
        try:
            player = ResearchPlayer(
                player_id=f"sleeper:{row.player_id}",
                name=name,
                position=position,
                team=team if team is not None and TEAM.fullmatch(team) else None,
            )
        except ValidationError:
            continue  # an id that is not a plain Sleeper id
        seen.add(row.player_id)
        ranked.append((adp, row.player_id, player))
    ranked.sort(key=lambda item: (item[0], item[1]))
    return [player for _, _, player in ranked[:top]]


def _one_line(*parts: str | None) -> str:
    """A name as one line of printable text. It goes into prompts, and it comes from
    someone else's data: a line break or a control character in it must not be able
    to start a line of its own there."""
    joined = " ".join(part for part in parts if part)
    printable = "".join(ch if ch.isprintable() else " " for ch in joined)
    return " ".join(printable.split())[:120].strip()


__all__ = ["ADP_KEYS", "NO_ADP", "players_from_rows"]
