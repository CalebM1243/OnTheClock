"""``/api/v1/plans/{league}``: a person's own draft plan (#2712).

For each round, up to four players in the order they are wanted, and a short note. For an
auction (#3002), the dollars and up to four players of each roster spot instead. It is
only shown back to the person who wrote it: nothing here reads or changes any advice. Kept
with the prep board's notes (board/notes.py), one plan a league.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import Field, ValidationError

from ontheclock.account_data import forget_if_deleted
from ontheclock.api.board import get_notes
from ontheclock.api.lineup import OMITTED
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_account, _caller_key
from ontheclock.board.notes import NoteStore, PlanLimitError, SavedPlan
from ontheclock.domain.models import DomainModel
from ontheclock.usage.features import Feature, counts_as

MAX_ROUNDS = 25
MAX_CHOICES = 4
MAX_ROUND_NOTE = 200
MAX_SPOTS = 80
"""A lineup's spots, and those of an earlier lineup that still hold a player."""
MAX_DOLLARS = 100_000

router = APIRouter(
    prefix="/api/v1", tags=["plan"], dependencies=[Depends(require_token), Depends(limit_client)]
)

LeagueKey = Annotated[str, Path(pattern=r"^(sleeper|espn|yahoo|none)(:[A-Za-z0-9_.-]{1,40})?$")]


class PlanPlayer(DomainModel):
    player_id: str = Field(pattern=r"^[A-Za-z0-9_:]{1,48}$")
    name: str = Field(min_length=1, max_length=60)
    position: str | None = Field(default=None, max_length=8)
    team: str | None = Field(default=None, max_length=8)


class PlanRound(DomainModel):
    round: int = Field(ge=1, le=MAX_ROUNDS)
    players: list[PlanPlayer] = Field(default_factory=list, max_length=MAX_CHOICES)
    note: str = Field(default="", max_length=MAX_ROUND_NOTE)


class PlanSpot(DomainModel):
    """A roster spot of an auction plan, named as the pages name it (``RB1``, ``FLEX1``)."""

    id: str = Field(
        pattern=r"^(QB|RB|WR|TE|WRRB_FLEX|REC_FLEX|FLEX|SUPER_FLEX|K|DEF|BN)[1-9][0-9]?$"
    )
    dollars: int = Field(ge=0, le=MAX_DOLLARS)
    players: list[PlanPlayer] = Field(default_factory=list, max_length=MAX_CHOICES)


def _none(value: object) -> bool:
    return value is None


class PlanBody(DomainModel):
    spot: int | None = Field(default=None, ge=1, le=32)
    """The draft spot the plan was made for; ``None`` when it wasn't known."""
    rounds: list[PlanRound] = Field(default_factory=list, max_length=MAX_ROUNDS)
    spots: list[PlanSpot] | None = Field(
        default=None, max_length=MAX_SPOTS, exclude_if=_none, json_schema_extra=OMITTED
    )
    """An auction's roster spots; left out of a snake draft's plan."""
    money: int | None = Field(
        default=None, ge=1, le=MAX_DOLLARS, exclude_if=_none, json_schema_extra=OMITTED
    )
    """What there was to spend when the spots got their dollars; left out while the plan
    holds players only."""


class PlanIn(PlanBody):
    base: datetime | None = None
    """When the plan being changed was saved, as this page read it."""


class PlanOut(PlanBody):
    updated_at: datetime | None = None
    """``None``: there is no plan."""
    replaced: bool = False
    """The save went over one made elsewhere since this page read the plan."""


def _out(saved: SavedPlan | None, replaced: bool = False) -> PlanOut:
    if saved is None:
        return PlanOut(replaced=replaced)
    try:
        body = PlanBody.model_validate(json.loads(saved.body))
    except (ValueError, ValidationError):
        return PlanOut(replaced=replaced)  # unreadable: as if there were none
    return PlanOut(
        spot=body.spot,
        rounds=body.rounds,
        spots=body.spots,
        money=body.money,
        updated_at=saved.updated_at,
        replaced=replaced,
    )


@router.get("/plans/{league}", response_model=PlanOut)
@counts_as(Feature.PREP_BOARD)
async def get_plan(
    request: Request, league: LeagueKey, store: Annotated[NoteStore, Depends(get_notes)]
) -> PlanOut:
    """The caller's own plan for a league; empty when there is none."""
    return _out(await asyncio.to_thread(store.plan, _caller_key(request), league))


@router.put("/plans/{league}", response_model=PlanOut)
@counts_as(Feature.PREP_BOARD)
async def put_plan(
    request: Request,
    league: LeagueKey,
    body: PlanIn,
    store: Annotated[NoteStore, Depends(get_notes)],
) -> PlanOut:
    """Replace the plan (the newest save wins); one with nothing in it is removed."""
    account = _caller_key(request)
    rounds = sorted((r for r in body.rounds if r.players or r.note.strip()), key=lambda r: r.round)
    if len({r.round for r in rounds}) != len(rounds):
        raise HTTPException(status_code=422, detail="a round is in the plan twice")
    spots = body.spots or None
    if spots is not None and len({s.id for s in spots}) != len(spots):
        raise HTTPException(status_code=422, detail="a roster spot is in the plan twice")
    before = await asyncio.to_thread(store.plan, account, league)
    replaced = before is not None and before.updated_at != body.base
    kept = PlanBody(
        spot=body.spot, rounds=rounds, spots=spots, money=None if spots is None else body.money
    )
    text = kept.model_dump_json(by_alias=True) if rounds or spots else None
    try:
        saved = await asyncio.to_thread(store.put_plan, account, league, text)
    except PlanLimitError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    # A request let in just before the account was deleted must not leave a plan.
    await forget_if_deleted(request.app, _caller_account(request))
    return _out(saved, replaced)
