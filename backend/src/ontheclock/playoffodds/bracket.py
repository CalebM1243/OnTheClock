"""Title odds once the playoffs have started (issue #949): the real bracket, and the
chance each team still in wins it. Pure: no I/O.

**The bracket.** A :class:`Field` is the round being played, as pairs in bracket order
(neighbouring pairs meet in the next round), who is still in, and the league's rules:
rounds of one or two weeks, and whether the best seed left plays the worst after each
round (``reseed``). It is read from Sleeper's ``winners_bracket`` (:func:`field_from_sleeper`,
following only the games that lead to the title, so a consolation game or a third-place
game is ignored and a hand-changed pairing is followed), or rebuilt from the seeds and
the finished playoff weeks with the rules of :mod:`ontheclock.backtest.season`
(:func:`field_from_seeds`), which is also how an ESPN league is read until its
own bracket is. A tied game goes to the higher seed, as on both platforms.

**The odds.** A game between ``a`` and ``b`` is won by ``a`` with chance
``Phi((mean_a - mean_b) / sqrt(var_a + var_b))``: each side's mean is its projected
points over the round's weeks, its variance the weeks still to play times one weekly
spread squared. The week being played has the Lineup tab's own chance instead, where the
lineups are known (:class:`PairForecast`). Every way the bracket can go is followed and
the chances added up (:func:`title_odds`): no random draws, except a reseeding bracket of more than
:data:`EXACT_TEAMS` teams, which draws :data:`DRAWS` brackets with a fixed seed.
"""

from __future__ import annotations

import dataclasses
import math
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ontheclock.backtest.season import bracket_order

__all__ = [
    "DRAWS",
    "EXACT_TEAMS",
    "SPREAD_SHARE",
    "Field",
    "Forecast",
    "Game",
    "PairForecast",
    "Parsed",
    "beat_chance",
    "field_from_seeds",
    "field_from_sleeper",
    "round_name",
    "title_odds",
    "win_this_round",
]

SPREAD_SHARE = 0.22
"""A team's weekly spread as a share of the league's average team score in the regular
season (about 28 points in a usual league). Fitted on 2022-2025 finished Sleeper
leagues; 24 and less was too sure of itself in 2025's finals."""
EXACT_TEAMS = 8
"""Most teams for which a reseeding bracket is followed path by path."""
DRAWS = 4000
"""Brackets drawn for a larger reseeding bracket (seeded, so the answer never wobbles)."""
MIN_WEEKS_VARIANCE = 1e-9

Forecast = Callable[[int, int], tuple[float, float]]
"""``(team, round_index)`` -> the mean and variance of the team's score over that round
(the round's weeks added; a week already played counts its points and no variance)."""


class PairForecast:
    """A :data:`Forecast` that also knows the chance of some games better than two bell
    curves do: ``beats(a, b, round_index)`` is ``a``'s chance, ``None`` where it doesn't."""

    def __init__(
        self,
        scores: Forecast,
        beats: Callable[[int, int, int], float | None],
    ) -> None:
        self._scores = scores
        self._beats = beats
        self._known: dict[tuple[int, int, int], float | None] = {}

    def __call__(self, team: int, round_index: int) -> tuple[float, float]:
        return self._scores(team, round_index)

    def beats(self, a: int, b: int, round_index: int) -> float | None:
        # Kept: a drawn bracket asks for the same game thousands of times.
        key = (a, b, round_index)
        if key not in self._known:
            self._known[key] = self._beats(a, b, round_index)
        return self._known[key]


@dataclass(frozen=True)
class Game:
    """One game of the round being played. ``b`` is ``None`` for a bye (and both are
    ``None`` for a slot nobody fills); ``winner`` is set once the platform has decided it."""

    a: int | None
    b: int | None
    winner: int | None = None


