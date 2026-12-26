"""A Yahoo league's playoff bracket, in the shape of Sleeper's ``winners_bracket``.

Yahoo sends no bracket. It does (by its documentation, to confirm: docs/YAHOO_SEASON.md)
give each team its ``playoff_seed`` and each playoff week's games, marked ``is_playoffs``
and ``is_consolation``. Games already set are taken as Yahoo has them, whatever the seeds
would say; only the rounds it hasn't set yet follow the seeds. Pure functions.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ontheclock.adapters.no_bracket import BracketNotSharedError
from ontheclock.adapters.yahoo.answers import as_dict, as_dicts, flag, number, text, whole
from ontheclock.adapters.yahoo.season import team_number
from ontheclock.adapters.yahoo.season_api import YahooPayloadError
from ontheclock.backtest.season import bracket_order

NOT_SHARED = "Yahoo doesn't share the bracket, so this one follows the seeds."
MAX_PLAYOFF_TEAMS = 32

Games = Sequence[Mapping[str, Any]]


@dataclass(frozen=True)
class Format:
    """How a league's playoffs are played."""

    start: int
    """The first playoff week."""
    teams: int
    two_week_final: bool
    reseed: bool
    over_before: int
    """Weeks before this one are over."""

    @property
    def rounds(self) -> int:
        return max(1, math.ceil(math.log2(self.teams)))

    def weeks_of(self, round_: int) -> range:
        """The weeks of round ``round_`` (from 0)."""
        first = self.start + round_
        long = self.two_week_final and round_ == self.rounds - 1
        return range(first, first + (2 if long else 1))


@dataclass(frozen=True)
class _Side:
    """Who comes into a round: a team (``None``: not decided yet), and the game it won
    to get there (``None``: it played none)."""

    team: int | None
    game: int | None = None


_Pair = tuple[_Side, _Side | None]
"""A game, or (``None``) a team with a week off."""


def seeds_of(teams: Games, weeks: Mapping[int, Games], field: int) -> dict[int, int]:
    """Each playoff team -> its seed (1 the best), as Yahoo gives it. Raises
    :class:`BracketNotSharedError` unless every seed up to ``field`` is one team's."""
    listed = [team for games in weeks.values() for game in games for team in _teams_in(game)]
    found: dict[int, int] = {}
    for team in (*listed, *teams):  # the standings are read last: they have the last word
        standing = as_dict(team.get("team_standings"))
        seed = whole(standing, "playoff_seed") or whole(team, "playoff_seed")
        number_ = team_number(team)
        if number_ is not None and seed is not None and 1 <= seed <= field:
            found[number_] = seed
    if sorted(found.values()) != list(range(1, field + 1)):
        raise BracketNotSharedError(NOT_SHARED)
    return found


def bracket_of(teams: Games, weeks: Mapping[int, Games], format_: Format) -> list[dict[str, Any]]:
    """The bracket. ``teams``: the standings; ``weeks``: each playoff week begun so far ->
    its scoreboard's matchups."""
    if format_.teams > MAX_PLAYOFF_TEAMS:
        raise YahooPayloadError("the Yahoo league has too many playoff teams")
    seeds = seeds_of(teams, weeks, format_.teams)
    by_seed = {seed: team for team, seed in seeds.items()}
    sides: list[_Side | None] = [
        _Side(by_seed[s + 1]) if s < format_.teams else None
        for s in bracket_order(1 << format_.rounds)
    ]
    out: list[dict[str, Any]] = []
    for round_ in range(format_.rounds):
        played = weeks.get(format_.weeks_of(round_).start, ())
        ahead: list[_Side | None] = []
        for a, b in _pairs(sides, played, seeds, format_, round_):
            if b is None:
                ahead.append(_Side(a.team))
                continue
            game = _game(len(out) + 1, round_, a, b)
            winner = _winner(a.team, b.team, weeks, seeds, format_, round_)
            if winner is not None:
                game |= {"w": winner, "l": b.team if winner == a.team else a.team}
            out.append(game)
            ahead.append(_Side(winner, game["m"]))
        sides = ahead
    out[-1]["p"] = 1
    return out


