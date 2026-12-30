"""``/api/v1/own-calls``: the caller's own calls on players (#3111): games one will miss,
and how good he is when he plays.

They count on the Board and the cheat sheet, for the caller only, when those are asked
with ``own_calls`` (:mod:`ontheclock.board.own_calls`). They are for one season: closed
once it starts, gone the year after.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from ontheclock.account_data import forget_if_deleted
from ontheclock.api.board import PlayerId, get_notes
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_account, _caller_key
from ontheclock.board.notes import NoteStore
from ontheclock.board.own_calls import (
    MAX_CALLS,
    Call,
    CallLimitError,
    SeasonCalls,
    calls_open,
    changed,
    read,
)
from ontheclock.domain.models import DomainModel
from ontheclock.sessions.advice import AdviceService
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1/own-calls",
    tags=["own-calls"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

Notes = Annotated[NoteStore, Depends(get_notes)]


class OwnCall(DomainModel):
    player_id: str
    call: Call


class EarlierCalls(DomainModel):
    """Calls of a season gone by, which count nowhere any more."""

    season: str
    count: int


class OwnCalls(DomainModel):
    season: str
    """The season calls are for now."""
    open: bool
    """Whether they can be made and count: until that season starts."""
    most: int = MAX_CALLS
    calls: list[OwnCall]
    earlier: EarlierCalls | None = None


def _out(request: Request, text: str | None) -> OwnCalls:
    advice: AdviceService = request.app.state.advice
    season, kept = advice.upcoming_season(), read(text)
    now = kept is not None and kept.season == season
    return OwnCalls(
        season=season,
        open=calls_open(advice.today()),
        calls=[OwnCall(player_id=p, call=c) for p, c in kept.calls.items()] if kept and now else [],
        earlier=None
        if kept is None or now or not kept.calls
        else EarlierCalls(season=kept.season, count=len(kept.calls)),
    )


@router.get("", response_model=OwnCalls)
@counts_as(Feature.PREP_BOARD)
async def list_calls(request: Request, store: Notes) -> OwnCalls:
    """The caller's own calls, the oldest first."""
    return _out(request, await asyncio.to_thread(store.own_calls, _caller_key(request)))


# Before the route with a player's id in its path.
@router.delete("/earlier", response_model=OwnCalls)
@counts_as(Feature.PREP_BOARD)
async def drop_earlier(request: Request, store: Notes) -> OwnCalls:
    """Forget the calls of a season gone by, once the person has been told."""
    advice: AdviceService = request.app.state.advice
    season = advice.upcoming_season()

    def dropped(text: str | None) -> str | None:
        kept = read(text)
        return text if kept is not None and kept.season == season else None

    kept = await asyncio.to_thread(store.change_own_calls, _caller_key(request), dropped)
    return _out(request, kept)


@router.put("/{player_id}", response_model=OwnCalls)
@counts_as(Feature.PREP_BOARD)
async def put_call(request: Request, player_id: PlayerId, body: Call, store: Notes) -> OwnCalls:
    """Set the caller's call on a player; no games missed and "same" takes it away."""
    advice: AdviceService = request.app.state.advice
    season = advice.upcoming_season()
    if not calls_open(advice.today()):
        raise HTTPException(status_code=409, detail="The season has started. Calls are closed.")

    def change(text: str | None) -> str | None:
        made: SeasonCalls = changed(read(text), season, player_id, body)
        return made.model_dump_json() if made.calls else None

    try:
        kept = await asyncio.to_thread(store.change_own_calls, _caller_key(request), change)
    except CallLimitError as exc:
        raise HTTPException(status_code=409, detail=f"{str(exc).capitalize()}.") from exc
    # A request let in just before the account was deleted must not leave a call.
    await forget_if_deleted(request.app, _caller_account(request))
    return _out(request, kept)