@dataclass(frozen=True)
class Field:
    games: tuple[Game, ...]
    """The round being played, in bracket order: games ``2k`` and ``2k + 1`` feed one
    game of the next round."""
    round_index: int
    """0 for the first round of the league's bracket."""
    rounds: int
    """Rounds the league's bracket has, the final included."""
    seed: Mapping[int, int]
    """Team -> its seed (0 is the best); breaks ties and re-seeds."""
    reseed: bool = False
    week_counts: tuple[int, ...] = ()
    """Weeks each round lasts, from the first round; empty: one each."""

    def teams(self) -> list[int]:
        """Every team still in, in bracket order."""
        out: list[int] = []
        for g in self.games:
            if g.winner is not None:
                out.append(g.winner)
            else:
                out.extend(t for t in (g.a, g.b) if t is not None)
        return out

    def weeks_in(self, round_index: int) -> int:
        counts = self.week_counts
        return counts[round_index] if 0 <= round_index < len(counts) else 1


@dataclass(frozen=True)
class Parsed:
    """A bracket as read: the round to play (``None`` when the final is decided), the
    champion if there is one, and the round (0-based) each team lost in."""

    field: Field | None
    champion: int | None
    out: Mapping[int, int]
    played: tuple[tuple[Game, ...], ...] = dataclasses.field(default=(), compare=False)
    """The games of the rounds before ``field``'s (every round once the final is decided),
    first round first, each in bracket order: what a drawn bracket shows. No odds read it."""


def round_name(field: Field | None, *, done: bool = False) -> str:
    """ "quarterfinals", "semifinals", "final", "done", else "round N"."""
    if done or field is None:
        return "done"
    left = field.rounds - field.round_index
    names = {1: "final", 2: "semifinals", 3: "quarterfinals"}
    return names.get(left, f"round {field.round_index + 1}")


# ---------------------------------------------------------------------- the odds


def _phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def beat_chance(field: Field, forecast: Forecast, round_index: int, a: int, b: int) -> float:
    """The chance ``a`` beats ``b`` in round ``round_index``; a tie goes to the better seed."""
    ma, va = forecast(a, round_index)
    mb, vb = forecast(b, round_index)
    variance = va + vb
    if variance <= MIN_WEEKS_VARIANCE:
        if ma == mb:
            return 1.0 if field.seed.get(a, 99) <= field.seed.get(b, 99) else 0.0
        return 1.0 if ma > mb else 0.0
    if (
        isinstance(forecast, PairForecast)
        and (known := forecast.beats(a, b, round_index)) is not None
    ):
        return known
    return _phi((ma - mb) / math.sqrt(variance))


def _game_dist(field: Field, forecast: Forecast, game: Game, r: int) -> dict[int, float]:
    if game.winner is not None:
        return {game.winner: 1.0}
    if game.a is None or game.b is None:
        only = game.a if game.a is not None else game.b
        return {} if only is None else {only: 1.0}
    p = beat_chance(field, forecast, r, game.a, game.b)
    return {game.a: p, game.b: 1.0 - p}


def _meet(
    field: Field, forecast: Forecast, r: int, x: Mapping[int, float], y: Mapping[int, float]
) -> dict[int, float]:
    if not x:
        return dict(y)
    if not y:
        return dict(x)
    out: dict[int, float] = defaultdict(float)
    for a, pa in x.items():
        for b, pb in y.items():
            p = beat_chance(field, forecast, r, a, b)
            out[a] += pa * pb * p
            out[b] += pa * pb * (1.0 - p)
    return dict(out)


def _fixed_odds(field: Field, forecast: Forecast) -> dict[int, float]:
    """A fixed bracket: each subtree's winner is worked out once, exactly."""
    r = field.round_index
    dists = [_game_dist(field, forecast, g, r) for g in field.games]
    while len(dists) > 1:
        r += 1
        dists = [
            _meet(field, forecast, r, x, y) for x, y in zip(dists[::2], dists[1::2], strict=False)
        ]
        if len(dists) == 1:
            break
    return dists[0] if dists else {}


def _reseeded(field: Field, alive: Sequence[int]) -> list[Game]:
    """The next round's games: the best seed left against the worst."""
    left = sorted(alive, key=lambda t: field.seed.get(t, 99))
    if len(left) < 2:
        return [Game(left[0], None)] if left else []
    # bracket_order wants a power of two; a field that is not one lets the best seeds rest.
    size = 1 << math.ceil(math.log2(len(left)))
    slots: list[int | None] = [left[s] if s < len(left) else None for s in bracket_order(size)]
    return [Game(a, b) for a, b in zip(slots[::2], slots[1::2], strict=True)]


