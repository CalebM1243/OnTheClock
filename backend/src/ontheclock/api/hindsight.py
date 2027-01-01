"""The best team you could have drafted (#2149): ``GET
/api/v1/rewind/sleeper/{draft_id}/hindsight?user=``. It runs in the rewind's worker with
the rewind's limits, and never while a live draft is under way."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request

from ontheclock.api.rewind import _HANDLED, Service, Username, _platform_error
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_key
from ontheclock.domain.enums import Position
from ontheclock.domain.models import DomainModel
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1/rewind",
    tags=["rewind"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class HindsightPlayerOut(DomainModel):
    player_id: str
    name: str
    position: Position | None
    nfl_team: str | None
    season_points: float


class HindsightPickOut(DomainModel):
    pick_no: int
    round: int
    real: HindsightPlayerOut
    best: HindsightPlayerOut
    kept: bool


class HindsightOut(DomainModel):
    season: str
    teams: int
    rounds: int
    seat: int
    picks: list[HindsightPickOut]
    points: float
    real_points: float
    place: int
    real_place: int
    margin: float
    """``points`` less the best of the other teams' (below 0: still behind them)."""


@router.get("/sleeper/{draft_id}/hindsight", response_model=HindsightOut)
@counts_as(Feature.REWIND)
async def hindsight(
    request: Request,
    service: Service,
    draft_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    user: Username,
) -> HindsightOut:
    try:
        answer = await service.hindsight(_caller_key(request), draft_id, user)
    except _HANDLED as exc:
        raise _platform_error(exc) from exc
    return HindsightOut.model_validate(answer.model_dump())
