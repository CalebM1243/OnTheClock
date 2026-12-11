"""Replacement level: the points a team can still get at a position without spending
a starter's pick on it.

It is the best player at the position who would not start for anyone, when the
league's open starting slots are filled with the best players left. Before a draft the
open slots are every team's whole lineup; during one they are what each team has yet
to fill, and the players are those still on the board. That is how scarcity enters: as
the running backs go, the best one nobody would start drops, and every running back
left is worth more against him.

Flex slots go to whoever is best among the positions they take, so a flex spot goes to
the position the league would really use it for and no "flex share" has to be guessed.
The fill is exact for any mix of slots, also ones that overlap without one containing
the other (a WR/TE flex next to a RB/WR flex): players are taken best first, each as
long as everyone taken so far can still be seated together.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements

MAX_SLOTS = 10_000
"""More open starting slots than any league has; a larger demand is a bug upstream."""


@dataclass(frozen=True)
class Demand:
    """Starting slots still to be filled across the league (bench spots don't count)."""

    slots: Mapping[RosterSlot, int]

    def __post_init__(self) -> None:
        for slot, count in self.slots.items():
            if not slot.is_starter:
                raise ValueError("bench spots are not starting slots")
            if count < 0:
                raise ValueError(f"negative demand for {slot}")
        if self.total > MAX_SLOTS:
            raise ValueError(f"more than {MAX_SLOTS} open starting slots")

    @property
    def total(self) -> int:
        return sum(self.slots.values())

    @classmethod
    def before_the_draft(cls, roster: RosterRequirements, teams: int) -> Demand:
        if teams < 1:
            raise ValueError("teams must be >= 1")
        return cls({s: n * teams for s, n in roster.slots.items() if s.is_starter and n > 0})

    @classmethod
    def from_open_slots(cls, teams: Iterable[Mapping[RosterSlot, int]]) -> Demand:
        """From each team's open slots (``TeamState.open_slots`` during a draft)."""
        total: Counter[RosterSlot] = Counter()
        for open_slots in teams:
            for slot, count in open_slots.items():
                if slot.is_starter and count > 0:
                    total[slot] += count
        return cls(dict(total))


@dataclass(frozen=True)
class ReplacementLevels:
    points: Mapping[Position, float]
    """Replacement-level points per position (only positions that have players)."""
    starters: Mapping[Position, int]
    """How many players of each position the open starting slots take."""

    def of(self, position: Position | None) -> float:
        """Replacement points for ``position``; 0 for a position nobody plays."""
        if position is None:
            return 0.0
        return self.points.get(position, 0.0)


def _starters(by_position: Mapping[Position, Sequence[float]], demand: Demand) -> Counter[Position]:
    """How many of each position's players (best first) the open starting slots take,
    for the most points in total.

    Players are taken best first. One more of a position can be taken if everyone taken
    so far can still be given a slot each, which by Hall's theorem is the case when no
    group of positions holds more players than there are slots taking any of them.
    Once a position cannot take another player it never can again, so it is closed.
    (The sets that can be seated form a matroid, which is why best-first is exact.)
    """
    positions = [position for position in Position if by_position.get(position)]
    bit = {position: 1 << n for n, position in enumerate(positions)}
    groups = 1 << len(positions)
    room = [0] * groups
    for slot, count in demand.slots.items():
        takes = sum(bit[position] for position in slot.eligible if position in bit)
        if count <= 0 or not takes:
            continue
        for group in range(1, groups):
            if group & takes:
                room[group] += count
    seated = [0] * groups
    taken: Counter[Position] = Counter()
    open_positions = set(positions)
    while open_positions:
        best = max(
            open_positions,
            key=lambda position: (by_position[position][taken[position]], -bit[position]),
        )
        with_best = [group for group in range(1, groups) if group & bit[best]]
        if any(seated[group] >= room[group] for group in with_best):
            open_positions.discard(best)
            continue
        for group in with_best:
            seated[group] += 1
        taken[best] += 1
        if taken[best] >= len(by_position[best]):
            open_positions.discard(best)  # nobody left there
    return taken


def replacement_levels(
    pool: Iterable[tuple[Position | None, float]], demand: Demand
) -> ReplacementLevels:
    """Replacement level per position for the players in ``pool`` (position, points).

    A position with no open slot has its best player as the replacement: nobody left
    there is worth a starter's pick. If every player left at a position would start,
    the last of them is the replacement.
    """
    by_position: dict[Position, list[float]] = {}
    for position, points in pool:
        if position is not None:
            by_position.setdefault(position, []).append(points)
    for values in by_position.values():
        values.sort(reverse=True)
    taken = _starters(by_position, demand)
    levels = {
        position: values[min(taken[position], len(values) - 1)]
        for position, values in by_position.items()
    }
    return ReplacementLevels(points=levels, starters={p: taken[p] for p in by_position})
