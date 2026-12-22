"""Grade a league's trades and waiver / free-agent moves by who really benefited.

Raw point totals mislead: three bad players for one star is a win for the star's side
even though it "got" fewer points. So each move is graded against a counterfactual.

**Method.** For one side of a move, take the team's real roster each week from the
week the move took effect on. The counterfactual roster is the same roster as if the
move never happened (the players it got removed, the players it gave kept). Each
week both rosters field their best legal starting lineup by the real points those
players scored that week, and the side's *gain* is the sum over weeks of
``lineup(real) - lineup(counterfactual)``.

Both lineups may also start a **replacement-level player** at any position (one per
open slot): what a waiver streamer would have scored. A roster spot freed in a
many-for-one trade is then filled at replacement level, and an empty slot never
scores zero in one world and a free-agent hero in the other. The star beats the
three bad players that would only have sat on the bench.

Each move is graded alone, against "everything else as it was": chained moves (a
player picked up and traded on) are each credited for the weeks their players were on
the roster. Only weeks from the one the move took effect on count, and only weeks in
the data (a live season is graded to date).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from ontheclock.backtest.scoring import _assign
from ontheclock.domain.enums import Position, RosterSlot

EVEN_BELOW = 1.0
"""A trade whose two gains differ by less than this many points is called even."""


class MoveKind(StrEnum):
    TRADE = "trade"
    WAIVER = "waiver"
    FREE_AGENT = "free_agent"


@dataclass(frozen=True)
class Side:
    team: int
    gets: frozenset[str]
    gives: frozenset[str]


@dataclass(frozen=True)
class Move:
    kind: MoveKind
    week: int
    """The week the platform filed it under."""
    sides: tuple[Side, ...]
    picks: int = 0
    """Future draft picks that changed hands in it (only counted)."""


@dataclass(frozen=True)
class SeasonData:
    seats: tuple[RosterSlot, ...]
    positions: Mapping[str, Position]
    rosters: Mapping[int, Mapping[int, frozenset[str]]]
    """Week -> team -> everyone on the roster that week."""
    points: Mapping[int, Mapping[str, float]]
    """Week -> player -> points scored in the league's scoring (rostered players)."""
    replacement: Mapping[int, Mapping[Position, float]]
    """Week -> position -> what a replacement-level player scored."""
    starters: Mapping[int, Mapping[int, frozenset[str]]] = field(default_factory=dict)
    """Week -> team -> the players the team really started (empty slots left out)."""

    @property
    def weeks(self) -> list[int]:
        return sorted(self.rosters)


@dataclass(frozen=True)
class SideGrade:
    team: int
    gain: float
    """Points of starting lineup added over the weeks counted (negative: lost)."""
    weeks: int
    first_week: int | None
    trail: tuple[float, ...] = ()
    """Running total of the gain after each week counted (for a chart)."""
    trail_weeks: tuple[int, ...] = ()
    """The week of each ``trail`` value (weeks not counted are skipped, not zero)."""


@dataclass(frozen=True)
class MoveGrade:
    move: Move
    sides: tuple[SideGrade, ...]
    winner: int | None = None
    """For a trade: the team that gained more, ``None`` when even. Waivers: ``None``."""
    swing: float = 0.0
    """Trade: how far apart the two gains are. Waiver: the gain."""


@dataclass
class TeamTotal:
    team: int
    trades: float = 0.0
    waivers: float = 0.0
    moves: int = 0

    @property
    def total(self) -> float:
        return self.trades + self.waivers


@dataclass(frozen=True)
class Report:
    grades: tuple[MoveGrade, ...]
    teams: tuple[TeamTotal, ...] = field(default_factory=tuple)


def grade_season(data: SeasonData, moves: Sequence[Move]) -> Report:
    real: dict[tuple[int, int], float] = {}  # each team's real lineup, worked out once
    grades = tuple(grade_move(data, move, real) for move in moves)
    totals: dict[int, TeamTotal] = {}
    for grade in grades:
        for side in grade.sides:
            total = totals.setdefault(side.team, TeamTotal(side.team))
            total.moves += 1
            if grade.move.kind is MoveKind.TRADE:
                total.trades += side.gain
            else:
                total.waivers += side.gain
    return Report(grades, tuple(sorted(totals.values(), key=lambda t: (-t.total, t.team))))


def grade_move(
    data: SeasonData, move: Move, real: dict[tuple[int, int], float] | None = None
) -> MoveGrade:
    real = {} if real is None else real
    sides = tuple(_grade_side(data, move, side, real) for side in move.sides)
    if move.kind is MoveKind.TRADE and len(sides) == 2:
        a, b = sides
        swing = abs(a.gain - b.gain)
        winner = None if swing < EVEN_BELOW else (a.team if a.gain > b.gain else b.team)
        return MoveGrade(move, sides, winner, swing)
    return MoveGrade(move, sides, None, sum(s.gain for s in sides))


def _grade_side(
    data: SeasonData, move: Move, side: Side, real_cache: dict[tuple[int, int], float]
) -> SideGrade:
    first = effective_week(data, move, side)
    if first is None:
        return SideGrade(side.team, 0.0, 0, None)
    gain, weeks = 0.0, 0
    trail: list[float] = []
    trail_weeks: list[int] = []
    for week in data.weeks:
        roster = data.rosters[week].get(side.team)
        if week < first or roster is None:
            continue
        key = (week, side.team)
        if key not in real_cache:
            real_cache[key] = _lineup_points(data, week, roster)
        real = real_cache[key]
        without = _lineup_points(data, week, (roster - side.gets) | side.gives)
        gain += real - without
        weeks += 1
        trail.append(gain)
        trail_weeks.append(week)
    return SideGrade(side.team, gain, weeks, first, tuple(trail), tuple(trail_weeks))


def effective_week(data: SeasonData, move: Move, side: Side) -> int | None:
    """The first week the move shows in the team's roster, found from the real
    rosters (platforms file a move under different weeks than its first game)."""
    weeks = data.weeks
    for index, week in enumerate(weeks):
        if week < move.week - 1:
            continue
        now = data.rosters[week].get(side.team)
        if now is None:
            continue
        before = data.rosters[weeks[index - 1]].get(side.team) if index else None
        if side.gets:
            if any(p in now and (before is None or p not in before) for p in side.gets):
                return week
        elif (
            side.gives
            and before is not None
            and any(p in before and p not in now for p in side.gives)
        ):
            return week
    return None


def best_lineup_points(data: SeasonData, week: int, roster: frozenset[str]) -> float:
    """What the best legal lineup of ``roster`` scored that week, in hindsight and with
    no replacement-level fill (only players really on the roster)."""
    points = data.points.get(week, {})
    players = [(data.positions.get(p), points.get(p, 0.0)) for p in sorted(roster)]
    return float(sum(players[i][1] for i, _ in _assign(data.seats, players)))


def _lineup_points(data: SeasonData, week: int, roster: frozenset[str]) -> float:
    points = data.points.get(week, {})
    players: list[tuple[Position | None, float]] = [
        (data.positions.get(p), points.get(p, 0.0)) for p in sorted(roster)
    ]
    repl = data.replacement.get(week, {})
    counts: dict[Position, int] = defaultdict(int)
    for seat in data.seats:
        for position in seat.eligible:
            counts[position] += 1
    for position, count in sorted(counts.items()):
        value = repl.get(position)
        if value is not None:
            players.extend([(position, value)] * count)
    return float(sum(players[i][1] for i, _ in _assign(data.seats, players)))
