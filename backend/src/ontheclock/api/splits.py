"""How a player did with and without a teammate (issue #2876), for the player view and the
page of its own. From this season's weekly stats in the asked scoring. Signed in, as the
other routes. Nothing here is advice.

* ``GET /api/v1/sleeper/leagues/{league_id}/players/{player_id}/splits``
* ``GET /api/v1/espn/leagues/{league_id}/players/{player_id}/splits``
* ``GET /api/v1/players/{player_id}/splits?scoring=&passTd=&tePremium=`` (no league)
* ``GET /api/v1/nfl/splits?scoring=&passTd=&tePremium=`` (the season's biggest)"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.projections import SleeperStatRow, league_table, played_scorer
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.espn_numbers import espn_number
from ontheclock.api.listed import listed_players
from ontheclock.api.nfl_roles import weeks_played
from ontheclock.api.pass_td import PassTd
from ontheclock.api.player import PlayerId, sleeper_scoring
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import SleeperLeagueId, sleeper_key
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import (
    EspnLeagueId,
    Lines,
    _caller_key,
    get_waivers,
    get_waivers_of,
    last_read_of,
    league_place,
)
from ontheclock.domain.models import DomainModel, ScoringSettings
from ontheclock.league_copies import Kind, restored
from ontheclock.shared_read import SharedReads
from ontheclock.usage.features import NFL_NUMBERS, ON_THE_WAY, not_counted
from ontheclock.waivers import splits as figures
from ontheclock.waivers.espn_form import league_scoring_of
from ontheclock.waivers.player_games import opponent_of
from ontheclock.waivers.service import WaiverService

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

NOT_IN = "This season's games aren't in yet."
NOT_READ = "Couldn't read this season's games. Try again."
NO_SCORING = "This league's scoring couldn't be read just now."
KEPT = 4
"""Season lists held at once, one per scoring asked."""
TOP = 150
"""How many players the season's list carries."""
_PPR = {"ppr": 1.0, "half": 0.5, "std": 0.0}


class SplitPlayer(DomainModel):
    player_id: str
    """Sleeper's number."""
    espn_id: int | None
    name: str
    position: str
    team: str
    """His club now."""


class SplitSide(DomainModel):
    games: int
    points: float
    targets: float
    carries: float


class TeammateSplit(DomainModel):
    player: SplitPlayer
    with_him: SplitSide
    without_him: SplitSide
    weeks_with: list[int]
    weeks_without: list[int]


class SplitGame(DomainModel):
    week: int
    points: float
    targets: int
    carries: int
    snaps: int | None
    home: bool | None
    opponent: str | None
    left_early: bool


class PlayerSplits(DomainModel):
    player: SplitPlayer | None = None
    games: list[SplitGame] = Field(default_factory=list)
    """Week 1 first. Week 18 is listed and left out of every average."""
    teammates: list[TeammateSplit] = Field(default_factory=list)
    home: SplitSide | None = None
    away: SplitSide | None = None
    closed: str | None = None
    """Why there is nothing to show."""


class TopSplit(DomainModel):
    player: SplitPlayer
    teammate: TeammateSplit


class TopSplits(DomainModel):
    rows: list[TopSplit] = Field(default_factory=list)
    """The biggest difference first."""
    closed: str | None = None


_Unpack = Callable[[], list[list[SleeperStatRow]]]


async def _weeks(request: Request) -> tuple[tuple[int, int, int], _Unpack] | None:
    """The season's rows and what they are kept by; ``None`` when there are none yet."""
    now = await weeks_played(request)
    if now is None:
        return None
    season, week = now
    try:
        held = await get_waivers_of(request.app).played_rows(season, week)
    except Exception as error:  # the feed is someone else's: any failure is the same here
        _log.warning("splits: the weeks couldn't be read: %s", type(error).__name__)
        raise HTTPException(503, NOT_READ) from None
    if held is None:
        return None
    if not listed_players(request.app):
        raise HTTPException(503, NOT_READ)
    unpack, generation = held
    return (int(season), week, generation), unpack


def _named(request: Request, player_id: str) -> SplitPlayer | None:
    player = listed_players(request.app).get(player_id)
    if player is None or player.position is None:
        return None
    return SplitPlayer(
        player_id=player_id,
        espn_id=espn_number(player),
        name=player.name,
        position=player.position.value,
        team=player.team or "",
    )


def _side(side: figures.Side) -> SplitSide:
    return SplitSide(
        games=side.games, points=side.points, targets=side.targets, carries=side.carries
    )


def _teammate(request: Request, found: figures.Teammate) -> TeammateSplit | None:
    player = _named(request, found.player_id)
    if player is None:
        return None
    return TeammateSplit(
        player=player,
        with_him=_side(found.beside),
        without_him=_side(found.without),
        weeks_with=list(found.weeks_beside),
        weeks_without=list(found.weeks_without),
    )


def _read(request: Request, unpack: _Unpack, scoring: ScoringSettings) -> figures.Season:
    return figures.season(unpack(), played_scorer(league_table(scoring)))


async def _games(
    lines: Lines, season: int, one: figures.Player
) -> list[tuple[figures.Game, bool | None, str | None]]:
    """His games with where each was played; ``None`` when the schedule can't be read."""
    readable = await lines.byes(season) is not None
    out = []
    for week, game in sorted(one.games.items()):
        read = await lines.week(season, week) if readable else None
        line = None if read is None else read.games.get(game.team)
        other = None if read is None else opponent_of(read.games, game.team)
        out.append((game, None if line is None else line.home, other))
    return out