def _next_games(field: Field, winners: Sequence[int | None]) -> list[Game]:
    if field.reseed:
        return _reseeded(field, [w for w in winners if w is not None])
    return [Game(a, b) for a, b in zip(winners[::2], winners[1::2], strict=False)]


def _outcomes(
    field: Field, forecast: Forecast, games: Sequence[Game], r: int
) -> list[tuple[list[int | None], float]]:
    """Every way a round can go: the winners in game order and the chance."""
    paths: list[tuple[list[int | None], float]] = [([], 1.0)]
    for game in games:
        dist = _game_dist(field, forecast, game, r) or {-1: 1.0}
        paths = [
            ([*done, None if team == -1 else team], p * q)
            for done, p in paths
            for team, q in dist.items()
            if p * q > 1e-12
        ]
    return paths


def _enumerated_odds(field: Field, forecast: Forecast) -> dict[int, float]:
    out: dict[int, float] = defaultdict(float)

    def go(games: Sequence[Game], r: int, p: float) -> None:
        for winners, q in _outcomes(field, forecast, games, r):
            alive = [w for w in winners if w is not None]
            if len(alive) == 1:
                out[alive[0]] += p * q
            elif alive:
                go(_next_games(field, winners), r + 1, p * q)

    go(field.games, field.round_index, 1.0)
    return dict(out)


def _drawn_odds(field: Field, forecast: Forecast) -> dict[int, float]:
    rng = np.random.default_rng(949)
    out: dict[int, float] = defaultdict(float)
    for _ in range(DRAWS):
        games: Sequence[Game] = field.games
        r = field.round_index
        while True:
            winners: list[int | None] = []
            for game in games:
                dist = _game_dist(field, forecast, game, r)
                if not dist:
                    winners.append(None)
                    continue
                pick = float(rng.random())
                total = 0.0
                chosen = next(iter(dist))
                for team, q in dist.items():
                    total += q
                    chosen = team
                    if pick < total:
                        break
                winners.append(chosen)
            alive = [w for w in winners if w is not None]
            if len(alive) <= 1:
                if alive:
                    out[alive[0]] += 1.0 / DRAWS
                break
            games = _next_games(field, winners)
            r += 1
    return dict(out)


def title_odds(field: Field, forecast: Forecast) -> dict[int, float]:
    """Each team still in -> its chance of winning the title (they add up to 1)."""
    if len(field.games) == 1 and field.games[0].winner is not None:
        return {field.games[0].winner: 1.0}
    if not field.reseed:
        raw = _fixed_odds(field, forecast)
    elif len(field.teams()) <= EXACT_TEAMS:
        raw = _enumerated_odds(field, forecast)
    else:
        raw = _drawn_odds(field, forecast)
    total = math.fsum(raw.values())
    return {t: p / total for t, p in raw.items()} if total > 0 else {}


def win_this_round(field: Field, forecast: Forecast) -> dict[int, tuple[int | None, float]]:
    """Each team in the round being played -> (its opponent, or ``None`` for a bye; its
    chance to win this round)."""
    out: dict[int, tuple[int | None, float]] = {}
    r = field.round_index
    for g in field.games:
        if g.winner is not None:
            for t in (g.a, g.b):
                if t is not None:
                    out[t] = (g.b if t == g.a else g.a, 1.0 if t == g.winner else 0.0)
        elif g.a is not None and g.b is not None:
            p = beat_chance(field, forecast, r, g.a, g.b)
            out[g.a], out[g.b] = (g.b, p), (g.a, 1.0 - p)
        else:
            only = g.a if g.a is not None else g.b
            if only is not None:
                out[only] = (None, 1.0)
    return out


# --------------------------------------------------------------------- the bracket


def _pairs_in_order(order: Sequence[int | None]) -> tuple[Game, ...]:
    return tuple(Game(a, b) for a, b in zip(order[::2], order[1::2], strict=True))


