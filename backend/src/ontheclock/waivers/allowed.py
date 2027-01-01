"""What each NFL defense has given up to each position, in a league's scoring (issue
#2074). Pure. It describes games that were played; nothing here advises, and the waiver
helper doesn't read it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.waivers.stats import SeasonStats

POSITIONS = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K)
RECENT = 4
MIN_WEEKS = 2
"""Fewer finished weeks than this say nothing about a defense yet."""

Games = Mapping[int, Mapping[str, str]]
"""By week, each club's opponent in the games that are over."""


@dataclass(frozen=True)
class Allowed:
    team: str
    games: int
    per_game: float
    place: int
    """1: the most points given up a game. Ties share a place."""
    recent: float
    """Points a game over its last :data:`RECENT` games."""


def _scored(stats: SeasonStats, games: Games) -> dict[tuple[int, str, Position], float]:
    """Points by (week, the defense that gave them up, position)."""
    out: dict[tuple[int, str, Position], float] = {}
    for week, opponents in games.items():
        for player_id, points in stats.shown_points(week).items():
            position = stats.positions.get(player_id)
            # The club he played for that week: a later trade moves nothing.
            club = stats.team_before(player_id, week + 1)
            against = None if club is None else opponents.get(club)
            if position in POSITIONS and against is not None:
                key = (week, against, position)
                out[key] = out.get(key, 0.0) + points
    return out


def allowed(stats: SeasonStats, games: Games) -> dict[Position, list[Allowed]]:
    """Each position's defenses, the most generous first; a defense with no game is left
    out. A bye adds no game."""
    scored = _scored(stats, games)
    weeks = sorted(games)
    out: dict[Position, list[Allowed]] = {}
    for position in POSITIONS:
        found: list[tuple[str, list[float]]] = []
        for team in sorted(NFL_TEAMS):
            values = [scored.get((w, team, position), 0.0) for w in weeks if team in games[w]]
            if values:
                found.append((team, values))
        means = {team: round(sum(v) / len(v), 2) for team, v in found}
        rows = [
            Allowed(
                team,
                len(v),
                means[team],
                1 + sum(other > means[team] for other in means.values()),
                round(sum(v[-RECENT:]) / len(v[-RECENT:]), 2),
            )
            for team, v in found
        ]
        out[position] = sorted(rows, key=lambda r: (r.place, r.team))
    return out
