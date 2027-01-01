"""Where each team stands at each position (issue #1984): the points its best lineup is
expected to score there, a week, over the weeks left, and its place in the league.

It describes the league and advises nothing: a test on past seasons found no gain in
aiming trades at another team's needs. Pure; the numbers are the trade analyzer's
(:mod:`ontheclock.trades.points`).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ontheclock.domain.enums import Position
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers.replay import best_lineup


@dataclass(frozen=True)
class PositionStrength:
    position: Position
    points: float
    """Expected points a week, to one decimal."""
    place: int
    """1 is the most; equal numbers share a place."""


@dataclass(frozen=True)
class TeamStrength:
    team_id: str
    positions: tuple[PositionStrength, ...]


@dataclass(frozen=True)
class Strengths:
    week: int
    weeks: int
    """Weeks the averages are over (:meth:`PlayerPoints.window`)."""
    teams: tuple[TeamStrength, ...]
    """Teams with someone on the roster who can play; the others have no place."""


def _by_position(
    points: PlayerPoints, positions: dict[str, Position], team: TradeTeam, weeks: int
) -> dict[Position, float]:
    """The team's points a week by position: each week's best lineup, each starter under
    his own position (a flex starter too)."""
    totals: dict[Position, float] = {}
    for week in range(weeks):
        worth = {p: points.weekly(p)[week] for p in team.active}
        for player in best_lineup(points.league.seats, team.active, positions, worth):
            position = positions[player]
            totals[position] = totals.get(position, 0.0) + worth[player]
    return {position: total / weeks for position, total in totals.items()}


def _shown(league: TradeLeague, found: Sequence[dict[Position, float]]) -> list[Position]:
    """The positions a lineup of this league can hold and somebody scores at, in the usual
    order: never a row of zeros."""
    seats = {position for seat in league.seats for position in seat.eligible}
    return [p for p in Position if p in seats and any(team.get(p, 0.0) > 0 for team in found)]


def strengths(league: TradeLeague) -> Strengths:
    points = PlayerPoints(league)
    weeks = points.window()
    positions = {p: known.position for p, known in league.players.items() if known.position}
    teams = [team for team in league.teams if team.active]
    if weeks == 0:
        teams = []
    found = [_by_position(points, positions, team, weeks) for team in teams]
    shown = _shown(league, found)
    rounded = [{p: round(team.get(p, 0.0), 1) for p in shown} for team in found]
    return Strengths(
        week=league.week,
        weeks=weeks,
        teams=tuple(
            TeamStrength(
                team.team_id,
                tuple(
                    PositionStrength(p, mine[p], 1 + sum(other[p] > mine[p] for other in rounded))
                    for p in shown
                ),
            )
            for team, mine in zip(teams, rounded, strict=True)
        ),
    )
