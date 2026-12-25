"""What-if standings: each team's head-to-head record with and without the league's trades.

The schedule and the real weekly scores come from the platform. A trade's effect on one
team in one week is a number of points: the team's best legal lineup from its roster
with the trade undone, minus its best lineup from the real roster (the same lineup
method as :mod:`ontheclock.transactions.grade`, replacement-level fill included). A
team's what-if score is its real score plus those numbers, so with every trade on it is
exactly the real score, and the real record falls out as a check.

Everything the page needs to switch trades on and off without asking the server again
is sent: the real games, and for every team-week touched by trades a table of effects
for each combination of undone trades (an exact answer, not a sum of one-trade effects,
since two trades can compete for one lineup slot). A team-week with more than
:data:`MAX_TRADES_PER_WEEK` trades in play (every trade the team made up to that week
counts, since an undone trade still changes the roster) gets the exact table for the
ones that move its lineup most and each other trade's own effect, added to the table
when switched off: every trade can still be switched, the combination is approximate.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from ontheclock.transactions.extras import MoveKey, move_key
from ontheclock.transactions.grade import (
    Move,
    MoveKind,
    SeasonData,
    Side,
    effective_week,
    lineup_points,
)

MAX_TRADES_PER_WEEK = 5
"""One team-week's exact table covers up to this many trades (2**5 entries)."""
DEFAULT_REGULAR_WEEKS = 14


@dataclass(frozen=True)
class Game:
    week: int
    home: int
    away: int
    home_score: float
    away_score: float


@dataclass(frozen=True)
class Schedule:
    """The head-to-head games played so far and how the season is split."""

    games: tuple[Game, ...]
    regular_weeks: int
    """Weeks 1 to this count toward the standings; later weeks are playoffs."""
    playoff_teams: int | None
    median_game: bool = False
    """Sleeper's ``league_average_match``: every team also plays the week's median."""
    median_scores: Mapping[int, Mapping[int, float]] = field(default_factory=dict)
    """With ``median_game``: every team's score, byes included, for each week in which
    all of the league's teams have one (:func:`schedule_of_weeks`)."""


@dataclass(frozen=True)
class WhatIfBye:
    """A team's score in a week it has no game, which still counts toward the median."""

    week: int
    team: int
    score: float


@dataclass(frozen=True)
class WhatIfMedian:
    weeks: tuple[int, ...]
    """The regular-season weeks in which every team also plays the median."""
    byes: tuple[WhatIfBye, ...]


@dataclass(frozen=True)
class WhatIfSide:
    team: int
    gets: tuple[str, ...]
    gives: tuple[str, ...]


@dataclass(frozen=True)
class WhatIfTrade:
    week: int
    sides: tuple[WhatIfSide, WhatIfSide]
    picks: int = 0
    """Draft picks that changed hands too."""
    money: bool = False
    """Waiver money changed hands too."""


@dataclass(frozen=True)
class Cell:
    """One team's week touched by trades: ``effects[mask]`` is the points added to the
    team's score when the trades whose bit is set in ``mask`` (bit i: ``trades[i]``)
    are undone."""

    team: int
    week: int
    trades: tuple[int, ...]
    effects: tuple[float, ...]
    extra_trades: tuple[int, ...] = ()
    """Trades past the exact table (more than :data:`MAX_TRADES_PER_WEEK` in play)."""
    extra_effects: tuple[float, ...] = ()
    """Each extra trade's own effect, added when it is switched off."""


@dataclass(frozen=True)
class WhatIf:
    teams: tuple[int, ...]
    trades: tuple[WhatIfTrade, ...]
    games: tuple[Game, ...]
    cells: tuple[Cell, ...]
    regular_weeks: int
    playoff_teams: int | None
    median: WhatIfMedian | None = None
    """``None`` when the league does not play the median."""


def weeks_of(matchup_weeks: Mapping[int, tuple[int, ...]] | None, matchup: int) -> tuple[int, ...]:
    """The NFL weeks of a schedule's ``week``. A league whose matchups last more than a
    week names them (``Schedule`` then counts matchups); otherwise a game's week is it."""
    return (matchup_weeks or {}).get(matchup, (matchup,))


