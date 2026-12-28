"""A league's record book from the games the rivalries are made of (docs/RIVALRIES.md):
the best single weeks, games and seasons, three of each, and the asking team's own best.

Platform-free and pure. Teams are the current season's team numbers, as in :mod:`.compute`;
regular-season games between managers still in the league. A week nobody set a lineup for
(no points) is never a "fewest".
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from ontheclock.rivalry.compute import Game

TOP = 3
MOST_SHOWN = 6
"""Places tied with the third are all shown, up to this many."""
MIN_START = 2


@dataclass(frozen=True)
class Mark:
    """One entry of a record: a team's week, game or season."""

    team: int
    season: int
    value: float
    week: int | None = None
    """``None``: a whole season."""
    other: int | None = None
    """The opponent, of a game."""
    points: float | None = None
    other_points: float | None = None


@dataclass(frozen=True)
class Kind:
    key: str
    low: bool = False
    """The smallest value holds it."""


@dataclass(frozen=True)
class Entries:
    key: str
    top: tuple[Mark, ...]
    yours: Mark | None = None
    broken_this_season: bool = False
    """The record was set in the newest season, and there was an earlier one."""


@dataclass(frozen=True)
class Book:
    records: tuple[Entries, ...]
    team_bests: tuple[Mark, ...]
    """Each team's best week, the best first."""
    first_season: int
    last_season: int


@dataclass(frozen=True)
class _Side:
    team: int
    season: int
    week: int
    points: float
    other: int
    other_points: float

    def mark(self, value: float) -> Mark:
        return Mark(
            self.team, self.season, round(value, 2), self.week,
            self.other, self.points, self.other_points,
        )  # fmt: skip


def _sides(games: Iterable[Game]) -> list[_Side]:
    out = []
    for g in games:
        if g.team_a == g.team_b:
            continue
        out.append(_Side(g.team_a, g.season, g.week, g.points_a, g.team_b, g.points_b))
        out.append(_Side(g.team_b, g.season, g.week, g.points_b, g.team_a, g.points_a))
    return out


def _once(sides: list[_Side]) -> list[_Side]:
    """One side of each game: the winner's, or the lower team's of a tie."""
    return [
        s
        for s in sides
        if s.points > s.other_points or (s.points == s.other_points and s.team < s.other)
    ]


def _game_marks(sides: list[_Side]) -> dict[str, list[Mark]]:
    games = _once(sides)
    wins = [s for s in games if s.points > s.other_points]
    losses = [s for s in sides if s.points < s.other_points]
    scored = [s for s in sides if s.points > 0]
    played = [s for s in games if s.points > 0 and s.other_points > 0]
    return {
        "most_week": [s.mark(s.points) for s in sides],
        "fewest_week": [s.mark(s.points) for s in scored],
        "biggest_win": [s.mark(s.points - s.other_points) for s in wins],
        "closest_win": [s.mark(s.points - s.other_points) for s in wins],
        "most_in_loss": [s.mark(s.points) for s in losses],
        "fewest_in_win": [s.mark(s.points) for s in wins],
        "highest_game": [s.mark(s.points + s.other_points) for s in games],
        "lowest_game": [s.mark(s.points + s.other_points) for s in played],
    }


def _seasons(sides: list[_Side]) -> dict[tuple[int, int], list[_Side]]:
    out: dict[tuple[int, int], list[_Side]] = defaultdict(list)
    for s in sides:
        out[s.team, s.season].append(s)
    for played in out.values():
        played.sort(key=lambda s: s.week)
    return out


def _start(played: list[_Side]) -> int:
    wins = 0
    for s in played:
        if s.points <= s.other_points:
            break
        wins += 1
    return wins