def field_from_seeds(
    seeded: Sequence[int],
    *,
    playoff_teams: int,
    week_counts: Sequence[int],
    reseed: bool,
    results: Sequence[Mapping[int, float]] = (),
) -> Parsed:
    """The bracket rebuilt from the seeds (best first) and the finished playoff rounds.

    ``results``: for each round already over, every team's points over that round's
    weeks. The rules are those of
    :func:`ontheclock.backtest.season.champion`: the top seeds rest in a short round, a
    tied game goes to the higher seed."""
    field_teams = list(seeded[:playoff_teams])
    seed = {t: i for i, t in enumerate(seeded)}
    rounds = math.ceil(math.log2(max(len(field_teams), 2)))
    size = 1 << rounds
    slots: list[int | None] = [
        field_teams[s] if s < len(field_teams) else None for s in bracket_order(size)
    ]
    counts = tuple(week_counts) if len(week_counts) == rounds else (1,) * rounds
    base = Field((), 0, rounds, seed, reseed, counts)
    out: dict[int, int] = {}
    played: list[tuple[Game, ...]] = []
    for round_no, scored in enumerate(results):
        winners: list[int | None] = []
        for a, b in zip(slots[::2], slots[1::2], strict=True):
            if a is None or b is None:
                winners.append(b if a is None else a)
                continue
            high, low = sorted((a, b), key=lambda t: seed.get(t, 99))
            won = high if scored.get(high, 0.0) >= scored.get(low, 0.0) else low
            out[low if won == high else high] = round_no
            winners.append(won)
        played.append(_decided(_pairs_in_order(slots), winners))
        alive = [w for w in winners if w is not None]
        if len(alive) <= 1:
            return Parsed(None, alive[0] if alive else None, out, tuple(played))
        if reseed:
            slots = [g for game in _reseeded(base, alive) for g in (game.a, game.b)]
        else:
            slots = winners
    games = _pairs_in_order(slots)
    now = Field(games, len(results), rounds, seed, reseed, counts)
    return Parsed(now, None, out, tuple(played))


def settle_round(parsed: Parsed, scored: Mapping[int, float]) -> Parsed:
    """The round being played, decided from its points: for a round that is over while the
    platform's bracket has not caught up. Its own pairings are kept; a game the platform
    decided stays as it is, a tie goes to the higher seed. ``scored``: each team's points
    over the round's weeks."""
    field = parsed.field
    if field is None:
        return parsed
    out = dict(parsed.out)
    winners: list[int | None] = []
    for game in field.games:
        a, b = game.a, game.b
        if game.winner is not None or a is None or b is None:
            won = game.winner if game.winner is not None else (b if a is None else a)
            if won is not None and a is not None and b is not None:
                out[b if won == a else a] = field.round_index
            winners.append(won)
            continue
        high, low = sorted((a, b), key=lambda t: field.seed.get(t, 99))
        won = high if scored.get(high, 0.0) >= scored.get(low, 0.0) else low
        out[low if won == high else high] = field.round_index
        winners.append(won)
    alive = [w for w in winners if w is not None]
    played = (*parsed.played, _decided(field.games, winners))
    if len(alive) <= 1:
        return Parsed(None, alive[0] if alive else None, out, played)
    games = tuple(_reseeded(field, alive) if field.reseed else _pairs_in_order(winners))
    return Parsed(
        Field(
            games, field.round_index + 1, field.rounds, field.seed, field.reseed, field.week_counts
        ),
        None,
        out,
        played,
    )


def _decided(games: Sequence[Game], winners: Sequence[int | None]) -> tuple[Game, ...]:
    return tuple(Game(g.a, g.b, w) for g, w in zip(games, winners, strict=True))


