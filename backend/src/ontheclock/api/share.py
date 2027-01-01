"""Sharing an ESPN league's past drafts: ``/api/v1/espn/leagues/{league}/share``.

The person presses "Share past drafts" on their league's ESPN page and agrees to what it
says; the extension then reads that league's finished drafts with their own ESPN login
and posts them here (no team or manager names). Only then does the account hold the
league (:mod:`ontheclock.imports`). ``GET`` says whether it does, ``DELETE`` forgets it.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import Field

from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.espn.history import MAX_PAST_SEASONS, EspnPastSeason, past_drafts
from ontheclock.api.espn import _body, _parse
from ontheclock.api.imports import save_drafts
from ontheclock.api.security import Caller, limit_client, require_token
from ontheclock.config import Settings
from ontheclock.domain.models import DomainModel, ExtensionModel
from ontheclock.imports import ImportLimitError, ImportStore
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.usage.features import ACCOUNT, ON_THE_WAY, UPLOAD, not_counted

log = logging.getLogger(__name__)

NEEDS_ACCOUNT = "Sharing needs your own Handcuff account: sign in on the extension's settings."
NOT_SET_UP = (
    "This server doesn't save drafts yet: its operator has to set "
    "ONTHECLOCK_DATA_KEY and ONTHECLOCK_IMPORT_SALT."
)
NO_EXCLUSIONS = (
    "This server saves no drafts until it has its list of people who asked not to be profiled."
)
NOT_SAVED = "The drafts couldn't be saved. Try again later."
MAX_SHARE_BYTES = 2_000_000

router = APIRouter(
    prefix="/api/v1/espn/leagues",
    tags=["imports"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

EspnLeagueId = Annotated[str, Path(pattern=r"^\d{1,12}$")]


class ShareSnapshot(ExtensionModel):
    season: int = Field(ge=2000, le=2100)
    """The season of the league page (its draft counts once it is done)."""
    seasons: list[EspnPastSeason] = Field(default_factory=list, max_length=MAX_PAST_SEASONS)
    wording: int | None = Field(default=None, ge=1, le=1000)
    """Which words of the consent box were agreed to; 2 is the first that says the drafts
    are shown back. Absent from older extensions."""


class LeagueShare(DomainModel):
    shared: bool
    """Whether the account now holds this league's drafts."""
    seasons: list[str]
    """The seasons it holds, newest first."""
    notes: list[str] = Field(default_factory=list)
    """Why a season that was sent wasn't saved."""


def _account(request: Request) -> str:
    caller = getattr(request.state, "caller", None)
    if not isinstance(caller, Caller) or caller.account is None:
        raise HTTPException(status_code=409, detail=NEEDS_ACCOUNT)
    return str(caller.account.id)


def _saving_store(request: Request) -> tuple[ImportStore, str]:
    """The store, when this server can save for the caller; else why it can't."""
    account = _account(request)
    store: ImportStore | None = getattr(request.app.state, "imports", None)
    if store is None or not store.readable:
        raise HTTPException(status_code=503, detail=NOT_SET_UP)
    settings: Settings = request.app.state.settings
    if settings.profile_exclusions_file is None:
        raise HTTPException(status_code=503, detail=NO_EXCLUSIONS)
    return store, account


SavingStore = Annotated[tuple[ImportStore, str], Depends(_saving_store)]


@router.get("/{league_id}/share", response_model=LeagueShare)
@not_counted(ON_THE_WAY)
async def share_status(league_id: EspnLeagueId, saving: SavingStore) -> LeagueShare:
    store, account = saving
    seasons = await asyncio.to_thread(
        lambda: store.seasons(account, store.league_of("espn", league_id))
    )
    return LeagueShare(shared=bool(seasons), seasons=list(seasons))


@router.post("/{league_id}/share", response_model=LeagueShare)
@not_counted(UPLOAD)
async def share_league(
    request: Request, league_id: EspnLeagueId, saving: SavingStore
) -> LeagueShare:
    """Save the league's finished drafts for this account. Calling this is the consent."""
    store, account = saving
    snapshot = _parse(ShareSnapshot, await _body(request, MAX_SHARE_BYTES))
    players: SleeperPlayerList | None = getattr(request.app.state, "sleeper_players", None)
    index = None if players is None else await players.index()
    drafts, notes = past_drafts(
        snapshot.seasons,
        index,
        league_id=league_id,
        # This season's finished draft counts too.
        current_season=str(snapshot.season + 1),
    )
    settings: Settings = request.app.state.settings

    def keep() -> tuple[str, ...]:
        if drafts:
            save_drafts(
                store, settings, account, "espn", league_id, drafts, wording=snapshot.wording or 0
            )
        return store.seasons(account, store.league_of("espn", league_id))

    try:
        seasons = await asyncio.to_thread(keep)
    except ImportLimitError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:  # never the values: they are a private league's
        log.warning("shared drafts were not saved (%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail=NOT_SAVED) from exc
    caller = request.state.caller
    if await forget_if_deleted(request.app, caller.account):
        raise HTTPException(status_code=401, detail="This account no longer exists.")
    return LeagueShare(shared=bool(seasons), seasons=list(seasons), notes=list(notes))


@router.delete("/{league_id}/share", status_code=204)
@not_counted(ACCOUNT)
async def stop_sharing(request: Request, league_id: EspnLeagueId) -> Response:
    """Delete what this account holds of the league. Works while saving is off."""
    account = _account(request)
    store: ImportStore | None = getattr(request.app.state, "imports", None)
    if store is None or not store.can_hash:
        raise HTTPException(
            status_code=503,
            detail="Delete it on your account page: this server can't look leagues up just now.",
        )
    await asyncio.to_thread(lambda: store.delete(account, store.league_of("espn", league_id)))
    return Response(status_code=204)
