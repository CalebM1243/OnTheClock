"""The printable cheat sheet's numbers, in one answer.

* ``GET /api/v1/sleeper/drafts/{id}/sheet?slot=``: for a Sleeper draft the server
  follows (as ``/live``, ``/advice`` and ``/availability`` would, plus the whole board).
* ``POST /api/v1/sheet``: from league settings alone, for a league whose draft room
  can't be read yet (ESPN's opens an hour before the draft) or that the dashboard
  doesn't follow: a made-up draft of that league with nothing picked yet. See
  :mod:`ontheclock.sessions.sheet`.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request

from ontheclock.adapters.sleeper.projections import LIST_FIELDS
from ontheclock.api.board import own_calls_for
from ontheclock.api.security import client_address, limit_client, require_token
from ontheclock.api.shown_picks import odds_for_others, picks_for_others, picks_source, shown_picks
from ontheclock.api.sleeper import Advice, Hub, Predictions, SleeperIdPath, followed
from ontheclock.api.waivers import get_game_lines
from ontheclock.board.shown_picks import SITE, Ours
from ontheclock.features import EXPERT_MIX, feature_on
from ontheclock.prediction.corpus import scoring_bucket
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceNotSetUpError,
    ProjectionsUnavailableError,
)
from ontheclock.sessions.advice import (
    draft_season as draft_season,  # re-exported: the season a cheat sheet is for
)
from ontheclock.sessions.hub import DraftSession, SessionNotReadyError
from ontheclock.sessions.predictions import PredictionBusyError
from ontheclock.sessions.sheet import (
    SHEET_ODDS,
    Sheet,
    SheetSessions,
    SheetSettings,
    make_sheet,
    sheet_context,
)
from ontheclock.usage.features import Feature, counts_as

router = APIRouter(
    prefix="/api/v1",
    tags=["sheet"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


def get_sheet_sessions_of(app: FastAPI) -> SheetSessions:
    sessions: SheetSessions | None = getattr(app.state, "sheet_sessions", None)
    if sessions is None:
        sessions = SheetSessions()
        app.state.sheet_sessions = sessions
    return sessions


def get_sheet_sessions(request: Request) -> SheetSessions:
    return get_sheet_sessions_of(request.app)


Sessions = Annotated[SheetSessions, Depends(get_sheet_sessions)]


OwnCalls = Annotated[bool, Query(description="Count the caller's own calls on players.")]


RESPONSES: dict[int | str, dict[str, object]] = {
    409: {"description": "There is no advice for this draft; the detail says why."},
    503: {
        "description": "Advice is not set up on this server, or (with `Retry-After`) "
        "it is not ready yet or the projections can't be read."
    },
}


BYES_SECONDS = 3.0


async def _with_byes(request: Request, sheet: Sheet) -> Sheet:
    """The sheet with each listed player's bye week, where the schedule can be had soon;
    otherwise as it is (a bye is never worth keeping the sheet waiting for)."""
    season = sheet.snapshot.context.season
    if not sheet.board or not season.isdecimal():
        return sheet
    try:
        byes = await asyncio.wait_for(get_game_lines(request).byes(int(season)), BYES_SECONDS)
    except TimeoutError:
        byes = None
    if byes is None:
        return sheet
    board = tuple(p.model_copy(update={"bye": byes.get(p.nfl_team or "")}) for p in sheet.board)
    return sheet.model_copy(update={"board": board})


async def _with_shown_picks(request: Request, sheet: Sheet, session: DraftSession) -> Sheet:
    """The average picks the caller may see (#2918). Who is on the sheet, his value and the
    order stay. The odds are cut to the first :data:`SHEET_ODDS` for everyone."""
    odds = sheet.availability
    if odds is not None:
        odds = await odds_for_others(odds, session.engine, picks_for_others(request), SHEET_ODDS)
        sheet = sheet.model_copy(update={"availability": odds})
    if picks_source(request) == SITE:
        return sheet
    context = session.engine.context
    bucket = scoring_bucket(context.scoring.points_per_reception, context.roster.is_superflex)
    ours = [
        Ours(p.player_id, p.name, p.position.value if p.position else "", p.nfl_team)
        for p in sheet.board
    ]
    found = await asyncio.to_thread(
        shown_picks(request).places, context.season, LIST_FIELDS[bucket], ours
    )
    board = tuple(p.model_copy(update={"adp": found.get(p.player_id)}) for p in sheet.board)
    return sheet.model_copy(update={"board": board, "picks_from": "ffc"})


async def _sheet(
    request: Request,
    advice: Advice,
    predictions: Predictions,
    session: DraftSession,
    manager_id: str,
    *,
    rookies: bool = False,
    own_calls: bool = False,
) -> Sheet:
    calls = {}
    if own_calls:
        calls = await own_calls_for(request, session.engine.context.season)
    try:
        sheet = await make_sheet(
            advice,
            predictions,
            session,
            manager_id,
            client_address(request),
            owner=feature_on(request, EXPERT_MIX),
            rookies=rookies,
            calls=calls,
        )
        return await _with_shown_picks(request, await _with_byes(request, sheet), session)
    except AdviceNotSetUpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AdviceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ProjectionsUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail=str(exc), headers={"Retry-After": "60"}
        ) from exc
    except (AdviceBusyError, PredictionBusyError) as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "2"}) from exc


@router.post(
    "/sheet",
    response_model=Sheet,
    responses={**RESPONSES, 422: {"description": "Not a league the server can draft."}},
)
@counts_as(Feature.CHEAT_SHEET)
async def sheet_from_settings(
    request: Request,
    body: SheetSettings,
    sessions: Sessions,
    advice: Advice,
    predictions: Predictions,
    own_calls: OwnCalls = False,
) -> Sheet:
    """The cheat sheet for a league described by its settings."""
    season = draft_season(advice.today())
    try:
        context = sheet_context(body, season)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    manager_id = context.slot_to_manager_id[body.slot]
    try:
        async with sessions.use(context) as session:
            return await _sheet(
                request,
                advice,
                predictions,
                session,
                manager_id,
                rookies=body.pool == "rookies",
                own_calls=own_calls,
            )
    except SessionNotReadyError as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "2"}) from exc


@router.get(
    "/sleeper/drafts/{draft_id}/sheet",
    response_model=Sheet,
    responses={**RESPONSES, 404: {"description": "No such draft, or no team in that slot."}},
)
@counts_as(Feature.CHEAT_SHEET)
async def sleeper_sheet(
    request: Request,
    draft_id: SleeperIdPath,
    hub: Hub,
    advice: Advice,
    predictions: Predictions,
    slot: Annotated[int, Query(ge=1, le=64, description="The team's column on the board.")],
    own_calls: OwnCalls = False,
) -> Sheet:
    """The cheat sheet for the team in ``slot`` of a Sleeper draft, as it stands."""
    session, engine = await followed(request, hub, draft_id)
    manager_id = engine.context.slot_to_manager_id.get(slot)
    if manager_id is None:
        raise HTTPException(status_code=404, detail=f"no team in slot {slot} of this draft")
    return await _sheet(request, advice, predictions, session, manager_id, own_calls=own_calls)
