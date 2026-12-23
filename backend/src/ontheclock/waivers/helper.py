"""The waiver helper's first engine: rank add/drop moves by how much they raise the
roster's value over the weeks ahead, and bid for them in FAAB leagues.

**Roster value.** The expected points of the best lineup the roster can field, summed
over this week and the next ``horizon - 1`` weeks, each later week weighed by
``discount`` (later weeks are less certain, and there will be other chances to fix
them). Expected points come from :meth:`Knowledge.outlook`: only what was known when
the week is decided.

**Moves.** Every pair of one of the best free agents at each position and a player to
drop (any of the roster, only when it is full) is tried; the best pair whose gain clears
the floor (:meth:`Helper.floor`: ``min_gain``, less when fewer weeks than ``horizon`` are
left, except for a defense) is claimed, then the next best on the new roster, up to ``max_moves``.
The drop is chosen by the same number, so a player back from injury or covering a bye
is kept when he is worth more than the add. A player we can't value is never the
drop, and a move over the league's position limit is paired with a drop at the added
player's position when that still clears the floor (:mod:`ontheclock.waivers.rules`).

**Equal gains.** Bench players who would not start in the horizon all cost nothing to
drop, so ties are common. The one dropped is the one worth least to hold: what he adds,
over all the weeks in ``view.remaining``, above the ``WIRE_DEPTH`` best free agents at
his position in the weeks he plays (:class:`_Hold`). Player ids decide only when that
ties too. This removes an arbitrary choice; a gain in points is not proven
(docs/WAIVERS.md).

**Bids.** ``dollars_per_point`` dollars per point of roster value gained per $100 of
the league's full budget (a $1,000 league bids ten times what a $100 league does), at
most ``max_share`` of the budget left. Scaling by the budget is a units fix, not a
proven points gain (docs/WAIVERS.md, "The helper").
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations

from ontheclock.domain.enums import Position
from ontheclock.waivers.replay import Claim, SeatView, best_lineup
from ontheclock.waivers.rules import droppable, over_limit
from ontheclock.waivers.strategies import top_free

TIE = 1e-9
"""Gains this close are equal: the difference is rounding in the sum."""
WIRE_DEPTH = 3
"""Free agents at a position averaged as what could be had instead of holding a player."""
UNCORRECTED_MIN_GAIN = 10.0
"""The floor on a platform's season projections (ESPN leagues, and a Sleeper league whose
weekly stats can't be read). The lower default :attr:`Helper.min_gain` was measured with
the fitted estimate and its kicker and defense correction, which those numbers don't get."""


