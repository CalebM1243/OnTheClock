"""An ESPN league's own playoff bracket (issue #949), as a ``bracket.Parsed``.

The extension reads the schedule's winners-bracket games (``playoffTierType`` is
``WINNERS_BRACKET``; a consolation game is never sent): per matchup period, the home and
away team (a bye has no away team) and ESPN's own ``winner``. This follows the bracket
from the seeds round by round with those real games: a decided game is as ESPN decided
it, a pairing ESPN made by hand is played as ESPN made it, and a round ESPN has not
listed yet (or lists in part) is filled from the winners. The teams in the field are the
ones ESPN's first round names (its own seeding and tie-breaks decide who is in), with
byes it leaves out going to the best seeds not named. Anything that makes no sense raises
``ValueError`` and the caller rebuilds the bracket from the seeds.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ontheclock.backtest.season import bracket_order
from ontheclock.playoffodds.bracket import Field, Game, Parsed, _reseeded

__all__ = ["EspnBracketGame", "field_from_espn"]

HOME = "HOME"
AWAY = "AWAY"


@dataclass(frozen=True)
class EspnBracketGame:
    week: int
    """The matchup period (ESPN's own number; the first playoff one follows the regular season)."""
    home: int
    away: int | None
    """``None``: a bye."""
    winner: str = "UNDECIDED"
    """``HOME``, ``AWAY`` or ``UNDECIDED``."""


def _side(game: EspnBracketGame) -> int | None:
    if game.winner == HOME:
        return game.home
    if game.winner == AWAY and game.away is not None:
        return game.away
    return None


def field_from_espn(
    listed: Sequence[EspnBracketGame],
    *,
    seeded: Sequence[int],
    playoff_teams: int,
    regular_weeks: int,
    reseed: bool,
) -> Parsed:
    """The bracket as ESPN plays it. ``seeded``: the teams in our seed order (best first),
    which stands in for ESPN's own where it is not sent (ties, re-seeding)."""
    need = min(playoff_teams, len(seeded))
    if need < 2:
        raise ValueError("the playoffs need two teams")
    seed = {t: i for i, t in enumerate(seeded)}
    by_week = _by_week(listed, seed, regular_weeks)
    rounds = math.ceil(math.log2(need))
    weeks = sorted(by_week)
    if not weeks or len(weeks) > rounds:
        raise ValueError("the bracket's rounds do not make sense")
    counts = (1,) * rounds
    base = Field((), 0, rounds, seed, reseed, counts)
    games = _first_round(by_week[weeks[0]], seed, seeded, need, rounds)
    out: dict[int, int] = {}
    played: list[tuple[Game, ...]] = []
    for r in range(rounds):
        winners: list[int | None] = []
        for g in games:
            won = g.winner if g.winner is not None else (g.b if g.a is None else g.a)
            winners.append(won)
            loser = g.b if won == g.a else g.a
            if g.winner is not None and g.a is not None and g.b is not None and loser is not None:
                out[loser] = r  # a decided game: its loser is out even if others are not
        if any(g.a is not None and g.b is not None and g.winner is None for g in games):
            now = Field(tuple(games), r, rounds, seed, reseed, counts)
            return Parsed(now, None, out, tuple(played))
        played.append(tuple(Game(g.a, g.b, w) for g, w in zip(games, winners, strict=True)))
        alive = [w for w in winners if w is not None]
        if len(alive) <= 1:
            return Parsed(None, alive[0] if alive else None, out, tuple(played))
        base = Field((), r + 1, rounds, seed, reseed, counts)
        games = _next_round(by_week.get(regular_weeks + 2 + r), winners, alive, base)
    raise ValueError("the bracket has more rounds than its teams give")


def _by_week(
    listed: Sequence[EspnBracketGame], seed: Mapping[int, int], regular_weeks: int
) -> dict[int, list[EspnBracketGame]]:
    by_week: dict[int, list[EspnBracketGame]] = defaultdict(list)
    for game in listed:
        if game.week <= regular_weeks:
            raise ValueError("a bracket game in the regular season")
        if game.home not in seed or (game.away is not None and game.away not in seed):
            raise ValueError("the bracket names a team that is not in the league")
        if game.winner not in (HOME, AWAY, "UNDECIDED"):
            raise ValueError("a bracket game with an unknown winner")
        if game.away == game.home:
            raise ValueError("a team plays itself")
        by_week[game.week].append(game)
    weeks = sorted(by_week)
    if weeks and (weeks[0] != regular_weeks + 1 or weeks != list(range(weeks[0], weeks[-1] + 1))):
        raise ValueError("the bracket's rounds have a gap or do not start after the regular season")
    return by_week


def _in_bracket_order(entities: Sequence[Game], seed: Mapping[int, int]) -> list[Game]:
    """Games (and byes) in bracket order, the best seed first against the worst: neighbours
    meet in the next round, so a bye shares its half with a game."""

    def rank(g: Game) -> tuple[int, int]:
        best = min(seed.get(t, 99) for t in (g.a, g.b) if t is not None)
        return (0 if g.b is None else 1, best)  # ESPN rests its top seeds: byes rank first

    ranked = sorted(range(len(entities)), key=lambda i: rank(entities[i]))
    return [entities[ranked[place]] for place in bracket_order(len(entities))]


def _first_round(
    listed: Sequence[EspnBracketGame],
    seed: Mapping[int, int],
    seeded: Sequence[int],
    need: int,
    rounds: int,
) -> list[Game]:
    """The first round: the teams ESPN names, plus the best seeds it leaves out as byes."""
    named: list[int] = []
    for g in listed:
        named.extend(t for t in (g.home, g.away) if t is not None)
    if len(named) != len(set(named)):
        raise ValueError("a team plays twice in a round")
    if len(named) > need:
        raise ValueError("the bracket names more teams than make the playoffs")
    field = [*named, *[t for t in seeded if t not in set(named)][: need - len(named)]]
    two_sided = [g for g in listed if g.away is not None]
    resting = [t for t in field if t not in {x for g in two_sided for x in (g.home, g.away)}]
    if len(resting) != (1 << rounds) - need:
        raise ValueError("the first round does not match the size of the field")
    entities = [Game(g.home, g.away, _side(g)) for g in two_sided]
    entities += [Game(t, None) for t in resting]
    return _in_bracket_order(entities, seed)


def _next_round(
    listed: Sequence[EspnBracketGame] | None,
    winners: Sequence[int | None],
    alive: Sequence[int],
    base: Field,
) -> list[Game]:
    """A later round: ESPN's games that are known, the rest from the winners. A one-sided
    game here means the opponent is not known yet."""
    if base.reseed:
        derived = _reseeded(base, alive)
    else:
        derived = [Game(a, b) for a, b in zip(winners[::2], winners[1::2], strict=True)]
    known = [g for g in listed or () if g.away is not None]
    if not known:
        return derived
    named = [t for g in known for t in (g.home, g.away)]
    if len(named) != len(set(named)) or not set(named) <= set(alive):
        raise ValueError("the bracket names teams that are no longer in")
    by_pair = {frozenset((g.home, g.away)): g for g in known}
    if set(by_pair) <= {frozenset((g.a, g.b)) for g in derived}:
        # What ESPN lists are games the winners make: keep the order, add its winners.
        return [
            Game(g.a, g.b, _side(by_pair[frozenset((g.a, g.b))]))
            if g.b is not None and frozenset((g.a, g.b)) in by_pair
            else g
            for g in derived
        ]
    left = [t for t in alive if t not in set(named)]
    left.sort(key=lambda t: base.seed.get(t, 99))
    entities = [Game(g.home, g.away, _side(g)) for g in known]
    entities += [Game(left[i], left[-1 - i]) for i in range(len(left) // 2)]
    return _in_bracket_order(entities, base.seed)