def _season_marks(sides: list[_Side]) -> dict[str, list[Mark]]:
    seasons = _seasons(sides)
    full = max((len(p) for p in seasons.values()), default=0)
    newest = max((season for _, season in seasons), default=0)

    def total(team: int, season: int, value: float) -> Mark:
        return Mark(team, season, round(value, 2))

    return {
        "most_season": [total(t, y, sum(s.points for s in p)) for (t, y), p in seasons.items()],
        # A season still being played has fewer points only because it isn't over.
        "fewest_season": [
            total(t, y, sum(s.points for s in p))
            for (t, y), p in seasons.items()
            if y != newest or len(p) >= full
        ],
        "best_start": [
            total(t, y, _start(p)) for (t, y), p in seasons.items() if _start(p) >= MIN_START
        ],
    }


KINDS = (
    Kind("most_week"),
    Kind("fewest_week", low=True),
    Kind("biggest_win"),
    Kind("closest_win", low=True),
    Kind("most_in_loss"),
    Kind("fewest_in_win", low=True),
    Kind("highest_game"),
    Kind("lowest_game", low=True),
    Kind("most_season"),
    Kind("fewest_season", low=True),
    Kind("best_start"),
)


def _ranked(marks: list[Mark], low: bool) -> list[Mark]:
    """The record's holder first; of equal ones, the earliest set."""
    sign = 1 if low else -1
    return sorted(marks, key=lambda m: (sign * m.value, m.season, m.week or 0, m.team))


def _top(ranked: list[Mark]) -> tuple[Mark, ...]:
    if len(ranked) <= TOP:
        return tuple(ranked)
    third = ranked[TOP - 1].value
    return tuple(m for m in ranked if m in ranked[:TOP] or m.value == third)[:MOST_SHOWN]


def _entries(
    kind: Kind, marks: list[Mark], mine: int | None, newest: int, seasons: int
) -> Entries | None:
    if not marks:
        return None
    ranked = _ranked(marks, kind.low)
    best = ranked[0].value
    holders = [m for m in ranked if m.value == best]
    return Entries(
        kind.key,
        _top(ranked),
        next((m for m in ranked if m.team == mine), None),
        seasons > 1 and all(m.season == newest for m in holders),
    )


def _team_bests(marks: list[Mark]) -> tuple[Mark, ...]:
    best: dict[int, Mark] = {}
    for mark in _ranked(marks, low=False):
        best.setdefault(mark.team, mark)
    return tuple(best.values())


def record_book(games: Iterable[Game], mine: int | None = None) -> Book | None:
    """``None`` when there is no game."""
    sides = _sides(games)
    if not sides:
        return None
    marks = {**_game_marks(sides), **_season_marks(sides)}
    years = {s.season for s in sides}
    found = (_entries(k, marks[k.key], mine, max(years), len(years)) for k in KINDS)
    return Book(
        tuple(e for e in found if e is not None),
        _team_bests(marks["most_week"]),
        min(years),
        max(years),
    )


WORDS: dict[str, Callable[[float], str]] = {
    "most_week": lambda v: f"scored {v:.2f}, the most in a week",
    "biggest_win": lambda v: f"won by {v:.2f}, the biggest win",
    "closest_win": lambda v: f"won by {v:.2f}, the closest win",
    "most_in_loss": lambda v: f"lost with {v:.2f}, the most points in a loss",
    "highest_game": lambda v: f"played a {v:.2f}-point game, the highest scoring",
}
"""The records worth saying in a week's recap, and how."""


def fallen(games: Iterable[Game], season: int, week: int) -> list[tuple[str, int, float]]:
    """The records set in this week, as ``(key, team, value)``: what stood after it that did
    not before it. Nothing in the first week of the first season."""
    upto = [g for g in games if (g.season, g.week) <= (season, week)]
    if not any((g.season, g.week) < (season, week) for g in upto):
        return []
    book = record_book(upto)
    assert book is not None  # upto holds games  # noqa: S101
    out = []
    for entries in book.records:
        holder = entries.top[0]
        if entries.key in WORDS and (holder.season, holder.week) == (season, week):
            out.append((entries.key, holder.team, holder.value))
    return out
