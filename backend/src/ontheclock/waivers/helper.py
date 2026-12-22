"""The waiver helper's first engine: rank add/drop moves by how much they raise the
roster's value over the weeks ahead, and bid for them in FAAB leagues.

**Roster value.** The expected points of the best lineup the roster can field, summed
over this week and the next ``horizon - 1`` weeks, each later week weighed by
``discount`` (later weeks are less certain, and there will be other chances to fix
them). Expected points come from :meth:`Knowledge.outlook`: only what was known when
the week is decided.

**Moves.** Every pair of one of the best free agents at each position and a player to
drop (only when the roster is full) is tried; the best pair whose gain clears
``min_gain`` is claimed, then the next best on the new roster, up to ``max_moves``.
The drop is chosen by the same number, so a player back from injury or covering a bye
is kept when he is worth more than the add. A player we can't value is never the
drop, and a move over the league's position limit is paired with a drop at the added
player's position when that still clears ``min_gain`` (:mod:`ontheclock.waivers.rules`).

**Bids.** ``dollars_per_point`` dollars per point of roster value gained per $100 of
the league's full budget (a $1,000 league bids ten times what a $100 league does), at
most ``max_share`` of the budget left. Scaling by the budget is a units fix, not a
proven points gain (docs/WAIVERS.md, "The helper").
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ontheclock.waivers.replay import Claim, SeatView, best_lineup
from ontheclock.waivers.rules import droppable, over_limit, position_of
from ontheclock.waivers.strategies import top_free


@dataclass(frozen=True)
class Helper:
    name: str = "helper"
    horizon: int = 4
    discount: float = 0.85
    min_gain: float = 10.0
    """Points of roster value (over the horizon) a move must add. Tuned on the first
    real crawl's tune leagues (docs/WAIVERS.md): moves the helper expected to add 2-10
    points lost points once played, and a floor of 10 beat 2, 5 and 20 in both news
    modes."""
    max_moves: int = 2
    candidates_per_position: int = 4
    drops_tried: int = 4
    dollars_per_point: float = 1.0
    """Per $100 of the league's full FAAB budget."""
    max_share: float = 0.5

    def __post_init__(self) -> None:
        if self.horizon < 1 or self.max_moves < 0 or self.candidates_per_position < 1:
            raise ValueError("horizon and candidates must be at least 1, max_moves at least 0")
        if not 0 < self.discount <= 1 or not 0 <= self.max_share <= 1:
            raise ValueError("discount must be in (0, 1] and max_share in [0, 1]")
        if self.dollars_per_point < 0:
            raise ValueError("dollars_per_point must be at least 0")

    def claims(self, view: SeatView) -> Sequence[Claim]:
        weeks = view.remaining[: self.horizon]
        worth = _Worth(view, weeks, self.discount)
        roster = set(view.roster)
        free = set(top_free(view, self.candidates_per_position))
        budget = view.budget
        stashed: set[str] = set()
        out: list[Claim] = []
        for _ in range(self.max_moves):
            best = self._best_move(view, roster, free, worth, self.min_gain, stashed)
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
        instead). The gain may be below ``min_gain``, or below 0
        when every drop costs more than he brings (a trending player who doesn't fit)."""
        worth = _Worth(view, view.remaining[: self.horizon], self.discount)
        best = self._best_move(view, set(view.roster), {add}, worth, float("-inf"), set())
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

        def cost(p: str) -> tuple[float, float, str]:
            # Bench players often cost the lineup nothing: then the one projected least.
            ahead = sum(view.knowledge.outlook(p, w, view.week) for w in weeks)
            return base - worth.value(held - {p}), ahead, p

        return min((p for p in held if droppable(view, p)), key=cost, default=None)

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
        min_gain: float,
        stashed: set[str],
    ) -> tuple[float, str, str | None] | None:
        """``stashed``: players of ``roster`` already moved to IR: still the team's (and
        worth their later weeks), but taking no spot and not offered as a drop."""
        base = worth.value(roster)
        drops: list[str | None] = [None]
        full = len(roster) - len(stashed) >= view.roster_cap
        if full and self._stash_for(view, roster, stashed) is None:
            # Only the players the roster misses least are offered as drops.
            held = roster - stashed
            cost = {p: base - worth.value(roster - {p}) for p in held if droppable(view, p)}
            drops = list(sorted(cost, key=lambda p: (cost[p], p))[: self.drops_tried])
        best: tuple[float, str, str | None] | None = None
        for add in sorted(free):
            for drop in drops:
                trial = (roster | {add}) - ({drop} if drop else set())
                gain = worth.value(trial) - base
                if gain >= min_gain and (best is None or gain > best[0]):
                    best = (gain, add, drop)
        if best is None:
            return None
        # Who is in IR, or goes there for this add, no longer counts against a limit.
        to_ir = None if best[2] else self._stash_for(view, roster, stashed)
        counted = roster - stashed - {to_ir or ""}
        if over_limit(view, counted, best[1], best[2]) is None:
            return best
        return self._same_position(view, roster, stashed, best[1], worth, base) or best

    def _same_position(
        self,
        view: SeatView,
        roster: set[str],
        stashed: set[str],
        add: str,
        worth: _Worth,
        base: float,
    ) -> tuple[float, str, str] | None:
        """The best drop at ``add``'s own position, if that move still clears the floor."""
        position = position_of(view, add)
        best: tuple[float, str, str] | None = None
        for drop in sorted(roster - stashed):
            if position_of(view, drop) is not position or not droppable(view, drop):
                continue
            gain = worth.value((roster | {add}) - {drop}) - base
            if gain >= self.min_gain and (best is None or gain > best[0]):
                best = (gain, add, drop)
        return best

    def _bid(self, gain: float, budget: int | None, total: int | None = None) -> int:
        """``budget``: dollars left (caps the bid). ``total``: the league's full budget
        (sets the scale); missing or not above 0 counts as $100."""
        if budget is None or budget <= 0:
            return 0
        scale = total / 100 if total is not None and total > 0 else 1.0
        dollars = round(gain * self.dollars_per_point * scale)
        return max(0, min(dollars, int(budget * self.max_share)))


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
        players = sorted(roster)
        total = 0.0
        for i, weight in enumerate(self._weights):
            week_worth = {p: self._of(p)[i] for p in players}
            starters = best_lineup(self._view.seats, players, self._view.positions, week_worth)
            total += weight * sum(week_worth[p] for p in starters)
        return total
