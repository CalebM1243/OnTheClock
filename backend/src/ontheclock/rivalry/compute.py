"""Head-to-head records between a league's teams, from the games they played.

Platform-free and pure: the caller turns a platform's matchups into :class:`Game` rows
(regular season only) and this adds them up. Teams are small integers (the current
season's team numbers); no names or account ids come in or go out.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

TOP_GAMES = 5
EPS = 1e-9


@dataclass(frozen=True)
class Game:
    season: int
    week: int
    team_a: int
    team_b: int
    points_a: float
    points_b: float

    @property
    def margin(self) -> float:
        return abs(self.points_a - self.points_b)

    @property
    def winner(self) -> int | None:
        if self.points_a > self.points_b + EPS:
            return self.team_a
        if self.points_b > self.points_a + EPS:
            return self.team_b
        return None


@dataclass(frozen=True)
class Pair:
    """The record of the lower-numbered team (``team_a``) against ``team_b``."""

    team_a: int
    team_b: int
    wins_a: int
    wins_b: int
    ties: int
    points_a: float
    points_b: float

    @property
    def games(self) -> int:
        return self.wins_a + self.wins_b + self.ties


@dataclass(frozen=True)
class Rivalries:
    pairs: tuple[Pair, ...]
    closest: tuple[Game, ...]
    """Smallest margin first."""
    blowouts: tuple[Game, ...]
    """Biggest margin first."""
    games: int
    seasons: int


def rivalries(games: Iterable[Game]) -> Rivalries:
    """Add up ``games``. A game of a team against itself is ignored."""
    tally: dict[tuple[int, int], list[float]] = defaultdict(lambda: [0, 0, 0, 0.0, 0.0])
    kept: list[Game] = []
    for game in games:
        if game.team_a == game.team_b:
            continue
        kept.append(game)
        low, high = sorted((game.team_a, game.team_b))
        row = tally[(low, high)]
        low_points = game.points_a if game.team_a == low else game.points_b
        high_points = game.points_b if game.team_a == low else game.points_a
        winner = game.winner
        if winner is None:
            row[2] += 1
        elif winner == low:
            row[0] += 1
        else:
            row[1] += 1
        row[3] += low_points
        row[4] += high_points
    pairs = tuple(
        Pair(low, high, int(r[0]), int(r[1]), int(r[2]), round(r[3], 2), round(r[4], 2))
        for (low, high), r in sorted(tally.items())
    )
    order = sorted(kept, key=lambda g: (g.margin, -g.season, g.week, g.team_a, g.team_b))
    blow = sorted(kept, key=lambda g: (-g.margin, -g.season, g.week, g.team_a, g.team_b))
    return Rivalries(
        pairs,
        tuple(g for g in order if g.winner is not None)[:TOP_GAMES],
        tuple(blow[:TOP_GAMES]),
        len(kept),
        len({g.season for g in kept}),
    )
