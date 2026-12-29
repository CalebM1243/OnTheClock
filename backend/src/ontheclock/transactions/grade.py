"""Grade a league's trades and waiver / free-agent moves by who really benefited.

Raw point totals mislead: three bad players for one star is a win for the star's side
even though it "got" fewer points. So each move is graded against a counterfactual.

**Method.** For one side of a move, take the team's real roster each week from the
week the move took effect on. The counterfactual roster is the same roster as if the
move never happened (the players it got removed, the players it gave kept). Each
week both rosters field their best legal starting lineup by the real points those
players scored that week, and the side's *gain* is the sum over weeks of
``lineup(real) - lineup(counterfactual)``.

**Lineups a manager could have set** (the rule since 23 Dec 2026, issue #777). Starters
are picked by each player's average over the weeks he played this season (a missing entry
or exactly 0 means he did not play that week: he can't start and the 0 does not enter
his average), then paid what they really scored that week. Hindsight lineups made a deep
bench look far more useful than any manager could make it (managers' real lineups caught
about none of the extra points). The "never happened" roster is cut to the real roster's
size, dropping its lowest averages, so a many-for-one trade does not compare a bigger
roster with a smaller one. The old hindsight rule is :func:`hindsight_lineup_points`
(still used by the draft grade and the trade backtest's second figure).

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
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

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
    first_week: int = 1
    """The league's first scored week (Sleeper's ``start_week``)."""
    _cache: dict[str, Any] = field(default_factory=dict, init=False, repr=False, compare=False)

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
    grades = tuple(grade_live(data, move, real) for move in moves)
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


def grade_live(
    data: SeasonData, move: Move, real: dict[tuple[int, int], float] | None = None
) -> MoveGrade:
    """:func:`grade_move` as the pages grade it, from :func:`live_week` (issue #1257).
    ``grade_move`` and :func:`effective_week` stay as they are: the sealed 2026 test (#247)
    uses them."""
    real = {} if real is None else real
    sides = tuple(_live_side(data, move, side, real) for side in move.sides)
    if move.kind is MoveKind.TRADE and len(sides) == 2:
        a, b = sides
        swing = abs(a.gain - b.gain)
        winner = None if swing < EVEN_BELOW else (a.team if a.gain > b.gain else b.team)
        return MoveGrade(move, sides, winner, swing)
    return MoveGrade(move, sides, None, sum(s.gain for s in sides))


def _live_side(
    data: SeasonData, move: Move, side: Side, real_cache: dict[tuple[int, int], float]
) -> SideGrade:
    first = live_week(data, move, side)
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
            real_cache[key] = lineup_points(data, week, roster)
        alt = (roster - side.gets) | side.gives
        without = lineup_points(data, week, alt, size=len(roster) if side.gets else None)
        gain += real_cache[key] - without
        weeks += 1
        trail.append(gain)
        trail_weeks.append(week)
    return SideGrade(side.team, gain, weeks, first, tuple(trail), tuple(trail_weeks))


def live_week(data: SeasonData, move: Move, side: Side) -> int | None:
    """The first week the move shows in the team's roster: a player received is newly on
    it, or, when none ever is (cut before a game, or only picks came), a player given is
    gone. Platforms file a move a week off at most, so nothing later than the first week
    read after that is looked at."""
    gone = None
    for week, before, now in _weeks_around(data, move.week, side.team):
        if any(p in now and (before is None or p not in before) for p in side.gets):
            return week
        if gone is None and any(
            p not in now and (before is None or p in before) for p in side.gives
        ):
            gone = week
    return gone


def _weeks_around(
    data: SeasonData, filed: int, team: int
) -> Iterator[tuple[int, frozenset[str] | None, frozenset[str]]]:
    """``(week, the roster the week read before it, the roster)`` from the week before
    ``filed`` to the first week read that is at least one week after it."""
    before = None
    for week in data.weeks:
        now = data.rosters[week].get(team)
        if week >= filed - 1 and now is not None:
            yield week, before, now
        if week >= filed + 1:
            return
        before = now


def grade_move(
    data: SeasonData,
    move: Move,
    real: dict[tuple[int, int], float] | None = None,
    *,
    hindsight: bool = False,
) -> MoveGrade:
    """``hindsight``: set every lineup in hindsight (the rule before issue #777), which
    is the old report card the trade backtest still prints beside the new figure."""
    real = {} if real is None else real
    sides = tuple(_grade_side(data, move, side, real, hindsight) for side in move.sides)
    if move.kind is MoveKind.TRADE and len(sides) == 2:
        a, b = sides
        swing = abs(a.gain - b.gain)
        winner = None if swing < EVEN_BELOW else (a.team if a.gain > b.gain else b.team)
        return MoveGrade(move, sides, winner, swing)
    return MoveGrade(move, sides, None, sum(s.gain for s in sides))


def _grade_side(
    data: SeasonData,
    move: Move,
    side: Side,
    real_cache: dict[tuple[int, int], float],
    hindsight: bool = False,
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
        alt = (roster - side.gets) | side.gives
        if hindsight:
            if key not in real_cache:
                real_cache[key] = hindsight_lineup_points(data, week, roster)
            real = real_cache[key]
            without = hindsight_lineup_points(data, week, alt)
        else:
            if key not in real_cache:
                real_cache[key] = lineup_points(data, week, roster)
            real = real_cache[key]
            without = lineup_points(data, week, alt, size=len(roster) if side.gets else None)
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


def season_averages(data: SeasonData) -> tuple[dict[str, float], dict[Position, float]]:
    """Each player's average over the weeks he played (a missing entry or 0 is not a week
    played), and each position's average replacement level over the season."""
    cached = data._cache.get("averages")
    if cached is not None:
        return cached  # type: ignore[no-any-return]
    total: dict[str, float] = defaultdict(float)
    played: dict[str, int] = defaultdict(int)
    for week_points in data.points.values():
        for player, value in week_points.items():
            if value != 0:
                total[player] += value
                played[player] += 1
    repl_total: dict[Position, float] = defaultdict(float)
    repl_weeks: dict[Position, int] = defaultdict(int)
    for week_levels in data.replacement.values():
        for position, level in week_levels.items():
            repl_total[position] += level
            repl_weeks[position] += 1
    found = (
        {p: total[p] / played[p] for p in played},
        {p: repl_total[p] / repl_weeks[p] for p in repl_weeks},
    )
    data._cache["averages"] = found
    return found


def starting_from(
    seats: tuple[RosterSlot, ...], players: list[tuple[Position | None, float]]
) -> frozenset[int]:
    """Which of ``players`` (position, value) the best lineup of ``seats`` takes."""
    return frozenset(i for i, _ in _assign(seats, players))


def lineup_points(
    data: SeasonData, week: int, roster: frozenset[str], size: int | None = None
) -> float:
    """What the lineup a manager could have set from ``roster`` scored in ``week``:
    starters picked by their season averages (replacement-level players too, at that
    position's season level), paid their real points that week. A player with no entry
    or exactly 0 that week did not play and can't start. ``size``: cut the roster to this
    many players first, dropping the lowest season averages (ties by id)."""
    averages, levels = season_averages(data)
    kept = sorted(roster)
    if size is not None and len(kept) > size:
        kept = sorted(kept, key=lambda p: (-averages.get(p, 0.0), p))[:size]
    points = data.points.get(week, {})
    picked: list[tuple[Position | None, float]] = []
    paid: list[float] = []
    for player in kept:
        got = points.get(player)
        if got is None or got == 0 or player not in averages:
            continue
        picked.append((data.positions.get(player), averages[player]))
        paid.append(got)
    repl = data.replacement.get(week, {})
    counts: dict[Position, int] = defaultdict(int)
    for seat in data.seats:
        for position in seat.eligible:
            counts[position] += 1
    for position, count in sorted(counts.items()):
        value = repl.get(position)
        if value is not None and position in levels:
            picked.extend([(position, levels[position])] * count)
            paid.extend([value] * count)
    return float(sum(paid[i] for i, _ in _assign(data.seats, picked)))


def hindsight_lineup_points(data: SeasonData, week: int, roster: frozenset[str]) -> float:
    """The old rule (before issue #777): the best lineup by what the players really
    scored that week, replacement-level fill included."""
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
