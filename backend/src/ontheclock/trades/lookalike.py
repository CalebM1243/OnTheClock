"""Does a trade look like the trades managers really make? (docs/TRADES.md, "Trade ideas")

A small model, fitted on the tune part of 2025's completed Sleeper trades against made-up
trades of the same size in the same league and week, held as plain decision trees in
``lookalike.json`` and scored with numpy. It is **not** the chance an offer is accepted:
refused offers are in no data. It only tells a real-looking trade from a random one.

The inputs are built exactly as they were for the fit (:meth:`Board.features`), so their
order and their definitions must not change without fitting the model again.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache, cached_property
from importlib import resources
from typing import Any

import numpy as np
from numpy.typing import NDArray

POSITIONS = 6
"""QB, RB, WR, TE, K, DEF: the values of :attr:`Board.pos`, in this order."""
TRADED_POSITIONS = 4
"""The first four positions are the ones traded (kickers and defenses are left out)."""
NOTHING = -1
"""Pads the second slot of a side that moves one player."""
ADP_CAP = 300.0
"""Draft positions later than this, or none, count as this."""
MOVED_OVER_WIRE = 1.0
"""Points per game over the waiver wire that make a player count at his position."""
_CHUNK = 20_000
"""Trades worked out together: bounds the memory a big league takes."""

Floats = NDArray[np.float64]
Ints = NDArray[np.int64]
Bools = NDArray[np.bool_]


def lineup_totals(values: Floats, positions: Ints, wire: Floats, seats: Bools) -> Floats:
    """Best-lineup points of many rosters at once, for one typical week.

    ``values`` and ``positions`` are ``(rosters, players)``; a value of ``-inf`` is an
    empty slot. ``wire`` is what a free agent at each position is worth (one row for all,
    or one per roster), and ``seats`` ``(seats, positions)`` which positions each starting
    seat takes, narrowest first. Seats are filled greedily: each takes the best player
    left who beats the wire. That is the best lineup when any two seats take either
    separate positions or one a part of the other's."""
    return lineup_fill(values, positions, wire, seats)[0]


def lineup_fill(
    values: Floats, positions: Ints, wire: Floats, seats: Bools
) -> tuple[Floats, Bools]:
    """:func:`lineup_totals` and, as ``(rosters, players)``, who starts in each lineup
    (a seat filled by a free agent starts nobody)."""
    count, width = values.shape
    total = np.zeros(count)
    used = np.zeros((count, width), dtype=bool)
    if width == 0:
        for seat in seats:
            total += wire[..., seat].max(axis=-1)
        return total, used
    rows = np.arange(count)
    for seat in seats:
        replacement = wire[..., seat].max(axis=-1)
        open_to = np.where(seat[positions] & ~used, values, -np.inf)
        choice = open_to.argmax(axis=1)
        best = open_to[rows, choice]
        take = best > replacement
        total += np.where(take, best, replacement)
        used[rows[take], choice[take]] = True
    return total, used


def swapped_totals(
    values: Floats,
    positions: Ints,
    roster: Ints,
    out: Ints,
    into: Ints,
    wire: Floats,
    seats: Bools,
) -> Floats:
    """Lineup totals of ``roster`` without ``out[i]`` and with ``into[i]``, for every i.
    ``out`` and ``into`` are ``(trades, k)``, padded with :data:`NOTHING`."""
    totals = np.empty(len(out))
    for start in range(0, len(out), _CHUNK):
        gone, come = out[start : start + _CHUNK], into[start : start + _CHUNK]
        count = len(gone)
        kept = np.broadcast_to(values[roster], (count, len(roster))).copy()
        kept[(roster[None, :, None] == gone[:, None, :]).any(axis=2)] = -np.inf
        added = np.where(come >= 0, values[come], -np.inf)
        all_positions = np.concatenate(
            [np.broadcast_to(positions[roster], (count, len(roster))), positions[come]], axis=1
        )
        totals[start : start + count] = lineup_totals(
            np.concatenate([kept, added], axis=1), all_positions, wire, seats
        )
    return totals