def whatif_of(
    data: SeasonData,
    moves: Sequence[Move],
    schedule: Schedule,
    names: Mapping[str, str],
    matchup_weeks: Mapping[int, tuple[int, ...]] | None = None,
    money: frozenset[MoveKey] = frozenset(),
) -> WhatIf | None:
    """``None`` when there is nothing to show: no trades, or no scored games.
    ``matchup_weeks``: see :func:`weeks_of`. ``money``: the trades waiver money moved
    in."""
    trades = [m for m in moves if m.kind is MoveKind.TRADE and len(m.sides) == 2]
    games = tuple(g for g in schedule.games if g.week <= schedule.regular_weeks)
    if not trades or not games:
        return None
    real: dict[tuple[int, int], float] = {}
    first: dict[tuple[int, int], int | None] = {}
    cells: list[Cell] = []
    median = _median(schedule, games) if schedule.median_game else None
    byes = () if median is None else median.byes
    teams = sorted({t for g in games for t in (g.home, g.away)} | {b.team for b in byes})
    for matchup in sorted({g.week for g in games}):
        for team in teams:
            spans = []
            for week in weeks_of(matchup_weeks, matchup):
                roster = data.rosters.get(week, {}).get(team)
                if roster is None:
                    continue
                active = _active(data, trades, first, team, week)
                if not active:
                    continue
                if (week, team) not in real:
                    real[(week, team)] = lineup_points(data, week, roster)
                spans.append((week, roster, tuple(active), real[(week, team)]))
            if spans:
                cells.append(_cell(data, trades, team, matchup, spans))
    return WhatIf(
        tuple(teams),
        tuple(_trade(t, names, move_key(t) in money) for t in trades),
        games,
        tuple(cells),
        schedule.regular_weeks,
        schedule.playoff_teams,
        median,
    )


def _median(schedule: Schedule, games: Sequence[Game]) -> WhatIfMedian:
    weeks = sorted({g.week for g in games} & schedule.median_scores.keys())
    playing = {(g.week, t) for g in games for t in (g.home, g.away)}
    return WhatIfMedian(
        tuple(weeks),
        tuple(
            WhatIfBye(week, team, score)
            for week in weeks
            for team, score in sorted(schedule.median_scores[week].items())
            if (week, team) not in playing
        ),
    )


_Week = tuple[int, frozenset[str], tuple[int, ...], float]
"""One NFL week of a team's game: the week, its roster, the trades that show in the
roster by then, and what its lineup scored."""


def _cell(
    data: SeasonData, trades: Sequence[Move], team: int, matchup: int, spans: Sequence[_Week]
) -> Cell:
    def week_effect(span: _Week, chosen: Sequence[int], mask: int) -> float:
        week, roster, shown, real = span
        undone = [i for bit, i in enumerate(chosen) if mask >> bit & 1 and i in shown]
        if not undone:
            return 0.0
        sides = [trades[i].sides for i in undone]
        every = (1 << len(sides)) - 1
        alt = _undo(roster, sides, team, every)
        # Like the trade grade: the roster is cut to its real size only when the trades
        # undone brought this team a player.
        brought = any(next(s for s in pair if s.team == team).gets for pair in sides)
        size = len(roster) if brought else None
        return lineup_points(data, week, alt, size=size) - real

    def effect(chosen: Sequence[int], mask: int) -> float:
        return round(sum(week_effect(span, chosen, mask) for span in spans), 2)

    active = sorted({i for _, _, shown, _ in spans for i in shown})
    exact = list(active)
    extra: list[tuple[int, float]] = []
    if len(active) > MAX_TRADES_PER_WEEK:
        alone = {i: effect([i], 1) for i in active}
        # The trades that move this week's lineup most get the exact table; the newest
        # first among equals.
        ranked = sorted(active, key=lambda i: (-abs(alone[i]), -i))
        exact = sorted(ranked[:MAX_TRADES_PER_WEEK])
        extra = [(i, alone[i]) for i in sorted(ranked[MAX_TRADES_PER_WEEK:])]
    effects = tuple(effect(exact, mask) for mask in range(1 << len(exact)))
    return Cell(
        team,
        matchup,
        tuple(exact),
        effects,
        tuple(i for i, _ in extra),
        tuple(v for _, v in extra),
    )


