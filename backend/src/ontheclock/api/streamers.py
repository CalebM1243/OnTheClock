"""Defenses and kickers for this week and the three after it
(:mod:`ontheclock.waivers.streamers`). Read-only.

* ``GET /api/v1/streamers?position=DEF|K``: every club, in standard scoring.
* ``GET /api/v1/sleeper/leagues/{league_id}/streamers?user=&position=``: the same in the
  league's scoring, with who has each.
* ``GET /api/v1/espn/leagues/{league_id}/streamers?position=``: the same in a league the
  extension read on ESPN, by its own rules; standard scoring where the read sent none.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.nfl_games import current_week
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import (
    SleeperLeagueId,
    SleeperUser,
    _espn,
    _espn_kept,
    _sleeper,
    _sleeper_errors,
    get_swap_reads,
)
from ontheclock.api.waivers import (
    EspnLeagueId,
    Lines,
    get_waivers,
    league_place,
)
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.league_copies import Kind, restored
from ontheclock.lineups.espn_count import band_pay
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.espn_form import league_scoring_of
from ontheclock.waivers.kept_weeks import KeptWeeks
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.streamers import Row, streamers, weeks_shown
from ontheclock.waivers.swap import Context
from ontheclock.waivers.swap_sleeper import SwapReads

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

_LOG = logging.getLogger(__name__)

KEEP_SECONDS = 30 * 60.0
"""How long a week's projections are used before they are read again."""
WEEKS_KEPT = 24
Spot = Literal["DEF", "K"]
AskedSpot = Annotated[Spot, Query(description="DEF or K")]


class StreamerCell(DomainModel):
    week: int
    opponent: str | None
    home: bool
    bye: bool
    points: float | None


class StreamerRow(DomainModel):
    team: str
    name: str
    opponent_total: float | None
    """What this week's betting line says the opponent will score."""
    started: bool
    holder: Literal["free", "yours", "taken"] | None = None
    """Who has him in the league asked about; ``None`` without one."""
    holder_name: str | None = None
    cells: list[StreamerCell]


class StreamersAnswer(DomainModel):
    week: int | None
    """The week being played; ``None`` outside the season."""
    weeks: list[int]
    rows: list[StreamerRow]
    projections_read: bool
    """``False``: a week's projections couldn't be read, so its numbers are missing."""
    scoring: Literal["league", "standard"]
    spots: list[Spot]
    """The positions the league starts (both without a league). The grid of one it
    doesn't start has no rows."""
    lines_at: datetime | None


async def _rows_of(request: Request, season: int, week: int) -> Sequence[SleeperStatRow] | None:
    """Sleeper's defense and kicker projections for one week, kept a while; ``None`` when
    they can't be read and none are kept."""
    kept: KeptWeeks | None = getattr(request.app.state, "streamer_rows", None)
    if kept is None:
        kept = request.app.state.streamer_rows = KeptWeeks(WEEKS_KEPT)
    client = request.app.state.sleeper_client
    try:
        return await kept.get(
            season,
            week,
            KEEP_SECONDS,
            lambda: client.get_week_projections(str(season), week, ("DEF", "K")),
        )
    except AdapterError as error:
        _LOG.warning("streamers: projections not read: %s", type(error).__name__)
        return kept.held(season, week)


Holder = Literal["free", "yours", "taken"]


def _sleeper_holder(row: Row, context: Context) -> tuple[Holder | None, str | None]:
    """Who has this club's defense, or its kicker, in a Sleeper league. Asked by id, not of
    ``context.players``: that lists this week's projections, so a club on bye isn't there."""
    if row.player_id is None:
        return None, None
    if row.player_id in context.mine:
        return "yours", None
    owner = context.owners.get(row.player_id)
    return ("free", None) if owner is None else ("taken", owner)


def _plain(name: str) -> str:
    return "".join(c for c in name.lower() if c.isalnum())


def _espn_holder(
    row: Row, context: Context, position: Position
) -> tuple[Holder | None, str | None]:
    """The same in an ESPN league, whose player ids are ESPN's own: a defense is found by
    its club, a kicker by club and name."""
    for player in context.players.values():
        if player.position != position or player.team != row.team:
            continue
        if position == Position.DEF or _plain(player.name) == _plain(row.name):
            if player.player_id in context.mine:
                return "yours", None
            owner = context.owners.get(player.player_id)
            return ("free", None) if owner is None else ("taken", owner)
    return None, None


