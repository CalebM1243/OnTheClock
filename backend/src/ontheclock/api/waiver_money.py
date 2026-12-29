"""Every team's waiver money and claim place (issue #2075). Read-only; asked for only
when the sheet on the Waivers tab is opened.

* ``GET /api/v1/sleeper/leagues/{league_id}/waiver-money``: with the biggest winning
  bids of the season.
* ``GET /api/v1/espn/leagues/{league_id}/waiver-money``: from the kept read.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.adapters.sleeper.team_names import read_team_names, rosters_by_owner
from ontheclock.api.league_names import team_names_of_league
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.transactions import EspnLeagueId, get_service_of
from ontheclock.api.waivers import (
    _caller_key,
    current_league,
    get_waivers,
    league_place,
    no_espn_read,
)
from ontheclock.league_copies import Kind, restored
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers import money
from ontheclock.waivers.service import WaiverService

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

NO_CLAIMS = "This league has no waiver money and no claim order."


@router.get(
    "/sleeper/leagues/{league_id}/waiver-money",
    response_model=money.WaiverMoney,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_waiver_money(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    user: Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username")],
    service: Annotated[WaiverService, Depends(get_waivers)],
) -> money.WaiverMoney:
    client = service.client
    try:
        league = obj(await client.get_raw(f"/league/{league_id}"))
        rosters = await client.get_raw(f"/league/{league_id}/rosters")
        if not isinstance(rosters, list):
            raise UnexpectedPayloadError("rosters are not a list")
        mine = rosters_by_owner(rosters).get((await client.get_user(user)).user_id)
        if mine is None:
            raise NotFoundError("that user has no team in this league")
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
    names = await read_team_names(client, league_id, rosters)
    out = money.sleeper_money(obj(league.get("settings")), rosters, names, mine)
    if out is None:
        raise HTTPException(status_code=404, detail=NO_CLAIMS)
    if out.budget is None:
        return out
    try:
        state = obj(await client.get_raw_nfl_state())
        moves = await get_service_of(request.app).all_claims(league_id, league, state)
    except (NotFoundError, UnexpectedPayloadError, PlatformUnavailableError):
        return out  # the money is still worth showing
    return out.model_copy(update={"biggest": money.biggest_bids(moves)})


@router.get(
    "/espn/leagues/{league_id}/waiver-money",
    response_model=money.WaiverMoney,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
async def espn_waiver_money(request: Request, league_id: EspnLeagueId) -> money.WaiverMoney:
    kept = await current_league(request, league_id)
    if kept is None or kept.snapshot is None:
        raise await no_espn_read(request, league_id)
    names = team_names_of_league(request.app, _caller_key(request), league_id)
    out = money.espn_money(kept.snapshot, kept.read_at, names)
    if out is None:
        raise HTTPException(status_code=404, detail=NO_CLAIMS)
    return out
