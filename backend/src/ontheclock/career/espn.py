"""Your record in an ESPN league, season by season (issue #2537), worked out from the
games the extension sent (:mod:`ontheclock.rivalry`). Those are regular-season games
between managers who are still in the league, so it is never a final record or place."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from ontheclock.rivalry.compute import Game

FEWEST_GAMES = 3
"""A season with fewer games than this says too little to be shown."""


@dataclass(frozen=True)
class Season:
    season: int
    wins: int
    losses: int
    ties: int
    points_per_game: float
    games: int


def my_seasons(games: Iterable[Game], my_team: int) -> list[Season]:
    """Newest first. Seasons with fewer than :data:`FEWEST_GAMES` of your games are left
    out."""
    mine: dict[int, list[tuple[float, Game]]] = {}
    for game in games:
        if my_team in (game.team_a, game.team_b):
            scored = game.points_a if game.team_a == my_team else game.points_b
            mine.setdefault(game.season, []).append((scored, game))
    out = []
    for season in sorted(mine, reverse=True):
        played = mine[season]
        if len(played) < FEWEST_GAMES:
            continue
        wins = sum(g.winner == my_team for _, g in played)
        ties = sum(g.winner is None for _, g in played)
        out.append(
            Season(
                season,
                wins,
                len(played) - wins - ties,
                ties,
                round(sum(p for p, _ in played) / len(played), 2),
                len(played),
            )
        )
    return out
