"""Touchdown luck (issue #2208): who has scored more or fewer touchdowns than an average
player would have from the same spots on the field.

The numbers are ffopportunity's weekly file (CC BY-SA 4.0), which the stand-in forecast
already downloads: one row per player and game with touchdowns, expected touchdowns, and
the same for PPR points. Passing is kept apart from running and catching, so a
quarterback's thrown touchdowns are never added to his own. **Not advice**: expected
points added nothing to Sleeper's projections when tested, and no projection reads this.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from ontheclock.domain.nfl import normalize_team

Group = Literal["all", "rb", "wr", "te", "qb", "qbrun"]
"""``qb``: thrown; ``qbrun``: a quarterback's own runs and catches; ``all``: everybody's
runs and catches."""

LAST_WEEK = 18
RECENT = 4
_POSITION = {"FB": "RB", "HB": "RB", "QB": "QB", "RB": "RB", "WR": "WR", "TE": "TE"}


@dataclass(frozen=True)
class Game:
    """One player's chances in one game: passing (``thrown``) or running and catching."""

    player: str
    """nflverse's (GSIS) id."""
    name: str
    position: str
    team: str
    week: int
    thrown: bool
    chances: float
    touchdowns: float
    expected: float
    points: float
    expected_points: float


@dataclass(frozen=True)
class Total:
    player: str
    name: str
    position: str
    team: str
    """The club of his last game."""
    games: int
    touchdowns: int
    expected: float
    points: float
    expected_points: float


@dataclass(frozen=True)
class Floor:
    """The least a player needs to be listed, so nobody with one catch leads."""

    games: int
    chances: int
    throws: int


SEASON_FLOOR = Floor(games=5, chances=20, throws=100)
RECENT_FLOOR = Floor(games=3, chances=12, throws=60)


def _number(value: str | None) -> float:
    try:
        number = float(value or "")
    except ValueError:
        return 0.0
    return number if math.isfinite(number) else 0.0


def _game(row: Mapping[str, str], week: int, position: str, *, thrown: bool) -> Game | None:
    kinds = ("pass",) if thrown else ("rush", "rec")

    def total(column: str) -> float:
        return sum(_number(row.get(column.format(kind))) for kind in kinds)

    chances = total("{}_attempt")
    if chances <= 0:
        return None
    return Game(
        player=row["player_id"],
        name=row.get("full_name") or "",
        position=position,
        team=normalize_team(row.get("posteam") or "") or "",
        week=week,
        thrown=thrown,
        chances=chances,
        touchdowns=total("{}_touchdown"),
        expected=total("{}_touchdown_exp"),
        points=total("{}_fantasy_points"),
        expected_points=total("{}_fantasy_points_exp"),
    )


def read(rows: Iterable[Mapping[str, str]]) -> list[Game]:
    """The regular season's games in the file; rows without a player, a name or one of
    the four positions are left out, and so is a second row for the same player and week."""
    found: list[Game] = []
    seen: set[tuple[str, int]] = set()
    for row in rows:
        week = int(_number(row.get("week")))
        player = (row.get("player_id") or "").strip()
        position = _POSITION.get(row.get("position") or "")
        if not 1 <= week <= LAST_WEEK or player in ("", "NA") or position is None:
            continue
        if not row.get("full_name") or (player, week) in seen:
            continue
        seen.add((player, week))
        kinds = (True, False) if position == "QB" else (False,)
        found.extend(g for t in kinds if (g := _game(row, week, position, thrown=t)) is not None)
    return found


def _wanted(game: Game, group: Group) -> bool:
    if group == "qb":
        return game.thrown
    if game.thrown:
        return False
    return group == "all" or game.position == ("QB" if group == "qbrun" else group.upper())


def totals(games: Iterable[Game], group: Group, *, recent: bool) -> list[Total]:
    """One line per player of ``group`` with enough to be listed, over the season or its
    last :data:`RECENT` weeks (counted back from the last week in the file)."""
    games = list(games)
    through = max((g.week for g in games), default=0)
    floor = RECENT_FLOOR if recent else SEASON_FLOOR
    by_player: dict[str, list[Game]] = {}
    for game in games:
        if _wanted(game, group) and (not recent or game.week > through - RECENT):
            by_player.setdefault(game.player, []).append(game)
    found: list[Total] = []
    for player, theirs in by_player.items():
        least = floor.throws if group == "qb" else floor.chances
        if len(theirs) < floor.games or sum(g.chances for g in theirs) < least:
            continue
        last = max(theirs, key=lambda g: g.week)
        found.append(
            Total(
                player=player,
                name=last.name,
                position=last.position,
                team=last.team,
                games=len(theirs),
                touchdowns=round(sum(g.touchdowns for g in theirs)),
                expected=math.fsum(g.expected for g in theirs),
                points=math.fsum(g.points for g in theirs),
                expected_points=math.fsum(g.expected_points for g in theirs),
            )
        )
    return found
