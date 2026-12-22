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
  out becomes a starter. And he counts for the chance that his season ends above
  the starter he would have to beat, as far as the waiver wire would not have had a
  starter anyway (``ReplacementLevels.wire_access``): a deep running back is worth
  his chance, a spare kicker or defense next to nothing, by the same sum.
* A roster has only so many bench spots; the players past that number who are worth
  least count for nothing, because they will be let go to seat the starters the
  lineup still needs.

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
from dataclasses import dataclass, field
from enum import StrEnum

import numpy as np
from scipy.optimize import linear_sum_assignment

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.valuation.replacement import ReplacementLevels, expected_over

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


ABSENCE: Mapping[Position, float] = {
    Position.QB: 0.22,
    Position.RB: 0.18,
    Position.WR: 0.24,
    Position.TE: 0.26,
    Position.K: 0.18,
    Position.DEF: 0.06,
}
"""The share of a fantasy season a starter misses, by position: one bye week in
seventeen, plus the games the players projected to start in a ten-team league missed
in 2024 and 2025 (quarterbacks 0.16, backs 0.12, receivers 0.18, tight ends 0.20,
kickers 0.12; a defense never misses a game).

A measurement the live advice does not use. Replayed on 247 real 2025 drafts, the
advice with this table scored below the advice with one rate for every position
(``TeamSettings.absence_rate``) however the season was scored: the table makes
quarterback, receiver and tight end backups worth more and their starters less, and
teams ended with more of those backups and weaker starters. A season projection
already expects some games missed, which may be why counting them again in full
costs points."""


LEAD_KEPT: Mapping[Position, float] = {Position.K: 0.55}
"""How much of a projected lead showed up in the results, where it was less than all
of it. Measured on 2024 and 2025: across the players projected inside two and a half
times a ten-team league's starters, the slope of actual points on projected points
(both centred per season, results scaled to the projections' level) was 1.23 for
quarterbacks, 1.20 for backs, 1.11 for receivers, 0.99 for tight ends, 1.14 for
defenses and 0.55 for kickers. A slope of 1 or more means a projected lead held in
full; only the kickers' did not. Fifty kicker-seasons: the 90% range is -0.66 to
1.56, so this is the best single figure, not a firm one.

A measurement the live advice does not use. Replayed on 247 real 2025 drafts, a
kicker valued at 0.55 of his lead was taken later and was a weaker one: the kicker
slot scored about 20 points less over the season, and the advice as a whole did
better counting every lead in full."""


