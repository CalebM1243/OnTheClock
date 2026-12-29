"""A league's newest adds, drops and trades (issue #2045). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/activity``: a Sleeper league's finished
  weeks as the report card reads them, and the running week.
* ``GET /api/v1/espn/leagues/{league_id}/activity``: the moves of the kept ESPN
  history: a week each, a time where the extension sends one, and the running week's
  from an extension that reads it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.look_back import history_is_current
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.transactions import (
    CardPlayerOut,
    EspnLeagueId,
    get_card_store,
    get_service_of,
)
from ontheclock.api.waivers import _caller_key, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.transactions.activity import Activity, ActivityKind
from ontheclock.transactions.service import TransactionsNotReadyError
from ontheclock.transactions.store import CardStore
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1",
    tags=["transactions"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class TradedPickOut(DomainModel):
    season: str
    round: int
    from_team: int
    """The team whose pick it was to begin with."""


class ActivitySideOut(DomainModel):
    team: int
    gets: list[CardPlayerOut]
    gives: list[CardPlayerOut]
    picks: list[TradedPickOut]
    """Draft picks this team got in a trade."""
    money: int
    """Waiver money this team got in a trade."""


class ActivityOut(DomainModel):
    kind: ActivityKind
    week: int
    at: datetime | None
    """When it went through; null where the site gives no time (ESPN)."""
    paid: int | None
    """What a waiver claim cost, in a league that bids."""
    sides: list[ActivitySideOut]


class LeagueActivity(DomainModel):
    moves: list[ActivityOut]
    """Newest first, at most 60."""
    read_at: datetime | None = None
    """When the extension read the history these come from (ESPN only)."""

    @staticmethod
    def of(moves: tuple[Activity, ...], read_at: datetime | None = None) -> LeagueActivity:
        return LeagueActivity(moves=[_out(m) for m in moves], read_at=read_at)


def _out(move: Activity) -> ActivityOut:
    at = None if move.at_ms is None else _time(move.at_ms)
    sides = [
        ActivitySideOut(
            team=side.team,
            gets=[CardPlayerOut.model_validate(p, from_attributes=True) for p in side.gets],
            gives=[CardPlayerOut.model_validate(p, from_attributes=True) for p in side.gives],
            picks=[TradedPickOut.model_validate(p, from_attributes=True) for p in side.picks],
            money=side.money,
        )
        for side in move.sides
    ]
    return ActivityOut(kind=move.kind, week=move.week, at=at, paid=move.paid, sides=sides)


def _time(at_ms: int) -> datetime | None:
    try:
        return datetime.fromtimestamp(at_ms / 1000, UTC)
    except (OverflowError, OSError, ValueError):
        return None


@router.get(
    "/sleeper/leagues/{league_id}/activity",
    response_model=LeagueActivity,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.REPORT_CARDS)
async def league_activity(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
) -> LeagueActivity:
    try:
        moves = await get_service_of(request.app).activity(league_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TransactionsNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
    return LeagueActivity.of(moves)


@router.get(
    "/espn/leagues/{league_id}/activity",
    response_model=LeagueActivity,
    dependencies=[restored(Kind.HISTORY)],
)
@counts_as(Feature.REPORT_CARDS)
def espn_activity(
    request: Request,
    league_id: EspnLeagueId,
    store: Annotated[CardStore, Depends(get_card_store)],
) -> LeagueActivity:
    kept = store.get(_caller_key(request), league_id)
    if not history_is_current(request, league_id, None if kept is None else kept.season):
        kept = None
    if kept is None:
        raise HTTPException(
            status_code=404,
            detail="No ESPN read of this league's moves yet: open it on ESPN with the extension.",
        )
    return LeagueActivity.of(kept.activity, kept.activity_read_at)
