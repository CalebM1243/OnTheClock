"""Draft rewind (docs/REWIND.md): a past draft replayed with the advice in the person's
seat, scored on the real season.

* ``GET /api/v1/rewind``: the seasons whose files are in place (an empty list when none
  are, which is how the pages know to leave rewinds out).
* ``GET /api/v1/rewind/sleeper/drafts?user=``: the person's finished Sleeper drafts of
  the seasons rewinds cover.
* ``GET /api/v1/rewind/{platform}/{draft_id}?user=`` (or ``&seat=``): the rewind.
  Sleeper only for now; ESPN drafts the extension imported come next.
* ``POST /api/v1/admin/rewind/{season}``: the operator's pack for a season (the ADP
  book and a held-out pick model; :mod:`ontheclock.rewind.data`).

Answers are kept in server memory per account and dropped with it; nothing about the
person is written to disk (the season files hold only Sleeper's public stats).
"""

from __future__ import annotations

import asyncio
import tempfile
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.admin_models import READ_SECONDS, require_models_access
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_key
from ontheclock.backtest.rewind import CLEAN_SEASONS, RewindRefusedError
from ontheclock.domain.enums import Position
from ontheclock.domain.models import DomainModel
from ontheclock.model_upload import UploadRejectedError
from ontheclock.rewind.data import (
    MAX_PACK_BYTES,
    SeasonNotReadyError,
    install_pack,
    ready_seasons,
)
from ontheclock.rewind.service import (
    RewindBusyError,
    RewindNoMemoryError,
    RewindNotFoundError,
    RewindService,
    RewindTimeoutError,
)
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1/rewind",
    tags=["rewind"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
admin_router = APIRouter(
    prefix="/api/v1/admin/rewind",
    tags=["admin"],
    include_in_schema=False,
    dependencies=[Depends(require_models_access), Depends(limit_client)],
)

Username = Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,40}$")]


class RewindDraftOut(DomainModel):
    draft_id: str
    season: str
    name: str | None
    started_at: int | None
    week: str | None
    """ISO week the draft started in (UTC)."""
    draft_type: str | None
    mock: bool
    teams: int | None
    rounds: int | None
    problem: str | None
    """Why it can't be rewound, when that is known from the list alone."""


class RewindPlayerOut(DomainModel):
    player_id: str
    name: str
    position: Position | None
    nfl_team: str | None
    season_points: float
    """Hindsight: what he scored that season in the league's scoring."""
    advice_value: float | None
    """What the advice said he would add to the team at this pick (draft-day view)."""


class RewindPickOut(DomainModel):
    pick_no: int
    round: int
    real: RewindPlayerOut
    advised: RewindPlayerOut
    agreed: bool
    value_gap: float | None


class RewindTotalsOut(DomainModel):
    lineups: str
    weeks: int
    real_points: float
    advised_points: float
    gain: float
    gain_per_week: float
    real_place: float
    advised_place: float
    real_win_rate: float | None
    advised_win_rate: float | None
    real_playoffs: float | None
    advised_playoffs: float | None
    real_title: float | None
    advised_title: float | None


class DraftRewindOut(DomainModel):
    season: str
    week: str | None
    teams: int
    rounds: int
    seat: int
    strategy: str
    odds_note: str | None
    scoring: str
    picks: list[RewindPickOut]
    totals: dict[str, RewindTotalsOut]
    """By how lineups were set: ``wire`` (the headline), ``projected``, ``best``."""
    substitutions: int
    gone: int
    fell_back: int


def get_service_of(app: FastAPI) -> RewindService:
    service: RewindService | None = getattr(app.state, "rewind", None)
    if service is None:
        root = app.state.settings.rewind_dir
        if root is None:
            raise HTTPException(
                status_code=503, detail="Draft rewinds aren't set up on this server."
            )
        service = RewindService(
            app.state.sleeper_client, root, live_drafts=lambda: drafts_under_way(app)
        )
        app.state.rewind = service
    return service


def drafts_under_way(app: FastAPI) -> int:
    """Drafts the server follows now, Sleeper, ESPN and Yahoo (as /healthz counts them)."""
    return sum(
        channels.drafts_under_way()
        for name in ("live_channels", "espn_channels", "yahoo_channels")
        if (channels := getattr(app.state, name, None)) is not None
    )


