"""What a set of players is worth to one team, so that a pick can be valued by what it
adds.

A team's **strength** is the season points its roster stands for:

* **Starters.** A starter counts his risk-adjusted points:
  ``points - risk_aversion x spread + upside_appetite x upside``.
* **Open slots.** A starting slot nobody on the roster is good enough for stays open and
  counts the position's replacement level, the player the team can expect to get for it
  later, as long as the team has picks left to spend on it. An open slot there is no
  pick left for counts the waiver level (or the best player the team has for it, if
  that is more): it will be filled with a pickup, not a draft pick.
* The lineup is the one that makes starters plus open slots worth most. It is found
  exactly, for any mix of flex slots. While the team has a pick for every open slot,
  players and "keep this slot open" stand-ins are seated best first, each as long as
  everyone seated so far still has a slot. Once picks are fewer than open slots, who
  starts, which slots get the picks and which go to the waiver wire is one assignment
  problem, and it is solved as one.
* **Bench.** A bench player counts what he adds over the waiver level, times the chance
  he is needed: the chance that enough of the starters he could stand in for are out at
  once (injury or bye), which falls fast with every player ahead of him at his
  position. His upside counts in full, at the bench's own appetite: a backup who breaks
  out becomes a starter.

What a player adds is the team's strength with him minus without him. So the same
running back is worth his full value over replacement to a team with an open running
back slot, the difference to the starter he would displace (plus that starter's new
worth as a backup) to a team that has one, and a backup's share to a team that is
set. Late in a draft the count of picks left does the rest: a backup taken with the
last pick leaves the kicker slot to the waiver wire, and that cost is in the number.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
from scipy.optimize import linear_sum_assignment

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.valuation.replacement import ReplacementLevels

MAX_ROSTER = 100
"""More players than any fantasy roster holds; a longer one is a bug upstream."""

_PICK = -1
_WAIVER = -2
_TIE = 1e-9
"""Far below any difference in points that means something; only breaks exact ties."""


@dataclass(frozen=True)
class Asset:
    """A player as a team sees him: position and season numbers, all in points."""

    player_id: str
    name: str
    position: Position | None
    points: float
    spread: float = 0.0
    upside: float = 0.0

    def __post_init__(self) -> None:
        for name in ("points", "spread", "upside"):
            if not math.isfinite(getattr(self, name)):
                raise ValueError(f"{name} of {self.player_id} is not a number")
        if self.spread < 0 or self.upside < 0:
            raise ValueError(f"spread and upside of {self.player_id} must be >= 0")


@dataclass(frozen=True)
class TeamSettings:
    risk_aversion: float = 0.5
    """Points given up per point of spread (the same factor as the value board's)."""
    upside_appetite: float = 0.3
    """Points gained per point of upside, for a starter."""
    bench_upside_appetite: float = 0.5
    """The same for a bench player. Higher: a backup is kept for what he might become."""
    absence_rate: float = 0.15
    """The share of the season a starter is expected to miss (injury and bye week)."""

    def __post_init__(self) -> None:
        for name in ("risk_aversion", "upside_appetite", "bench_upside_appetite"):
            number = getattr(self, name)
            if not math.isfinite(number) or number < 0:
                raise ValueError(f"{name} must be a number >= 0")
        if not 0 <= self.absence_rate <= 1:
            raise ValueError("absence_rate must be between 0 and 1")


class Role(StrEnum):
    STARTER = "starter"
    BENCH = "bench"


@dataclass(frozen=True)
class Place:
    """Where a player stands on the team."""

    role: Role
    worth: float
    """What he counts for in the team's strength."""
    slot: RosterSlot | None = None
    """The starting slot he fills."""
    depth: int | None = None
    """On the bench: 1 for the first backup at his position, 2 for the second, ..."""


@dataclass(frozen=True)
class Lineup:
    strength: float
    places: Mapping[str, Place]
    """Every player on the team, by player id."""
    open_slots: tuple[RosterSlot, ...]
    """Starting slots kept open for a later pick."""
    unfilled_slots: tuple[RosterSlot, ...]
    """Starting slots with nobody to fill them and no pick left to spend on them."""


@dataclass(frozen=True)
class _Slot:
    slot: RosterSlot
    eligible: frozenset[Position]
    fallback: float
    waiver: float


def chance_needed(expected_out: float, ahead: int) -> float:
    """Chance that more than ``ahead`` of the starters a backup covers are out at once,
    when ``expected_out`` of them are out on average (Poisson)."""
    if expected_out <= 0:
        return 0.0
    term = math.exp(-expected_out)
    below = 0.0
    for k in range(ahead + 1):
        below += term
        term *= expected_out / (k + 1)
    return max(0.0, 1.0 - below)


def _position(asset: Asset) -> Position:
    if asset.position is None:  # pragma: no cover - only players with a position are seated
        raise ValueError(f"{asset.player_id} has no position")
    return asset.position


class TeamModel:
    """Values rosters for one league's lineup at one moment of its draft.

    ``levels`` are the replacement and waiver levels for the players still on the board
    (:func:`ontheclock.valuation.replacement.replacement_levels`).
    """

    def __init__(
        self,
        roster: RosterRequirements,
        levels: ReplacementLevels,
        settings: TeamSettings | None = None,
    ) -> None:
        self.settings = settings or TeamSettings()
        self.levels = levels
        ordered = sorted(
            (slot for slot, count in roster.slots.items() if slot.is_starter and count > 0),
            key=lambda slot: (len(slot.eligible), slot.value),
        )
        self._slots: list[_Slot] = []
        """One entry per starting slot, narrowest kind first."""
        covered: dict[Position, float] = {}
        for slot in ordered:
            count = roster.slots[slot]
            known = [p for p in slot.eligible if p in levels.points]
            fallback = max((levels.of(p) for p in known), default=0.0)
            waiver = max((levels.waiver_of(p) for p in known), default=0.0)
            self._slots.extend(
                _Slot(slot, slot.eligible, fallback, min(waiver, fallback)) for _ in range(count)
            )
            for position in slot.eligible:
                covered[position] = covered.get(position, 0.0) + count / len(slot.eligible)
        self._slots_for: dict[Position, list[int]] = {
            position: [n for n, slot in enumerate(self._slots) if position in slot.eligible]
            for position in Position
        }
        self._stand_ins = sorted(
            range(len(self._slots)), key=lambda n: (-self._slots[n].fallback, -n)
        )
        """Slots by what keeping them open is worth, most first; of two worth the same,
        the wider one, so that it is the flex that stays open and not the RB slot."""
        self._expected_out = {
            position: slots * self.settings.absence_rate for position, slots in covered.items()
        }
        """Per position: how many of the starters a backup could stand in for are out
        in an average week. A flex slot is shared by the positions it takes."""

    # ------------------------------------------------------------------ valuing

    def strength(self, assets: Sequence[Asset], spots: int) -> float:
        """The team's strength with ``assets`` on a roster that will hold ``spots``
        players when its draft is over."""
        return self._fill(assets, spots, None)

    def lineup(self, assets: Sequence[Asset], spots: int) -> Lineup:
        """The same, with where every player stands."""
        places: dict[str, Place] = {}
        opened: list[RosterSlot] = []
        unfilled: list[RosterSlot] = []
        strength = self._fill(assets, spots, (places, opened, unfilled))
        return Lineup(
            strength=strength,
            places=places,
            open_slots=tuple(opened),
            unfilled_slots=tuple(unfilled),
        )

    def _fill(
        self,
        assets: Sequence[Asset],
        spots: int,
        record: tuple[dict[str, Place], list[RosterSlot], list[RosterSlot]] | None,
    ) -> float:
        if len(assets) > MAX_ROSTER:
            raise ValueError(f"more than {MAX_ROSTER} players on one team")
        settings = self.settings
        # Best first, by what each would count as a starter; ties keep the given order.
        scored = sorted(
            (
                (
                    asset.points
                    - settings.risk_aversion * asset.spread
                    + settings.upside_appetite * asset.upside,
                    n,
                )
                for n, asset in enumerate(assets)
                if asset.position is not None
            ),
            key=lambda pair: (-pair[0], pair[1]),
        )
        slots = self._slots
        # Phase one: the best seating of players and open slots. Everything that could
        # sit somewhere, best first: a player (worth his score, in any slot that takes
        # his position) or a stand-in that keeps one slot open (worth its fallback, in
        # that slot only). Each is seated if those seated before can make room for it
        # (an augmenting path). Sets that can be seated together form a matroid, so
        # best-first is exact. A player goes before a stand-in of the same worth.
        owner: list[int | None] = [None] * len(slots)
        """Per slot: the player (index into ``assets``) or, as -1 - slot, its stand-in."""

        def seat(who: int, options: Sequence[int], seen: set[int]) -> bool:
            # A free slot first (the narrowest: that is the order of the options), so
            # that nobody is moved who need not be and the best back stays in the RB
            # slot. Only then ask those seated to make room.
            for slot_no in options:
                if owner[slot_no] is None:
                    owner[slot_no] = who
                    return True
            for slot_no in options:
                if slot_no in seen:
                    continue
                seen.add(slot_no)
                holder = owner[slot_no]
                # (A stand-in has nowhere else to go.)
                if (
                    holder is not None
                    and holder >= 0
                    and seat(holder, self._slots_for[_position(assets[holder])], seen)
                ):
                    owner[slot_no] = who
                    return True
            return False

        seated = 0
        next_stand_in = 0
        stand_ins = self._stand_ins
        score_of: dict[int, float] = {}
        for score, n in scored:
            # Stand-ins worth more than this player go first.
            while next_stand_in < len(stand_ins) and (
                slots[stand_ins[next_stand_in]].fallback > score
            ):
                slot_no = stand_ins[next_stand_in]
                next_stand_in += 1
                seated += seat(-1 - slot_no, (slot_no,), set())
            if seated >= len(slots):
                break
            if seat(n, self._slots_for[_position(assets[n])], set()):
                seated += 1
                score_of[n] = score
        for slot_no in stand_ins[next_stand_in:]:
            if seated >= len(slots):
                break
            seated += seat(-1 - slot_no, (slot_no,), set())

        # Phase two: the picks. With a pick for every slot held open, that seating
        # stands (nothing with fewer picks can beat it). With fewer, a held slot may
        # have to make do with a player the team already has or with the waiver wire,
        # and that changes who should sit where: all of it is settled together.
        picks_left = max(0, spots - len(assets))
        picked = {n for n, holder in enumerate(owner) if holder is None or holder < 0}
        if picks_left < len(picked):
            plan = self._with_few_picks(assets, scored, picks_left)
            picked = {n for n, what in enumerate(plan) if what == _PICK}
            chosen = {what for what in plan if what >= 0}
            # Seat the chosen starters again, best first, so that each stands in the
            # narrowest slot he can; the other slots are not theirs to take.
            for slot_no, what in enumerate(plan):
                owner[slot_no] = None if what >= 0 else -1 - slot_no
            for score, n in scored:
                if n in chosen:
                    if not seat(
                        n, self._slots_for[_position(assets[n])], set()
                    ):  # pragma: no cover - the plan itself is one such seating
                        raise AssertionError("a starter of the best lineup has no slot")
                    score_of[n] = score

        starting: set[int] = set()
        total = 0.0
        for slot_no, holder in enumerate(owner):
            slot = slots[slot_no]
            if holder is not None and holder >= 0:
                starting.add(holder)
                total += score_of[holder]
                if record is not None:
                    record[0][assets[holder].player_id] = Place(
                        Role.STARTER, score_of[holder], slot=slot.slot
                    )
            elif slot_no in picked:
                total += slot.fallback  # a later pick should do better than anyone here
                if record is not None:
                    record[1].append(slot.slot)
            else:
                total += slot.waiver
                if record is not None:
                    record[2].append(slot.slot)
        # Everyone else is on the bench, deepest last at each position.
        ahead: dict[Position | None, int] = {}
        bench = sorted(
            (n for n in range(len(assets)) if n not in starting),
            key=lambda n: (
                -(assets[n].points - settings.risk_aversion * assets[n].spread),
                n,
            ),
        )
        for n in bench:
            asset = assets[n]
            depth = ahead.get(asset.position, 0)
            ahead[asset.position] = depth + 1
            worth = settings.bench_upside_appetite * asset.upside
            if asset.position is not None:
                safe = asset.points - settings.risk_aversion * asset.spread
                over = safe - self.levels.waiver_of(asset.position)
                if over > 0:
                    needed = chance_needed(self._expected_out.get(asset.position, 0.0), depth)
                    worth += needed * over
            total += worth
            if record is not None:
                record[0][asset.player_id] = Place(Role.BENCH, worth, depth=depth + 1)
        return total

    def _with_few_picks(
        self, assets: Sequence[Asset], scored: Sequence[tuple[float, int]], picks: int
    ) -> list[int]:
        """Per starting slot, what makes the lineup worth most when the team has only
        ``picks`` picks left: a player (his index in ``assets``), a pick (``_PICK``,
        worth the slot's replacement level) or the waiver wire (``_WAIVER``).

        It is an assignment problem: slots on one side; on the other the players, one
        token per pick, and one waiver token per slot. Exact ties go to the waiver
        wire before a player (he must beat it to start), to a player before a pick,
        and to the narrower slot for a player or a pick.
        """
        slots = self._slots
        # Only the best few at each position can start: as many as slots take them.
        room = {position: len(taking) for position, taking in self._slots_for.items()}
        able: list[tuple[float, int]] = []
        for score, n in scored:
            position = _position(assets[n])
            if room[position] > 0:
                room[position] -= 1
                able.append((score, n))
        picks = min(picks, len(slots))
        worth = np.full((len(slots), len(able) + picks + len(slots)), -np.inf)
        for column, (score, n) in enumerate(able):
            for slot_no in self._slots_for[_position(assets[n])]:
                worth[slot_no, column] = score + _TIE * (1.0 - slot_no / (2 * len(slots)))
        for slot_no, slot in enumerate(slots):
            narrow = 1.0 - slot_no / len(slots)
            worth[slot_no, len(able) : len(able) + picks] = slot.fallback + 0.4 * _TIE * narrow
            worth[slot_no, len(able) + picks + slot_no] = slot.waiver + 2 * _TIE
        rows, columns = linear_sum_assignment(worth, maximize=True)
        plan = [_WAIVER] * len(slots)
        for slot_no, column in zip(rows.tolist(), columns.tolist(), strict=True):
            if column < len(able):
                plan[slot_no] = able[column][1]
            elif column < len(able) + picks:
                plan[slot_no] = _PICK
        return plan
