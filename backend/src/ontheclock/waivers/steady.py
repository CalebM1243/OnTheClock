"""How often each player has given a good week, for the Steady page (issue #2229). Counts
over games already played this season, in the league's points; nothing here is a forecast.

The counting is the player view's (``clients/src/player/steady.ts``), and both run on one
file of examples (``tests/fixtures/steady-examples.json``). This list keeps each
position's own marks, so that its columns can be sorted."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from statistics import median
from typing import Final

from ontheclock.waivers.player_games import played_weeks
from ontheclock.waivers.stats import SeasonStats

MIN_GAMES: Final = 6
"""Fewer games than this and a player is left out: too few to call steady or not."""

_HALF: Final = 4  # the middle half: a quarter of his games dropped at each end

MARKS: Final[Mapping[str, tuple[int, int, int]]] = {
    "QB": (15, 20, 25),
    "RB": (10, 15, 20),
    "WR": (10, 15, 20),
    "TE": (10, 15, 20),
    "K": (5, 10, 15),
    "DEF": (5, 10, 15),
}

STARTERS: Final[Mapping[str, int]] = {"QB": 12, "RB": 24, "WR": 24, "TE": 12, "K": 12, "DEF": 12}
"""How many of a position start across a twelve-team league."""

_FEW_SNAPS: Final = 0.15
_USUAL_SNAPS: Final = 0.4

TEAM_BEST: Final[Mapping[str, int]] = {"QB": 1, "RB": 2, "WR": 2, "TE": 1}
"""The players a team is judged by: its best at each of these positions."""
_TEAM_LEAST: Final = 4
_FEWEST_TEAMS: Final = 4


@dataclass(frozen=True)
class Game:
    week: int
    points: float
    few_snaps: bool = False
    """He normally plays a good share of snaps and played very few in this game."""


@dataclass(frozen=True)
class Counted:
    games: int
    median: float
    low: float
    """With ``high``: the middle half of his games."""
    high: float
    best: float
    worst: float
    reached: tuple[int, ...]
    """How many games reached each of the position's marks."""


def count(points: Sequence[float], position: str) -> Counted | None:
    """``None`` without a game."""
    if not points:
        return None
    ordered = sorted(points)
    drop = len(ordered) // _HALF
    return Counted(
        games=len(ordered),
        median=float(median(ordered)),
        low=ordered[drop],
        high=ordered[len(ordered) - 1 - drop],
        best=ordered[-1],
        worst=ordered[0],
        reached=tuple(sum(value >= mark for value in ordered) for mark in MARKS[position]),
    )


def spread(low: float, high: float, middle: float) -> float | None:
    """How wide his usual range is beside his usual game: the less, the steadier.
    ``None`` when his usual game is nothing to speak of."""
    return None if middle <= 0 else (high - low) / middle


@dataclass(frozen=True)
class Player:
    player_id: str
    position: str
    counted: Counted
    played: tuple[Game, ...]
    missed: int
    starter_weeks: int
    """Weeks he was among the top :data:`STARTERS` of his position."""


def _cut_offs(stats: SeasonStats, position: str) -> dict[int, float]:
    """By week, the points of the last starter at the position."""
    place = STARTERS[position]
    found: dict[int, float] = {}
    for week in range(1, stats.weeks + 1):
        scored = sorted(
            (
                points
                for player_id, points in stats.shown_points(week).items()
                if _position(stats, player_id) == position
            ),
            reverse=True,
        )
        if scored:
            found[week] = scored[min(place, len(scored)) - 1]
    return found


def _position(stats: SeasonStats, player_id: str) -> str | None:
    found = stats.positions.get(player_id)
    return None if found is None else found.value


def _games(stats: SeasonStats, player_id: str, weeks: Iterable[tuple[int, float]]) -> list[Game]:
    played = list(weeks)
    shares = {week: stats.snap_share(player_id, week) for week, _ in played}
    known = [share for share in shares.values() if share is not None]
    regular = bool(known) and median(known) >= _USUAL_SNAPS
    return [
        Game(
            week,
            round(points, 1),
            regular and (share := shares[week]) is not None and share <= _FEW_SNAPS,
        )
        for week, points in played
    ]


def players(stats: SeasonStats, position: str) -> list[Player]:
    """Everyone at the position with :data:`MIN_GAMES` games or more."""
    ids = {
        player_id
        for week in range(1, stats.weeks + 1)
        for player_id in stats.shown_points(week)
        if _position(stats, player_id) == position
    }
    cut_offs = _cut_offs(stats, position)
    found = []
    for player_id in sorted(ids):
        weeks = played_weeks(stats, player_id)
        scored = [(one.week, one.points) for one in weeks if one.points is not None]
        if len(scored) < MIN_GAMES:
            continue
        # Counted on the same rounded points the dots show.
        games = _games(stats, player_id, scored)
        counted = count([game.points for game in games], position)
        if counted is None:
            continue
        found.append(
            Player(
                player_id,
                position,
                counted,
                tuple(games),
                missed=sum(one.points is None and not one.bye for one in weeks),
                starter_weeks=sum(points >= cut_offs[week] for week, points in scored),
            )
        )
    return found


def _team_spread(team: Iterable[str], by_position: Mapping[str, Sequence[Player]]) -> float | None:
    """The average spread of a team's best players; ``None`` with too few counted."""
    mine = frozenset(team)
    found: list[float] = []
    for position, wanted in TEAM_BEST.items():
        best = sorted(
            (one for one in by_position.get(position, ()) if one.player_id in mine),
            key=lambda one: -one.counted.median,
        )[:wanted]
        for one in best:
            wide = spread(one.counted.low, one.counted.high, one.counted.median)
            if wide is not None:
                found.append(wide)
    return sum(found) / len(found) if len(found) >= _TEAM_LEAST else None


def verdict(
    mine: Iterable[str],
    others: Iterable[Iterable[str]],
    by_position: Mapping[str, Sequence[Player]],
) -> str | None:
    """``"steadier"``, ``"less"`` or ``"same"``: where the best players of my team stand
    among the league's, by thirds. ``None`` with too few teams to say."""
    own = _team_spread(mine, by_position)
    rest = [wide for team in others if (wide := _team_spread(team, by_position)) is not None]
    if own is None or len(rest) < _FEWEST_TEAMS - 1:
        return None
    steadier_than = sum(own < wide for wide in rest) / len(rest)
    if steadier_than >= 2 / 3:
        return "steadier"
    return "less" if steadier_than <= 1 / 3 else "same"
