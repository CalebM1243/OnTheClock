"""The dummy of the in-season test: every player's numbers belong to someone else of his
position (one of the six nearest by preseason projection). Advice built on it must not
beat doing nothing; a test that lets it pass is broken."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from ontheclock.domain.enums import Position
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.stats import SeasonStats

NEAREST = 6
"""Players whose numbers are dealt among themselves."""


def swaps(stats: SeasonStats) -> dict[str, str]:
    """Whose numbers each player gets. The same for the same season's players."""
    by_position: dict[Position, list[str]] = {}
    for player, position in stats.positions.items():
        by_position.setdefault(position, []).append(player)
    found: dict[str, str] = {}
    for position, players in by_position.items():
        players.sort(key=lambda p: (-(stats.preseason.get(p) or 0.0), p))
        rng = random.Random(f"dummy{position.value}")  # noqa: S311 - a seeded deal, not a secret
        for start in range(0, len(players), NEAREST):
            group = players[start : start + NEAREST]
            dealt = group[:]
            rng.shuffle(dealt)
            found.update(zip(group, dealt, strict=True))
    return found


@dataclass(frozen=True)
class SwappedKnowledge:
    """``base``, read under other players' names. Who is on which team, and who is in
    which lineup slot, stay real."""

    base: Knowledge
    per_game_too: bool
    """Whether :meth:`per_game` is swapped as well as the weekly numbers."""
    _swaps: dict[str, str] = field(default_factory=dict, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self._swaps:
            self._swaps.update(swaps(self.base.stats))

    @property
    def stats(self) -> SeasonStats:
        return self.base.stats

    def _as(self, player_id: str) -> str:
        return self._swaps.get(player_id, player_id)

    def per_game(self, player_id: str, week: int) -> float:
        return self.base.per_game(self._as(player_id) if self.per_game_too else player_id, week)

    def plays(self, player_id: str, week: int) -> float:
        return self.base.plays(self._as(player_id), week)

    def expected(self, player_id: str, week: int) -> float:
        return self.base.expected(self._as(player_id), week)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return self.base.outlook(self._as(player_id), week, now)
