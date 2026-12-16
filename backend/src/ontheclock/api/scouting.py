"""Pre-draft scouting reports (docs/SCOUTING.md). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/scouting``: each leaguemate's habits from
  the league's past drafts, and who the model expects them to take in rounds 1-2.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.security import limit_client, require_token
from ontheclock.scouting.report import ScoutingReport
from ontheclock.scouting.service import ScoutingService

router = APIRouter(
    prefix="/api/v1",
    tags=["scouting"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


def get_scouting(request: Request) -> ScoutingService:
    service: ScoutingService | None = getattr(request.app.state, "scouting", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Scouting reports aren't ready yet")
    return service


@router.get("/sleeper/leagues/{league_id}/scouting", response_model=ScoutingReport)
async def sleeper_scouting(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[ScoutingService, Depends(get_scouting)],
) -> ScoutingReport:
    try:
        return await service.sleeper(league_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="No such Sleeper league") from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
