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

There is a second, lower level: the **waiver level**, the best player at a position
nobody would roster at all, once the league's open bench spots are filled too. A
starter is worth what he adds over the replacement level; a bench player can only be
worth what he adds over the waiver level, because that is who a team could pick up for
nothing when it needs a fill-in. Bench spots are split between positions the way
lineups use them (:func:`bench_shares`), with none for kickers and defenses.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements

_POSITION_ORDER = {position: n for n, position in enumerate(Position)}

MAX_SLOTS = 10_000
"""More open starting slots than any league has; a larger demand is a bug upstream."""


NO_BENCH_FOR: frozenset[Position] = frozenset({Position.K, Position.DEF})
"""Positions a bench spot is not spent on: a second kicker or defense is a waiver pickup."""


def bench_shares(roster: RosterRequirements) -> dict[Position, float]:
    """How a league's bench spots split between positions: as its lineup uses them.

    Each starting slot counts once, shared equally by the positions it takes (a
    RB/WR/TE flex is a third of a slot for each). Kickers and defenses get none. The
    shares add up to 1, or the result is empty for a lineup with no such slot.

    This is a structural guess, good enough to tell the 30th running back from the
    70th. Shares measured from real drafts can be passed to :class:`Demand` instead.
    """
    weight: dict[Position, float] = {}
    for slot, count in roster.slots.items():
        if not slot.is_starter or count <= 0:
            continue
        for position in slot.eligible - NO_BENCH_FOR:
            weight[position] = weight.get(position, 0.0) + count / len(slot.eligible)
    total = sum(weight.values())
    if total <= 0:
        return {}
    return {position: weight[position] / total for position in Position if position in weight}


@dataclass(frozen=True)
class Demand:
    """Roster spots still to be filled across the league: starting slots by kind, and
    bench spots as one number with the shares they are expected to split in."""

    slots: Mapping[RosterSlot, int]
    bench: int = 0
    bench_shares: Mapping[Position, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for slot, count in self.slots.items():
            if not slot.is_starter:
                raise ValueError("bench spots are not starting slots (see `bench`)")
            if count < 0:
                raise ValueError(f"negative demand for {slot}")
        if self.bench < 0:
            raise ValueError("negative bench demand")
        if self.total + self.bench > MAX_SLOTS:
            raise ValueError(f"more than {MAX_SLOTS} open roster spots")
        for position, share in self.bench_shares.items():
            if not math.isfinite(share) or share < 0:
                raise ValueError(f"bench share for {position} must be a number >= 0")

    @property
    def total(self) -> int:
        """Open starting slots."""
        return sum(self.slots.values())

    @classmethod
    def before_the_draft(cls, roster: RosterRequirements, teams: int) -> Demand:
        if teams < 1:
            raise ValueError("teams must be >= 1")
        return cls(
            {s: n * teams for s, n in roster.slots.items() if s.is_starter and n > 0},
            bench=roster.slots.get(RosterSlot.BENCH, 0) * teams,
            bench_shares=bench_shares(roster),
        )

    @classmethod
    def from_open_slots(
        cls,
        teams: Iterable[Mapping[RosterSlot, int]],
        roster: RosterRequirements | None = None,
    ) -> Demand:
        """From each team's open slots (``TeamState.open_slots`` during a draft).

        With ``roster`` the open bench spots count too, split by its
        :func:`bench_shares`; without it only starting slots do.
        """
        total: Counter[RosterSlot] = Counter()
        bench = 0
        for open_slots in teams:
            for slot, count in open_slots.items():
                if count <= 0:
                    continue
                if slot.is_starter:
                    total[slot] += count
                else:
                    bench += count
        if roster is None:
            return cls(dict(total))
        return cls(dict(total), bench=bench, bench_shares=bench_shares(roster))

    def bench_by_position(self, positions: Iterable[Position]) -> dict[Position, int]:
        """The open bench spots split between ``positions`` by their shares, in whole
        spots that add up to :attr:`bench` (largest remainders get the odd ones).
        Empty when no listed position has a share."""
        listed = [p for p in Position if p in set(positions) and self.bench_shares.get(p, 0) > 0]
        total = sum(self.bench_shares[position] for position in listed)
        if not listed or self.bench <= 0:
            return {}
        exact = {p: self.bench * self.bench_shares[p] / total for p in listed}
        spots = {p: int(exact[p]) for p in listed}
        left = self.bench - sum(spots.values())
        by_remainder = sorted(listed, key=lambda p: (-(exact[p] - spots[p]), _POSITION_ORDER[p]))
        for position in by_remainder[:left]:
            spots[position] += 1
        return spots


OUTCOME_SPREAD: Mapping[Position, float] = {
    Position.QB: 0.32,
    Position.RB: 0.49,
    Position.WR: 0.37,
    Position.TE: 0.31,
    Position.K: 0.38,
    Position.DEF: 0.25,
}
"""How far a season lands from its projection, by position: the standard deviation of
(actual - projected) / projected. Measured on the 2024 and 2025 seasons (preseason
season projections against season results, the players projected inside two and a
half times a ten-team league's starters at each position, 50 to 120 player-seasons
each, results scaled to the projections' level). The two seasons agree to within 0.08
at every position."""

MAX_WIRE_PLAYERS = 80
"""How many of the best players left on the wire are asked whether they might break
out; the ones after them are too far down to matter."""


def expected_over(mean: float, spread: float, bar: float) -> float:
    """Expected amount by which an outcome with this mean and standard deviation ends
    above ``bar`` (0 when it ends below): the worth of the chance, not of the mean."""
    if spread <= 0:
        return max(0.0, mean - bar)
    z = (mean - bar) / spread
    density = math.exp(-0.5 * z * z) / math.sqrt(2 * math.pi)
    return spread * density + (mean - bar) * _chance_over(z)


def _chance_over(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2)))


