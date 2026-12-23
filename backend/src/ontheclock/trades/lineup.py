"""Best-lineup points of a roster over the weeks left, for the trade analyzer.

Each week counted (:meth:`PlayerPoints.window`), the points of the best legal starting
lineup the roster can field (flex and superflex slots included), from each player's
expected points that week (:class:`~ontheclock.trades.points.PlayerPoints`). A slot
nobody on the roster fills better is filled at **replacement level**: the average of
the :data:`WIRE_DEPTH` best free agents at that position that week, so giving up a
starter costs only what he is worth above the wire.

**Missed games.** A player's expected points are his chance to play times his points
per game. Each week is played :data:`AVAILABILITY_DRAWS` times with each player in or
out at random by that chance (the same draws for him on any roster), and the best
lineups are averaged: a bench player is worth the starts he really gets.

**Roster limit.** A side that ends up with more players than the roster allows drops
the players its lineup misses least until it fits (the drops are reported). Where defensive
players start, one we can't value is never one of them (:mod:`ontheclock.waivers.rules`).

On its own this view picked real trade winners no better than adding up the players'
points; blended with that sum it did better (docs/TRADES.md, :mod:`analysis`).
"""

from __future__ import annotations

import zlib
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.trades.lookalike import Bools, Floats, lineup_fill, lineup_totals
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers.replay import best_lineup
from ontheclock.waivers.rules import may_drop

WIRE_DEPTH = 10
"""Free agents averaged into one position's replacement level. Chosen on the trade
backtest's tune part (docs/TRADES.md): 10 and 30 tracked real trades alike, 1 and 3
worse (a lone hot free agent makes every starter look cheap to give up)."""
AVAILABILITY_DRAWS = 16
"""Weeks played per roster with players missing games at random (as often as their
expected points say), so a deep bench is worth what it really covers. 16 and 32 drew
alike on the trade backtest's tune part, both better than none."""
_WIRE = "~wire:"
_ORDER = tuple(Position)


def _seat_matrix(seats: Sequence[RosterSlot]) -> Bools | None:
    """``(seats, positions)``, narrowest seat first, when filling seats greedily in that
    order gives the best lineup: any two seats take separate positions, or one takes a
    part of the other's. ``None`` for the other lineups (both WR/RB and WR/TE flex)."""
    taken = [seat.eligible for seat in seats]
    if any(a & b and not (a <= b or b <= a) for a in taken for b in taken):
        return None
    ordered = sorted(taken, key=len)
    return np.array([[p in eligible for p in _ORDER] for eligible in ordered], dtype=bool).reshape(
        -1, len(_ORDER)
    )


@dataclass(frozen=True)
class LineupDetail:
    """Where a roster's best-lineup points come from (:meth:`Lineups.detail`)."""

    weekly: tuple[float, ...]
    """Best-lineup points in each week counted; they add up to :meth:`Lineups.points`."""
    starts: Mapping[str, float]
    """Weeks each rostered player starts, of the weeks counted (a share of each week
    for the draws he plays in). Players who never start are left out."""