def _team_id(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _game_table(raw: object) -> dict[int, dict[str, Any]]:
    """Sleeper's winners bracket by game number; anything that isn't a game is dropped."""
    out: dict[int, dict[str, Any]] = {}
    if isinstance(raw, list):
        for g in raw:
            if isinstance(g, dict) and _team_id(g.get("m")) is not None:
                out[int(g["m"])] = g
    return out


def _final_game(games: Mapping[int, Mapping[str, Any]]) -> int | None:
    """The championship: the game marked ``p == 1``, else the last round's game that is
    fed by two winners."""
    if not games:
        return None
    marked = [m for m, g in games.items() if g.get("p") == 1]
    if marked:
        return marked[0]
    last = max(int(g.get("r") or 0) for g in games.values())
    pool = [m for m, g in games.items() if int(g.get("r") or 0) == last]
    fed = [m for m in pool if _feeders(games[m])]
    return (fed or pool)[0]


def _feeders(game: Mapping[str, Any]) -> list[int]:
    """The games whose *winners* play in ``game`` (a loser's link leads to a third-place game)."""
    out: list[int] = []
    for key in ("t1_from", "t2_from"):
        link = game.get(key)
        if isinstance(link, dict) and _team_id(link.get("w")) is not None:
            out.append(int(link["w"]))
    return out


def field_from_sleeper(
    raw: object,
    *,
    seed: Mapping[int, int],
    reseed: bool,
    week_counts: Sequence[int],
) -> Parsed:
    """``_sleeper_bracket`` with every way the answer can be odd turned into a ``ValueError``
    (the caller then rebuilds the bracket from the seeds)."""
    try:
        parsed = _sleeper_bracket(raw, seed=seed, reseed=reseed, week_counts=week_counts)
    except (TypeError, KeyError, AttributeError, IndexError) as error:
        raise ValueError(f"the bracket is not readable: {error}") from error
    named = set(parsed.out) | ({parsed.champion} if parsed.champion is not None else set())
    if parsed.field is not None:
        in_round = parsed.field.teams()
        if len(in_round) != len(set(in_round)):
            raise ValueError("a team is in the bracket twice")
        named |= set(in_round)
    if not named <= set(seed):
        raise ValueError("the bracket names a team that is not in the league")
    return parsed


def _sleeper_bracket(
    raw: object,
    *,
    seed: Mapping[int, int],
    reseed: bool,
    week_counts: Sequence[int],
) -> Parsed:
    """The bracket Sleeper reports (``/league/{id}/winners_bracket``).

    Only the games that lead to the title are followed, back from the championship. A
    team that first appears after round 1 had a bye. Raises ``ValueError`` when the answer is not a
    bracket this code understands (the caller then rebuilds it from the seeds)."""
    games = _game_table(raw)
    final = _final_game(games)
    if final is None:
        raise ValueError("no bracket")
    tree: dict[int, Mapping[str, Any]] = {}
    stack = [final]
    while stack:
        m = stack.pop()
        if m in tree:
            raise ValueError("a game of the bracket feeds two others")
        if m not in games:
            raise ValueError("the bracket names a game it does not list")
        tree[m] = games[m]
        stack.extend(_feeders(games[m]))
    if any(not isinstance(g.get("r"), int) for g in tree.values()):
        raise ValueError("a game of the bracket has no round number")
    top = int(tree[final].get("r") or 0)
    linked = min(int(g.get("r") or 0) for g in tree.values())
    # A reseeding league's rounds before the last two carry no links to the games that
    # feed them: they are the title games all the same, and count as rounds.
    tree.update(_unlinked_rounds(games, linked))
    low = min(int(g.get("r") or 0) for g in tree.values())
    if top < low or top - low >= 6:
        raise ValueError("the bracket's rounds do not make sense")
    out = _eliminated(tree, low)
    winner = _team_id(tree[final].get("w"))
    if winner is not None:
        return Parsed(None, winner, out, _played(tree, final, range(low, top + 1), linked))
    undecided = [int(g.get("r") or 0) for g in tree.values() if _team_id(g.get("w")) is None]
    current = min(undecided)
    if current < linked:
        raise ValueError("a round still being played is not linked to the next")
    rounds = top - low + 1
    counts = tuple(week_counts) if len(week_counts) == rounds else (1,) * rounds
    games_now = _games_at(tree, final, current)
    if len(games_now) < 1 or len(games_now) & (len(games_now) - 1):
        raise ValueError("the bracket is not a whole number of games wide")
    now = Field(tuple(games_now), current - low, rounds, seed, reseed, counts)
    return Parsed(now, None, out, _played(tree, final, range(low, current), linked))


def _played(
    tree: Mapping[int, Mapping[str, Any]], final: int, rounds: range, linked: int
) -> tuple[tuple[Game, ...], ...]:
    """The games of rounds already over, for drawing. Empty when Sleeper's links don't
    say them whole (the odds, which never read this, are unchanged)."""
    out: list[tuple[Game, ...]] = []
    try:
        for r in rounds:
            if r >= linked:
                out.append(tuple(_games_at(tree, final, r)))
            else:  # a reseeding league's early rounds carry no links: as Sleeper numbers them
                out.append(
                    tuple(
                        Game(_team_id(g.get("t1")), _team_id(g.get("t2")), _team_id(g.get("w")))
                        for _, g in sorted(tree.items())
                        if g.get("r") == r
                    )
                )
    except ValueError:
        return ()
    return tuple(out)


def _unlinked_rounds(
    games: Mapping[int, Mapping[str, Any]], linked: int
) -> dict[int, Mapping[str, Any]]:
    """The title games of the rounds before ``linked``, first round first: not a placement
    game (``p``), not fed by a loser, and without a team that has already lost."""
    out: dict[int, Mapping[str, Any]] = {}
    lost: set[int] = set()
    for r in range(1, linked):
        found = {
            m: g
            for m, g in games.items()
            if g.get("r") == r
            and g.get("p") is None
            and not any(
                isinstance(link := g.get(key), dict) and "l" in link
                for key in ("t1_from", "t2_from")
            )
            and not lost & {_team_id(g.get("t1")), _team_id(g.get("t2"))}
        }
        out.update(found)
        lost |= {t for g in found.values() if (t := _loser(g)) is not None}
    return out


def _loser(game: Mapping[str, Any]) -> int | None:
    """Who lost a decided game: Sleeper's ``l``, else (not sent) the other side."""
    winner = _team_id(game.get("w"))
    if winner is None:
        return None
    loser = _team_id(game.get("l"))
    if loser is None:
        sides = [_team_id(game.get("t1")), _team_id(game.get("t2"))]
        loser = next((t for t in sides if t is not None and t != winner), None)
    return loser


def _eliminated(tree: Mapping[int, Mapping[str, Any]], low: int) -> dict[int, int]:
    """Team -> the round (0-based) it lost in, from the decided games on the way to the title."""
    out: dict[int, int] = {}
    for g in tree.values():
        loser = _loser(g)
        if loser is not None:
            out[loser] = int(g.get("r") or 0) - low
    return out


def _games_at(tree: Mapping[int, Mapping[str, Any]], m: int, current: int) -> list[Game]:
    """The games of round ``current`` under game ``m``, in bracket order. A team that is
    only in the bracket from a later round (a bye) is a game with no opponent."""
    game = tree[m]
    r = int(game.get("r") or 0)
    if r == current:
        sides = []
        for key in ("t1", "t2"):
            team = _team_id(game.get(key))
            link = game.get(f"{key}_from")
            feeder = tree.get(_team_id(link.get("w")) or -1) if isinstance(link, dict) else None
            # Sleeper fills a side in once its feeder is decided; if not yet, read it there.
            sides.append(team if team is not None or feeder is None else _team_id(feeder.get("w")))
        winner = _team_id(game.get("w"))
        if sides[0] is None and sides[1] is None and winner is None:
            raise ValueError("a game of the bracket has no teams")
        return [Game(sides[0], sides[1], winner)]
    out: list[Game] = []
    for key in ("t1", "t2"):
        link = game.get(f"{key}_from")
        below = _team_id(link.get("w")) if isinstance(link, dict) else None
        if below is not None and below in tree:
            out.extend(_games_at(tree, below, current))
        else:
            width = 1 << max(r - 1 - current, 0)
            out.append(Game(_team_id(game.get(key)), None))
            out.extend([Game(None, None)] * (width - 1))
    return out
