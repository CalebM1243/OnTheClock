"""``GET /api/v1/called/{sleeper|espn|yahoo}/{draft}?season=2027``: "Did we call it?", the card of a
finished draft (issue #3048, :mod:`ontheclock.called`).

``draft`` is a Sleeper draft's number, or another site's league. Only the person's own
card, under their account; without an account nothing is kept, and the answer is ``none``."""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, Path, Query, Request

from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_key
from ontheclock.called import Called, CalledService, CalledStore, Count, Line
from ontheclock.domain.models import DomainModel
from ontheclock.usage.features import ON_THE_WAY, not_counted

router = APIRouter(
    prefix="/api/v1/called",
    tags=["drafts"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class CalledCount(DomainModel):
    of: int
    """A round, or a team's place in the draft order."""
    picks: int
    ours: int
    """Picks that were among our first three names."""
    average: int
    """Picks that were among the next three by average pick."""


class CalledPick(DomainModel):
    pick_no: int
    slot: int
    name: str
    position: str | None
    chance: float
    """The chance we gave him just before the pick."""


class CalledCard(DomainModel):
    kind: Literal["league", "mock"]
    since: int
    """The first pick counted from; 1: the whole draft."""
    picks: int
    first: int
    three: int
    average_first: int
    average_three: int
    rounds: list[CalledCount]
    teams: list[CalledCount]
    best: list[CalledPick]
    missed: list[CalledPick]


class CalledAnswer(DomainModel):
    status: Literal["ready", "working", "none"]
    """``working``: the draft is over and its picks are being counted. ``none``: no card."""
    card: CalledCard | None = None


def get_called_of(app: FastAPI) -> CalledStore:
    store: CalledStore | None = getattr(app.state, "called", None)
    if store is None:
        store = app.state.called = CalledStore(None)
    return store


def service_of(app: FastAPI) -> CalledService | None:
    return getattr(app.state, "called_service", None)


def _count(one: Count) -> CalledCount:
    return CalledCount(of=one.of, picks=one.picks, ours=one.ours, average=one.average)


def _pick(one: Line) -> CalledPick:
    return CalledPick(
        pick_no=one.pick_no,
        slot=one.slot,
        name=one.name,
        position=one.position,
        chance=one.chance,
    )


def _card(kept: Called) -> CalledCard:
    return CalledCard(
        kind="mock" if kept.kind == "mock" else "league",
        since=kept.since,
        picks=kept.picks,
        first=kept.first,
        three=kept.three,
        average_first=kept.average_first,
        average_three=kept.average_three,
        rounds=[_count(one) for one in kept.rounds],
        teams=[_count(one) for one in kept.teams],
        best=[_pick(one) for one in kept.best],
        missed=[_pick(one) for one in kept.missed],
    )


@router.get("/{platform}/{draft}", response_model=CalledAnswer)
@not_counted(ON_THE_WAY)
async def called(
    request: Request,
    platform: Literal["sleeper", "espn", "yahoo"],
    draft: Annotated[str, Path(pattern=r"^[A-Za-z0-9-]{1,64}$")],
    season: Annotated[int, Query(ge=2020, le=2100)],
) -> CalledAnswer:
    account = _caller_key(request)
    kept = await asyncio.to_thread(get_called_of(request.app).get, account, platform, draft, season)
    if kept is not None:
        return CalledAnswer(status="ready", card=_card(kept))
    service = service_of(request.app)
    working = service is not None and service.working(account, platform, draft)
    return CalledAnswer(status="working" if working else "none")