def _active(
    data: SeasonData,
    trades: Sequence[Move],
    first: dict[tuple[int, int], int | None],
    team: int,
    week: int,
) -> list[int]:
    out = []
    for index, trade in enumerate(trades):
        side = next((s for s in trade.sides if s.team == team), None)
        if side is None:
            continue
        key = (index, team)
        if key not in first:
            first[key] = effective_week(data, trade, side)
        start = first[key]
        if start is not None and start <= week:
            out.append(index)
    return out


def _undo(
    roster: frozenset[str], sides: Sequence[tuple[Side, ...]], team: int, mask: int
) -> frozenset[str]:
    """``roster`` without the trades in ``mask``. Each player is netted over all of them
    first, so one received in a trade and sent on in another is not handed back, whatever
    order the trades are listed in; one who nets out at zero stays as the roster has him."""
    net: Counter[str] = Counter()
    for bit, pair in enumerate(sides):
        if mask >> bit & 1:
            side = next(s for s in pair if s.team == team)
            net.update(side.gets)
            net.subtract(side.gives)
    without = roster - {player for player, count in net.items() if count > 0}
    return without | {player for player, count in net.items() if count < 0}


def _trade(move: Move, names: Mapping[str, str], money: bool) -> WhatIfTrade:
    a, b = (
        WhatIfSide(
            s.team,
            tuple(sorted(names.get(p, "Unknown player") for p in s.gets))[:12],
            tuple(sorted(names.get(p, "Unknown player") for p in s.gives))[:12],
        )
        for s in move.sides
    )
    return WhatIfTrade(move.week, (a, b), move.picks, money)


def schedule_of_weeks(
    weeks: Mapping[int, Sequence[tuple[int, int | None, float | None]]],
    *,
    regular_weeks: int | None,
    playoff_teams: int | None,
    median_game: bool = False,
) -> Schedule:
    """From each week's ``(team, matchup id, points)`` rows: teams sharing a matchup id
    played each other. Weeks with a missing score are left out whole."""
    games: list[Game] = []
    for week in sorted(weeks):
        by_id: dict[int, list[tuple[int, float | None]]] = {}
        for team, matchup, points in weeks[week]:
            if matchup is not None:
                by_id.setdefault(matchup, []).append((team, points))
        for pair in by_id.values():
            if len(pair) != 2:
                continue
            (a, pa), (b, pb) = sorted(pair)
            if pa is None or pb is None or (pa == 0 and pb == 0):
                continue
            games.append(Game(week, a, b, pa, pb))
    return Schedule(
        tuple(games),
        DEFAULT_REGULAR_WEEKS if regular_weeks is None else regular_weeks,
        playoff_teams,
        median_game,
        _full_weeks(weeks) if median_game else {},
    )


def _full_weeks(
    weeks: Mapping[int, Sequence[tuple[int, int | None, float | None]]],
) -> dict[int, dict[int, float]]:
    """Each week's scores, for the weeks in which every team of the league has one, so
    that a median never comes from part of the league. A 0 is what a week still to play
    lists, so it is a score only once a later week has been scored (a team that started
    nobody)."""
    league = {team for rows in weeks.values() for team, _, _ in rows}
    last = max((w for w, rows in weeks.items() if any(p for _, _, p in rows)), default=0)
    out: dict[int, dict[int, float]] = {}
    for week, rows in weeks.items():
        scores = {t: p for t, _, p in rows if p is not None and (p != 0 or week < last)}
        if scores.keys() == league and any(scores.values()):
            out[week] = scores
    return out


__all__ = [
    "Cell",
    "Game",
    "Schedule",
    "WhatIf",
    "WhatIfBye",
    "WhatIfMedian",
    "schedule_of_weeks",
    "whatif_of",
]
