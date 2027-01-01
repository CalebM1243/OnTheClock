"""``GET /api/v1/depth-changes`` (issue #2707): who moved up or down a club's depth chart,
newest first. Rows come from :mod:`ontheclock.depth_changes`. No league in it, so one
answer serves everybody. Signed in, as the other routes."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from ontheclock.api.security import limit_client, require_token
from ontheclock.depth_changes import Change, DepthChanges
from ontheclock.domain.models import DomainModel
from ontheclock.usage.features import TABLE, not_counted

MOST_DAYS = 60
SHOWN = 300

router = APIRouter(
    prefix="/api/v1",
    tags=["depth changes"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class DepthChangeOut(DomainModel):
    player_id: str
    name: str
    position: str
    club: str
    """The club of the chart he moved on: the new one, or the one he left the chart of."""
    was_club: str | None
    """Set when he also changed clubs."""
    before: int | None
    """His place before; ``None``: he wasn't on the chart."""
    after: int | None
    """``None``: he is off it now."""
    day: str


class DepthChangesOut(DomainModel):
    since: str | None
    """The day of the first look at the list; ``None`` before it."""
    changes: list[DepthChangeOut]


def answer(rows: list[Change], days: int, today: date) -> list[DepthChangeOut]:
    """The rows of the last ``days`` days, newest first; on one day by club and place."""
    cutoff = (today - timedelta(days=days)).isoformat()
    recent = [row for row in rows if row.day > cutoff]
    recent.sort(key=lambda r: (r.club, r.position, r.after or 99, r.name))
    recent.sort(key=lambda r: r.day, reverse=True)
    return [DepthChangeOut(**vars(row)) for row in recent[:SHOWN]]


@router.get("/depth-changes", response_model=DepthChangesOut)
@not_counted(TABLE)
async def depth_changes(
    request: Request, days: Annotated[int, Query(ge=1, le=MOST_DAYS)] = 30
) -> DepthChangesOut:
    held: DepthChanges | None = getattr(request.app.state, "depth_changes", None)
    if held is None:
        return DepthChangesOut(since=None, changes=[])
    today = datetime.now(UTC).date()
    return DepthChangesOut(
        since=held.since(), changes=await asyncio.to_thread(answer, held.rows(), days, today)
    )
