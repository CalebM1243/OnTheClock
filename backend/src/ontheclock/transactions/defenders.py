"""The individual defenders of a league's season, kept apart from the players we rate.

They are in no grade, so :class:`SeasonData` gives them no position. A week's best lineup in
hindsight needs one all the same: a defender who sat may have beaten the one who started.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from ontheclock.domain.enums import Position
from ontheclock.transactions.grade import SeasonData


@dataclass(frozen=True)
class SeasonWithDefenders(SeasonData):
    defenders: Mapping[str, Position] = field(default_factory=dict)


def with_defenders(data: SeasonData, defenders: Mapping[str, Position]) -> SeasonWithDefenders:
    return SeasonWithDefenders(
        data.seats,
        data.positions,
        data.rosters,
        data.points,
        data.replacement,
        data.starters,
        data.first_week,
        defenders=defenders,
    )


def seated_as(data: SeasonData, player: str) -> Position | None:
    """The position ``player`` fills a seat by, a defender's included where it is known."""
    found = data.positions.get(player)
    if found is None and isinstance(data, SeasonWithDefenders):
        return data.defenders.get(player)
    return found
