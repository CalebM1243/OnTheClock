"""Manager profiles: what each team's season shows about how its manager plays the
market and sets a lineup, from the same data the report card is graded on.

Per team (labelled by team number; names are the platform's team names, never the
manager's account):

* **Trades**: how many, and the net lineup points they added or cost
  (:mod:`ontheclock.transactions.grade`).
* **Pickups**: waiver and free-agent adds, and the *hit rate*: the share that added
  lineup points (a pickup that never got started, or only displaced a better player,
  is a miss).
* **Drop regret**: the dropped player who then scored the most for other teams.
* **Lineup accuracy**: points the team started over the points of the best lineup its
  roster allowed, week by week, and the points left on the bench.

Badges are given only for a clear lead over the league, so a quiet league has few.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ontheclock.transactions.grade import (
    MoveGrade,
    MoveKind,
    SeasonData,
    _effective_week,
    best_lineup_points,
)

MIN_TRADES_FOR_BADGE = 3
MIN_PICKUPS_FOR_BADGE = 4
MIN_REGRET_POINTS = 25.0
"""A dropped player must have scored this much elsewhere to be called a regret."""
MIN_EFFICIENCY_GAP = 0.02
"""A lineup badge needs this much more (or less) efficiency than the league's median."""
MIN_TRADE_EDGE = 5.0
MIN_HIT_RATE_EDGE = 0.15

BADGE_TRADER = "trader"
BADGE_TRADE_SHARK = "trade_shark"
BADGE_TRADE_VICTIM = "trade_victim"
BADGE_WIRE_HAWK = "wire_hawk"
BADGE_SNIPER = "sniper"
BADGE_SHARP = "sharp_lineups"
BADGE_SLOPPY = "sloppy_lineups"
BADGE_REGRET = "regret"


@dataclass(frozen=True)
class DropRegret:
    player: str
    points: float
    """Points he scored for other teams after being dropped."""


@dataclass(frozen=True)
class Profile:
    team: int
    trades: int
    trade_net: float
    pickups: int
    pickup_hits: int
    drop_regret: DropRegret | None
    lineup_efficiency: float | None
    """Started points over best-lineup points; ``None`` when lineups are unknown."""
    bench_points: float
    """Points the best lineup would have added over the one started."""
    weeks: int
    badges: tuple[str, ...]

    @property
    def hit_rate(self) -> float | None:
        return self.pickup_hits / self.pickups if self.pickups else None


def profiles_of(
    data: SeasonData, grades: tuple[MoveGrade, ...], names: Mapping[str, str]
) -> tuple[Profile, ...]:
    teams = sorted({t for week in data.rosters.values() for t in week})
    trades = dict.fromkeys(teams, 0)
    net = dict.fromkeys(teams, 0.0)
    pickups = dict.fromkeys(teams, 0)
    hits = dict.fromkeys(teams, 0)
    regrets: dict[int, DropRegret] = {}
    for grade in grades:
        for side, graded in zip(grade.move.sides, grade.sides, strict=True):
            if side.team not in trades:
                continue
            if grade.move.kind is MoveKind.TRADE:
                trades[side.team] += 1
                net[side.team] += graded.gain
                continue
            if side.gets:
                pickups[side.team] += 1
                hits[side.team] += graded.gain > 0
            regret = _regret(data, grade, side.team, names)
            if regret is not None and (
                side.team not in regrets or regret.points > regrets[side.team].points
            ):
                regrets[side.team] = regret
    efficiency, bench, weeks = _lineups(data, teams)
    rows = [
        Profile(
            team, trades[team], round(net[team], 1), pickups[team], hits[team],
            regrets.get(team), efficiency.get(team), round(bench[team], 1), weeks[team], (),
        )
        for team in teams
    ]  # fmt: skip
    badges = _badges(rows)
    return tuple(
        Profile(**{**p.__dict__, "badges": badges.get(p.team, ())}) for p in rows
    )  # fmt: skip


def _regret(
    data: SeasonData, grade: MoveGrade, team: int, names: Mapping[str, str]
) -> DropRegret | None:
    side = next(s for s in grade.move.sides if s.team == team)
    first = _effective_week(data, grade.move, side)
    best: DropRegret | None = None
    if first is None:
        return None
    for player in side.gives:
        later = sum(
            data.points[week].get(player, 0.0)
            for week in data.weeks
            if week >= first and player not in data.rosters[week].get(team, frozenset())
        )
        if later >= MIN_REGRET_POINTS and (best is None or later > best.points):
            best = DropRegret(names.get(player, "Unknown player"), round(later, 1))
    return best


def _lineups(
    data: SeasonData, teams: list[int]
) -> tuple[dict[int, float], dict[int, float], dict[int, int]]:
    started = dict.fromkeys(teams, 0.0)
    best = dict.fromkeys(teams, 0.0)
    weeks = dict.fromkeys(teams, 0)
    for week in data.weeks:
        points = data.points.get(week, {})
        for team, roster in data.rosters[week].items():
            lineup = data.starters.get(week, {}).get(team)
            if lineup is None or not lineup:
                continue
            started[team] += sum(points.get(p, 0.0) for p in lineup)
            best[team] += max(best_lineup_points(data, week, roster), 0.0)
            weeks[team] += 1
    efficiency = {t: started[t] / best[t] for t in teams if weeks[t] and best[t] > 0}
    bench = {t: max(best[t] - started[t], 0.0) for t in teams}
    return efficiency, bench, weeks


def _badges(rows: list[Profile]) -> dict[int, tuple[str, ...]]:
    out: dict[int, list[str]] = {p.team: [] for p in rows}

    def lead(code: str, pool: list[Profile], key, minimum) -> None:  # type: ignore[no-untyped-def]
        if not pool:
            return
        top = max(pool, key=key)
        value = key(top)
        if value >= minimum and sum(key(p) == value for p in pool) == 1:
            out[top.team].append(code)

    lead(BADGE_TRADER, rows, lambda p: p.trades, MIN_TRADES_FOR_BADGE)
    lead(BADGE_WIRE_HAWK, rows, lambda p: p.pickups, MIN_PICKUPS_FOR_BADGE)
    lead(BADGE_TRADE_SHARK, rows, lambda p: p.trade_net, MIN_TRADE_EDGE)
    lead(BADGE_TRADE_VICTIM, rows, lambda p: -p.trade_net, MIN_TRADE_EDGE)
    lead(
        BADGE_SNIPER,
        [p for p in rows if p.pickups >= MIN_PICKUPS_FOR_BADGE],
        lambda p: p.hit_rate or 0.0,
        MIN_HIT_RATE_EDGE,
    )
    lead(BADGE_REGRET, rows, lambda p: p.drop_regret.points if p.drop_regret else 0.0,
         MIN_REGRET_POINTS)  # fmt: skip
    with_lineups = [p for p in rows if p.lineup_efficiency is not None]
    if len(with_lineups) >= 4:
        ranked = sorted(p.lineup_efficiency or 0.0 for p in with_lineups)
        median = ranked[len(ranked) // 2]
        lead(BADGE_SHARP, with_lineups, lambda p: (p.lineup_efficiency or 0.0) - median,
             MIN_EFFICIENCY_GAP)  # fmt: skip
        lead(BADGE_SLOPPY, with_lineups, lambda p: median - (p.lineup_efficiency or 0.0),
             MIN_EFFICIENCY_GAP)  # fmt: skip
    return {team: tuple(codes) for team, codes in out.items()}
