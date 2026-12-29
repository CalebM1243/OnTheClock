"""``GET /api/v1/start`` (issue #2137): "Who should I start?" for two to four players, with no
league (one is answered too, for the page while the second is still to be named). This week's
expected points in the scoring asked for, from the same copies and with the same Questionable,
rain and ESPN-average rules as the Lineup tab, so the two never disagree (docs/LINEUP.md, "Who
should I start"). Signed in, as the other routes."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ontheclock.adapters.errors import PlatformUnavailableError, UnexpectedPayloadError
from ontheclock.adapters.sleeper.projections import STANDARD
from ontheclock.api.lineup import ADVICE_SECONDS, hrrr_of
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import get_game_lines, get_waivers, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.features import STAND_IN, feature_on
from ontheclock.lineups.rain import rain_over, rainy
from ontheclock.usage.features import not_counted
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import WeekLines
from ontheclock.waivers.player_games import opponent_of

_LOG = logging.getLogger(__name__)

MOST_PLAYERS = 4
_IDS = r"^[A-Za-z0-9]{1,8}(,[A-Za-z0-9]{1,8}){0,3}$"
_RECEPTIONS = {"ppr": 1.0, "half": 0.5, "std": 0.0}
CLOSED = "This opens during the NFL regular season, weeks 1 to 18."

router = APIRouter(
    prefix="/api/v1",
    tags=["start"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

Why = Literal["unknown", "bye", "started", "out", "none"]
"""Why a player can't be picked: nobody we know, no game this week, his game has begun,
ruled out, or no projected points."""


class StartPlayer(DomainModel):
    player_id: str
    name: str | None
    position: str | None
    team: str | None
    opponent: str | None
    home: bool | None
    kickoff: datetime | None
    injury: str | None
    projected: float | None
    """The platform's number, as the Lineup tab shows it."""
    counted: float | None
    """Set when he is counted for less (a doubt, or rain): the number to compare by."""
    rain: str | None
    """The city, where rain is forecast at his game."""
    why: Why | None


class WhoToStartOut(DomainModel):
    week: int | None
    """``None``: there is no week to answer for, and ``message`` says so."""
    message: str | None
    players: list[StartPlayer]
    """The ones who can start first, the most expected points first; then the rest in the
    order asked."""
    as_of: datetime | None
    rain_pending: bool


def expected(player: StartPlayer) -> float:
    """What to compare by."""
    if player.counted is not None:
        return player.counted
    return player.projected or 0.0


@router.get("/start", response_model=WhoToStartOut, dependencies=[Depends(league_place)])
@not_counted("a look something up page, with no part of its own in the totals")
async def who_to_start(
    request: Request,
    players: Annotated[str, Query(pattern=_IDS)],
    scoring: Literal["ppr", "half", "std"] = "ppr",
    pass_td: Annotated[str, Query(alias="passTd", pattern=r"^[46]$")] = "4",  # noqa: S107
    te: Annotated[str, Query(pattern=r"^(0|0\.5|1)$")] = "0",
) -> WhoToStartOut:
    ids = list(dict.fromkeys(players.split(",")))
    table = {
        **STANDARD,
        "pass_td": float(pass_td),
        "rec": _RECEPTIONS[scoring],
        "bonus_rec_te": float(te),
    }
    try:
        return await asyncio.wait_for(_answer(request, ids, table), ADVICE_SECONDS)
    except UnexpectedPayloadError as exc:
        raise HTTPException(502, "Unexpected data from Sleeper") from exc
    except (PlatformUnavailableError, TimeoutError) as exc:
        raise HTTPException(503, "Sleeper is unavailable") from exc


async def _answer(request: Request, ids: list[str], table: Mapping[str, float]) -> WhoToStartOut:
    waivers = get_waivers(request)
    found = await waivers.nfl_week()
    if found is None or not found[0].isdecimal():
        return WhoToStartOut(week=None, message=CLOSED, players=[], as_of=None, rain_pending=False)
    season, week = found
    lines = get_game_lines(request)
    players, read_at, _, _, _ = await waivers.league_players(
        {"scoring_settings": table},
        season,
        week,
        [{"players": ids}],  # so one on a bye is filled in, as a rostered player is
        lines=lines,
        owner=feature_on(request, STAND_IN),
        average=True,
    )
    games = await lines.week(int(season), week)
    now = lines.now()
    chosen = {i: players[i] for i in ids if i in players}
    rain, pending = await _rain(request, chosen, games, now)
    rows = [_row(i, chosen.get(i), week, games, now, rain) for i in ids]
    ready = sorted(
        (r for r in rows if r.why is None), key=lambda r: (-expected(r), r.name or r.player_id)
    )
    rows = [*ready, *(r for r in rows if r.why is not None)]
    return WhoToStartOut(week=week, message=None, players=rows, as_of=read_at, rain_pending=pending)


async def _rain(
    request: Request,
    chosen: Mapping[str, LivePlayer],
    games: WeekLines | None,
    now: datetime,
) -> tuple[Mapping[str, str], bool]:
    forecast = hrrr_of(request.app)
    if forecast is None or games is None:
        return {}, False
    teams: Sequence[str] = [p.team for p in chosen.values() if p.team is not None]
    return await rain_over(teams, games, forecast, now)


def _why(player: LivePlayer, week: int, games: WeekLines | None, now: datetime) -> Why | None:
    team = player.team
    if player.bye_week == week or (
        games is not None and team is not None and team not in games.games
    ):
        return "bye"
    if games is not None and games.started(team, now):
        return "started"
    if player.chance == 0.0:
        return "out"
    return None if player.this_week > 0 else "none"


def _row(
    player_id: str,
    player: LivePlayer | None,
    week: int,
    games: WeekLines | None,
    now: datetime,
    rain: Mapping[str, str],
) -> StartPlayer:
    if player is None:
        return StartPlayer(
            player_id=player_id, name=None, position=None, team=None, opponent=None,
            home=None, kickoff=None, injury=None, projected=None, counted=None,
            rain=None, why="unknown",
        )  # fmt: skip
    why = _why(player, week, games, now)
    team = player.team
    game = None if games is None or team is None else games.games.get(team)
    city = None
    if why is None and team is not None and team in rain:
        wet = rainy(player)
        if wet is not player:
            player, city = wet, rain[team]
    projected, counted = None, None
    if why is None:
        projected = round(player.this_week, 1)
        if round(player.counted, 1) != projected:
            counted = round(player.counted, 1)
    elif why == "out":
        projected = 0.0
    return StartPlayer(
        player_id=player_id,
        name=player.name,
        position=None if player.position is None else player.position.value,
        team=team,
        opponent=None if games is None or team is None else opponent_of(games.games, team),
        home=None if game is None else game.home,
        kickoff=None if game is None else game.kickoff,
        injury=player.injury,
        projected=projected,
        counted=counted,
        rain=city,
        why=why,
    )
