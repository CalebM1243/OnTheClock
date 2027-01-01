"""Which players will score most over the whole NFL playoffs (#2221). Pure: the clubs'
chances (:mod:`ontheclock.lineups.nfl_bracket`) and each player's regular-season games in,
one number each out.

A player is expected to score his average over the last :data:`RECENT` games he played,
once for each game his club is expected to have left. A player on injured reserve counts
for nothing; other hurt players keep their number and carry the tag.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ontheclock.domain.nfl import team_code
from ontheclock.lineups.nfl_bracket import Club

RECENT = 8
SCORINGS = {"ppr": "pts_ppr", "half": "pts_half_ppr", "std": "pts_std"}
POSITIONS = ("QB", "RB", "WR", "TE", "K", "DEF")
MOST = 60
"""The most players listed at one position."""
SEASON_OVER_FOR = frozenset({"IR"})


@dataclass(frozen=True)
class Scored:
    """One player's regular season."""

    player_id: str
    name: str
    position: str
    team: str
    points: tuple[float, ...]
    """One for each game he played, oldest first."""


@dataclass(frozen=True)
class Pick:
    player_id: str
    name: str
    position: str
    team: str
    per_game: float
    games: int
    """How many games the average is over."""
    games_left: float
    expected: float
    injury: str | None
    final: float
    """The chance his club reaches the Super Bowl."""
    out: bool


def _points(stats: Mapping[str, Any], key: str) -> float | None:
    value = stats.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def _name(player: Mapping[str, Any], fallback: str) -> str:
    whole = f"{player.get('first_name') or ''} {player.get('last_name') or ''}".strip()
    return whole or fallback


def scored(weeks: Sequence[object], scoring: str) -> list[Scored]:
    """Every player with a game, from Sleeper's weekly stat rows, week 1 first."""
    key = SCORINGS[scoring]
    found: dict[str, tuple[str, str, str, list[float]]] = {}
    for week in weeks:
        for row in week if isinstance(week, list) else []:
            if not isinstance(row, Mapping):
                continue
            stats, player = row.get("stats"), row.get("player")
            pid = row.get("player_id")
            if not (isinstance(pid, str) and isinstance(stats, Mapping)):
                continue
            player = player if isinstance(player, Mapping) else {}
            position = str(player.get("position"))
            team = team_code(str(row.get("team") or player.get("team") or ""))
            points = _points(stats, key)
            played = stats.get("gp") or stats.get("gms_active") or position == "DEF"
            if position not in POSITIONS or team is None or points is None or not played:
                continue
            games = found[pid][3] if pid in found else []
            games.append(points)
            found[pid] = (_name(player, pid), position, team, games)
    return [Scored(pid, n, p, t, tuple(g)) for pid, (n, p, t, g) in found.items()]


def picks(
    players: Sequence[Scored], clubs: Sequence[Club], injuries: Mapping[str, str]
) -> list[Pick]:
    """The players of the clubs in the playoffs, most expected points first, up to
    :data:`MOST` at each position."""
    by_team = {c.team: c for c in clubs}
    out = []
    for player in players:
        club = by_team.get(player.team)
        recent = player.points[-RECENT:]
        if club is None or not recent:
            continue
        per_game = sum(recent) / len(recent)
        injury = injuries.get(player.player_id)
        counted = 0.0 if injury in SEASON_OVER_FOR else per_game
        out.append(
            Pick(
                player_id=player.player_id,
                name=player.name,
                position=player.position,
                team=player.team,
                per_game=per_game,
                games=len(recent),
                games_left=club.games_left,
                expected=counted * club.games_left,
                injury=injury,
                final=club.super_bowl,
                out=club.out,
            )
        )
    out.sort(key=lambda p: (-p.expected, -p.per_game, p.name))
    listed: dict[str, int] = {}
    kept = []
    for pick in out:
        listed[pick.position] = listed.get(pick.position, 0) + 1
        if listed[pick.position] <= MOST:
            kept.append(pick)
    return kept
