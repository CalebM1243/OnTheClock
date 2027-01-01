"""An ESPN lineup change someone asked for (issue #2010): from the steps on their screen
to the players' spots before and after, in ESPN's own numbers. Pure: no I/O.

The server never talks to ESPN. The person's own browser makes the change, after it has
read the team again and found it exactly as in :attr:`Change.before`.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ontheclock.adapters.espn.mapping import LINEUP_SLOTS, RESERVE_SLOTS
from ontheclock.domain.enums import RosterSlot
from ontheclock.waivers.espn import EspnWaiverSnapshot

BENCH = 20
IR = 21


MAX_TEAM = 150
"""Players a team may have here: more than any real league allows (every change is kept)."""
PLAYER_NUMBERS = range(-100_000, 100_000_001)
"""ESPN's player numbers; a defense's is below zero."""
SPOT_NUMBERS = range(26)


class OrderError(ValueError):
    """Why the change can't be made, in words for the page."""


@dataclass(frozen=True)
class Step:
    """One line of the page's list: a bench player into a spot, and who leaves it."""

    player: int
    slot: RosterSlot
    out: int | None


@dataclass(frozen=True)
class Move:
    player: int
    from_slot: int
    to_slot: int


@dataclass(frozen=True)
class Change:
    before: dict[int, int]
    """Every player of the team -> the ESPN slot he is in, as the page showed it."""
    moves: tuple[Move, ...]

    @property
    def after(self) -> dict[int, int]:
        return {**self.before, **{m.player: m.to_slot for m in self.moves}}


READ_AGAIN = "Your team changed since this page read it. Look at the new advice first."


def team_spots(snapshot: EspnWaiverSnapshot) -> tuple[dict[int, int], frozenset[int]]:
    """Where each of my players is, and who can't be moved any more."""
    if snapshot.lineup is None:
        raise OrderError("Your lineup wasn't read. Open the league on ESPN on this computer.")
    mine = next(t for t in snapshot.teams if t.id == snapshot.team_id)
    away = set(mine.reserve)
    spots = {p: IR if p in away else BENCH for p in mine.players}
    for seat in snapshot.lineup:
        if seat.player_id not in spots:
            raise OrderError(READ_AGAIN)
        spots[seat.player_id] = seat.slot_id
    known = all(p in PLAYER_NUMBERS and s in SPOT_NUMBERS for p, s in spots.items())
    if len(spots) > MAX_TEAM or not known:
        raise OrderError("We can't read this team well enough to change it. Set it on ESPN.")
    return spots, frozenset(s.player_id for s in snapshot.lineup if s.locked)


def _empty(slot: RosterSlot, spots: Mapping[int, int], counts: Mapping[int, int]) -> int:
    """An empty spot of this kind."""
    used = Counter(spots.values())
    for slot_id, count in sorted(counts.items()):
        if LINEUP_SLOTS.get(slot_id) is slot and used[slot_id] < count:
            return slot_id
    raise OrderError(READ_AGAIN)


def _starts(slot_id: int) -> bool:
    return LINEUP_SLOTS.get(slot_id) not in (None, RosterSlot.BENCH)


def change_of(snapshot: EspnWaiverSnapshot, steps: Sequence[Step]) -> Change:
    """The steps, followed one by one, as one change. Raises :class:`OrderError`."""
    before, locked = team_spots(snapshot)
    spots = dict(before)
    for step in steps:
        if spots.get(step.player) != BENCH or step.player == step.out:
            raise OrderError(READ_AGAIN)
        if step.out is None:
            to = _empty(step.slot, spots, snapshot.lineup_slot_counts)
        else:
            to = spots.get(step.out, BENCH)
            if not _starts(to) or LINEUP_SLOTS.get(to) is not step.slot:
                raise OrderError(READ_AGAIN)
            spots[step.out] = BENCH
        spots[step.player] = to
    moves = tuple(Move(p, before[p], to) for p, to in spots.items() if before[p] != to)
    if not moves:
        raise OrderError("Your lineup is already set this way.")
    if any(m.player in locked for m in moves):
        raise OrderError("A player's game has started, so he can't be moved.")
    if any({m.from_slot, m.to_slot} & RESERVE_SLOTS for m in moves):
        raise OrderError(READ_AGAIN)
    return Change(before, moves)


def undo_of(change: Change) -> Change:
    """The same moves the other way round."""
    return Change(change.after, tuple(Move(m.player, m.to_slot, m.from_slot) for m in change.moves))