@dataclass(frozen=True)
class TeamSettings:
    risk_aversion: float = 0.5
    """Points given up per point of spread (the same factor as the value board's)."""
    upside_appetite: float = 0.3
    """Points gained per point of upside, for a starter."""
    bench_upside_appetite: float = 0.5
    """The same for a bench player. Higher: a backup is kept for what he might become."""
    absence_rate: float = 0.15
    """The share of the season a starter is expected to miss (injury and bye week),
    at a position :attr:`absence` does not list."""
    absence: Mapping[Position, float] = field(default_factory=dict)
    """The same per position, where it is known. The live advice passes the measured
    table (:data:`ABSENCE`)."""
    lead_kept: Mapping[Position, float] = field(default_factory=dict)
    """Per position, the share of a projected lead over the replacement level that a
    starter is counted for (1 where not listed). The live advice passes the measured
    table (:data:`LEAD_KEPT`)."""
    breakout_capture: float = 0.3
    """How much of a bench player's chance to outscore a starter a team can act on:
    it finds out as the season goes, not before it. A judgement, to be tuned by
    backtesting."""

    count_wire: bool = True
    """Whether a bench player counts only as far as the wire would not have supplied
    the same (the levels' ``wire_access``). Off, a backup's cover counts in full."""

    def __post_init__(self) -> None:
        for name in ("risk_aversion", "upside_appetite", "bench_upside_appetite"):
            number = getattr(self, name)
            if not math.isfinite(number) or number < 0:
                raise ValueError(f"{name} must be a number >= 0")
        if not 0 <= self.absence_rate <= 1:
            raise ValueError("absence_rate must be between 0 and 1")
        if any(not 0 <= rate <= 1 for rate in self.absence.values()):  # (also refuses NaN)
            raise ValueError("absence must be between 0 and 1 at every position")
        if any(not 0 <= kept <= 1 for kept in self.lead_kept.values()):
            raise ValueError("lead_kept must be between 0 and 1 at every position")
        if not 0 <= self.breakout_capture <= 1:
            raise ValueError("breakout_capture must be between 0 and 1")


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
        self._bench_spots = max(0, roster.slots.get(RosterSlot.BENCH, 0))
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
            position: slots * self.settings.absence.get(position, self.settings.absence_rate)
            for position, slots in covered.items()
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
        # Best first, by what each would count as a starter; ties go by player id, so
        # that a set of players is worth the same in whatever order it is given.
        scored = sorted(
            (
                (
                    self._kept(
                        asset.position,
                        asset.points
                        - settings.risk_aversion * asset.spread
                        + settings.upside_appetite * asset.upside,
                    ),
                    n,
                )
                for n, asset in enumerate(assets)
                if asset.position is not None
            ),
            key=lambda pair: (-pair[0], assets[pair[1]].player_id, pair[1]),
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
        # What a bench player has to beat to start: what a slot he could fill counts
        # for now. A slot can be bettered by one breakout only, so each bench player in
        # turn aims at the weakest such slot that no bench player before him aims at.
        bars: list[tuple[float, int]] = []
        if self.levels.spread:
            for slot_no, holder in enumerate(owner):
                slot = slots[slot_no]
                if holder is not None and holder >= 0:
                    counts = score_of[holder]
                else:
                    counts = slot.fallback if slot_no in picked else slot.waiver
                bars.append((counts, slot_no))
            bars.sort()
        aimed_at: set[int] = set()
        # Everyone else is on the bench, deepest last at each position.
        ahead: dict[Position | None, int] = {}
        bench = sorted(
            (n for n in range(len(assets)) if n not in starting),
            key=lambda n: (
                -(assets[n].points - settings.risk_aversion * assets[n].spread),
                assets[n].player_id,
                n,
            ),
        )
        benched: list[tuple[float, int, int]] = []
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
                    # (As far as the wire would not have had a starter that week.)
                    worth += needed * over * self.scarce(asset.position)
                for bar, slot_no in bars:
                    if slot_no not in aimed_at and asset.position in slots[slot_no].eligible:
                        aimed_at.add(slot_no)
                        worth += self._breakout(asset, bar)
                        break
            benched.append((worth, n, depth + 1))
        # A roster has only so many bench spots (the league's, or more if the team is
        # to end with more players than that). Players past that number will be let go
        # to make room for the starters the lineup still needs, from a pick or from the
        # wire, so the ones worth least count for nothing.
        surplus = len(benched) - max(self._bench_spots, spots - len(slots))
        let_go = (
            {
                n
                for _, n, _ in sorted(
                    benched, key=lambda one: (one[0], assets[one[1]].player_id, -one[1])
                )[:surplus]
            }
            if surplus > 0
            else set()
        )
        for worth, n, place in benched:
            if n in let_go:
                worth = 0.0
            total += worth
            if record is not None:
                record[0][assets[n].player_id] = Place(Role.BENCH, worth, depth=place)
        return total

    def _kept(self, position: Position, score: float) -> float:
        """A starter's score with only as much of his lead over the replacement level
        as projected leads at his position have held (``TeamSettings.lead_kept``)."""
        kept = self.settings.lead_kept.get(position, 1.0)
        level = self.levels.of(position)
        return score if kept == 1.0 or score <= level else level + kept * (score - level)

    def expected_out(self, position: Position) -> float:
        """How many of the starters a backup at ``position`` could stand in for are out
        in an average week."""
        return self._expected_out.get(position, 0.0)

    def scarce(self, position: Position) -> float:
        """The share of a position's surprise starters that the wire will not hold
        (1 when the levels say nothing about the wire)."""
        if not self.settings.count_wire:
            return 1.0
        return max(0.0, 1.0 - self.levels.wire_access.get(position, 0.0))

    def _breakout(self, asset: Asset, bar: float) -> float:
        """What a bench player is worth for the chance that his season ends above
        ``bar``, what the starter he would have to beat counts for: the expected amount
        by which it does, as far as a team can act on it, and only as far as the wire
        would not have supplied a starter anyway. Zero when the levels carry no outcome
        spread."""
        position = _position(asset)
        share = self.levels.spread.get(position)
        if share is None:
            return 0.0
        scarce = self.scarce(position)
        if scarce <= 0:
            return 0.0
        chance = expected_over(asset.points, share * abs(asset.points), bar)
        return self.settings.breakout_capture * scarce * chance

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
