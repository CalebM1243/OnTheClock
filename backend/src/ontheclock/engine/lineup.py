"""Which roster slots a team still needs to fill, given the positions it has drafted.

Prediction uses this for its "roster need" features: a team with an open RB starting slot
values RBs differently from one whose RB and FLEX slots are full.

The assignment is greedy: each player goes to the most specific open starting slot that
accepts them (a dedicated RB slot before FLEX, FLEX before SUPER_FLEX), and only then to
the bench. Flex eligibility is nested in every common lineup (RB ⊂ WRRB_FLEX ⊂ FLEX ⊂
SUPER_FLEX), and for nested slots filling the narrowest one first is optimal. The one
non-nested pair (WRRB_FLEX and REC_FLEX in the same lineup) can be a slot off; that is
close enough for a "roster need" feature.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements


def _specificity(slot: RosterSlot) -> tuple[int, str]:
    # Fewer eligible positions = more specific. Name breaks ties deterministically.
    return (len(slot.eligible), slot.value)


_STARTER_ORDER: tuple[RosterSlot, ...] = tuple(
    sorted((s for s in RosterSlot if s.is_starter), key=_specificity)
)


@dataclass(frozen=True, slots=True)
class LineupFill:
    """The result of placing a team's players into its roster slots."""

    open_slots: Mapping[RosterSlot, int]
    """Slots (starters and bench) still unfilled. Slots with 0 open are omitted."""
    overflow: int
    """Players that fit no slot at all (more players than roster spots)."""

    @property
    def open_starters(self) -> int:
        return sum(n for slot, n in self.open_slots.items() if slot.is_starter)

    @property
    def open_total(self) -> int:
        return sum(self.open_slots.values())

    def open_starting_slots_for(self, position: Position) -> int:
        """Open starting slots (dedicated or flex) that ``position`` could fill."""
        return sum(
            n
            for slot, n in self.open_slots.items()
            if slot.is_starter and position in slot.eligible
        )

    def open_dedicated_slots_for(self, position: Position) -> int:
        """Open starting slots that accept *only* ``position`` (e.g. RB for an RB)."""
        return sum(
            n
            for slot, n in self.open_slots.items()
            if slot.is_starter and slot.eligible == frozenset({position})
        )


def fill_lineup(
    requirements: RosterRequirements, positions: Iterable[Position | None]
) -> LineupFill:
    """Place players (by position) into ``requirements`` and report what is still open.

    Players with an unknown position (``None``) can only go to the bench.
    """
    remaining = {slot: n for slot, n in requirements.slots.items() if n > 0}
    overflow = 0
    for position in positions:
        placed = False
        if position is not None:
            for slot in _STARTER_ORDER:
                if remaining.get(slot, 0) > 0 and position in slot.eligible:
                    remaining[slot] -= 1
                    placed = True
                    break
        if not placed:
            if remaining.get(RosterSlot.BENCH, 0) > 0:
                remaining[RosterSlot.BENCH] -= 1
            else:
                overflow += 1
    return LineupFill(
        open_slots={slot: n for slot, n in remaining.items() if n > 0}, overflow=overflow
    )
