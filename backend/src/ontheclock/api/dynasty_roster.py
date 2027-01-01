"""A dynasty league's rosters by the trade value chart, for the Off-season page
(docs/DYNASTY_TRADES.md). Read-only; nothing about the league is kept or logged.

* ``GET /api/v1/sleeper/leagues/{league_id}/dynasty-roster?user=``: the user's players with
  the values the Dynasty page shows for the league's format, their total, and where it
  stands among the league's teams. The other teams' players and totals are not sent.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.schemas import SleeperRoster
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.dynasty import chart_of
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import get_waivers, league_kind, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.dynasty.roster_value import RosterValue, format_of, value_roster
from ontheclock.dynasty.trade_value import TradeFormat
from ontheclock.sessions.advice import AdviceService
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.service import WaiverService, settled, value

router = APIRouter(
    prefix="/api/v1",
    tags=["dynasty"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class DynastyRosterPlayer(DomainModel):
    player_id: str
    name: str | None
    """``None``: nobody we read knows him."""
    position: str | None
    team: str | None
    age: int | None
    value: float | None
    """As in ``/dynasty/trade-values``; ``None``: he is not on the dynasty list."""


class DynastyRosterOut(DomainModel):
    format: TradeFormat
    """The values used: the league's own lineup decides."""
    players: list[DynastyRosterPlayer]
    """Most valuable first; those without a value last."""
    total: int
    """The sum of the players' values in whole points, as the pages write them."""
    rank: int
    """1 = the league's highest total."""
    teams: int

    @classmethod
    def of(cls, fmt: TradeFormat, roster: RosterValue) -> DynastyRosterOut:
        return cls(
            format=fmt,
            players=[
                DynastyRosterPlayer(
                    player_id=p.player_id, name=p.name, position=p.position,
                    team=p.team, age=p.age, value=p.value,
                )
                for p in roster.players
            ],
            total=roster.total,
            rank=roster.rank,
            teams=roster.teams,
        )  # fmt: skip


@router.get(
    "/sleeper/leagues/{league_id}/dynasty-roster",
    response_model=DynastyRosterOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.DYNASTY)
async def dynasty_roster(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    user: Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username")],
    service: Annotated[WaiverService, Depends(get_waivers)],
) -> DynastyRosterOut:
    client = service.client
    try:
        league_r, rosters_r, user_r = await settled(
            client.get_raw(f"/league/{league_id}"),
            client.get_league_rosters(league_id),
            client.get_user(user),
        )
        league = obj(value(league_r))
        mine, others = _split(value(rosters_r), value(user_r).user_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc
    if league_kind(league) != "dynasty":
        raise HTTPException(status_code=409, detail="this league is not a dynasty league")
    if not mine:
        raise HTTPException(status_code=409, detail="this team has no players yet")
    lineup = league.get("roster_positions")
    fmt = format_of(lineup if isinstance(lineup, list) else [])
    chart, _ = await chart_of(request, fmt)
    advice: AdviceService | None = getattr(request.app.state, "advice", None)
    index = await advice.players.index() if advice is not None else None
    today = datetime.now(UTC).date()
    listed = index.players if index is not None else {}
    return DynastyRosterOut.of(fmt, value_roster(mine, others, chart, listed, today))


def _split(rosters: list[SleeperRoster], user_id: str) -> tuple[list[str], list[list[str]]]:
    """The user's players and every other team's."""
    own = next(
        (r for r in rosters if user_id == r.owner_id or user_id in (r.co_owners or ())), None
    )
    if own is None:
        raise NotFoundError("that user has no team in this league")
    return own.players or [], [r.players or [] for r in rosters if r is not own]
