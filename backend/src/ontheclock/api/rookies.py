"""``GET /api/v1/rookies`` (issue #2146): this season's rookies for a one-year league, with
club, place on the depth chart, NFL draft pick, our rank and the average pick."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock.adapters.sleeper.projections import LIST_FIELDS
from ontheclock.api.board import get_history
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.shown_picks import Source, picks_source, rows_to_show
from ontheclock.board.adp_history import AdpHistory
from ontheclock.board.build import make_board
from ontheclock.board.shown_picks import SITE
from ontheclock.domain.models import DomainModel
from ontheclock.dynasty.live import rookie_keys
from ontheclock.prediction.corpus import scoring_bucket
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.rookies.draft_picks import DraftPicks
from ontheclock.rookies.page import Rookie, ranked, unnumbered
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceNotSetUpError,
    AdviceService,
    Inputs,
    ProjectionsUnavailableError,
    current_date,
)
from ontheclock.sessions.room_list import listed_payload
from ontheclock.usage.features import not_counted

PPR = {"ppr": 1.0, "half": 0.5, "std": 0.0}

router = APIRouter(
    prefix="/api/v1/rookies",
    tags=["rookies"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class RookiesOut(DomainModel):
    season: int
    """The rookies' first season."""
    last_season: bool
    """The new list isn't in yet: these are last season's rookies."""
    teams: int
    ppr: float
    picks_from: Source = "sleeper"
    """Whose average picks these are (#2918)."""
    adp_season: str | None = None
    """The season of the list the average picks are from, when it is newer than the
    numbers: last season's points stand in (#2459)."""
    adp_days: int | None
    depth_date: date | None
    """When the depth charts were read; ``None``: not read, so no places are given."""
    players: list[Rookie]
    unnumbered: list[Rookie]


def _picks(request: Request) -> DraftPicks:
    held: DraftPicks | None = getattr(request.app.state, "draft_picks", None)
    if held is None:
        held = request.app.state.draft_picks = DraftPicks()
    return held


async def _inputs(advice: AdviceService, season: str) -> Inputs:
    try:
        return await advice.season_inputs(season)
    except AdviceNotSetUpError as exc:
        raise HTTPException(503, str(exc)) from exc
    except AdviceUnavailableError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ProjectionsUnavailableError as exc:
        raise HTTPException(503, str(exc), headers={"Retry-After": "60"}) from exc
    except AdviceBusyError as exc:
        raise HTTPException(503, str(exc), headers={"Retry-After": "2"}) from exc


@router.get(
    "", response_model=RookiesOut, responses={409: {"description": "No list for this season."}}
)
@not_counted("a list of the season's new players: no feature bit of its own")
async def rookies(
    request: Request,
    history: Annotated[AdpHistory, Depends(get_history)],
    scoring: Annotated[Literal["ppr", "half", "std"], Query()] = "ppr",
    teams: Annotated[int, Query(ge=4, le=20)] = 12,
) -> RookiesOut:
    advice: AdviceService = request.app.state.advice
    wanted = advice.upcoming_season()
    inputs = await _inputs(advice, wanted)
    year = int(wanted)
    keys = rookie_keys(inputs.payload.rows, year)
    last = not keys
    if last:
        year -= 1
        keys = rookie_keys(inputs.payload.rows, year)
    draft = await _picks(request).season(year)
    players = getattr(request.app.state, "sleeper_players", None)
    if players is not None:
        players.index_now()  # starts a read when the list is missing or a day old
    depth = {} if players is None else players.depth()
    depth_date = None if players is None else players.depth_date
    # The list the Board prints, so that one player has one average pick (#2459).
    field = LIST_FIELDS[scoring_bucket(PPR[scoring], superflex=False)]
    listed = await listed_payload(inputs.store, wanted, field, current_date())
    source = picks_source(request)
    if source != SITE:
        base = listed or inputs.payload
        rows = await rows_to_show(request, base.season, base.rows, [field])
        listed, history = replace(base, rows=rows), AdpHistory(None)

    def work() -> RookiesOut:
        board = make_board(
            inputs,
            season=wanted,
            ppr=PPR[scoring],
            pass_td=4,
            superflex=False,
            teams=teams,
            history=history,
            today=datetime.now(UTC).date(),
            listed=listed,
        )
        numbered = ranked(board, keys, depth, draft)
        return RookiesOut(
            season=year,
            last_season=last,
            teams=teams,
            ppr=PPR[scoring],
            picks_from=source,
            adp_season=board.list_season,
            adp_days=next(iter(board.moves.values())).days if board.moves else None,
            depth_date=depth_date if depth else None,
            players=numbered,
            unnumbered=unnumbered(
                inputs.payload.rows, keys, {r.player_id for r in board.rows}, depth, draft
            ),
        )

    return await asyncio.to_thread(work)
