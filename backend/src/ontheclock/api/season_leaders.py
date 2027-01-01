"""The best fantasy seasons since 1999 (issue #2233), in standard scoring with a reader's
settings or in a league's own. Read from files that ship with the server
(:mod:`ontheclock.seasons_past`). Nothing here is advice.

* ``GET /api/v1/season-leaders?view=season&season=&position=``
* ``view=best&position=``: the best single seasons of all years
* ``view=player&player=``: one player's seasons and his place in each
* the same under ``/sleeper/leagues/{league_id}`` and ``/espn/leagues/{league_id}``"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.pass_td import PassTd
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import SleeperLeagueId
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import (
    EspnLeagueId,
    _caller_key,
    get_waivers,
    last_read_of,
    league_place,
    no_espn_read,
)
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.league_copies import Kind, restored
from ontheclock.seasons_past import leaders
from ontheclock.usage.features import LOOKUP_PAGE, not_counted
from ontheclock.waivers.espn_form import league_scoring_of
from ontheclock.waivers.service import WaiverService

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

NO_SCORING = "This league's scoring couldn't be read just now."
_PPR = {"ppr": 1.0, "half": 0.5, "std": 0.0}


@dataclass
class Question:
    view: Annotated[Literal["season", "best", "player"], Query()] = "season"
    season: Annotated[int | None, Query(ge=1999, le=2100)] = None
    """``None``: the newest held."""
    position: Annotated[leaders.Position, Query()] = "RB"
    per: Annotated[leaders.Per, Query()] = "total"
    player: Annotated[str | None, Query(pattern=r"^[0-9]{2}-[0-9]{7}$")] = None


class SeasonRow(DomainModel):
    rank: int | None
    """``None``: too few games for a place in a points-a-game list."""
    player_id: str
    name: str
    position: str
    team: str | None
    """His club that season, under its name then."""
    year: int
    games: int
    points: float
    per_game: float
    line: str | None
    age: int | None
    """On 1 September of that season; ``None``: no birth date."""


class SeasonLeaders(DomainModel):
    first: int
    last: int
    season: int
    """The season answered, where the view is one season."""
    rows: list[SeasonRow] = Field(default_factory=list)
    without_bonuses: bool = False
    """The league pays a bonus these totals don't count."""
    closed: str | None = None


def _row(placed: leaders.Placed) -> SeasonRow:
    season = placed.season
    return SeasonRow(
        rank=placed.rank,
        player_id=season.player_id,
        name=season.name,
        position=season.position,
        team=season.team,
        year=season.year,
        games=season.games,
        points=placed.points,
        per_game=placed.per_game,
        line=leaders.line_of(season),
        age=season.age,
    )


def answer(asked: Question, scoring: ScoringSettings | None) -> SeasonLeaders:
    years = sorted(leaders.every_season())
    first, last = years[0], years[-1]
    season = last if asked.season is None else min(max(asked.season, first), last)
    empty = SeasonLeaders(first=first, last=last, season=season)
    if scoring is None:
        return empty.model_copy(update={"closed": NO_SCORING})
    if asked.view == "best":
        found = leaders.best_ever(asked.position, scoring, asked.per)
    elif asked.view == "player":
        found = leaders.of_player(asked.player or "", scoring, asked.per)
    else:
        found = leaders.of_season(season, asked.position, scoring, asked.per)
    return empty.model_copy(
        update={"rows": [_row(p) for p in found], "without_bonuses": leaders.unpaid(scoring)}
    )


async def _in_turn(
    request: Request, asked: Question, scoring: ScoringSettings | None
) -> SeasonLeaders:
    return await turns_of(request.app).run(_caller_key(request), answer, asked, scoring)


@router.get("/season-leaders", response_model=SeasonLeaders)
@not_counted(LOOKUP_PAGE)
async def season_leaders(
    request: Request,
    asked: Annotated[Question, Depends()],
    scoring: Annotated[Literal["ppr", "half", "std"], Query()] = "half",
    pass_td: PassTd = 4,
    te_premium: Annotated[float, Query(alias="tePremium", ge=0.0, le=2.0)] = 0.0,
) -> SeasonLeaders:
    settings = ScoringSettings(
        points_per_reception=_PPR[scoring],
        passing_td_points=float(pass_td),
        te_reception_bonus=te_premium,
    )
    return await _in_turn(request, asked, settings)


@router.get(
    "/sleeper/leagues/{league_id}/season-leaders",
    response_model=SeasonLeaders,
    dependencies=[Depends(league_place)],
)
@not_counted(LOOKUP_PAGE)
async def sleeper_season_leaders(
    request: Request,
    league_id: SleeperLeagueId,
    asked: Annotated[Question, Depends()],
    service: Annotated[WaiverService, Depends(get_waivers)],
) -> SeasonLeaders:
    try:
        league = obj(await service.client.get_raw(f"/league/{league_id}"))
    except (AdapterError, ValueError) as exc:
        _log.warning("a league's scoring could not be read (%s)", type(exc).__name__)
        return await _in_turn(request, asked, None)
    table = finite_numbers(league.get("scoring_settings"))
    scoring = league_scoring(table.get("rec", 0.0), table.get("bonus_rec_te", 0.0), table=table)
    return await _in_turn(request, asked, scoring)


@router.get(
    "/espn/leagues/{league_id}/season-leaders",
    response_model=SeasonLeaders,
    dependencies=[restored(Kind.WAIVERS)],
)
@not_counted(LOOKUP_PAGE)
async def espn_season_leaders(
    request: Request, league_id: EspnLeagueId, asked: Annotated[Question, Depends()]
) -> SeasonLeaders:
    kept = await last_read_of(request, league_id)  # a finished season's scoring too
    if kept is None:
        raise await no_espn_read(request, league_id)
    scoring = None if kept.snapshot is None else league_scoring_of(kept.snapshot)
    return await _in_turn(request, asked, scoring)
