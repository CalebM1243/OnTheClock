"""What a player did in earlier seasons, for the player view (issue #2076), in the league's
scoring. Read from what :mod:`ontheclock.waivers.past_seasons` holds: no request waits for
a season to be read. Nothing here is advice.

* ``GET /api/v1/sleeper/leagues/{league_id}/players/{player_id}/seasons``
* ``GET /api/v1/espn/leagues/{league_id}/players/{player_id}/seasons``
* ``GET /api/v1/players/{player_id}/seasons?scoring=&passTd=&tePremium=`` (no league: the
  Board and practice)"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.projections import league_table, played_scorer
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.listed import listed_players
from ontheclock.api.pass_td import PassTd
from ontheclock.api.player import PlayerId
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import SleeperLeagueId, sleeper_key
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import (
    EspnLeagueId,
    _caller_key,
    get_waivers,
    last_read_of,
    league_place,
)
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.league_copies import Kind, restored
from ontheclock.usage.features import ON_THE_WAY, not_counted
from ontheclock.waivers.espn_form import league_scoring_of
from ontheclock.waivers.past_seasons import PastSeason, PastSeasons
from ontheclock.waivers.player_games import stat_line
from ontheclock.waivers.service import WaiverService

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

NOT_READ = "Earlier seasons haven't been read from Sleeper yet. Try again later."
NO_SCORING = "This league's scoring couldn't be read just now."
_PPR = {"ppr": 1.0, "half": 0.5, "std": 0.0}


class EarlierSeason(DomainModel):
    year: int
    team: str | None
    """His club that season."""
    games: int
    points: float
    per_game: float
    rank: int
    """His place among his position's players by points that season, in the same scoring."""
    ranked: int
    line: str | None
    """His main stats for the season: "88 rec, 1203 yds, 9 TD"."""
    without_bonuses: bool = False
    """The league pays a bonus that this season's totals don't count."""


class EarlierSeasons(DomainModel):
    player_id: str
    seasons: list[EarlierSeason] = Field(default_factory=list)
    """Newest first."""
    missed: list[int] = Field(default_factory=list)
    """Held years in which he was in the league and got into no game."""
    first_season: bool = False
    """He wasn't in the league in any finished season."""
    closed: str | None = None
    """Why there is nothing to show."""


def season_line(season: PastSeason, key: str, scoring: ScoringSettings) -> EarlierSeason | None:
    player = season.players.get(key)
    if player is None:
        return None
    table = league_table(scoring)
    score = played_scorer(table)
    stats = season.stats(player)
    mine = round(score(stats), 2)
    ahead, ranked = 0, 0
    for other in season.players.values():
        if other.position is player.position:
            ranked += 1
            ahead += round(score(season.stats(other)), 2) > mine
    games = round(stats.get("gp", 0.0))
    unpaid = any(k.startswith("bonus_") and v and k not in season.keys for k, v in table.items())
    return EarlierSeason(
        year=season.year,
        team=player.team,
        games=games,
        points=round(mine, 1),
        per_game=round(mine / games, 1),
        rank=ahead + 1,
        ranked=ranked,
        line=stat_line(stats, short=True),
        without_bonuses=unpaid,
    )


def earlier_seasons(
    seasons: Sequence[PastSeason],
    player_id: str,
    key: str,
    scoring: ScoringSettings,
    current: int | None,
    club_now: Mapping[str, str | None],
) -> EarlierSeasons:
    """``key``: the player's Sleeper id. ``club_now``: by Sleeper id, the club of each
    player Sleeper lists now."""
    if not seasons:
        return EarlierSeasons(player_id=player_id, closed=NOT_READ)
    shown = [found for s in seasons if (found := season_line(s, key, scoring)) is not None]
    rookie = next(
        (
            year
            for s in seasons
            for year in [s.players[key].rookie_year if key in s.players else s.rookies.get(key)]
            if year is not None
        ),
        None,
    )
    if not shown:
        this_season = current if current is not None else seasons[0].year + 1
        new = rookie is not None and rookie >= this_season
        unlisted = rookie is None and key in club_now
        return EarlierSeasons(player_id=player_id, first_season=new or unlisted)
    played = {s.year for s in shown}
    first = min(played) if rookie is None else min(rookie, min(played))
    # Without a club now he may have retired: only years between ones he played are missed.
    last = seasons[0].year if club_now.get(key) is not None else max(played)
    missed = [s.year for s in seasons if first <= s.year <= last and s.year not in played]
    return EarlierSeasons(player_id=player_id, seasons=shown, missed=missed)


