"""An ESPN league's own playoff bracket (issue #949), as a ``bracket.Parsed``.

The extension reads the schedule's winners-bracket games (``playoffTierType`` is
``WINNERS_BRACKET``; a consolation game is never sent): per matchup period, the home and
away team (a bye has no away team) and ESPN's own ``winner``. This follows the bracket
from the seeds round by round with those real games: a decided game is as ESPN decided
it, a pairing ESPN made by hand is played as ESPN made it, and a round ESPN has not
listed yet is the next round of the winners. Anything that makes no sense raises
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
    """The bracket as ESPN plays it. ``seeded``: the teams in seed order (best first)."""
    field_teams = list(seeded[:playoff_teams])
    if len(field_teams) < 2:
        raise ValueError("the playoffs need two teams")
    seed = {t: i for i, t in enumerate(seeded)}
    rounds = math.ceil(math.log2(len(field_teams)))
    size = 1 << rounds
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
    if weeks and (weeks != list(range(weeks[0], weeks[0] + len(weeks))) or len(weeks) > rounds):
        raise ValueError("the bracket's rounds do not make sense")
    if weeks and weeks[0] != regular_weeks + 1:
        raise ValueError("the bracket does not start after the regular season")
    counts = (1,) * rounds
    slots: list[int | None] = [
        field_teams[s] if s < len(field_teams) else None for s in bracket_order(size)
    ]
    out: dict[int, int] = {}
    for r in range(rounds):
        pairs = list(zip(slots[::2], slots[1::2], strict=True))
        games = _round(by_week.get(regular_weeks + 1 + r), pairs, seed)
        if games is None:  # ESPN lists nothing for this round yet: it is the winners' round
            return Parsed(Field(_games_of(pairs), r, rounds, seed, reseed, counts), None, out)
        if any(g.a is not None and g.b is not None and g.winner is None for g in games):
            return Parsed(Field(tuple(games), r, rounds, seed, reseed, counts), None, out)
        winners: list[int | None] = []
        for g in games:
            won = g.winner if g.winner is not None else (g.b if g.a is None else g.a)
            winners.append(won)
            loser = g.b if won == g.a else g.a
            if g.a is not None and g.b is not None and loser is not None:
                out[loser] = r
        alive = [w for w in winners if w is not None]
        if len(alive) <= 1:
            return Parsed(None, alive[0] if alive else None, out)
        base = Field((), r, rounds, seed, reseed, counts)
        slots = [t for g in _reseeded(base, alive) for t in (g.a, g.b)] if reseed else list(winners)
    raise ValueError("the bracket has more rounds than its teams give")


def _games_of(pairs: Sequence[tuple[int | None, int | None]]) -> tuple[Game, ...]:
    return tuple(Game(a, b) for a, b in pairs)


def _round(
    listed: Sequence[EspnBracketGame] | None,
    pairs: Sequence[tuple[int | None, int | None]],
    seed: Mapping[int, int],
) -> list[Game] | None:
    """The round's games in bracket order with ESPN's winners, ``None`` when ESPN lists none."""
    if not listed:
        return None
    two_sided = [g for g in listed if g.away is not None]
    actual = {frozenset((g.home, g.away)): g for g in two_sided}
    if len(actual) != len(two_sided):
        raise ValueError("a pairing is listed twice")
    expected = {frozenset(p) for p in pairs if p[0] is not None and p[1] is not None}
    if set(actual) == expected:
        out: list[Game] = []
        for a, b in pairs:
            if a is None or b is None:
                out.append(Game(a, b))
                continue
            g = actual[frozenset((a, b))]
            out.append(Game(a, b, _side(g)))
        return out
    # A pairing ESPN made by hand: play the games as ESPN lists them, if they are the
    # teams still in and no one else (a bye team is one the listing leaves out).
    still = {t for p in pairs for t in p if t is not None}
    named = {t for g in two_sided for t in (g.home, g.away)}
    byes = still - named
    if not named <= still:
        raise ValueError("the bracket's teams are not the teams still in")
    games = [Game(g.home, g.away, _side(g)) for g in two_sided]
    games += [Game(t, None) for t in sorted(byes, key=lambda t: seed.get(t, 99))]
    if len(games) & (len(games) - 1):
        raise ValueError("the bracket is not a whole number of games wide")
    return games
