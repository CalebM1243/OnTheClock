"""``GET /api/v1/club-changes`` (issue #2209): who Sleeper's list has moved to another
club, newest first, with what each did in the newest season held: points, place at his
position, and his share of his old club's targets and carries. Rows come from
:mod:`ontheclock.club_changes`; the numbers from the season files the stand-in forecast
keeps. Real numbers only: nothing says who gets what is left. No league in it, so one
answer serves everybody. Signed in, as the other routes."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, Request

from ontheclock.api.security import limit_client, require_token
from ontheclock.api.touchdowns import gsis_ids
from ontheclock.club_changes import Change, ClubChanges
from ontheclock.domain.models import DomainModel
from ontheclock.domain.nfl import normalize_team
from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.usage.features import TABLE, not_counted

_LOG = logging.getLogger(__name__)

SHOWN = 400
LEAST_IN_SEASON = 20.0
"""In the season, practice-squad traffic is noise: only players with this many points."""
_IN_SEASON = frozenset({9, 10, 11, 12, 1})

router = APIRouter(
    prefix="/api/v1",
    tags=["club changes"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class ClubChangeOut(DomainModel):
    player_id: str
    name: str
    position: str
    before: str | None
    """``None``: he had no club."""
    after: str | None
    """``None``: he has none now."""
    day: str
    points: float | None = None
    """PPR points in ``season``; ``None``: no games there, or the file isn't held."""
    place: int | None = None
    """At his position by those points, 1 the most."""
    target_share: float | None = None
    """Of ``before``'s targets that season, 0 to 1."""
    carry_share: float | None = None


class ClubChangesOut(DomainModel):
    since: str | None
    """The newest look at the list; ``None`` before the first."""
    season: int | None
    changes: list[ClubChangeOut]


@dataclass
class SeasonTotals:
    points: dict[str, float] = field(default_factory=dict)
    """Sleeper id -> PPR points."""
    places: dict[str, int] = field(default_factory=dict)
    used: dict[tuple[str, str], list[float]] = field(default_factory=dict)
    """(Sleeper id, club) -> [targets, carries]."""
    clubs: dict[str, list[float]] = field(default_factory=dict)
    """Club -> [targets, carries]."""


@dataclass(frozen=True)
class _Held:
    key: tuple[int, str, str]
    year: SeasonTotals


def _number(value: str | None) -> float:
    try:
        return float(value) if value and value != "NA" else 0.0
    except ValueError:
        return 0.0


def season_totals(cache: Cache, season: int, ids: dict[str, str]) -> SeasonTotals:
    year = SeasonTotals()
    positions: dict[str, str] = {}
    for row in cache.rows("player_stats", season):
        if row.get("season_type") != "REG":
            continue
        club = normalize_team(row.get("team")) or ""
        used = [_number(row.get("targets")), _number(row.get("carries"))]
        total = year.clubs.setdefault(club, [0.0, 0.0])
        total[0] += used[0]
        total[1] += used[1]
        sleeper = ids.get(row.get("player_id") or "")
        if sleeper is None:
            continue
        year.points[sleeper] = year.points.get(sleeper, 0.0) + _number(
            row.get("fantasy_points_ppr")
        )
        positions[sleeper] = row.get("position") or ""
        mine = year.used.setdefault((sleeper, club), [0.0, 0.0])
        mine[0] += used[0]
        mine[1] += used[1]
    seen: dict[str, int] = {}
    for sleeper in sorted(year.points, key=lambda s: (-year.points[s], s)):
        position = positions[sleeper]
        seen[position] = seen.get(position, 0) + 1
        year.places[sleeper] = seen[position]
    return year


def _load(root: Path, today: date, held: _Held | None) -> _Held | None:
    """This season's numbers once there are some, else the last one's; ``None`` if
    neither file is held."""
    cache = Cache(root)
    ids = cache.entry("player_ids")
    newest = today.year if today.month >= 9 else today.year - 1
    for season in (newest, newest - 1):
        entry = cache.entry("player_stats", season)
        if entry is None or ids is None:
            continue
        key = (season, entry.sha256, ids.sha256)
        if held is not None and held.key == key:
            return held
        return _Held(key, season_totals(cache, season, gsis_ids(cache)))
    return None


def share_of(used: float, total: float) -> float | None:
    return round(used / total, 3) if total > 0 else None


def _out(row: Change, year: SeasonTotals | None) -> ClubChangeOut:
    points = place = targets = carries = None
    if year is not None and row.player_id in year.points:
        points = round(year.points[row.player_id], 1)
        place = year.places[row.player_id]
        used = year.used.get((row.player_id, row.before or ""))
        if used is not None and row.before:
            targets = share_of(used[0], year.clubs[row.before][0])
            carries = share_of(used[1], year.clubs[row.before][1])
    return ClubChangeOut(
        player_id=row.player_id,
        name=row.name,
        position=row.position,
        before=row.before,
        after=row.after,
        day=row.day,
        points=points,
        place=place,
        target_share=targets,
        carry_share=carries,
    )


def answer(rows: list[Change], year: SeasonTotals | None, today: date) -> list[ClubChangeOut]:
    """Newest first; in the season only players who have scored."""
    out = [_out(row, year) for row in reversed(rows)]
    out.sort(key=lambda c: c.day, reverse=True)
    if today.month in _IN_SEASON:
        out = [c for c in out if (c.points or 0.0) >= LEAST_IN_SEASON]
    return out[:SHOWN]


@router.get("/club-changes", response_model=ClubChangesOut)
@not_counted(TABLE)
async def club_changes(request: Request) -> ClubChangesOut:
    held: ClubChanges | None = getattr(request.app.state, "club_changes", None)
    if held is None:
        return ClubChangesOut(since=None, season=None, changes=[])
    today = datetime.now(UTC).date()
    root: Path | None = request.app.state.settings.own_week_dir
    numbers: _Held | None = None
    if root is not None:
        before: _Held | None = getattr(request.app.state, "club_numbers", None)
        try:
            numbers = await asyncio.to_thread(_load, root, today, before)
        except (NflverseError, OSError, KeyError) as error:
            _LOG.warning("club changes: the season file can't be read: %s", type(error).__name__)
        request.app.state.club_numbers = numbers
    year = None if numbers is None else numbers.year
    return ClubChangesOut(
        since=held.last_look(),
        season=None if numbers is None else numbers.key[0],
        changes=await asyncio.to_thread(answer, held.rows(), year, today),
    )
