"""The best of a week (issue #2205): the leaders at each position and the best lineup the
week's points could have made. Pure: no I/O and no forecast.

Points are a week's real stats in the scoring asked for, counted as All players and the
player view count them (:mod:`ontheclock.waivers.shown`)."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from ontheclock.adapters.sleeper.projections import (
    SleeperStatRow,
    league_table,
    position_of,
    unpaid_points,
)
from ontheclock.backtest.scoring import week_points
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import ScoringSettings
from ontheclock.domain.nfl import normalize_team
from ontheclock.waivers.player_games import stat_line
from ontheclock.waivers.replay import seated_lineup

POSITIONS = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF)
SHOWN = 15
"""Leaders listed at each position; anyone level with the last of them is listed too."""
_DEEP = 40
"""Players of a position that the best lineup can be picked from: no league starts more."""
USUAL_SEATS = (
    RosterSlot.QB,
    RosterSlot.RB,
    RosterSlot.RB,
    RosterSlot.WR,
    RosterSlot.WR,
    RosterSlot.TE,
    RosterSlot.FLEX,
    RosterSlot.K,
    RosterSlot.DEF,
)


@dataclass(frozen=True)
class Scorer:
    player_id: str
    position: Position
    team: str | None
    """His club that week; ``None``: not known, or a season's total."""
    points: float
    name: str | None = None
    line: str | None = None


def week_scorers(rows: Sequence[SleeperStatRow], scoring: ScoringSettings) -> list[Scorer]:
    """Everyone who played a week, from that week's stats rows."""
    points = week_points(rows, ppr=0.0, scoring=scoring)
    table = league_table(scoring)
    found: dict[str, Scorer] = {}
    for row in rows:
        position = position_of(row)
        if row.player_id in found or row.player_id not in points or position not in POSITIONS:
            continue
        found[row.player_id] = Scorer(
            row.player_id,
            position,
            _club(row, position),
            round(points[row.player_id] + unpaid_points(row, table), 2),
            _name(row),
            stat_line(row.stats),
        )
    return list(found.values())


def _club(row: SleeperStatRow, position: Position) -> str | None:
    if position is Position.DEF:
        return normalize_team(row.player_id)
    return normalize_team(row.team or (None if row.player is None else row.player.team))


def _name(row: SleeperStatRow) -> str | None:
    player = row.player
    if player is None:
        return None
    return " ".join(p for p in (player.first_name, player.last_name) if p) or None


def _order(scorer: Scorer) -> tuple[float, str, str]:
    """Most points first; level ones by name."""
    return (-scorer.points, (scorer.name or "").casefold(), scorer.player_id)


def leaders(scorers: Collection[Scorer]) -> dict[Position, list[Scorer]]:
    found: dict[Position, list[Scorer]] = {}
    for position in POSITIONS:
        ranked = sorted((s for s in scorers if s.position is position), key=_order)
        if len(ranked) > SHOWN:
            last = ranked[SHOWN - 1].points
            ranked = [s for i, s in enumerate(ranked) if i < SHOWN or s.points == last]
        found[position] = ranked
    return found


def best_team(
    scorers: Collection[Scorer], seats: Sequence[RosterSlot]
) -> list[tuple[RosterSlot, Scorer | None]]:
    """The most points ``seats`` could have scored, seat by seat in their order, by the
    function Lineup regret uses. Seats for defensive players are left out: none are
    listed. A seat nobody can fill has ``None``."""
    seats = [s for s in seats if s.eligible & set(POSITIONS)]
    pool: dict[str, Scorer] = {}
    for position in POSITIONS:
        ranked = sorted((s for s in scorers if s.position is position), key=_order)
        pool.update({s.player_id: s for s in ranked[:_DEEP]})
    positions = {p: s.position for p, s in pool.items()}
    worth = {p: s.points for p, s in pool.items()}
    seated: dict[RosterSlot, list[Scorer]] = {}
    for player_id, slot in seated_lineup(seats, list(pool), positions, worth):
        seated.setdefault(slot, []).append(pool[player_id])
    for found in seated.values():
        found.sort(key=_order)
    return [(seat, seated[seat].pop(0) if seated.get(seat) else None) for seat in seats]


def total(lineup: Sequence[tuple[RosterSlot, Scorer | None]]) -> float:
    return round(sum(s.points for _, s in lineup if s is not None), 2)


def season_scorers(
    weeks: Sequence[Mapping[str, float]], positions: Mapping[str, Position]
) -> list[Scorer]:
    """Each player's points over ``weeks`` (week by week, as the pages show them)."""
    totals: dict[str, float] = {}
    for week in weeks:
        for player_id, points in week.items():
            totals[player_id] = totals.get(player_id, 0.0) + points
    return [
        Scorer(p, positions[p], None, round(points, 2))
        for p, points in totals.items()
        if positions.get(p) in POSITIONS
    ]