@dataclass(frozen=True)
class Helper:
    name: str = "helper"
    horizon: int = 4
    discount: float = 0.85
    min_gain: float = 6.0
    """Points of roster value a move must add over a full horizon (:meth:`floor` shrinks
    it near the season's end). 6 passed on made-up leagues together with the kicker and
    defense correction, after it was 10 (docs/WAIVERS.md, "The floor's level"). It is not
    proven, and issue #646 checks it on 2027."""
    max_moves: int = 2
    candidates_per_position: int = 4
    dollars_per_point: float = 1.0
    """Per $100 of the league's full FAAB budget."""
    max_share: float = 0.5
    hold_ties: bool = True
    """``False``: among equal gains the player id decides whom to drop, as before the
    hold value (kept to measure it)."""
    strict: frozenset[str] = frozenset()
    """Players whose numbers can't carry the lower floor: a move for one of them needs
    :data:`UNCORRECTED_MIN_GAIN` (an ESPN league's kickers and defenses without a
    corrected value, :mod:`ontheclock.waivers.espn_form`)."""

    def __post_init__(self) -> None:
        if self.horizon < 1 or self.max_moves < 0 or self.candidates_per_position < 1:
            raise ValueError("horizon and candidates must be at least 1, max_moves at least 0")
        if not 0 < self.discount <= 1 or not 0 <= self.max_share <= 1:
            raise ValueError("discount must be in (0, 1] and max_share in [0, 1]")
        if self.dollars_per_point < 0:
            raise ValueError("dollars_per_point must be at least 0")

    def floor(self, view: SeatView, add: str) -> float:
        """The points a move for ``add`` must bring with the weeks this view has left:
        ``min_gain`` for a full horizon, and the same per week counted when fewer are
        left. A gain sums only the weeks left, so a fixed floor asks three times as much
        of a move in the final week and silences the helper in the fantasy playoffs
        (docs/WAIVERS.md).

        A defense always needs the full ``min_gain``: which one to play for a week is the
        betting-line pick's question (:mod:`ontheclock.waivers.matchup`), which answers it
        better and is hidden when a move here shares a player with it. With no week left
        the floor stays ``min_gain`` too, so a move that gains nothing is never claimed."""
        least = max(self.min_gain, UNCORRECTED_MIN_GAIN) if add in self.strict else self.min_gain
        left = len(view.remaining)
        if not 0 < left < self.horizon or view.positions.get(add) is Position.DEF:
            return least
        counted = sum(self.discount**i for i in range(left))
        return least * counted / sum(self.discount**i for i in range(self.horizon))

    def claims(self, view: SeatView) -> Sequence[Claim]:
        weeks = view.remaining[: self.horizon]
        worth = _Worth(view, weeks, self.discount)
        hold = _Hold(view)
        roster = set(view.roster)
        free = set(top_free(view, self.candidates_per_position)) | set(view.played)
        budget = view.budget
        floors = {p: self.floor(view, p) for p in free}
        stashed: set[str] = set()
        out: list[Claim] = []
        for _ in range(self.max_moves):
            best = self._best_move(view, roster, free, worth, hold, floors, stashed)
            if best is None:
                break
            gain, add, drop = best
            bid = self._bid(gain, budget, view.budget_total)
            to_ir = None if drop else self._stash_for(view, roster, stashed)
            out.append(Claim(add, drop, bid, gain, to_ir))
            if to_ir is not None:
                stashed.add(to_ir)
            roster.add(add)
            roster.discard(drop or "")
            free.discard(add)
            if budget is not None:
                budget -= bid
        return out

    def add_value(self, view: SeatView, add: str) -> tuple[float, str | None]:
        """What adding one given free agent is worth to this roster, with the best
        drop for him: ``(gain, drop)`` (no drop when :meth:`ir_room` can make the space
        instead). The gain may be below :meth:`floor`, or below 0
        when every drop costs more than he brings (a trending player who doesn't fit)."""
        worth = _Worth(view, view.remaining[: self.horizon], self.discount)
        best = self._best_move(
            view, set(view.roster), {add}, worth, _Hold(view), {add: float("-inf")}, set()
        )
        if best is None:  # a full roster with nobody who may be dropped
            return 0.0, None
        return best[0], best[2]

    def ir_room(self, view: SeatView) -> str | None:
        """Who would go to IR to make room for one add to this roster; ``None`` when
        there is room already or nobody may go."""
        return self._stash_for(view, set(view.roster), set())

    def roster_value(self, view: SeatView, roster: Iterable[str]) -> float:
        """The expected points of the best lineup this roster can field, summed over
        the helper's horizon and discounted as for a move."""
        return _Worth(view, view.remaining[: self.horizon], self.discount).value(roster)

    def cheapest_drop(self, view: SeatView, roster: Iterable[str]) -> str | None:
        """The player this roster misses least over the weeks ahead, of those who may
        be dropped; ``None`` when nobody may."""
        weeks = view.remaining[: self.horizon]
        worth = _Worth(view, weeks, self.discount)
        held = set(roster)
        base = worth.value(held)
        cost = {
            p: base - worth.value(held - {p}) for p in held - set(view.locked) if droppable(view, p)
        }
        if not cost:
            return None
        # Bench players often cost the lineup nothing: then the one worth least to
        # hold, as for a move, so a star who is out for these weeks isn't the cut.
        least, hold = min(cost.values()), _Hold(view)
        return min((p for p in cost if cost[p] <= least + TIE), key=lambda p: (hold.of(p), p))

    def _stash_for(self, view: SeatView, roster: set[str], stashed: set[str]) -> str | None:
        """Who goes to IR to make room for an add, when the roster is full."""
        if len(roster) - len(stashed) < view.roster_cap:
            return None
        return next((p for p in view.stash if p in roster and p not in stashed), None)

    def _best_move(
        self,
        view: SeatView,
        roster: set[str],
        free: set[str],
        worth: _Worth,
        hold: _Hold,
        floors: Mapping[str, float],
        stashed: set[str],
    ) -> tuple[float, str, str | None] | None:
        """``floors``: what a move for each of ``free`` must gain. ``stashed``: players of
        ``roster`` already moved to IR: still the team's (and worth their later weeks),
        but taking no spot and not offered as a drop."""
        base = worth.value(roster)
        best = self._best_pair(view, roster, free, worth, hold, floors, stashed, base)
        if best is None:
            return None
        # Who is in IR, or goes there for this add, no longer counts against a limit.
        to_ir = None if best[2] else self._stash_for(view, roster, stashed)
        counted = roster - stashed - {to_ir or ""}
        if over_limit(view, counted, best[1], best[2]) is None:
            return best
        return self._same_position(view, roster, stashed, best[1], worth, hold, base) or best

    def _best_pair(
        self,
        view: SeatView,
        roster: set[str],
        free: set[str],
        worth: _Worth,
        hold: _Hold,
        floors: Mapping[str, float],
        stashed: set[str],
        base: float,
    ) -> tuple[float, str, str | None] | None:
        """The best add and drop, position limits aside."""
        spot = len(roster) - len(stashed) < view.roster_cap
        if spot or self._stash_for(view, roster, stashed) is not None:
            best: tuple[float, str, str | None] | None = None
            for add in sorted(free):
                gain = worth.value(roster | {add}) - base
                if gain >= floors[add] and (best is None or gain > best[0]):
                    best = (gain, add, None)
            return best
        drops = [p for p in sorted(roster - stashed - set(view.locked)) if droppable(view, p)]
        moves: list[tuple[float, str, str]] = []
        for add in sorted(free):
            everyone = roster | {add}
            full, starters = worth.value_and_starters(everyone)
            if full - base < floors[add] - TIE:  # dropping someone can't add to it
                continue
            for drop in drops:
                # Without a player who starts in no week, the lineups are the same.
                value = worth.value(everyone - {drop}) if drop in starters else full
                gain = value - base
                if gain >= floors[add]:
                    moves.append((gain, add, drop))
        if not moves:
            return None
        top = max(gain for gain, _, _ in moves)
        # Among equal gains: drop who is worth least to hold, then add who is worth most.
        return min(
            (m for m in moves if m[0] >= top - TIE),
            key=(
                (lambda m: (hold.of(m[2]), tuple(-v for v in hold.of(m[1])), m[1], m[2]))
                if self.hold_ties
                else (lambda m: (m[1], m[2]))
            ),
        )

    def _same_position(
        self,
        view: SeatView,
        roster: set[str],
        stashed: set[str],
        add: str,
        worth: _Worth,
        hold: _Hold,
        base: float,
    ) -> tuple[float, str, str] | None:
        """The best drop at ``add``'s own position, if that move still clears the floor;
        among equal gains, the one worth least to hold."""
        position = view.positions.get(add)
        moves = [
            (worth.value((roster | {add}) - {drop}) - base, add, drop)
            for drop in sorted(roster - stashed - set(view.locked) - view.frozen)
            if view.positions.get(drop) is position
        ]
        floor = self.floor(view, add)
        moves = [m for m in moves if m[0] >= floor]
        if not moves:
            return None
        top = max(gain for gain, _, _ in moves)
        return min((m for m in moves if m[0] >= top - TIE), key=lambda m: (hold.of(m[2]), m[2]))

    def depends_on(self, view: SeatView, claims: Sequence[Claim]) -> list[tuple[int, ...]]:
        """For each claim, the positions of the claims above it that it only makes sense
        after (issue #941). Each claim is valued on the roster the ones above it leave;
        here it is valued on today's roster too, by the same number and floor. One that
        still clears its floor alone has ``()``. Otherwise the fewest earlier claims whose
        being done first make it clear (the earliest ones when sizes tie: when either of
        two quarterbacks would do, the first is named); if none do, all of them.
        Never changes the claims, their order, points or bids."""
        worth = _Worth(view, view.remaining[: self.horizon], self.discount)
        start = frozenset(view.roster)
        out: list[tuple[int, ...]] = [()] * len(claims)
        for i in range(1, len(claims)):
            if self._holds(view, worth, start, claims[i]):
                continue
            out[i] = tuple(range(i))
            for size in range(1, i):
                found = next(
                    (
                        subset
                        for subset in combinations(range(i), size)
                        if self._holds(
                            view, worth, _after(start, [claims[j] for j in subset]), claims[i]
                        )
                    ),
                    None,
                )
                if found is not None:
                    out[i] = found
                    break
        return out

    def _holds(self, view: SeatView, worth: _Worth, roster: frozenset[str], claim: Claim) -> bool:
        """Whether ``claim`` on its own, on ``roster``, still gains its floor."""
        if claim.add in roster or (claim.drop is not None and claim.drop not in roster):
            return False
        gain = worth.value((roster | {claim.add}) - {claim.drop or ""}) - worth.value(roster)
        return gain >= self.floor(view, claim.add) - TIE

    def _bid(self, gain: float, budget: int | None, total: int | None = None) -> int:
        """``budget``: dollars left (caps the bid). ``total``: the league's full budget
        (sets the scale); missing or not above 0 counts as $100."""
        if budget is None or budget <= 0:
            return 0
        scale = total / 100 if total is not None and total > 0 else 1.0
        dollars = round(gain * self.dollars_per_point * scale)
        return max(0, min(dollars, int(budget * self.max_share)))


