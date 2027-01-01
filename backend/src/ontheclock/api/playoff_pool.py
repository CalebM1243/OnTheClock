"""``GET /api/v1/playoff-pool`` (issue #2221): the players expected to score most over the
whole NFL playoffs. No league in it, so one answer serves everybody: it is worked out
once a day and again when a game has ended. Signed in, as the other routes."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.listed import listed_players
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import get_game_lines
from ontheclock.domain.models import DomainModel
from ontheclock.lineups import nfl_bracket, playoff_pool
from ontheclock.usage.features import PLAYOFF_POOL, not_counted

_LOG = logging.getLogger(__name__)
_WEEKS = range(1, 19)
_READ_SECONDS = 20.0

router = APIRouter(
    prefix="/api/v1",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

Scoring = Literal["ppr", "half", "std"]


class PoolClubOut(DomainModel):
    team: str
    conference: str
    seed: int
    out: bool
    games_left: float
    divisional: float
    conference_final: float
    super_bowl: float
    champion: float


class PoolPlayerOut(DomainModel):
    player_id: str
    name: str
    position: str
    team: str
    per_game: float
    games: int
    games_left: float
    expected: float
    injury: str | None
    final: float
    out: bool


class PlayoffPoolOut(DomainModel):
    season: int
    status: Literal["waiting", "open", "over"]
    """``waiting``: the first round isn't set yet (it is after week 18)."""
    champion: str | None
    clubs: list[PoolClubOut]
    players: list[PoolPlayerOut]


@dataclass
class _Kept:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    reads: dict[tuple[int, date], tuple[list[Any], dict[str, str]]] = field(default_factory=dict)
    answers: dict[tuple[int, str, date, int], PlayoffPoolOut] = field(default_factory=dict)


def _kept(app: FastAPI) -> _Kept:
    found: _Kept | None = getattr(app.state, "playoff_pool", None)
    if found is None:
        found = app.state.playoff_pool = _Kept()
    return found


def _injuries(rows: object) -> dict[str, str]:
    out = {}
    for row in rows if isinstance(rows, list) else []:
        row = obj(row)
        player = row.get("player")
        word = player.get("injury_status") if isinstance(player, dict) else None
        if isinstance(word, str) and word and isinstance(row.get("player_id"), str):
            out[row["player_id"]] = word
    return out


async def _reads(app: FastAPI, season: int, today: date) -> tuple[list[Any], dict[str, str]]:
    """The regular season's weekly stats and who is hurt now, read once a day."""
    kept = _kept(app)
    found = kept.reads.get((season, today))
    if found is not None:
        return found
    client = app.state.sleeper_client
    async with asyncio.timeout(_READ_SECONDS):
        weeks = [await client.get_raw_week_stats(str(season), week) for week in _WEEKS]
        try:
            hurt = _injuries(await client.get_raw_week_projections(str(season), _WEEKS[-1]))
        except AdapterError:
            hurt = {}  # the tags are an extra
    kept.reads = {(season, today): (weeks, hurt)}
    return weeks, hurt


def _players(
    listed: Mapping[str, SleeperPlayer], weeks: list[Any], scoring: str
) -> list[playoff_pool.Scored]:
    """Each player with the club he is on now, where Sleeper's list says."""
    out = []
    for player in playoff_pool.scored(weeks, scoring):
        now = listed.get(player.player_id)
        if now is not None and now.team is not None:
            player = playoff_pool.Scored(
                player.player_id, now.name, player.position, now.team, player.points
            )
        out.append(player)
    return out


def _answer(
    season: int,
    clubs: list[nfl_bracket.Club],
    games: list[nfl_bracket.Game],
    picks: list[playoff_pool.Pick],
) -> PlayoffPoolOut:
    final = next((g for g in games if g.round == "SB" and g.winner is not None), None)
    return PlayoffPoolOut(
        season=season,
        status="open" if final is None else "over",
        champion=None if final is None else final.winner,
        clubs=[PoolClubOut.model_validate(c, from_attributes=True) for c in clubs],
        players=[PoolPlayerOut.model_validate(p, from_attributes=True) for p in picks],
    )


async def _playoffs(app: FastAPI, rows: list[Any]) -> tuple[int, list[nfl_bracket.Game]]:
    """The season whose pool is shown and its playoff games. Between the league's new year
    and August that is last January's, as on the bracket page."""
    async with asyncio.timeout(_READ_SECONDS):
        state = obj(await app.state.sleeper_client.get_raw_nfl_state())
    season = int(str(state.get("season")))
    games = await asyncio.to_thread(nfl_bracket.parse, rows, season)
    if nfl_bracket.seeds(games) is None and state.get("season_type") == "off":
        season -= 1
        games = await asyncio.to_thread(nfl_bracket.parse, rows, season)
    return season, games


@router.get("/playoff-pool", response_model=PlayoffPoolOut)
@not_counted(PLAYOFF_POOL)
async def playoff_pool_route(request: Request, scoring: Scoring = "ppr") -> PlayoffPoolOut:
    app = request.app
    lines = get_game_lines(request)
    try:
        rows = await lines.rows()
        if rows is None:
            raise HTTPException(503, "The NFL schedule couldn't be read. Try again.")
        season, games = await _playoffs(app, rows)
        if nfl_bracket.seeds(games) is None:
            return PlayoffPoolOut(
                season=season, status="waiting", champion=None, clubs=[], players=[]
            )
        today = lines.now().date()
        key = (season, scoring, today, sum(g.winner is not None for g in games))
        kept = _kept(app)
        async with kept.lock:  # a room asking at once is worked out once
            if key not in kept.answers:
                weeks, hurt = await _reads(app, season, today)
                clubs = await asyncio.to_thread(nfl_bracket.play_out, games)
                assert clubs is not None  # noqa: S101 - the seeds are there
                listed = listed_players(app)
                if any(g.round == "SB" and g.winner is not None for g in games):
                    listed, hurt = {}, {}  # a finished pool keeps the clubs of that January
                players = await asyncio.to_thread(_players, listed, weeks, scoring)
                picks = playoff_pool.picks(players, clubs, hurt)
                kept.answers = {k: v for k, v in kept.answers.items() if k[2:] == key[2:]}
                kept.answers[key] = _answer(season, clubs, games, picks)
            return kept.answers[key]
    except (AdapterError, TimeoutError, ValueError) as error:
        _LOG.warning("playoff pool: %s", type(error).__name__)
        raise HTTPException(503, "Couldn't read the season's scores. Try again.") from None