async def _answer(
    request: Request, player_id: str, key: str, scoring: ScoringSettings
) -> EarlierSeasons:
    store: PastSeasons = request.app.state.past_seasons
    listed = listed_players(request.app)
    club_now = {key: listed[key].team} if key in listed else {}
    return await turns_of(request.app).run(
        _caller_key(request),
        earlier_seasons,
        store.held(),
        player_id,
        key,
        scoring,
        store.current,
        club_now,
    )


@router.get("/players/{player_id}/seasons", response_model=EarlierSeasons)
@not_counted(ON_THE_WAY)
async def player_seasons(
    request: Request,
    player_id: PlayerId,
    scoring: Annotated[Literal["ppr", "half", "std"], Query()] = "half",
    pass_td: PassTd = 4,
    te_premium: Annotated[float, Query(alias="tePremium", ge=0.0, le=2.0)] = 0.0,
) -> EarlierSeasons:
    """In standard scoring with these settings, for a page with no league."""
    settings = ScoringSettings(
        points_per_reception=_PPR[scoring],
        passing_td_points=float(pass_td),
        te_reception_bonus=te_premium,
    )
    return await _answer(request, player_id, player_id, settings)


@router.get(
    "/sleeper/leagues/{league_id}/players/{player_id}/seasons",
    response_model=EarlierSeasons,
    dependencies=[Depends(league_place)],
)
@not_counted(ON_THE_WAY)
async def sleeper_player_seasons(
    request: Request,
    league_id: SleeperLeagueId,
    player_id: PlayerId,
    service: Annotated[WaiverService, Depends(get_waivers)],
) -> EarlierSeasons:
    try:
        league = obj(await service.client.get_raw(f"/league/{league_id}"))
    except (AdapterError, ValueError) as exc:
        _log.warning("a league's scoring could not be read (%s)", type(exc).__name__)
        return EarlierSeasons(player_id=player_id, closed=NO_SCORING)
    table = finite_numbers(league.get("scoring_settings"))
    scoring = league_scoring(table.get("rec", 0.0), table.get("bonus_rec_te", 0.0), table=table)
    return await _answer(request, player_id, player_id, scoring)


@router.get(
    "/espn/leagues/{league_id}/players/{player_id}/seasons",
    response_model=EarlierSeasons,
    dependencies=[restored(Kind.WAIVERS)],
)
@not_counted(ON_THE_WAY)
async def espn_player_seasons(
    request: Request, league_id: EspnLeagueId, player_id: PlayerId
) -> EarlierSeasons:
    kept = await last_read_of(request, league_id)  # a finished season's scoring too
    snapshot = None if kept is None else kept.snapshot
    scoring = None if snapshot is None else league_scoring_of(snapshot)
    if snapshot is None or scoring is None:
        return EarlierSeasons(player_id=player_id, closed=NO_SCORING)
    player = next((p for p in snapshot.players if str(p.id) == player_id), None)
    if player is None:
        raise HTTPException(status_code=404, detail="This league's numbers don't have him.")
    try:
        key = await sleeper_key(request, player)
    except (AdapterError, ValueError) as exc:
        _log.warning("an ESPN player's seasons could not be read (%s)", type(exc).__name__)
        return EarlierSeasons(player_id=player_id, closed=NOT_READ)
    if key is None:
        return EarlierSeasons(player_id=player_id)
    return await _answer(request, player_id, key, scoring)