@dataclass(frozen=True)
class Board:
    """A league as the model reads it: one entry per player, all from what is known
    before :attr:`week` (no result of that week or later)."""

    week: int
    pos: Ints
    per_game: Floats
    """Points expected in a game he plays."""
    preseason: Floats
    """Preseason projected points per game."""
    average: Floats
    """Average points of the games he has played this season (0: none)."""
    last: Floats
    """Points last week (0: did not play)."""
    adp: Floats
    """Average draft position before the season (0: not known)."""
    chance: Floats
    """Best chance he plays in the next three weeks."""
    free: Bools
    rosters: Mapping[str, Ints]
    """Each team's players, by index, in ascending order."""
    seats: Bools
    wire_per_game: Floats
    """Per position, the average per game of the ten best free agents."""

    @cached_property
    def _over_wire(self) -> list[Floats]:
        base = self.wire_per_game[self.pos]
        rates = (self.per_game, self.preseason, self.average, self.last)
        return [np.maximum(0.0, x - base) for x in rates]

    @cached_property
    def _draft(self) -> Floats:
        adp = np.where(self.adp > 0, np.minimum(self.adp, ADP_CAP), ADP_CAP)
        return np.asarray(np.log(adp + 5.0), dtype=np.float64)

    @cached_property
    def _counts(self) -> dict[str, Ints]:
        counted = self._over_wire[0] > MOVED_OVER_WIRE
        return {
            team: np.array(
                [counted[r][self.pos[r] == q].sum() for q in range(TRADED_POSITIONS)],
                dtype=np.int64,
            )
            for team, r in self.rosters.items()
        }

    def features(self, to: str, frm: str, gets: Ints, gives: Ints) -> NDArray[np.float32]:
        """The model's inputs for trades in which team ``to`` gets ``gets`` from team
        ``frm`` and gives ``gives``: ``(trades, 2)`` index arrays padded with
        :data:`NOTHING`."""
        count = len(gets)
        g, h = gets >= 0, gives >= 0
        columns: list[NDArray[Any]] = [g.sum(1), h.sum(1)]
        for metric in self._over_wire:
            a = np.where(g, metric[gets], 0.0)
            b = np.where(h, metric[gives], 0.0)
            columns += [a.sum(1), b.sum(1), a.max(1), b.max(1)]
            columns += [a.sum(1) - b.sum(1), a.max(1) - b.max(1)]
        a = np.where(g, self._draft[gets], 9.0).min(1)
        b = np.where(h, self._draft[gives], 9.0).min(1)
        columns += [a, b, a - b]
        columns += [
            np.where(g, self.chance[gets], 1.0).min(1),
            np.where(h, self.chance[gives], 1.0).min(1),
        ]
        for q in range(TRADED_POSITIONS):
            columns += [
                (g & (self.pos[gets] == q)).sum(1),
                (h & (self.pos[gives] == q)).sum(1),
                np.full(count, self._counts[to][q]),
                np.full(count, self._counts[frm][q]),
            ]
        expected = self.per_game * self.chance
        nobody = np.full((1, 1), NOTHING)
        for team, out, into in ((to, gives, gets), (frm, gets, gives)):
            roster = self.rosters[team]
            now = swapped_totals(
                expected, self.pos, roster, nobody, nobody, self.wire_per_game, self.seats
            )[0]
            after = swapped_totals(
                expected, self.pos, roster, out, into, self.wire_per_game, self.seats
            )
            columns.append(after - now)
        columns.append(np.full(count, self.week))
        return np.column_stack(columns).astype(np.float32)


@dataclass(frozen=True)
class Tree:
    feature: Ints
    threshold: Floats
    left: Ints
    right: Ints
    leaf: Bools
    value: Floats


@dataclass(frozen=True)
class Model:
    baseline: float
    floor: float
    """The median score of completed trades: a suggestion must score at least this."""
    inputs: int
    trees: tuple[Tree, ...]

    def decision(self, rows: NDArray[np.float32]) -> Floats:
        """The score of each row of inputs (higher looks more like a completed trade)."""
        if rows.shape[1] != self.inputs:
            raise ValueError(f"the model reads {self.inputs} inputs, not {rows.shape[1]}")
        total = np.full(len(rows), self.baseline)
        every = np.arange(len(rows))
        for tree in self.trees:
            node = np.zeros(len(rows), dtype=np.int64)
            for _ in range(len(tree.leaf)):  # a tree is no deeper than it has nodes
                inside = ~tree.leaf[node]
                if not inside.any():
                    break
                low = rows[every, tree.feature[node]] <= tree.threshold[node]
                node = np.where(inside, np.where(low, tree.left[node], tree.right[node]), node)
            total += tree.value[node]
        return total

    def score(self, board: Board, me: str, other: str, gives: Ints, gets: Ints) -> Floats:
        """How real each trade looks: the mean of the two teams' views of it."""
        theirs = self.decision(board.features(other, me, gives, gets))
        mine = self.decision(board.features(me, other, gets, gives))
        return (theirs + mine) / 2.0


def parse_model(data: Mapping[str, Any]) -> Model:
    trees = tuple(
        Tree(
            np.array(t["feature"], dtype=np.int64),
            np.array([np.nan if x is None else x for x in t["threshold"]], dtype=np.float64),
            np.array(t["left"], dtype=np.int64),
            np.array(t["right"], dtype=np.int64),
            np.array(t["leaf"], dtype=bool),
            np.array(t["value"], dtype=np.float64),
        )
        for t in data["trees"]
    )
    return Model(
        float(data["baseline"]), float(data["floor_median_real"]), int(data["features"]), trees
    )


@cache
def load_model() -> Model:
    text = resources.files("ontheclock.trades").joinpath("lookalike.json").read_text("utf-8")
    return parse_model(json.loads(text))