@dataclass(frozen=True)
class ReplacementLevels:
    points: Mapping[Position, float]
    """Replacement-level points per position (only positions that have players)."""
    starters: Mapping[Position, int]
    """How many players of each position the open starting slots take."""
    waiver: Mapping[Position, float] = field(default_factory=dict)
    """Waiver-level points per position: the best player nobody would roster once the
    open bench spots are filled too. Equal to :attr:`points` when the demand has no
    bench, and never above it."""
    benched: Mapping[Position, int] = field(default_factory=dict)
    """How many players of each position the open bench spots take."""
    wire_access: Mapping[Position, float] = field(default_factory=dict)
    """Per position, how easily the waiver wire yields a starter during the season:
    the players nobody will roster who can be expected to finish above the
    replacement level, per team, capped at 1. Near 1 where the league leaves many
    near-starters unrostered (kickers and defenses: thirty-two of each, one per
    team), near 0 where benches soak up everyone who might break out (running
    backs). Empty unless the levels were made with ``teams``."""
    spread: Mapping[Position, float] = field(default_factory=dict)
    """The outcome spread the wire access was worked out with (see
    :data:`OUTCOME_SPREAD`). Empty with ``wire_access``."""

    def of(self, position: Position | None) -> float:
        """Replacement points for ``position``; 0 for a position nobody plays."""
        if position is None:
            return 0.0
        return self.points.get(position, 0.0)

    def waiver_of(self, position: Position | None) -> float:
        """Waiver-level points for ``position``; 0 for a position nobody plays."""
        if position is None:
            return 0.0
        return self.waiver.get(position, self.of(position))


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
    pool: Iterable[tuple[Position | None, float]],
    demand: Demand,
    *,
    teams: int | None = None,
    spread: Mapping[Position, float] | None = None,
) -> ReplacementLevels:
    """Replacement level per position for the players in ``pool`` (position, points).

    A position with no open slot has its best player as the replacement: nobody left
    there is worth a starter's pick. If every player left at a position would start,
    the last of them is the replacement. The waiver level is found the same way,
    after the position's share of the open bench spots.

    With ``teams`` (how many teams the league has) the result also says how easily
    the wire yields a starter at each position (``wire_access``), from how far seasons
    land from projections (``spread``, :data:`OUTCOME_SPREAD` unless given).
    """
    if teams is not None and teams < 1:
        raise ValueError("teams must be >= 1")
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
    benched = demand.bench_by_position(by_position)
    waiver = {
        position: values[min(taken[position] + benched.get(position, 0), len(values) - 1)]
        for position, values in by_position.items()
    }
    access: dict[Position, float] = {}
    used: dict[Position, float] = {}
    if teams is not None:
        shares = OUTCOME_SPREAD if spread is None else spread
        for position, values in by_position.items():
            share = shares.get(position)
            if share is None or not math.isfinite(share) or share < 0:
                continue
            rostered = taken[position] + benched.get(position, 0)
            free = values[rostered : rostered + MAX_WIRE_PLAYERS]
            bar = levels[position]
            starters = 0.0
            for points in free:
                deviation = share * abs(points)
                if deviation > 0:
                    starters += _chance_over((points - bar) / deviation)
                elif points > bar:  # pragma: no cover - a free player is never above the bar
                    starters += 1.0
            access[position] = min(1.0, starters / teams)
            used[position] = share
    return ReplacementLevels(
        points=levels,
        starters={p: taken[p] for p in by_position},
        waiver=waiver,
        benched={p: benched.get(p, 0) for p in by_position},
        wire_access=access,
        spread=used,
    )