def _after(roster: frozenset[str], claims: Sequence[Claim]) -> frozenset[str]:
    """``roster`` once ``claims`` are done in order."""
    held = set(roster)
    for claim in claims:
        held.add(claim.add)
        held.discard(claim.drop or "")
    return frozenset(held)


class _Worth:
    """Roster values for one decision, with each player's weekly outlook read once."""

    def __init__(self, view: SeatView, weeks: Sequence[int], discount: float) -> None:
        self._view = view
        self._weeks = weeks
        self._weights = [discount**i for i in range(len(weeks))]
        self._outlook: dict[str, list[float]] = {}

    def _of(self, player: str) -> list[float]:
        if player not in self._outlook:
            k = self._view.knowledge
            self._outlook[player] = [k.outlook(player, w, self._view.week) for w in self._weeks]
        return self._outlook[player]

    def value(self, roster: Iterable[str]) -> float:
        return self.value_and_starters(roster)[0]

    def value_and_starters(self, roster: Iterable[str]) -> tuple[float, set[str]]:
        """The value, and everyone who starts in at least one of the weeks."""
        players = sorted(roster)
        total = 0.0
        view = self._view
        used: set[str] = set()
        for i, weight in enumerate(self._weights):
            week_worth = {p: self._of(p)[i] for p in players}
            # This week a locked starter's slot is taken. His own points are the same
            # whatever else is done, so they are left out of every value alike.
            now = self._weeks[i] == view.week and view.locked
            seats = view.open_seats() if now else view.seats
            able = [p for p in players if p not in view.locked] if now else players
            starters = best_lineup(seats, able, view.positions, week_worth)
            total += weight * sum(week_worth[p] for p in starters)
            used.update(starters)
        return total, used


