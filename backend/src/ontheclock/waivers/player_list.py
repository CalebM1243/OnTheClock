"""Every player of one league in one list (issue #2008): what he has scored over the weeks
asked for, in the league's scoring, and the few facts beside it. Pure: no I/O, and no
forecast of its own; the number expected this week is the Waivers page's.

Points are added up as the player view adds them (:func:`played_totals`), so the two
pages say the same figure."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal, cast, get_args

from ontheclock.waivers.addable import Add
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.use_totals import Use

PAGE_SIZE = 50

Who = Literal["all", "free", "taken", "mine"]
Over = Literal["season", "4", "1"]
UseSort = Literal[
    "snaps",
    "touches",
    "targets",
    "carries",
    "near_goal",
    "catches",
    "yards",
    "touchdowns",
    "passes",
    "pass_yards",
    "pass_touchdowns",
    "interceptions",
]
Sort = (
    Literal[
        "points",
        "per_game",
        "ahead",
        "name",
        "games",
        "last",
        "owned",
        "started",
        "change",
        "bye",
        "opponent",
    ]
    | UseSort
)
USE_SORTS: frozenset[str] = frozenset(get_args(UseSort))
LEAST_FIRST: frozenset[str] = frozenset({"name", "bye", "opponent"})
"""The columns that start from the smallest; every other starts from the most."""
Show = Literal["points", "use", "all"]
"""``all``: the points and what each was given to do, for a wide table."""
Status = Literal["yours", "free", "taken"]


@dataclass(frozen=True)
class Played:
    games: int
    points: float
    """Unrounded past two places, as the player view holds a season's points."""


NONE_PLAYED = Played(0, 0.0)


@dataclass(frozen=True)
class Listed:
    """One player, before any window of weeks is asked for."""

    player_id: str
    name: str
    position: str | None
    team: str | None
    injury: str | None
    status: Status
    owner: str | None
    addable: Add | None
    """For a free player: whether he can be added now."""
    expected: float | None
    """Points expected this week; ``None`` when the Waivers page has no number for him."""
    bye: int | None
    stats_key: str | None
    """The id his games are kept under (Sleeper's); ``None``: none."""
    opponent: str | None = None
    """Whom his club plays this week."""
    owned: int | None = None
    """Percent of Sleeper leagues that have him."""
    started: int | None = None
    change: int | None = None
    """Percent points of ``owned`` since the week before."""


@dataclass(frozen=True)
class Row:
    player: Listed
    games: int
    points: float | None
    per_game: float | None
    """Both ``None``: he has no games in the weeks asked for."""
    use: Use | None = None
    """Only when asked for (:func:`with_use`)."""
    last: float | None = None
    """Points in the latest week counted; ``None``: he didn't play it."""


def first_week(weeks: int, over: Over) -> int:
    """The first week counted when ``weeks`` are behind us."""
    return 1 if over == "season" else max(1, weeks - int(over) + 1)


def played_totals(stats: SeasonStats, first: int) -> dict[str, Played]:
    """Games and points of everyone who played from week ``first`` on."""
    games: dict[str, int] = {}
    points: dict[str, float] = {}
    for week in range(first, stats.weeks + 1):
        for player_id, scored in stats.shown_points(week).items():
            games[player_id] = games.get(player_id, 0) + 1
            points[player_id] = points.get(player_id, 0.0) + scored
    return {p: Played(n, round(points[p], 2)) for p, n in games.items()}


def rows(players: Iterable[Listed], totals: Mapping[str, Played]) -> list[Row]:
    found = []
    for player in players:
        played = (
            NONE_PLAYED if player.stats_key is None else totals.get(player.stats_key, NONE_PLAYED)
        )
        found.append(
            Row(
                player,
                played.games,
                round(played.points, 1) if played.games else None,
                round(played.points / played.games, 1) if played.games else None,
            )
        )
    return found


def with_last(found: Iterable[Row], totals: Mapping[str, Played]) -> list[Row]:
    """Each row with what he scored in the latest week, from that week's ``totals``."""
    return [
        replace(row, last=round(played.points, 1))
        if (played := totals.get(row.player.stats_key or "")) is not None
        else row
        for row in found
    ]


def with_use(found: Iterable[Row], totals: Mapping[str, Use]) -> list[Row]:
    return [
        row if row.player.stats_key is None else replace(row, use=totals.get(row.player.stats_key))
        for row in found
    ]


def _wanted(row: Row, position: str | None, who: Who) -> bool:
    if position is not None and row.player.position != position:
        return False
    if who == "all":
        return True
    return row.player.status == {"free": "free", "taken": "taken", "mine": "yours"}[who]


def _figure(row: Row, sort: Sort) -> float | str | None:
    if sort in USE_SORTS:
        return None if row.use is None else getattr(row.use, sort)
    player = row.player
    return {
        "points": row.points,
        "per_game": row.per_game,
        "ahead": player.expected,
        "games": row.games or None,
        "last": row.last,
        "owned": player.owned,
        "started": player.started,
        "change": player.change,
        "bye": player.bye,
        "opponent": player.opponent,
    }.get(sort)


def chosen(
    every: Sequence[Row], *, position: str | None, who: Who, sort: Sort, reverse: bool = False
) -> list[Row]:
    """The rows asked for, in order. ``reverse`` turns the column's usual direction round.
    Players without the figure are last either way, and level ones go by name (then by id,
    so two of one name never swap between pages)."""
    found = sorted(
        (row for row in every if _wanted(row, position, who)),
        key=lambda row: (row.player.name.casefold(), row.player.player_id),
    )
    if sort == "name":
        return found[::-1] if reverse else found
    figures = [(_figure(row, sort), row) for row in found]
    # A column holds words or numbers, never both; a stable sort keeps level rows by name.
    have = sorted(
        ((figure, row) for figure, row in figures if figure is not None),
        key=lambda pair: cast(float, pair[0]),
        reverse=(sort not in LEAST_FIRST) != reverse,
    )
    return [row for _, row in have] + [row for figure, row in figures if figure is None]