async def _player(
    request: Request, player_id: str, key: str, scoring: ScoringSettings, lines: Lines
) -> PlayerSplits:
    held = await _weeks(request)
    player = _named(request, key)
    if held is None:
        return PlayerSplits(player=player, closed=NOT_IN)
    (season, _, _), unpack = held
    found = await turns_of(request.app).run(_caller_key(request), _read, request, unpack, scoring)
    one = found.players.get(key)
    if player is None or one is None or not one.games:
        return PlayerSplits(player=player)
    games = await _games(lines, season, one)
    rows = [_teammate(request, t) for t in figures.teammates(found, key)]
    counted = [(g, home) for g, home, _ in games if g.week < figures.REST_WEEK]
    home = figures.side([g for g, at_home in counted if at_home])
    away = figures.side([g for g, at_home in counted if at_home is False])
    return PlayerSplits(
        player=player,
        games=[
            SplitGame(
                week=g.week,
                points=g.points,
                targets=g.targets,
                carries=g.carries,
                snaps=g.snaps,
                home=at_home,
                opponent=opponent,
                left_early=g.left_early,
            )
            for g, at_home, opponent in games
        ],
        teammates=[r for r in rows if r is not None],
        home=_side(home) if home.games else None,
        away=_side(away) if away.games else None,
    )


def _settings(scoring: str, pass_td: int, te_premium: float) -> ScoringSettings:
    return ScoringSettings(
        points_per_reception=_PPR[scoring],
        passing_td_points=float(pass_td),
        te_reception_bonus=te_premium,
    )


@router.get("/players/{player_id}/splits", response_model=PlayerSplits)
@not_counted(ON_THE_WAY)
async def player_splits(
    request: Request,
    player_id: PlayerId,
    lines: Lines,
    scoring: Annotated[Literal["ppr", "half", "std"], Query()] = "half",
    pass_td: PassTd = 4,
    te_premium: Annotated[float, Query(alias="tePremium", ge=0.0, le=2.0)] = 0.0,
) -> PlayerSplits:
    settings = _settings(scoring, pass_td, te_premium)
    return await _player(request, player_id, player_id, settings, lines)


@router.get(
    "/sleeper/leagues/{league_id}/players/{player_id}/splits",
    response_model=PlayerSplits,
    dependencies=[Depends(league_place)],
)
@not_counted(ON_THE_WAY)
async def sleeper_player_splits(
    request: Request,
    league_id: SleeperLeagueId,
    player_id: PlayerId,
    lines: Lines,
    service: Annotated[WaiverService, Depends(get_waivers)],
) -> PlayerSplits:
    try:
        league = obj(await service.client.get_raw(f"/league/{league_id}"))
    except (AdapterError, ValueError) as exc:
        _log.warning("a league's scoring could not be read (%s)", type(exc).__name__)
        return PlayerSplits(closed=NO_SCORING)
    return await _player(request, player_id, player_id, sleeper_scoring(league), lines)


@router.get(
    "/espn/leagues/{league_id}/players/{player_id}/splits",
    response_model=PlayerSplits,
    dependencies=[restored(Kind.WAIVERS)],
)
@not_counted(ON_THE_WAY)
async def espn_player_splits(
    request: Request, league_id: EspnLeagueId, player_id: PlayerId, lines: Lines
) -> PlayerSplits:
    kept = await last_read_of(request, league_id)  # a finished season's scoring too
    snapshot = None if kept is None else kept.snapshot
    scoring = None if snapshot is None else league_scoring_of(snapshot)
    if snapshot is None or scoring is None:
        return PlayerSplits(closed=NO_SCORING)
    player = next((p for p in snapshot.players if str(p.id) == player_id), None)
    if player is None:
        raise HTTPException(status_code=404, detail="This league's numbers don't have him.")
    try:
        key = await sleeper_key(request, player)
    except (AdapterError, ValueError) as exc:
        _log.warning("an ESPN player's splits could not be read (%s)", type(exc).__name__)
        return PlayerSplits(closed=NOT_READ)
    if key is None:
        return PlayerSplits()
    return await _player(request, player_id, key, scoring, lines)


def _top(request: Request, unpack: _Unpack, scoring: ScoringSettings) -> TopSplits:
    rows = []
    for player_id, found in figures.largest(_read(request, unpack, scoring)):
        player, mate = _named(request, player_id), _teammate(request, found)
        if player is not None and mate is not None:
            rows.append(TopSplit(player=player, teammate=mate))
        if len(rows) == TOP:
            break
    return TopSplits(rows=rows)


@router.get("/nfl/splits", response_model=TopSplits)
@not_counted(NFL_NUMBERS)
async def top_splits(
    request: Request,
    scoring: Annotated[Literal["ppr", "half", "std"], Query()] = "half",
    pass_td: PassTd = 4,
    te_premium: Annotated[float, Query(alias="tePremium", ge=0.0, le=2.0)] = 0.0,
) -> TopSplits:
    """This season's biggest differences with and without a teammate."""
    held = await _weeks(request)
    if held is None:
        return TopSplits(closed=NOT_IN)
    kept, unpack = held
    settings = _settings(scoring, pass_td, te_premium)
    state = request.app.state
    saved: dict[str, TopSplits] = getattr(state, "split_kept", {})
    reads: SharedReads[TopSplits] | None = getattr(state, "split_reads", None)
    if reads is None:
        reads = state.split_reads = SharedReads()
    # Kept until a week is read again or Sleeper's player list is.
    key = f"{kept}:{id(listed_players(request.app))}:{scoring}:{pass_td}:{te_premium}"
    if (answer := saved.get(key)) is not None:
        return answer

    async def building() -> TopSplits:
        answer = await asyncio.to_thread(_top, request, unpack, settings)
        state.split_kept = dict([*saved.items(), (key, answer)][-KEPT:])
        return answer

    return await reads.get(key, building)
