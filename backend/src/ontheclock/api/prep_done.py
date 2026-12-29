"""``/api/v1/prep-done/{league}``: when a person last finished a practice draft for a league
and last printed its cheat sheet (#2979).

So that the "left to do" list ticks them on every device the person signs in on. Only the
times and what the sheet was printed for are kept, one row a league with the prep board's
notes (board/notes.py): nothing here reads or changes any advice. The practice drafts
themselves stay in the browser.
"""

from __future__ import annotations

import asyncio
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Request
from pydantic import Field, ValidationError

from ontheclock.account_data import forget_if_deleted
from ontheclock.api.board import get_notes
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_account, _caller_key
from ontheclock.board.notes import NoteStore
from ontheclock.domain.models import DomainModel
from ontheclock.usage.features import Feature, counts_as

LAST_TIME_MS = 4_102_444_800_000
"""The year 2100: a time past it is not a time."""

router = APIRouter(
    prefix="/api/v1",
    tags=["prep-done"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

LeagueKey = Annotated[str, Path(pattern=r"^(sleeper|espn|yahoo):[A-Za-z0-9_.-]{1,40}$")]

Time = Annotated[int, Field(ge=0, le=LAST_TIME_MS)]
"""Milliseconds since 1970, as the pages keep their times."""


class PrintedSheet(DomainModel):
    """What a printed sheet was made for (``Printed`` in clients/src/site/ready.ts)."""

    at: Time
    spot: int = Field(ge=0, le=32)
    teams: int = Field(ge=1, le=64)
    scoring: Literal["ppr", "half", "std"]
    date_ms: Time | None = None
    auction: bool = False
    lineup: Literal["1qb", "sf", "2qb"] = "1qb"


class PrepDone(DomainModel):
    practiced_at: Time | None = None
    printed: PrintedSheet | None = None


def _read(text: str | None) -> PrepDone:
    if text is None:
        return PrepDone()
    try:
        return PrepDone.model_validate_json(text)
    except ValidationError:
        return PrepDone()  # unreadable: as if there were nothing


def _newer(kept: PrepDone, sent: PrepDone, now_ms: int) -> PrepDone:
    """The newer of each of the two. A time ahead of the server's is brought back to it, or
    a device with a wrong clock would keep its mark for good."""
    practiced = None if sent.practiced_at is None else min(sent.practiced_at, now_ms)
    times = [t for t in (kept.practiced_at, practiced) if t is not None]
    printed = kept.printed
    if sent.printed is not None:
        new = sent.printed.model_copy(update={"at": min(sent.printed.at, now_ms)})
        if printed is None or new.at >= printed.at:
            printed = new
    return PrepDone(practiced_at=max(times, default=None), printed=printed)


@router.get("/prep-done/{league}", response_model=PrepDone)
@counts_as(Feature.PREP_BOARD)
async def get_prep_done(
    request: Request, league: LeagueKey, store: Annotated[NoteStore, Depends(get_notes)]
) -> PrepDone:
    """What the caller has done for a league; empty when nothing is kept."""
    return _read(await asyncio.to_thread(store.prep_done, _caller_key(request), league))


@router.put("/prep-done/{league}", response_model=PrepDone)
@counts_as(Feature.PREP_BOARD)
async def put_prep_done(
    request: Request,
    league: LeagueKey,
    body: PrepDone,
    store: Annotated[NoteStore, Depends(get_notes)],
) -> PrepDone:
    """Keep what was just done; what is left out stays as it was."""
    account = _caller_key(request)
    if body.practiced_at is None and body.printed is None:
        return _read(await asyncio.to_thread(store.prep_done, account, league))
    now_ms = int(time.time() * 1000)

    def merged(kept: str | None) -> str:
        return _newer(_read(kept), body, now_ms).model_dump_json(by_alias=True)

    saved = await asyncio.to_thread(store.merge_prep_done, account, league, merged)
    # A request let in just before the account was deleted must not leave a row.
    await forget_if_deleted(request.app, _caller_account(request))
    return _read(saved)