class _Hold:
    """What each player is worth to hold, for one decision, as a pair to compare.

    First, what he adds above a free agent in the weeks he plays: his expected points
    over every week left, times the share of his per-game score that is above the free
    agents' (0 when he scores no more than they do). A week he misses doesn't count
    against him, since someone else plays then, so a hurt star isn't taken for worthless.

    Second, for those level on the first (mostly at 0): his points over those weeks less
    the free agents' points over the same weeks."""

    def __init__(self, view: SeatView) -> None:
        self._view = view
        self._wire: dict[Position, tuple[float, float]] | None = None
        self._points: dict[str, float] = {}

    def of(self, player: str) -> tuple[float, float]:
        position = self._view.positions.get(player)
        wire_total, wire_per_game = (
            (0.0, 0.0) if position is None else self._free_agents().get(position, (0.0, 0.0))
        )
        total, per_game = self._total(player), self._per_game(player)
        above = total * (1 - wire_per_game / per_game) if per_game > wire_per_game else 0.0
        return above, total - wire_total

    def _per_game(self, player: str) -> float:
        return self._view.knowledge.per_game(player, self._view.week)

    def _total(self, player: str) -> float:
        if player not in self._points:
            k, now = self._view.knowledge, self._view.week
            self._points[player] = sum(k.outlook(player, w, now) for w in self._view.remaining)
        return self._points[player]

    def _free_agents(self) -> dict[Position, tuple[float, float]]:
        """The mean points over the weeks left, and per game, of each position's
        ``WIRE_DEPTH`` best free agents (by the points over the weeks left)."""
        if self._wire is None:
            found: dict[Position, list[tuple[float, float]]] = {}
            for player in sorted(self._view.free):
                position = self._view.positions.get(player)
                if position is not None:
                    pair = (self._total(player), self._per_game(player))
                    found.setdefault(position, []).append(pair)
            self._wire = {}
            for position, pairs in found.items():
                best = sorted(pairs, reverse=True)[:WIRE_DEPTH]
                self._wire[position] = (
                    sum(t for t, _ in best) / len(best),
                    sum(g for _, g in best) / len(best),
                )
        return self._wire
