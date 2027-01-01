"""What stands out about a player (issue #2539): up to three facts for his view, each
from the code behind the page it links to, so the numbers are that page's. Facts only,
never advice. An extra: a part that fails or is slow is left out."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable
from datetime import UTC, datetime
from typing import Literal

from fastapi import Request

from ontheclock.api import nfl_roles, touchdowns
from ontheclock.api.listed import listed_players
from ontheclock.domain.models import DomainModel
from ontheclock.waivers import roles as figures
from ontheclock.waivers.matchup import GameLines
from ontheclock.waivers.own_week.touchdowns import Group
from ontheclock.waivers.service import MAX_WEEK
from ontheclock.waivers.stats import SeasonStats

_log = logging.getLogger(__name__)

PART_SECONDS = 1.5
"""The view doesn't wait longer than this for any one fact."""
AHEAD = 3
AMONG = 10
_GROUPS: dict[str, tuple[Group, ...]] = {
    "QB": ("qb", "qbrun"),
    "RB": ("rb",),
    "WR": ("wr",),
    "TE": ("te",),
}


class TouchdownsFact(DomainModel):
    kind: Literal["touchdowns"] = "touchdowns"
    scored: int
    expected: float
    thrown: bool
    """A quarterback's passing touchdowns; otherwise his runs and catches."""


class RoleFact(DomainModel):
    kind: Literal["role"] = "role"
    way: Literal["up", "down"]
    by: Literal["snaps", "touches"]
    """Which of the two changed enough to list him: his share of the snaps, else what
    was thrown and handed to him."""
    snaps_before: int | None
    snaps_now: int | None
    targets_before: float | None
    targets_now: float | None
    carries_before: float | None
    carries_now: float | None


class AheadFact(DomainModel):
    kind: Literal["ahead"] = "ahead"
    way: Literal["most", "fewest"]
    count: int
    of: int
    """The opponents looked at: three, or what is left of the season."""


StandOut = TouchdownsFact | RoleFact | AheadFact


async def _touchdowns(request: Request, key: str, position: str) -> TouchdownsFact | None:
    """His line when the Touchdown luck page lists him for the season."""
    today = datetime.now(UTC).date()
    newest = today.year if today.month >= 9 else today.year - 1
    for group in _GROUPS[position]:
        found = await touchdowns.touchdown_luck(request, group, weeks="season")
        if found.season != newest:  # last season's file, until this one's is out
            return None
        for line in (*found.more, *found.fewer):
            if line.player_id == key:
                return TouchdownsFact(
                    scored=line.touchdowns, expected=line.expected, thrown=group == "qb"
                )
    return None


async def _role(request: Request, key: str) -> RoleFact | None:
    """His row when the Playing time page lists him."""
    found = await nfl_roles.nfl_roles(request, position=None, way=None)
    row = next((r for r in found.rows if r.player_id == key), None)
    if row is None:
        return None
    change = 0.0
    if row.snaps_before is not None and row.snaps_now is not None:
        change = (row.snaps_now - row.snaps_before) * (1 if row.way == "up" else -1)
    return RoleFact(
        by="snaps" if change >= figures.SNAP_CHANGE else "touches",
        **row.model_dump(include=set(RoleFact.model_fields) - {"kind", "by"}),
    )


async def _ahead(
    lines: GameLines, season: int, stats: SeasonStats, position: str, team: str
) -> AheadFact | None:
    """How many of his next opponents are at one end of what "What defenses give up"
    shows for his position. Said when it is more than half of them."""
    # Here, because that module reads the season's games through the player view's.
    from ontheclock.api.allowed import GAME_LENGTH, _answer

    table = await _answer(lines, season, stats)
    defenses = next((p.defenses for p in table.positions if p.position == position), [])
    if not defenses:
        return None
    most = {d.team for d in defenses if d.place <= AMONG}
    fewest = {d.team for d in defenses if sum(o.per_game < d.per_game for o in defenses) < AMONG}
    opponents: list[str] = []
    now = lines.now()
    for week in range(table.week, MAX_WEEK + 1):
        for away, home, kickoff in await lines.pairs(season, week):
            if team in (away, home) and kickoff + GAME_LENGTH > now:
                opponents.append(home if team == away else away)
        if len(opponents) >= AHEAD:
            break
    ends: tuple[tuple[Literal["most", "fewest"], set[str]], ...] = (
        ("most", most),
        ("fewest", fewest),
    )
    for way, clubs in ends:
        count = sum(o in clubs for o in opponents[:AHEAD])
        if count * 2 > len(opponents[:AHEAD]):
            return AheadFact(way=way, count=count, of=len(opponents[:AHEAD]))
    return None


async def _part[T](reading: Awaitable[T]) -> T | None:
    try:
        return await asyncio.wait_for(reading, PART_SECONDS)
    except Exception as error:  # an extra, from someone else's files: any failure is the same
        _log.warning("a player's standout could not be worked out: %s", type(error).__name__)
        return None


async def stands_out(
    request: Request,
    key: str | None,
    *,
    lines: GameLines | None = None,
    season: int | None = None,
    stats: SeasonStats | None = None,
) -> list[StandOut] | None:
    """What stands out about the player Sleeper knows as ``key``; ``None`` for nothing.
    Without a league's ``stats`` there is no page to say what is ahead, so it isn't
    said."""
    listed = None if key is None else listed_players(request.app).get(key)
    position = None if listed is None or listed.position is None else listed.position.value
    if key is None or listed is None or position not in _GROUPS:
        return None
    parts: list[Awaitable[StandOut | None]] = [
        _part(_touchdowns(request, key, position)),
        _part(_role(request, key)),
    ]
    if lines is not None and season is not None and stats is not None and listed.team:
        parts.append(_part(_ahead(lines, season, stats, position, listed.team)))
    return [fact for fact in await asyncio.gather(*parts) if fact is not None] or None
