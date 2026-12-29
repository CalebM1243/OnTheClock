"""An account's imported league drafts: ``/api/v1/imports``.

A person shares a league's past drafts with the button on its ESPN page
(:mod:`ontheclock.api.share`); they are kept for that account, without names or ids
(:mod:`ontheclock.imports`), so they can join the shared data set. After that, the
drafts the extension reads for the draft room and the scouting report refresh it. Here
the account lists what it shared and deletes a league; the operator's export and
deletion are in :mod:`ontheclock.api.admin`.

Keeping them never fails a draft: if the store can't be written, the draft is followed
all the same and the server logs why.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response

from ontheclock.api.security import Caller, limit_client, require_token
from ontheclock.config import Settings
from ontheclock.domain.models import DomainModel
from ontheclock.imports import ImportStore
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.privacy import ExclusionList
from ontheclock.usage.features import ACCOUNT, not_counted

log = logging.getLogger(__name__)

LeaguePath = Annotated[str, Path(pattern=r"^[0-9a-f]{16}$")]

router = APIRouter(
    prefix="/api/v1/imports",
    tags=["imports"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class ImportedLeagueOut(DomainModel):
    league: str
    """The league's keyed hash: what to delete it by. Not the platform's league id."""
    platform: str
    seasons: list[str]
    """Newest first."""
    added_at: datetime


def _account_store(request: Request) -> tuple[ImportStore, str]:
    store: ImportStore | None = getattr(request.app.state, "imports", None)
    caller = getattr(request.state, "caller", None)
    if store is None or not isinstance(caller, Caller) or caller.account is None:
        raise HTTPException(status_code=404, detail="Imported drafts are kept only for accounts.")
    return store, str(caller.account.id)


AccountImports = Annotated[tuple[ImportStore, str], Depends(_account_store)]


@router.get("", response_model=list[ImportedLeagueOut])
@not_counted(ACCOUNT)
async def list_imports(imports: AccountImports) -> list[ImportedLeagueOut]:
    """The leagues whose past drafts this account's extension sent."""
    store, account = imports
    if not store.readable:
        raise HTTPException(
            status_code=503,
            detail="Imported drafts can't be listed right now; deleting one still works.",
        )
    leagues = await asyncio.to_thread(store.leagues, account)
    return [
        ImportedLeagueOut(
            league=league.league,
            platform=league.platform,
            seasons=list(league.seasons),
            added_at=league.added_at,
        )
        for league in leagues
    ]


@router.delete("/{league}", status_code=204, responses={404: {"description": "Nothing imported."}})
@not_counted(ACCOUNT)
async def delete_import(league: LeaguePath, imports: AccountImports) -> Response:
    """Forget a league's imported drafts (this account's copy)."""
    store, account = imports
    if not await asyncio.to_thread(store.delete, account, league):
        raise HTTPException(status_code=404, detail="This account imported no such league.")
    return Response(status_code=204)


async def keep_history(
    request: Request, platform: str, league_id: str, drafts: Sequence[CorpusDraft]
) -> int:
    """Refresh a shared league with the past drafts a read brought. Nothing is kept
    for a league the caller's account hasn't shared (:func:`save_drafts` is the share).
    Returns how many were kept; never raises (the draft must start either way)."""
    store: ImportStore | None = getattr(request.app.state, "imports", None)
    caller = getattr(request.state, "caller", None)
    settings: Settings = request.app.state.settings
    if (
        not drafts
        or store is None
        or not store.readable  # open only to delete (the key or salt is missing)
        or not isinstance(caller, Caller)
        or caller.account is None
        # Without the list of people who asked not to be profiled, nothing is kept.
        or settings.profile_exclusions_file is None
    ):
        return 0
    account = str(caller.account.id)

    try:
        return await asyncio.to_thread(
            save_drafts,
            store,
            settings,
            account,
            platform,
            league_id,
            drafts,
            only_existing=True,
        )
    except Exception as exc:  # logged; the draft goes on
        log.warning("past drafts were not kept (%s)", type(exc).__name__)
        return 0


def save_drafts(
    store: ImportStore,
    settings: Settings,
    account: str,
    platform: str,
    league_id: str,
    drafts: Sequence[CorpusDraft],
    *,
    only_existing: bool = False,
    wording: int = 0,
) -> int:
    """Store ``drafts`` for ``account``, the excluded managers as unknown. Blocking.
    ``only_existing`` refreshes a shared league and saves nothing otherwise."""
    if settings.profile_exclusions_file is None:  # checked by every caller
        raise ValueError("no exclusion list")
    exclusions = ExclusionList.load(
        settings.profile_exclusions_file, salt_file=settings.profile_salt_file
    )
    excluded = exclusions.excluded(key for draft in drafts for key in draft.team_managers.values())
    return store.add(
        account,
        platform,
        league_id,
        drafts,
        excluded=excluded,
        only_existing=only_existing,
        wording=wording,
    )
