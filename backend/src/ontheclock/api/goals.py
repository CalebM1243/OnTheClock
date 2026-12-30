"""``/api/v1/goals/{league}``: a person's own goals for next season (#3049).

Up to three, offered by the Off-season card from what the season showed, kept in their own
words. Only shown back to the person who keeps them: nothing here reads or changes any
advice. Kept with the prep board's notes (board/notes.py).
"""

from __future__ import annotations

import asyncio
import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, ValidationError

from ontheclock.account_data import forget_if_deleted
from ontheclock.api.board import get_notes
from ontheclock.api.plan import LeagueKey
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_account, _caller_key
from ontheclock.board.notes import NoteStore, PlanLimitError
from ontheclock.domain.models import DomainModel
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1", tags=["goals"], dependencies=[Depends(require_token), Depends(limit_client)]
)


class Goal(DomainModel):
    id: Literal["drafted", "added", "traded", "lineups"]
    text: str = Field(min_length=1, max_length=160)


class GoalsBody(DomainModel):
    season: int | None = Field(default=None, ge=2000, le=2100)
    """The season the goals were made from; they are for the one after it."""
    goals: list[Goal] = Field(default_factory=list, max_length=3)


def _out(text: str | None) -> GoalsBody:
    if text is None:
        return GoalsBody()
    try:
        return GoalsBody.model_validate(json.loads(text))
    except (ValueError, ValidationError):
        return GoalsBody()  # unreadable: as if there were none


@router.get("/goals/{league}", response_model=GoalsBody)
@counts_as(Feature.REPORT_CARDS)
async def get_goals(
    request: Request, league: LeagueKey, store: Annotated[NoteStore, Depends(get_notes)]
) -> GoalsBody:
    """The caller's own goals for a league; empty when there are none."""
    return _out(await asyncio.to_thread(store.goals, _caller_key(request), league))


@router.put("/goals/{league}", response_model=GoalsBody)
@counts_as(Feature.REPORT_CARDS)
async def put_goals(
    request: Request,
    league: LeagueKey,
    body: GoalsBody,
    store: Annotated[NoteStore, Depends(get_notes)],
) -> GoalsBody:
    """Replace a league's goals; none removes them."""
    if len({g.id for g in body.goals}) != len(body.goals):
        raise HTTPException(status_code=422, detail="a goal is there twice")
    text = body.model_dump_json(by_alias=True) if body.goals else None
    try:
        await asyncio.to_thread(store.put_goals, _caller_key(request), league, text)
    except PlanLimitError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    # A request let in just before the account was deleted must not leave a goal.
    await forget_if_deleted(request.app, _caller_account(request))
    return _out(text)
