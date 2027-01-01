"""The playoffs as a drawn bracket (issue #2037): every round's games, the points of the
rounds played and each side's chance in the games still open. Pure: no I/O.

Read off the same :class:`~ontheclock.playoffodds.bracket.Parsed` bracket the title odds
use; it works out no chance of its own.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from ontheclock.playoffodds.bracket import Game, Parsed

__all__ = ["BracketGame", "BracketRound", "BracketSide", "RoundClock", "draw_rounds"]


@dataclass(frozen=True)
class BracketSide:
    team: int | None = None
    """``None``: not known yet."""
    seed: int | None = None
    """1 is the best."""
    points: float | None = None
    """Points scored in this round so far (``None``: none of its weeks played)."""
    chance: float | None = None
    """Chance to win this game, for a game still open in the round being played."""
    either: tuple[int, ...] = ()
    """For an unknown side: the two teams whose winner it will be, when both are known."""


@dataclass(frozen=True)
class BracketGame:
    a: BracketSide
    b: BracketSide | None
    """``None``: a bye."""
    winner: int | None = None


@dataclass(frozen=True)
class BracketRound:
    name: str
    weeks: tuple[int, ...]
    """The league weeks the round is played in."""
    games: tuple[BracketGame, ...]
    """In bracket order: games ``2k`` and ``2k + 1`` feed game ``k`` of the next round."""
    weeks_played: int = 0
    current: bool = False


@dataclass(frozen=True)
class RoundClock:
    """What the calendar and the scores say about each round (0 is the first)."""

    name: Callable[[int], str]
    weeks: Callable[[int], tuple[int, ...]]
    weeks_played: Callable[[int], int]
    points: Callable[[int, int], float]
    """``(team, round)`` -> the points scored in the round's played weeks."""


def draw_rounds(
    parsed: Parsed,
    *,
    rounds: int,
    seed: Mapping[int, int],
    reseed: bool,
    clock: RoundClock,
    chances: Mapping[int, float],
) -> tuple[BracketRound, ...]:
    """Every round of the bracket. ``chances``: each team's chance to win the current
    round, as the title odds have it. Empty when the earlier rounds aren't known."""
    live = parsed.field
    now = rounds if live is None else live.round_index
    if len(parsed.played) != now:
        return ()
    games: tuple[Game, ...] = ()
    every: list[tuple[Game, ...]] = []
    for r in range(rounds):
        if r < now:
            games = parsed.played[r]
        elif live is not None and r == now:
            games = live.games
        else:
            games = _later(games, reseed, rested=r == now + 1)
        every.append(games)
    out: list[BracketRound] = []
    for r, games in enumerate(_arranged(every, seed, reseed)):
        # A reseeding league's later games wait on no one game in particular.
        before = out[-1] if out and not reseed else None
        drawn = tuple(
            _game(
                g,
                settled=r <= now,
                side=_Sides(r, seed, clock, chances if r == now else {}, before),
                k=k,
            )
            for k, g in enumerate(games)
        )
        weeks_played = clock.weeks_played(r)
        out.append(BracketRound(clock.name(r), clock.weeks(r), drawn, weeks_played, r == now))
    return tuple(out)


def _arranged(
    every: list[tuple[Game, ...]], seed: Mapping[int, int], reseed: bool
) -> list[tuple[Game, ...]]:
    """The same bracket however the platform listed it: the better seed's half first, at
    every join, and games ``2k`` and ``2k + 1`` still feeding game ``k``."""

    def best(teams: tuple[int | None, ...]) -> int:
        return min((seed.get(t, 99) for t in teams if t is not None), default=99)

    halved = all(len(b) == max(len(a) // 2, 1) for a, b in itertools.pairwise(every))
    if reseed or not halved or len(every[-1]) != 1:
        return [
            tuple(sorted((_turned(g, best) for g in games), key=lambda g: best((g.a, g.b))))
            for games in every
        ]

    def walk(r: int, k: int) -> tuple[int, list[list[Game]]]:
        """The half of the bracket under game ``k`` of round ``r``: its best seed and its
        games by round."""
        g = every[r][k]
        if r == 0 or 2 * k + 1 >= len(every[r - 1]):
            return best((g.a, g.b)), [[] for _ in range(r)] + [[_turned(g, best)]]
        left, right = walk(r - 1, 2 * k), walk(r - 1, 2 * k + 1)
        if right[0] < left[0]:
            left, right = right, left
            g = Game(g.b, g.a, g.winner)
        under = [x + y for x, y in zip(left[1], right[1], strict=True)]
        return min(left[0], best((g.a, g.b))), [*under, [g]]

    return [tuple(games) for games in walk(len(every) - 1, 0)[1]]


def _turned(g: Game, best: Callable[[tuple[int | None, ...]], int]) -> Game:
    if g.a is None or g.b is None or best((g.a,)) <= best((g.b,)):
        return g
    return Game(g.b, g.a, g.winner)


def _later(before: tuple[Game, ...], reseed: bool, *, rested: bool) -> tuple[Game, ...]:
    """A round not reached yet. A fixed bracket takes its winners in order (the ones known);
    a reseeding league's pairings aren't fixed. ``rested``: in ``before`` a team with no
    opponent had a bye (later on it only means the opponent isn't known)."""
    count = max(len(before) // 2, 1)
    if reseed:
        return tuple(Game(None, None) for _ in range(count))

    def through(i: int) -> int | None:
        if i >= len(before):
            return None
        g = before[i]
        return g.a if rested and g.winner is None and g.b is None else g.winner

    return tuple(Game(through(2 * k), through(2 * k + 1)) for k in range(count))


@dataclass(frozen=True)
class _Sides:
    round: int
    seed: Mapping[int, int]
    clock: RoundClock
    chances: Mapping[int, float]
    before: BracketRound | None

    def of(self, team: int | None, place: int, winner: int | None) -> BracketSide:
        """``place``: the side's feeder game in the round before."""
        if team is None:
            return BracketSide(either=_either(self.before, place))
        played = self.clock.weeks_played(self.round)
        scored = self.clock.points(team, self.round) if played else None
        rank = self.seed.get(team)
        return BracketSide(
            team,
            None if rank is None else rank + 1,
            None if scored is None else round(scored, 2),
            None if winner is not None else self.chances.get(team),
        )


def _game(g: Game, *, settled: bool, side: _Sides, k: int) -> BracketGame:
    if settled and g.a is None and g.b is not None:
        g = Game(g.b, None, g.winner)
    if settled and g.a is not None and g.b is None:
        return BracketGame(side.of(g.a, 2 * k, g.a), None, g.a)
    return BracketGame(side.of(g.a, 2 * k, g.winner), side.of(g.b, 2 * k + 1, g.winner), g.winner)


def _either(before: BracketRound | None, i: int) -> tuple[int, ...]:
    """The two teams of the earlier game an unknown side waits on."""
    if before is None or i >= len(before.games):
        return ()
    game = before.games[i]
    if game.b is None or game.a.team is None or game.b.team is None:
        return ()
    return (game.a.team, game.b.team)
