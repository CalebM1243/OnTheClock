"""One table of every player's stats (issue #2879): sums of the weeks asked for, or a
finished season's totals, in one shape. Pure. What no row says stays ``None``: it is never
counted as 0."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal, Protocol

from ontheclock.waivers import more_stats

Per = Literal["total", "game"]
Position = Literal["all", "QB", "RB", "WR", "TE", "FLEX"]

SHOWN = 300
"""The most players one answer holds, the best by points."""
FLEX = ("RB", "WR", "TE")
POSITIONS = ("QB", *FLEX)

# What the table calls a number, and the stats it adds up.
COLUMNS: Mapping[str, tuple[str, ...]] = {
    "completions": ("pass_cmp",),
    "attempts": ("pass_att",),
    "pass_yards": ("pass_yd",),
    "pass_touchdowns": ("pass_td",),
    "interceptions": ("pass_int",),
    "carries": ("rush_att",),
    "rush_yards": ("rush_yd",),
    "rush_touchdowns": ("rush_td",),
    "targets": ("rec_tgt",),
    "catches": ("rec",),
    "rec_yards": ("rec_yd",),
    "rec_touchdowns": ("rec_td",),
    "near_goal": ("rec_rz_tgt", "rush_rz_att"),
}


class WeekRow(Protocol):
    """One player's row of one week, as the weekly store keeps it."""

    @property
    def player_id(self) -> str: ...
    @property
    def team(self) -> str | None: ...
    @property
    def keys(self) -> Sequence[str]: ...
    @property
    def values(self) -> Sequence[float]: ...


@dataclass(frozen=True, slots=True)
class Line:
    player_id: str
    name: str
    position: str
    team: str | None
    """His last club in the weeks counted."""
    clubs: tuple[str, ...]
    """Every club he played for in them, first first."""
    games: int
    points: float
    numbers: Mapping[str, float | None]
    """By :data:`COLUMNS`, and ``snaps``: his share of his teams' offensive snaps."""
    more: Mapping[str, float | None] = field(default_factory=dict)
    """By :mod:`ontheclock.waivers.more_stats`; empty when they were not asked for."""
    few: tuple[str, ...] = ()
    """The tries too few for their rates to be ranked."""


def summed(games: Iterable[Mapping[str, float]]) -> dict[str, float | None]:
    """The table's numbers over ``games`` (or one season's totals)."""
    found: dict[str, list[float]] = {name: [] for name in COLUMNS}
    his = all_of = 0.0
    for stats in games:
        for name, keys in COLUMNS.items():
            for key in keys:
                value = stats.get(key)
                if value is not None and math.isfinite(value):
                    found[name].append(value)
        own, team = stats.get("off_snp"), stats.get("tm_off_snp")
        if own is not None and team is not None and math.isfinite(own + team):
            his, all_of = his + own, all_of + team
    numbers: dict[str, float | None] = {
        name: round(sum(values)) if values else None for name, values in found.items()
    }
    numbers["snaps"] = round(100 * his / all_of) if all_of > 0.0 else None
    return numbers


def weekly_rows(
    weeks: Sequence[Sequence[WeekRow]], first: int, last: int
) -> dict[str, list[tuple[int, WeekRow]]]:
    """Each player's rows of weeks ``first`` to ``last`` (week 1's rows come first in
    ``weeks``). His first row of a week is the one read, as the player view reads it."""
    found: dict[str, dict[int, WeekRow]] = {}
    for week in range(max(first, 1), min(last, len(weeks)) + 1):
        for row in weeks[week - 1]:
            found.setdefault(row.player_id, {}).setdefault(week, row)
    return {player: sorted(rows.items()) for player, rows in found.items()}


def per_game(line: Line) -> Line:
    """``line``'s numbers for one game he got into. A share of snaps already is one."""
    numbers = {
        name: value if value is None or name == "snaps" else round(value / line.games, 1)
        for name, value in line.numbers.items()
    }
    more = {
        name: round(value / line.games, 1)
        if value is not None and name in more_stats.COUNTS
        else value
        for name, value in line.more.items()
    }
    return replace(line, points=line.points / line.games, numbers=numbers, more=more)


def table(
    lines: Iterable[Line], position: Position, per: Per, weeks: int
) -> tuple[list[Line], int]:
    """The best :data:`SHOWN` by points of those at ``position``, and how many a game's
    average hides: those in fewer than a third of the ``weeks`` asked for."""
    wanted = FLEX if position == "FLEX" else POSITIONS if position == "all" else (position,)
    found = [line for line in lines if line.position in wanted and line.games > 0]
    hidden = 0
    if per == "game":
        enough = [line for line in found if 3 * line.games >= weeks]
        hidden = len(found) - len(enough)
        found = [per_game(line) for line in enough]
    found.sort(key=lambda line: (-line.points, line.name, line.player_id))
    return [replace(line, points=round(line.points, 1)) for line in found[:SHOWN]], hidden