def _game(match: int, round_: int, a: _Side, b: _Side) -> dict[str, Any]:
    game: dict[str, Any] = {"r": round_ + 1, "m": match}
    for key, side in (("t1", a), ("t2", b)):
        game[key] = side.team
        if side.game is not None:
            game[f"{key}_from"] = {"w": side.game}
    return game


def _pairs(
    sides: Sequence[_Side | None],
    played: Games,
    seeds: Mapping[int, int],
    format_: Format,
    round_: int,
) -> list[_Pair]:
    """Who meets whom in a round, in bracket order: Yahoo's games where it has set them."""
    coming = [side for side in sides if side is not None]
    at = {side.team: i for i, side in enumerate(coming) if side.team is not None}
    real: list[tuple[int, int]] = []
    taken: set[int] = set()
    for game in played:
        found = sorted(at[t] for t in _meeting(game) if t in at)
        if len(found) == 2 and not taken & set(found):
            real.append((found[0], found[1]))
            taken |= set(found)
    wanted = len(coming) - (1 << (format_.rounds - round_ - 1))
    if len(real) > wanted:
        raise YahooPayloadError("Yahoo lists too many playoff games")
    if real:
        rest = [i for i in range(len(coming)) if i not in taken]
        rest.sort(key=lambda i: seeds.get(coming[i].team or 0, MAX_PLAYOFF_TEAMS + 1))
        real += _best_against_worst(rest, wanted - len(real))
        used = {i for pair in real for i in pair}
        every = [*real, *((i, None) for i in range(len(coming)) if i not in used)]
        every.sort(key=lambda pair: pair[0] if pair[1] is None else min(pair[0], pair[1]))
        return [(coming[i], None if j is None else coming[j]) for i, j in every]
    if format_.reseed and round_ > 0 and len(at) == len(coming):
        coming.sort(key=lambda side: seeds[side.team or 0])
        return [(coming[i], coming[-1 - i]) for i in range(len(coming) // 2)]
    out: list[_Pair] = []
    for a, b in zip(sides[::2], sides[1::2], strict=True):
        if a is not None:
            out.append((a, b))
        elif b is not None:
            out.append((b, None))
    return out


def _best_against_worst(rest: Sequence[int], games: int) -> list[tuple[int, int]]:
    """``games`` games among ``rest`` (best first): the best of them rest."""
    playing = rest[len(rest) - 2 * games :]
    return [(playing[i], playing[-1 - i]) for i in range(games)]


def _teams_in(game: Mapping[str, Any]) -> list[dict[str, Any]]:
    return as_dicts(game.get("teams"))


def _meeting(game: Mapping[str, Any]) -> list[int]:
    """The two teams of a title-bracket game; nothing for any other game."""
    if flag(game, "is_consolation") or ("is_playoffs" in game and not flag(game, "is_playoffs")):
        return []
    found = [t for team in _teams_in(game) if (t := team_number(team)) is not None]
    return found if len(found) == 2 else []


def _winner(
    a: int | None,
    b: int | None,
    weeks: Mapping[int, Games],
    seeds: Mapping[int, int],
    format_: Format,
    round_: int,
) -> int | None:
    """Who won, once the round is over: Yahoo's word for a game of one week, else the
    points of its weeks (a tie goes to the better seed). ``None``: not known."""
    span = format_.weeks_of(round_)
    if a is None or b is None or span.stop > format_.over_before:
        return None
    scored = {a: 0.0, b: 0.0}
    for week in span:
        game = next((g for g in weeks.get(week, ()) if set(_meeting(g)) == {a, b}), None)
        if game is None:
            return None
        said = team_number({"team_key": text(game, "winner_team_key")})
        if len(span) == 1 and said in scored:
            return said
        for team in _teams_in(game):
            points = number(as_dict(team.get("team_points")), "total") or 0.0
            scored[team_number(team) or a] += points
    return max((a, b), key=lambda t: (scored[t], -seeds[t]))
