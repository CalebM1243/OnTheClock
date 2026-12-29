"""``GET /api/v1/touchdown-luck`` (issue #2208): the players furthest above and below
their expected touchdowns, from the files the stand-in forecast keeps
(:mod:`ontheclock.waivers.own_week.touchdowns`). No league in it, so one answer serves
everybody; the page's "Yours" and "Free" marks are ``/owners`` (:mod:`ontheclock.api.owners`).
Signed in, as the other routes."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.usage.features import TABLE, not_counted
from ontheclock.waivers.own_week.touchdowns import Game, Group, Total, read, totals

_LOG = logging.getLogger(__name__)

SHOWN = 20
NOT_HERE = "The touchdown numbers can't be read right now."

router = APIRouter(
    prefix="/api/v1",
    tags=["touchdowns"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class TouchdownLineOut(DomainModel):
    player_id: str
    """Sleeper's id, so a page can mark the players of a league."""
    name: str
    position: str
    team: str
    games: int
    touchdowns: int
    expected: float
    difference: float
    points: float
    """PPR points from the same chances."""
    expected_points: float


class TouchdownLuckOut(DomainModel):
    season: int
    through_week: int
    """The last week in the file, which can be a day or two behind."""
    more: list[TouchdownLineOut]
    """Scored more than their chances, furthest first."""
    fewer: list[TouchdownLineOut]


@dataclass(frozen=True)
class _Held:
    key: tuple[int, str, str]
    games: list[Game]
    ids: dict[str, str]
    """GSIS id -> Sleeper id."""


def gsis_ids(cache: Cache) -> dict[str, str]:
    """GSIS id -> Sleeper id, as the stand-in matches players."""
    found: dict[str, str] = {}
    for row in cache.rows("player_ids"):
        gsis, sleeper = row.get("gsis_id") or "", row.get("sleeper_id") or ""
        if gsis not in ("", "NA") and sleeper not in ("", "NA"):
            found.setdefault(gsis, sleeper.removesuffix(".0"))
    return found


def _load(root: Path, today: date, held: _Held | None) -> _Held:
    """This season's file, or the last one's until it is out. Raises
    :class:`NflverseError` when neither is held."""
    cache = Cache(root)
    newest = today.year if today.month >= 9 else today.year - 1
    ids = cache.entry("player_ids")
    for season in (newest, newest - 1):
        entry = cache.entry("ep_weekly", season)
        if entry is None or ids is None:
            continue
        key = (season, entry.sha256, ids.sha256)
        if held is not None and held.key == key:
            return held
        return _Held(key, read(cache.rows("ep_weekly", season)), gsis_ids(cache))
    raise NflverseError("no expected points file is held")


def _out(total: Total, sleeper: str) -> TouchdownLineOut:
    expected = round(total.expected, 1)
    return TouchdownLineOut(
        player_id=sleeper,
        name=total.name,
        position=total.position,
        team=total.team,
        games=total.games,
        touchdowns=total.touchdowns,
        expected=expected,
        difference=round(total.touchdowns - expected, 1),  # of the numbers as shown
        points=round(total.points, 1),
        expected_points=round(total.expected_points, 1),
    )


def _answer(held: _Held, group: Group, *, recent: bool) -> TouchdownLuckOut:
    rows = [
        _out(t, held.ids[t.player])
        for t in totals(held.games, group, recent=recent)
        if t.player in held.ids
    ]
    rows.sort(key=lambda r: (-r.difference, r.name))
    return TouchdownLuckOut(
        season=held.key[0],
        through_week=max((g.week for g in held.games), default=0),
        more=[r for r in rows if r.difference > 0][:SHOWN],
        fewer=[r for r in reversed(rows) if r.difference < 0][:SHOWN],
    )


@router.get("/touchdown-luck", response_model=TouchdownLuckOut)
@not_counted(TABLE)
async def touchdown_luck(
    request: Request,
    position: Group = "all",
    weeks: Annotated[Literal["season", "4"], Query()] = "season",
) -> TouchdownLuckOut:
    root: Path | None = request.app.state.settings.own_week_dir
    if root is None:
        raise HTTPException(503, NOT_HERE)
    before: _Held | None = getattr(request.app.state, "touchdowns", None)
    try:
        held = await asyncio.to_thread(_load, root, datetime.now(UTC).date(), before)
    except (NflverseError, OSError, KeyError) as error:
        _LOG.warning("touchdown luck: the files can't be read: %s", type(error).__name__)
        raise HTTPException(503, NOT_HERE) from None
    request.app.state.touchdowns = held
    return await asyncio.to_thread(_answer, held, position, recent=weeks == "4")