class Lineups:
    """Best-lineup points of rosters in one league; each roster is worked out once.

    ``positions`` defaults to the live league's players' own; the trade backtest passes
    a past season's."""

    def __init__(
        self,
        points: PlayerPoints,
        positions: Mapping[str, Position] | None = None,
        draws: int = AVAILABILITY_DRAWS,
    ) -> None:
        self.players = points
        self.league = points.league
        self.draws = draws
        self._rates: dict[str, float] = {}
        self._draws: dict[str, list[list[float]]] = {}
        self._totals: dict[frozenset[str], float] = {}
        self._details: dict[frozenset[str], LineupDetail] = {}
        self._positions: dict[str, Position] = (
            dict(positions)
            if positions is not None
            else {
                pid: p.position for pid, p in self.league.players.items() if p.position is not None
            }
        )
        self._weeks = points.window()
        self._wire = self._wire_levels()
        self._slots = self._slot_positions()
        self._matrix = _seat_matrix(self.league.seats)
        self._worths: dict[str, Floats] = {}

    def _wire_levels(self) -> dict[Position, tuple[float, ...]]:
        by_position: dict[Position, list[str]] = defaultdict(list)
        for pid in sorted(self.league.free):
            position = self._positions.get(pid)
            if position is not None:
                by_position[position].append(pid)
        levels: dict[Position, tuple[float, ...]] = {}
        for position, ids in by_position.items():
            weekly = []
            for i in range(self._weeks):
                best = sorted((self.players.weekly(p)[i] for p in ids), reverse=True)
                top = best[:WIRE_DEPTH]
                weekly.append(sum(top) / len(top))
            levels[position] = tuple(weekly)
        return levels

    def _slot_positions(self) -> dict[Position, int]:
        """How many replacement players each position can need: one per seat it may fill."""
        counts: dict[Position, int] = defaultdict(int)
        for seat in self.league.seats:
            for position in seat.eligible:
                counts[position] += 1
        return dict(counts)

    @property
    def wire(self) -> Mapping[Position, tuple[float, ...]]:
        """Replacement level per position, each week counted (no entry: no free agent)."""
        return self._wire

    def points(self, roster: Iterable[str]) -> float:
        """Best-lineup points over the weeks counted."""
        key = frozenset(roster)
        if key not in self._totals:
            self._totals[key] = self._total(sorted(key))
        return self._totals[key]

    def _total(self, roster: Sequence[str]) -> float:
        if self._matrix is not None:
            return self._total_at_once(roster, self._matrix)
        return self._total_one_by_one(roster)

    def _total_at_once(self, roster: Sequence[str], seats: Bools) -> float:
        """:meth:`_total_one_by_one` for every week and draw together (about fifty times
        faster; used when greedy seat filling is the best lineup, :func:`_seat_matrix`)."""
        known = [p for p in roster if p in self._positions]
        draws = max(1, self.draws)
        rows = self._weeks * draws
        values = np.empty((rows, len(known)))
        for column, player in enumerate(known):
            values[:, column] = self._player_worths(player)
        positions = np.broadcast_to(
            np.array([_ORDER.index(self._positions[p]) for p in known], dtype=np.int64),
            (rows, len(known)),
        )
        wire = np.zeros((self._weeks, len(_ORDER)))
        for position, levels in self._wire.items():
            wire[:, _ORDER.index(position)] = np.maximum(levels, 0.0)
        totals = lineup_totals(values, positions, np.repeat(wire, draws, axis=0), seats)
        return float(totals.sum()) / draws

    def detail(self, roster: Iterable[str]) -> LineupDetail:
        """The lineup week by week and who starts, in the same draws as :meth:`points`."""
        key = frozenset(roster)
        if key in self._details:
            return self._details[key]
        ordered = sorted(key)
        if self._matrix is not None:
            made, total = self._detail_at_once(ordered, self._matrix)
        else:
            made, total = self._detail_one_by_one(ordered)
        # The same lineups, so the same total, and nobody works it out again.
        self._totals.setdefault(key, total)
        self._details[key] = made
        return made

    def _detail_at_once(self, roster: Sequence[str], seats: Bools) -> tuple[LineupDetail, float]:
        known = [p for p in roster if p in self._positions]
        draws = max(1, self.draws)
        rows = self._weeks * draws
        values = np.empty((rows, len(known)))
        for column, player in enumerate(known):
            values[:, column] = self._player_worths(player)
        positions = np.broadcast_to(
            np.array([_ORDER.index(self._positions[p]) for p in known], dtype=np.int64),
            (rows, len(known)),
        )
        wire = np.zeros((self._weeks, len(_ORDER)))
        for position, levels in self._wire.items():
            wire[:, _ORDER.index(position)] = np.maximum(levels, 0.0)
        totals, used = lineup_fill(values, positions, np.repeat(wire, draws, axis=0), seats)
        weekly = totals.reshape(self._weeks, draws).sum(axis=1) / draws
        weeks_started = used.sum(axis=0) / draws
        starts = {p: float(n) for p, n in zip(known, weeks_started, strict=True) if n > 0}
        return LineupDetail(tuple(float(x) for x in weekly), starts), float(totals.sum()) / draws

    def _detail_one_by_one(self, roster: Sequence[str]) -> tuple[LineupDetail, float]:
        replacements: dict[str, Position] = {}
        for position, count in sorted(self._slots.items(), key=lambda kv: kv[0].value):
            if position in self._wire:
                for i in range(count):
                    replacements[f"{_WIRE}{position.value}:{i}"] = position
        ids = [*roster, *replacements]
        positions = {**self._positions, **replacements}
        draws = max(1, self.draws)
        weekly: list[float] = []
        started: dict[str, float] = defaultdict(float)
        for i in range(self._weeks):
            week = 0.0
            for draw in range(draws):
                worth = {p: self._worth(p, i, draw) for p in roster}
                for rid, position in replacements.items():
                    worth[rid] = self._wire[position][i]
                lineup = best_lineup(self.league.seats, ids, positions, worth)
                week += sum(worth[p] for p in lineup)
                for p in lineup:
                    if p in worth and not p.startswith(_WIRE):
                        started[p] += 1 / draws
            weekly.append(week / draws)
        total = 0.0
        for week_points in weekly:  # as _total_one_by_one adds them up
            total += week_points
        return LineupDetail(tuple(weekly), dict(started)), total

    def _player_worths(self, player_id: str) -> Floats:
        """:meth:`_worth` for every week counted and draw, week by week."""
        if player_id not in self._worths:
            self._worths[player_id] = np.array(
                [
                    self._worth(player_id, i, draw)
                    for i in range(self._weeks)
                    for draw in range(max(1, self.draws))
                ]
            )
        return self._worths[player_id]

    def _total_one_by_one(self, roster: Sequence[str]) -> float:
        replacements: dict[str, Position] = {}
        for position, count in sorted(self._slots.items(), key=lambda kv: kv[0].value):
            if position in self._wire:
                for i in range(count):
                    replacements[f"{_WIRE}{position.value}:{i}"] = position
        ids = [*roster, *replacements]
        positions = {**self._positions, **replacements}
        total = 0.0
        for i in range(self._weeks):
            week = 0.0
            for draw in range(max(1, self.draws)):
                worth = {p: self._worth(p, i, draw) for p in roster}
                for rid, position in replacements.items():
                    worth[rid] = self._wire[position][i]
                starters = best_lineup(self.league.seats, ids, positions, worth)
                week += sum(worth[p] for p in starters)
            total += week / max(1, self.draws)
        return total

    def _worth(self, player_id: str, week_index: int, draw: int) -> float:
        """The player's points in one availability draw: with ``draws`` 0, his expected
        points; else his points per game when the draw has him playing (as often as his
        expected points say: expected = chance x per game), nothing when it doesn't."""
        expected = self.players.weekly(player_id)[week_index]
        if self.draws == 0 or expected <= 0:
            return expected
        rate = self._rate(player_id)
        if rate <= expected:
            return expected
        return rate if self._uniforms(player_id)[week_index][draw] < expected / rate else 0.0

    def _rate(self, player_id: str) -> float:
        if player_id not in self._rates:
            knowledge = self.players.knowledge
            self._rates[player_id] = knowledge.per_game(player_id, self.league.week)
        return self._rates[player_id]

    def _uniforms(self, player_id: str) -> list[list[float]]:
        """Fixed random numbers per player, week and draw (seeded by his id): the same
        in every roster he is on, so two rosters differ only by who is on them."""
        if player_id not in self._draws:
            rng = np.random.default_rng(zlib.crc32(player_id.encode()))
            weeks = len(self.players.weeks)
            self._draws[player_id] = rng.random((weeks, self.draws)).tolist()
        return self._draws[player_id]

    def fit(self, roster: Iterable[str], limit: int) -> tuple[frozenset[str], list[str]]:
        """``roster`` cut to ``limit`` players, dropping each time the player the
        lineup misses least (ties: the lower expected points, then the id). The kept
        roster and the players dropped, first drop first. The roster stays over
        ``limit`` when nobody left may be dropped."""
        kept = set(roster)
        dropped: list[str] = []
        while len(kept) > limit:
            candidates = [
                p
                for p in sorted(kept)
                if may_drop(
                    self.league.seats, self._positions.get(p) or self.league.unseated.get(p)
                )
            ]
            if not candidates:
                break
            base = self.points(kept)
            worst = min(
                candidates,
                key=lambda p: (round(base - self.points(kept - {p}), 9), self.players.of(p)),
            )
            kept.discard(worst)
            dropped.append(worst)
        return frozenset(kept), dropped
