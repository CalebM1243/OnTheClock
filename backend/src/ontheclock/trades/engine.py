"""Rest-of-season value of a roster, for the trade analyzer.

**Value of a roster.** Each week from now to the end of the season, the points of the
best legal starting lineup the roster can field, using each player's expected points
that week (:class:`~ontheclock.waivers.live.LiveKnowledge`: the injury status, next
week's schedule, and the projection per game for the weeks after that, the same
numbers the waiver helper acts on). A slot nobody on the roster fills better is filled
by a **replacement-level** player, the average of the three best free agents at each
position that week, so that giving up a starter costs only what he is worth above the
wire and an empty lineup slot never scores zero in one world and a star in the other.
(The same idea as the report card in :mod:`ontheclock.transactions.grade`.)

**Roster limit.** A side that ends up with more players than the roster allows drops
the players its lineup misses least until it fits (the drops are reported). A side
with fewer players simply fills the lineup from the wire.

Bye weeks after next week and in-season injuries not yet known are not in the
numbers; they cost both sides about alike. Everything here is an estimate of what
*will* happen, from projections, not a promise.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ontheclock.domain.enums import Position
from ontheclock.report.simulate import DEFAULT_CV, WEEKLY_CV
from ontheclock.trades.league import TradeLeague
from ontheclock.waivers.live import LiveKnowledge
from ontheclock.waivers.replay import best_lineup

WIRE_DEPTH = 3
"""Free agents averaged into one position's replacement level."""
_WIRE = "~wire:"


@dataclass(frozen=True)
class Profile:
    """One roster's lineup over the weeks left: ``mean[i]`` and ``spread[i]`` are the
    expected points and the standard deviation of the best lineup in week
    ``league.week + i``."""

    mean: tuple[float, ...]
    spread: tuple[float, ...]


class Valuer:
    """Values rosters of one league; each player's weekly outlook is worked out once."""

    def __init__(self, league: TradeLeague) -> None:
        self.league = league
        self.weeks = tuple(range(league.week, league.last_week + 1))
        self._knowledge = LiveKnowledge(league.week, league.players)
        self._out: dict[str, tuple[float, ...]] = {}
        self._profiles: dict[frozenset[str], Profile] = {}
        self._positions: dict[str, Position] = {
            pid: p.position for pid, p in league.players.items() if p.position is not None
        }
        self._wire = self._wire_levels()
        self._slots = self._slot_positions()

    # -------------------------------------------------------------- players

    def outlook(self, player_id: str) -> tuple[float, ...]:
        """Expected points of the player in each week left (0 when he is unknown)."""
        if player_id not in self._out:
            now = self.league.week
            self._out[player_id] = tuple(
                self._knowledge.outlook(player_id, week, now) for week in self.weeks
            )
        return self._out[player_id]

    def regular_weeks_left(self) -> int:
        """How many of the weeks left are regular-season weeks."""
        return sum(1 for w in self.weeks if w <= self.league.regular_weeks)

    def points_window(self) -> int:
        """Weeks counted in "rest-of-season points": the regular season left, or every
        week left when the regular season is over (the playoffs only)."""
        left = self.regular_weeks_left()
        return left if left > 0 else len(self.weeks)

    def player_points(self, player_id: str) -> float:
        """Expected points of the player over :meth:`points_window`, in his own right."""
        return sum(self.outlook(player_id)[: self.points_window()])

    def _wire_levels(self) -> dict[Position, tuple[float, ...]]:
        league = self.league
        by_position: dict[Position, list[str]] = defaultdict(list)
        for pid in sorted(league.free):
            player = league.players.get(pid)
            if player is not None and player.position is not None:
                by_position[player.position].append(pid)
        levels: dict[Position, tuple[float, ...]] = {}
        for position, ids in by_position.items():
            weekly = []
            for week in range(league.week, league.last_week + 1):
                now = league.week
                best = sorted((self._knowledge.outlook(p, week, now) for p in ids), reverse=True)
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

    # -------------------------------------------------------------- lineups

    def profile(self, roster: Iterable[str]) -> Profile:
        key = frozenset(roster)
        if key not in self._profiles:
            self._profiles[key] = self._build(sorted(key))
        return self._profiles[key]

    def _build(self, roster: Sequence[str]) -> Profile:
        league = self.league
        replacements: dict[str, Position] = {}
        for position, count in sorted(self._slots.items(), key=lambda kv: kv[0].value):
            if position in self._wire:
                for i in range(count):
                    replacements[f"{_WIRE}{position.value}:{i}"] = position
        ids = [*roster, *replacements]
        positions = {**self._positions, **replacements}
        mean: list[float] = []
        spread: list[float] = []
        for i in range(len(self.weeks)):
            worth = {p: self.outlook(p)[i] for p in roster}
            for rid, position in replacements.items():
                worth[rid] = self._wire[position][i]
            starters = best_lineup(league.seats, ids, positions, worth)
            mean.append(sum(worth[p] for p in starters))
            spread.append(
                math.sqrt(
                    sum((WEEKLY_CV.get(positions[p], DEFAULT_CV) * worth[p]) ** 2 for p in starters)
                )
            )
        return Profile(tuple(mean), tuple(spread))

    def points(self, roster: Iterable[str]) -> float:
        """Best-lineup points over :meth:`points_window`."""
        return sum(self.profile(roster).mean[: self.points_window()])

    def fit(self, roster: Iterable[str], limit: int) -> tuple[frozenset[str], list[str]]:
        """``roster`` cut to ``limit`` players, dropping each time the player the
        lineup misses least (ties: the lower total outlook, then the id). The kept
        roster and the players dropped, first drop first."""
        kept = set(roster)
        dropped: list[str] = []
        while len(kept) > limit:
            base = self.points(kept)
            worst = min(
                sorted(kept),
                key=lambda p: (round(base - self.points(kept - {p}), 9), sum(self.outlook(p))),
            )
            kept.discard(worst)
            dropped.append(worst)
        return frozenset(kept), dropped
