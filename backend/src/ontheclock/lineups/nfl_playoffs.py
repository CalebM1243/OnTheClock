"""The playoff bracket as the page shows it (#2222): each round's games in seed order,
who moves on, the places still to be decided, and each game's best players. Pure."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ontheclock.lineups.nfl_bracket import CONFERENCES
from ontheclock.lineups.nfl_games import NflGame
from ontheclock.lineups.playoff_pool import Scored

ROUND_NAMES = ("Wild card", "Divisional", "Conference championships", "Super Bowl")
GAMES = (6, 4, 2, 1)
BEST = 4
"""How many players of each club a game lists."""


@dataclass(frozen=True)
class Star:
    player_id: str
    name: str
    position: str
    team: str
    points: float


def conference(game: NflGame) -> str | None:
    """``None``: the Super Bowl."""
    for name, clubs in CONFERENCES.items():
        if game.home in clubs and game.away in clubs:
            return name
    return None


def winner(game: NflGame) -> str | None:
    if game.state != "over" or game.home_score is None or game.away_score is None:
        return None
    if game.home_score == game.away_score:
        return None
    return game.home if game.home_score > game.away_score else game.away


def ordered(games: Sequence[NflGame], seeds: Mapping[str, Sequence[str]] | None) -> list[NflGame]:
    """AFC before NFC, the game of the best seed first; canceled rows (games that never
    were) left out."""
    place = {t: n for order in (seeds or {}).values() for n, t in enumerate(order)}

    def key(game: NflGame) -> tuple[str, int, str]:
        best = min(place.get(game.home, 99), place.get(game.away, 99))
        return (conference(game) or "Z", best, str(game.kickoff))

    return sorted((g for g in games if g.state != "canceled"), key=key)


def stars(players: Sequence[Scored], game: NflGame) -> list[Star]:
    """The best of each club in this round, the away club first. ``players`` hold the
    round's points alone."""
    out: list[Star] = []
    for team in (game.away, game.home):
        mine = sorted(
            (p for p in players if p.team == team and p.points),
            key=lambda p: (-p.points[-1], p.name),
        )
        out += [Star(p.player_id, p.name, p.position, p.team, p.points[-1]) for p in mine[:BEST]]
    return out
