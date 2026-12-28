"""Next season's early picks beside this season's (issue #2260): places, average picks,
finishes and movers, worked out from Sleeper's rows. Numbers only: no advice and no value
of ours."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from ontheclock.adapters.sleeper.projections import (
    SleeperStatRow,
    listed_places,
    player_name,
    position_of,
)
from ontheclock.domain.nfl import team_code

SHOWN = 200
"""The list on the page."""
MOVERS = 10

NO_FINISH = 999
"""A position rank this high is filler, as the draft positions' 999 is."""


@dataclass(frozen=True)
class Listing:
    """One player's place on a list: 1, 2, 3 by average pick."""

    place: int
    average_pick: float


def places(rows: Iterable[SleeperStatRow], list_field: str) -> dict[str, Listing]:
    """Each listed player's place (by average pick, then id) on list ``list_field``."""
    ordered = sorted(listed_places(rows, list_field).items(), key=lambda kv: (kv[1], kv[0]))
    return {pid: Listing(place, at) for place, (pid, at) in enumerate(ordered, start=1)}


def finishes(rows: Iterable[SleeperStatRow], scoring: str) -> dict[str, int]:
    """Each player's finish at his position (``ppr``, ``half`` or ``std``), for those who
    played: a man who missed the whole season has no finish."""
    key = f"pos_rank_{'half_ppr' if scoring == 'half' else scoring}"
    out: dict[str, int] = {}
    for row in rows:
        rank, games = row.stats.get(key), row.stats.get("gp")
        if rank is not None and games and 0 < rank < NO_FINISH:
            out[row.player_id] = int(rank)
    return out


@dataclass(frozen=True)
class Early:
    player_id: str
    name: str
    position: str | None
    team: str | None
    place: int
    average_pick: float
    position_place: int
    """His place among players of his position on the new list."""
    last_place: int | None
    last_average_pick: float | None
    finish: int | None
    week_change: int | None
    """Places gained since the copy a week ago (negative: fell); ``None``: no copy, or he
    wasn't on it."""


@dataclass(frozen=True)
class View:
    players: tuple[Early, ...]
    risers: tuple[Early, ...] = ()
    fallers: tuple[Early, ...] = ()


def early_view(
    rows: Iterable[SleeperStatRow],
    list_field: str,
    last: Mapping[str, Listing],
    finished: Mapping[str, int],
    week_ago: Mapping[str, float] | None,
) -> View:
    """The new list's first :data:`SHOWN` with the old season beside each, and who moved
    most since it. A mover must be on both lists and in the first ``SHOWN`` of one."""
    rows = list(rows)
    by_id = {row.player_id: row for row in rows}
    now = places(rows, list_field)
    before = _ranked(week_ago or {})
    counts: dict[str | None, int] = {}
    every: list[Early] = []
    for pid, listing in now.items():
        row = by_id[pid]
        position = position_of(row)
        where = None if position is None else position.value
        counts[where] = counts.get(where, 0) + 1
        then = last.get(pid)
        ago = before.get(f"sleeper:{pid}")
        every.append(
            Early(
                player_id=pid,
                name=player_name(row),
                position=where,
                team=team_code(row.player.team) if row.player is not None else None,
                place=listing.place,
                average_pick=listing.average_pick,
                position_place=counts[where],
                last_place=None if then is None else then.place,
                last_average_pick=None if then is None else then.average_pick,
                finish=finished.get(pid),
                week_change=None if ago is None else ago - listing.place,
            )
        )
    moved = [
        (one.last_place - one.place, one)
        for one in every
        if one.last_place is not None and min(one.place, one.last_place) <= SHOWN
    ]
    risers = sorted((m for m in moved if m[0] > 0), key=lambda m: (-m[0], m[1].place))
    fallers = sorted((m for m in moved if m[0] < 0), key=lambda m: (m[0], m[1].place))
    return View(
        players=tuple(every[:SHOWN]),
        risers=tuple(one for _, one in risers[:MOVERS]),
        fallers=tuple(one for _, one in fallers[:MOVERS]),
    )


def _ranked(week_ago: Mapping[str, float]) -> dict[str, int]:
    ordered = sorted(week_ago.items(), key=lambda kv: (kv[1], kv[0].partition(":")[2]))
    return {pid: place for place, (pid, _) in enumerate(ordered, start=1)}


def season_over(season: int, today: date) -> bool:
    """Whether ``season``'s regular season is over (week 18 is played in early January)."""
    return today >= date(season + 1, 1, 12)
