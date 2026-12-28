"""One team's weeks still to come (:mod:`ontheclock.waivers.weeks_ahead`). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/weeks-ahead?user=``
* ``GET /api/v1/espn/leagues/{league_id}/weeks-ahead``

The league is read as ``/free`` reads it (:mod:`ontheclock.api.swap`), with the same
refusals."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import (
    SleeperLeagueId,
    SleeperUser,
    _espn,
    _sleeper,
    get_swap_reads,
)
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import (
    EspnLeagueId,
    Lines,
    WaiverPlayer,
    _caller_key,
    get_waivers,
    league_place,
    waiver_player,
)
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.swap import Context
from ontheclock.waivers.swap_sleeper import SwapReads
from ontheclock.waivers.weeks_ahead import Ahead, weeks_ahead

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class AheadSeat(DomainModel):
    slot: str
    player: WaiverPlayer
    points: float


class AheadWeek(DomainModel):
    week: int
    points: float
    """The best lineup's expected points."""
    byes: list[WaiverPlayer]
    open: list[str]
    """Starting slots nobody on the roster with expected points can fill."""
    lineup: list[AheadSeat]

    @classmethod
    def of(cls, week: Ahead) -> AheadWeek:
        seats = [
            AheadSeat(
                slot=seat.slot.value,
                player=waiver_player(seat.player),
                points=round(seat.points, 1),
            )
            for seat in week.lineup
        ]
        return cls(
            week=week.week,
            # The sum of the figures shown, so the rows of an opened week add up.
            points=round(sum(seat.points for seat in seats), 1),
            byes=[waiver_player(p) for p in week.byes],
            open=[slot.value for slot in week.open],
            lineup=seats,
        )


class WeeksAheadAnswer(DomainModel):
    week: int
    """The week being played; ``weeks`` are the ones after it."""
    weeks: list[AheadWeek]
    byes_known: bool
    """The schedule was read, so an empty ``byes`` means nobody is on one."""
    out: str | None
    """Why this team has no weeks to plan (it has been knocked out)."""
    projections_at: datetime | None
    unrated_defenders: bool
    """Defender spots are left out of every week: we have no numbers for them."""


def _answer_of(context: Context) -> WeeksAheadAnswer:
    found = weeks_ahead(context)
    return WeeksAheadAnswer(
        week=found.week,
        weeks=[AheadWeek.of(week) for week in found.weeks],
        byes_known=found.byes_known,
        out=found.out,
        projections_at=context.read_at,
        unrated_defenders=found.unrated,
    )


async def _in_turn(request: Request, context: Context) -> WeeksAheadAnswer:
    return await turns_of(request.app).run(_caller_key(request), _answer_of, context)


@router.get(
    "/sleeper/leagues/{league_id}/weeks-ahead",
    response_model=WeeksAheadAnswer,
    dependencies=[Depends(league_place)],
)
async def sleeper_weeks_ahead(
    request: Request,
    league_id: SleeperLeagueId,
    user: SleeperUser,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    reads: Annotated[SwapReads, Depends(get_swap_reads)],
) -> WeeksAheadAnswer:
    """This team's byes, open spots and best lineup in every week left after this one."""
    context = await _sleeper(request, league_id, user, service, lines, reads)
    return await _in_turn(request, context)


@router.get(
    "/espn/leagues/{league_id}/weeks-ahead",
    response_model=WeeksAheadAnswer,
    dependencies=[restored(Kind.WAIVERS)],
)
async def espn_weeks_ahead(
    request: Request, league_id: EspnLeagueId, lines: Lines
) -> WeeksAheadAnswer:
    """As :func:`sleeper_weeks_ahead`, for a league the extension read on ESPN."""
    return await _in_turn(request, await _espn(request, league_id, lines))
