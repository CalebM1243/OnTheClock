"""``TeamModel._fill`` as it was before it was made faster (issue 455), kept as the
reference the fast one is compared with. Do not tidy or "improve" it."""

from __future__ import annotations

from collections.abc import Sequence

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.recommend.team import (
    _PICK,
    MAX_ROSTER,
    Asset,
    Place,
    Role,
    TeamModel,
    _position,
    chance_needed,
)


class ReferenceTeamModel(TeamModel):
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
