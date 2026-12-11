"""Read-only Sleeper endpoints, mainly for checking the adapter against real drafts.

The live push channel (websockets) arrives with the draft engine; these are plain
request/response views of the same data.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper import SleeperClient, SleeperDraftSource
from ontheclock.api.security import limit_client, require_token
from ontheclock.domain.models import DraftContext, DraftPick

router = APIRouter(
    prefix="/api/v1/sleeper",
    tags=["sleeper"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

SleeperIdPath = Annotated[str, Path(pattern=r"^\d{1,25}$")]
"""Sleeper ids are numbers. Anything else never reaches the outbound URL."""


def get_sleeper_client(request: Request) -> SleeperClient:
    client: SleeperClient = request.app.state.sleeper_client
    return client


Client = Annotated[SleeperClient, Depends(get_sleeper_client)]


def _to_http(exc: Exception) -> HTTPException:
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, UnexpectedPayloadError):
        return HTTPException(status_code=502, detail=f"Unexpected data from Sleeper: {exc}")
    return HTTPException(status_code=503, detail=f"Sleeper is unavailable: {exc}")


_ADAPTER_ERRORS = (NotFoundError, PlatformUnavailableError, UnexpectedPayloadError)


@router.get("/drafts/{draft_id}/context", response_model=DraftContext)
async def draft_context(draft_id: SleeperIdPath, client: Client) -> DraftContext:
    try:
        return await SleeperDraftSource(client, draft_id).load_context()
    except _ADAPTER_ERRORS as exc:
        raise _to_http(exc) from exc


@router.get("/drafts/{draft_id}/picks", response_model=list[DraftPick])
async def draft_picks(draft_id: SleeperIdPath, client: Client) -> list[DraftPick]:
    try:
        source = SleeperDraftSource(client, draft_id)
        return await source.fetch_picks(await source.load_context())
    except _ADAPTER_ERRORS as exc:
        raise _to_http(exc) from exc


@router.get("/leagues/{league_id}/draft", response_model=DraftContext)
async def league_draft_context(league_id: SleeperIdPath, client: Client) -> DraftContext:
    try:
        source = await SleeperDraftSource.for_league(client, league_id)
        return await source.load_context()
    except _ADAPTER_ERRORS as exc:
        raise _to_http(exc) from exc