def _spots(context: Context | None) -> list[Spot]:
    if context is None:
        return ["DEF", "K"]
    seats = context.view.seats
    both: tuple[tuple[Spot, RosterSlot], ...] = (("DEF", RosterSlot.DEF), ("K", RosterSlot.K))
    return [spot for spot, slot in both if slot in seats]


async def _answer(
    request: Request,
    lines: Lines,
    spot: Spot,
    season: int,
    week: int | None,
    scoring: ScoringSettings | None = None,
    context: Context | None = None,
    espn: bool = False,
    bands: dict[int, float] | None = None,
) -> StreamersAnswer:
    """``scoring``: the league's own, or ``None`` for standard scoring. ``bands``: an ESPN
    league's points- and yards-allowed rules."""
    league = scoring is not None
    spots = _spots(context)
    if week is None or spot not in spots:
        return StreamersAnswer(
            week=week,
            weeks=[],
            rows=[],
            projections_read=True,
            scoring="league" if league else "standard",
            spots=spots,
            lines_at=None,
        )
    weeks = weeks_shown(week)
    this = await lines.week(season, week)
    games = await asyncio.gather(*(lines.pairs(season, w) for w in weeks))
    projections = await asyncio.gather(*(_rows_of(request, season, w) for w in weeks))
    found = streamers(
        spot,
        week,
        this,
        dict(zip(weeks, games, strict=True)),
        {w: rows or () for w, rows in zip(weeks, projections, strict=True)},
        scoring or league_scoring(0.0),
        lines.now(),
        bands,
    )
    position = Position(spot)
    out: list[StreamerRow] = []
    for row in found:
        holder, name = None, None
        if context is not None:
            holder, name = (
                _espn_holder(row, context, position) if espn else _sleeper_holder(row, context)
            )
        out.append(
            StreamerRow(
                team=row.team,
                name=row.name,
                opponent_total=None if row.opponent_total is None else round(row.opponent_total, 1),
                started=row.started,
                holder=holder,
                holder_name=name,
                cells=[
                    StreamerCell(
                        week=c.week,
                        opponent=c.opponent,
                        home=c.home,
                        bye=c.bye,
                        points=None if c.points is None else round(c.points, 1),
                    )
                    for c in row.cells
                ],
            )
        )
    return StreamersAnswer(
        week=week,
        weeks=list(weeks),
        rows=out,
        projections_read=all(rows is not None for rows in projections),
        scoring="league" if league else "standard",
        spots=spots,
        lines_at=None if this is None else this.read_at,
    )


@router.get("/streamers", response_model=StreamersAnswer)
@counts_as(Feature.WAIVERS)
async def all_streamers(
    request: Request, lines: Lines, position: AskedSpot = "DEF"
) -> StreamersAnswer:
    """Every club's defense or kicker, in standard scoring, with no league."""
    season, week = await current_week(request)
    return await _answer(request, lines, position, season, week)


@router.get(
    "/sleeper/leagues/{league_id}/streamers",
    response_model=StreamersAnswer,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_streamers(
    request: Request,
    league_id: SleeperLeagueId,
    user: SleeperUser,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    reads: Annotated[SwapReads, Depends(get_swap_reads)],
    position: AskedSpot = "DEF",
) -> StreamersAnswer:
    """The clubs in this league's scoring, with who has each."""
    context = await _sleeper(request, league_id, user, service, lines, reads)
    with _sleeper_errors():
        league = obj(await service.client.get_raw(f"/league/{league_id}"))
    table = finite_numbers(league.get("scoring_settings"))
    scoring = league_scoring(table.get("rec", 0.0), table.get("bonus_rec_te", 0.0), table=table)
    if context.season is None:
        season, _ = await current_week(request)
    else:
        season = context.season
    return await _answer(request, lines, position, season, context.view.week, scoring, context)


@router.get(
    "/espn/leagues/{league_id}/streamers",
    response_model=StreamersAnswer,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.WAIVERS)
async def espn_streamers(
    request: Request, league_id: EspnLeagueId, lines: Lines, position: AskedSpot = "DEF"
) -> StreamersAnswer:
    """As :func:`sleeper_streamers`, for a league the extension read on ESPN, by the rules
    it sent; standard scoring for a read without them."""
    context = await _espn(request, league_id, lines)
    kept, snapshot = await _espn_kept(request, league_id)
    scoring = league_scoring_of(snapshot)
    return await _answer(
        request,
        lines,
        position,
        kept.season,
        kept.period,
        scoring,
        context,
        espn=True,
        bands=None if scoring is None else band_pay(snapshot),
    )
