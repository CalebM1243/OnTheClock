"""Draft state for prediction, for many simulated drafts at once.

:class:`DraftSpec` is what doesn't change during a draft: team count, pick order and
lineup. :class:`BatchState` is what does, kept as NumPy arrays with one row per
simulated run, so the Monte Carlo simulator advances 10,000 drafts with one array
operation per pick. Training uses the same class with a single run, replaying real
picks, so the features a model is fitted on are computed by exactly the code that
computes them in a live simulation.

Teams are indexed 0..teams-1 by original draft slot (board column).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ontheclock.domain.draft_order import position_of_pick
from ontheclock.domain.enums import DraftType, Position, RosterSlot
from ontheclock.prediction.universe import OTHER, POSITION_GROUPS, G, group_of

RECENT_WINDOW = 12
"""League-wide picks remembered for position-run features."""

EXTRA_ROSTER = 4
"""Room in :attr:`BatchState.roster` past the draft's rounds, for kept players whose
slot is not one of the team's picks. A player past it is left off the list (only the
stack offsets read it, see :mod:`ontheclock.prediction.stacks`)."""

NO_LIMIT = int(np.iinfo(np.int64).max)
"""A position group without a limit, in :attr:`DraftSpec.limits`."""

_DEDICATED: dict[RosterSlot, int] = {
    RosterSlot.QB: 0,
    RosterSlot.RB: 1,
    RosterSlot.WR: 2,
    RosterSlot.TE: 3,
    RosterSlot.K: 4,
    RosterSlot.DEF: 5,
    RosterSlot.DL: G - 1,
    RosterSlot.LB: G - 1,
    RosterSlot.DB: G - 1,
}


def _flex_mask(slot: RosterSlot) -> NDArray[np.bool_]:
    mask = np.zeros(G, dtype=bool)
    for position in slot.eligible:
        mask[group_of(position)] = True
    return mask


@dataclass(frozen=True)
class DraftSpec:
    teams: int
    rounds: int
    order: NDArray[np.int64]
    """Team index (0-based) that owns each overall pick; ``order[pick_no - 1]``."""
    dedicated: NDArray[np.int64]
    """Starting slots that take only one position group, per group."""
    flex: tuple[tuple[int, NDArray[np.bool_]], ...]
    """(count, eligible groups) per flex slot type, narrowest first."""
    bench: int
    superflex: bool
    limits: NDArray[np.int64] | None = None
    """(G,) the most players of each position group one team may hold, where the
    platform's draft room refuses a pick past it (:data:`NO_LIMIT` for a group without
    one). ``None`` when the draft enforces no limits at all."""

    @property
    def total_picks(self) -> int:
        return self.teams * self.rounds

    @property
    def position_limits(self) -> dict[Position, int]:
        """:attr:`limits` by position (only the positions that have one)."""
        if self.limits is None:
            return {}
        return {
            position: int(self.limits[g])
            for g, position in enumerate(POSITION_GROUPS)
            if position is not None and self.limits[g] < NO_LIMIT
        }

    @classmethod
    def build(
        cls,
        *,
        teams: int,
        rounds: int,
        roster_slots: Mapping[RosterSlot, int],
        draft_type: DraftType = DraftType.SNAKE,
        reversal_round: int = 0,
        order: Sequence[int] | None = None,
        position_limits: Mapping[Position, int] | None = None,
    ) -> DraftSpec:
        """``order`` overrides the computed pick order (e.g. after traded picks); it
        lists the 0-based team for every overall pick. ``position_limits`` are the
        limits the draft room enforces (see :func:`limits_array`)."""
        if draft_type is DraftType.AUCTION:
            raise ValueError("auction drafts have no pick order to predict")
        total = teams * rounds
        if order is None:
            order = [
                position_of_pick(
                    n, teams=teams, draft_type=draft_type, reversal_round=reversal_round
                ).slot
                - 1
                for n in range(1, total + 1)
            ]
        order_arr = np.asarray(order, dtype=np.int64)
        if order_arr.shape != (total,) or order_arr.min() < 0 or order_arr.max() >= teams:
            raise ValueError("order must list a valid team for every pick")
        dedicated = np.zeros(G, dtype=np.int64)
        flex: list[tuple[int, NDArray[np.bool_]]] = []
        bench = 0
        for slot, count in roster_slots.items():
            if count <= 0:
                continue
            if slot is RosterSlot.BENCH:
                bench += count
            elif slot in _DEDICATED:
                dedicated[_DEDICATED[slot]] += count
            else:
                flex.append((count, _flex_mask(slot)))
        flex.sort(key=lambda item: int(item[1].sum()))
        superflex = any(mask[0] for _, mask in flex) or dedicated[0] > 1
        return cls(
            teams=teams,
            rounds=rounds,
            order=order_arr,
            dedicated=dedicated,
            flex=tuple(flex),
            bench=bench,
            superflex=bool(superflex),
            limits=limits_array(position_limits or {}),
        )


def limits_array(position_limits: Mapping[Position, int]) -> NDArray[np.int64] | None:
    """Position limits per position group, or ``None`` if there are none to apply.

    Only positions with a group of their own can be limited here. The defensive
    positions share one group with every unknown player, and drafts that use them are
    not predicted, so their limits are left out."""
    limits = np.full(G, NO_LIMIT, dtype=np.int64)
    for position, limit in position_limits.items():
        group = group_of(position)
        if group == OTHER:
            continue
        if limit < 1:
            raise ValueError(f"position limit for {position} must be at least 1")
        limits[group] = limit
    return limits if bool((limits < NO_LIMIT).any()) else None


def limits_kept(
    limits: NDArray[np.int64] | None, counts: NDArray[np.int64]
) -> NDArray[np.int64] | None:
    """``limits`` without the ones the draft itself has broken.

    ``counts`` is (teams, G): what each team has drafted so far (kept players are not
    counted, see :meth:`BatchState.open_to`). A
    team over a limit shows that the draft room is not holding teams to it (the
    commissioner made the pick, the setting changed after the draft, or the platform
    counts differently than we assume). A limit that has been broken once is not a hard
    rule, so it is dropped for every team instead of calling the next such pick
    impossible. Returns ``None`` when no limit is left."""
    if limits is None:
        return None
    broken = (np.asarray(counts) > limits).any(axis=0)
    if not broken.any():
        return limits
    kept = np.where(broken, NO_LIMIT, limits)
    return kept if bool((kept < NO_LIMIT).any()) else None


@dataclass(frozen=True)
class LineupNeed:
    open_dedicated: NDArray[np.int64]
    """(..., G) open starting slots only that group can fill."""
    open_flex: NDArray[np.int64]
    """(..., G) open flex slots that group could fill."""
    open_bench: NDArray[np.int64]
    """(...) open bench spots after starters overflow onto the bench."""


def lineup_need(spec: DraftSpec, counts: NDArray[np.int64]) -> LineupNeed:
    """Vectorized version of :func:`ontheclock.engine.lineup.fill_lineup` from counts.

    ``counts`` has shape (..., G). Dedicated slots fill first, then flex slots from the
    narrowest, then the bench.
    """
    counts = np.asarray(counts, dtype=np.int64)
    open_dedicated = np.maximum(spec.dedicated - counts, 0)
    over = np.maximum(counts - spec.dedicated, 0)
    open_flex = np.zeros_like(counts)
    for count, mask in spec.flex:
        remaining = np.full(counts.shape[:-1], count, dtype=np.int64)
        for g in np.flatnonzero(mask):
            take = np.minimum(over[..., g], remaining)
            over[..., g] -= take
            remaining -= take
        open_flex += remaining[..., None] * mask
    open_bench = np.maximum(spec.bench - over.sum(axis=-1), 0)
    return LineupNeed(open_dedicated, open_flex, open_bench)


class BatchState:
    """Mutable state of ``runs`` copies of one draft."""

    def __init__(self, spec: DraftSpec, universe_size: int, runs: int = 1) -> None:
        if runs < 1:
            raise ValueError("runs must be >= 1")
        self.spec = spec
        self.runs = runs
        self.size = universe_size
        teams = spec.teams
        self.available = np.ones((runs, universe_size), dtype=bool)
        self.counts = np.zeros((runs, teams, G), dtype=np.int64)
        self.kept = np.zeros((runs, teams, G), dtype=np.int64)
        """Players on each roster from before the draft (keepers), per position group.
        They are part of :attr:`counts` too."""
        self.own_picks = np.zeros((runs, teams), dtype=np.int64)
        self.last_group = np.full((runs, teams), -1, dtype=np.int64)
        self.run_length = np.zeros((runs, teams), dtype=np.int64)
        self.last_pick_of_group = np.full((runs, teams, G), -1, dtype=np.int64)
        self.recent = np.full((runs, RECENT_WINDOW), -1, dtype=np.int64)
        self.roster = np.full((runs, teams, spec.rounds + EXTRA_ROSTER), -1, dtype=np.int32)
        """Universe index of each player on each team, kept ones first, then picks in
        order (-1: an empty place, or a player outside the universe)."""
        self.roster_len = np.zeros((runs, teams), dtype=np.int32)
        self.picks_made = 0

    def copy(self, runs: int | None = None) -> BatchState:
        """A deep copy; with ``runs``, a single-run state is broadcast to that many runs."""
        new = BatchState.__new__(BatchState)
        new.spec = self.spec
        new.size = self.size
        new.picks_made = self.picks_made
        if runs is None:
            new.runs = self.runs
            for name in _ARRAYS:
                setattr(new, name, getattr(self, name).copy())
            return new
        if self.runs != 1:
            raise ValueError("only a single-run state can be broadcast")
        new.runs = runs
        for name in _ARRAYS:
            arr = getattr(self, name)
            setattr(new, name, np.repeat(arr, runs, axis=0))
        return new

    def apply(
        self, team: int, player: NDArray[np.int64] | int, group: NDArray[np.int64] | int
    ) -> None:
        """Record a pick by ``team`` in every run. ``player`` is the universe index per
        run (-1 for a player outside the universe); ``group`` the player's group."""
        rows = np.arange(self.runs)
        player_arr = np.broadcast_to(np.asarray(player, dtype=np.int64), (self.runs,))
        group_arr = np.broadcast_to(np.asarray(group, dtype=np.int64), (self.runs,))
        inside = player_arr >= 0
        self.available[rows[inside], player_arr[inside]] = False
        self.counts[rows, team, group_arr] += 1
        same = self.last_group[:, team] == group_arr
        self.run_length[:, team] = np.where(same, self.run_length[:, team] + 1, 1)
        self.last_group[:, team] = group_arr
        self.last_pick_of_group[rows, team, group_arr] = self.own_picks[:, team]
        self.own_picks[:, team] += 1
        self.recent[:, self.picks_made % RECENT_WINDOW] = group_arr
        self._add_to_roster(team, player_arr)
        self.picks_made += 1

    def _add_to_roster(self, team: int, player: NDArray[np.int64]) -> None:
        """Note ``player`` (per run, -1 for nobody known) on ``team``'s roster list."""
        place = self.roster_len[:, team]
        room = place < self.roster.shape[2]
        rows = np.flatnonzero(room)
        self.roster[rows, team, place[rows]] = player[rows]
        self.roster_len[rows, team] += 1

    def seed_roster(self, team: int, player: int, group: int) -> None:
        """Put a player on ``team`` before the draft (a keeper): they leave the pool and
        count toward the roster, but are not a pick, so streaks, pick counts and
        league-wide runs are untouched."""
        if player >= 0:
            self.available[:, player] = False
        self.counts[:, team, group] += 1
        self.kept[:, team, group] += 1
        self._add_to_roster(team, np.full(self.runs, player, dtype=np.int64))

    def open_to(self, team: int, groups: NDArray[np.int64]) -> NDArray[np.bool_]:
        """(runs, size) the players ``team`` may take now: still available, and not of
        a position the team is full at under the draft's limits. ``groups`` is each
        player's position group (:attr:`Universe.group`).

        Without limits this is :attr:`available` itself, not a copy. A run in which the
        limits leave the team nobody to take falls back to everyone available, so there
        is always a choice to make while players remain.

        Only players drafted count towards a limit, not kept ones. Whether a platform
        counts keepers is not verified, and closing a position to a team that may still
        draft there is the worse mistake: left open, the team merely keeps a small
        chance at a pick it can't make.

        A team's count goes by the position each pick was recorded with, while a player
        here is closed by the position the ADP table gives him. The two differ only for
        a player whose position changed between the table and the draft, which can
        close (or leave open) that one player wrongly."""
        limits = self.spec.limits
        if limits is None:
            return self.available
        drafted = self.counts[:, team, :] - self.kept[:, team, :]
        full = drafted >= limits  # (runs, G)
        if not full.any():
            return self.available
        allowed = self.available & ~full[:, groups]
        stuck = ~allowed.any(axis=1)
        if stuck.any():
            allowed[stuck] = self.available[stuck]
        return allowed

    def ranks(
        self, among: NDArray[np.bool_] | None = None, order: NDArray[np.int64] | None = None
    ) -> NDArray[np.int64]:
        """(runs, size) rank of each player among the available ones (1 = best ADP),
        or among ``among`` (the players a team may take, from :meth:`open_to`).
        ``order``: rank by this ordering of the players instead of by ADP (see
        :func:`ranks_among`). Meaningless for players outside that set."""
        return ranks_among(self.available if among is None else among, order)


def ranks_among(
    mask: NDArray[np.bool_], order: NDArray[np.int64] | None = None
) -> NDArray[np.int64]:
    """(runs, size) each player's rank among the players ``mask`` marks, counting from
    1 in index order (the universe is sorted by ADP), or in ``order``: a permutation
    of the indices, best first (:attr:`Universe.list_order`)."""
    if order is None:
        return np.cumsum(mask, axis=1, dtype=np.int64)
    ranks = np.empty(mask.shape, dtype=np.int64)
    ranks[:, order] = np.cumsum(mask[:, order], axis=1, dtype=np.int64)
    return ranks


_ARRAYS = (
    "available",
    "counts",
    "kept",
    "own_picks",
    "last_group",
    "run_length",
    "last_pick_of_group",
    "recent",
    "roster",
    "roster_len",
)