def close_service(app: FastAPI) -> None:
    service: RewindService | None = getattr(app.state, "rewind", None)
    if service is not None:
        service.close()
        app.state.rewind = None


def get_service(request: Request) -> RewindService:
    return get_service_of(request.app)


Service = Annotated[RewindService, Depends(get_service)]


def _platform_error(exc: Exception) -> HTTPException:
    if isinstance(exc, RewindRefusedError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, RewindNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail="Sleeper doesn't know that draft or user.")
    if isinstance(exc, SeasonNotReadyError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, RewindBusyError):
        return HTTPException(status_code=429, detail=str(exc))
    if isinstance(exc, RewindNoMemoryError):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, RewindTimeoutError):
        return HTTPException(status_code=504, detail="The rewind took too long and was stopped.")
    if isinstance(exc, UnexpectedPayloadError):
        return HTTPException(status_code=502, detail="Unexpected data from Sleeper")
    if isinstance(exc, PlatformUnavailableError):
        return HTTPException(status_code=503, detail="Sleeper is unavailable")
    raise exc


_HANDLED = (
    RewindRefusedError,
    RewindNotFoundError,
    NotFoundError,
    SeasonNotReadyError,
    RewindBusyError,
    RewindNoMemoryError,
    RewindTimeoutError,
    UnexpectedPayloadError,
    PlatformUnavailableError,
)


@router.get("", response_model=list[str])
@counts_as(Feature.REWIND)
async def rewind_seasons(request: Request) -> list[str]:
    """The seasons a draft can be rewound in right now; empty until the owner has put a
    season's files on the server."""
    root = request.app.state.settings.rewind_dir
    return await asyncio.to_thread(ready_seasons, root)


@router.get("/sleeper/drafts", response_model=list[RewindDraftOut])
@counts_as(Feature.REWIND)
async def rewind_drafts(service: Service, user: Username) -> list[RewindDraftOut]:
    try:
        drafts = await service.drafts(user)
    except _HANDLED as exc:
        raise _platform_error(exc) from exc
    return [RewindDraftOut.model_validate(vars(one)) for one in drafts]


@router.get("/{platform}/{draft_id}", response_model=DraftRewindOut)
@counts_as(Feature.REWIND)
async def rewind_draft(
    request: Request,
    platform: Annotated[str, Path(pattern=r"^(sleeper|espn)$")],
    draft_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    user: Annotated[str | None, Query(pattern=r"^[A-Za-z0-9_]{1,40}$")] = None,
    seat: Annotated[int | None, Query(ge=1, le=20)] = None,
) -> DraftRewindOut:
    if platform == "espn":
        raise HTTPException(
            status_code=501,
            detail="ESPN drafts can't be rewound yet; Sleeper drafts can.",
        )
    if user is None and seat is None:
        raise HTTPException(status_code=422, detail="Say whose team to rewind (user or seat).")
    service = get_service(request)
    try:
        rewind = await service.rewind(_caller_key(request), draft_id, username=user, seat=seat)
    except _HANDLED as exc:
        raise _platform_error(exc) from exc
    return DraftRewindOut.model_validate(rewind.model_dump())


@admin_router.post("/{season}")
async def upload_pack(
    request: Request, season: Annotated[str, Path(pattern=r"^\d{4}$")]
) -> dict[str, object]:
    """The body is the pack's zip (``Content-Type: application/zip``)."""
    root = request.app.state.settings.rewind_dir
    if root is None:
        raise HTTPException(status_code=503, detail="Draft rewinds aren't set up on this server.")
    if season not in CLEAN_SEASONS:
        raise HTTPException(status_code=422, detail="Rewinds don't cover that season.")
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/zip":
        raise HTTPException(status_code=415, detail="Send the pack as application/zip.")
    with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as body:
        try:
            async with asyncio.timeout(READ_SECONDS):
                size = 0
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_PACK_BYTES:
                        raise HTTPException(status_code=413, detail="The upload is too large.")
                    body.write(chunk)
        except TimeoutError as exc:
            raise HTTPException(status_code=408, detail="The upload took too long.") from exc
        body.seek(0)
        try:
            names = await asyncio.to_thread(install_pack, root, season, body)
        except UploadRejectedError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"season": season, "files": sorted(names)}


ROUTERS = (router,)  # admin_router: main puts it in, when the server keeps rewinds
