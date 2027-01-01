"""``GET /api/v1/nfl/playoffs`` (issue #2222): the playoff bracket with its scores and each
game's best players. No league in it, so one answer serves everybody; the feeds are read
again after half a minute while a game is on, and seldom otherwise. Signed in, as the
other routes. The playoff weeks count from 1 again: everything kept here is kept apart from
the regular season's."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request

from ontheclock.adapters.errors import AdapterError, NotFoundError
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.listed import listed_players
from ontheclock.api.playoff_pool import Scoring
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_key, get_game_lines, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.lineups import nfl_bracket, nfl_playoffs, playoff_pool
from ontheclock.lineups.espn import get_lineup_store_of
from ontheclock.lineups.game_clock import time_of
from ontheclock.lineups.nfl_games import NflGame, parse_games
from ontheclock.usage.features import PLAYOFF_POOL, not_counted

_LOG = logging.getLogger(__name__)
_READ_SECONDS = 10.0
_LIVE = timedelta(seconds=30)
_QUIET = timedelta(minutes=10)
_MOST_LEAGUES = 12
_MOST_MINE = 200
_AT_ONCE = 4

router = APIRouter(
    prefix="/api/v1/nfl",
    tags=["nfl"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class PlayoffStarOut(DomainModel):
    player_id: str
    name: str
    position: str
    team: str
    points: float


class PlayoffGameOut(DomainModel):
    away: str
    home: str
    conference: str | None
    """``None``: the Super Bowl."""
    kickoff: datetime | None
    state: Literal["before", "on", "over", "postponed", "canceled"]
    channel: str | None
    away_score: int | None
    home_score: int | None
    time: str | None
    winner: str | None
    players: list[PlayoffStarOut]


class PlayoffRoundOut(DomainModel):
    name: str
    games: list[PlayoffGameOut]
    to_be_decided: int
    """Games of this round whose clubs aren't known yet."""


class NflPlayoffsOut(DomainModel):
    season: int
    status: Literal["waiting", "open", "over"]
    champion: str | None
    week_off: list[str]
    """The clubs that skip the first round."""
    rounds: list[PlayoffRoundOut]
    current: int
    """The place in ``rounds`` of the round being played or next."""


@dataclass
class _Kept:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    reads: dict[str, tuple[datetime, Any]] = field(default_factory=dict)


def _kept(app: FastAPI) -> _Kept:
    found: _Kept | None = getattr(app.state, "nfl_playoffs", None)
    if found is None:
        found = app.state.nfl_playoffs = _Kept()
    return found


async def _read(
    app: FastAPI, key: str, now: datetime, age: timedelta, ask: Callable[[], Awaitable[Any]]
) -> Any:
    """One read of a feed, used again for ``age``. A round with nothing yet is ``[]``."""
    kept = _kept(app)
    async with kept.lock:
        found = kept.reads.get(key)
        if found is not None and now - found[0] < age:
            return found[1]
        try:
            async with asyncio.timeout(_READ_SECONDS):
                raw = await ask()
        except NotFoundError:
            raw = []
        kept.reads[key] = (now, raw)
        return raw


def _current(rounds: list[PlayoffRoundOut]) -> int:
    """The first round not finished, else the last."""
    unfinished = (
        n for n, r in enumerate(rounds) if not r.games or any(g.state != "over" for g in r.games)
    )
    return next(unfinished, len(rounds) - 1)


def _live(games: list[NflGame], now: datetime) -> bool:
    return any(
        g.state == "on" or (g.state == "before" and g.kickoff is not None and g.kickoff <= now)
        for g in games
    )


async def _round(app: FastAPI, season: int, week: int, now: datetime) -> list[NflGame]:
    client = app.state.sleeper_client
    key = f"post-scores-{season}-{week}"
    # A round with a game on is asked again soon; the last read says which that is.
    last = _kept(app).reads.get(key)
    age = _LIVE if last is not None and _live(parse_games(last[1], time_of), now) else _QUIET
    raw = await _read(app, key, now, age, partial(client.get_raw_playoff_scores, season, week))
    return parse_games(raw, time_of)


async def _players(
    app: FastAPI, season: int, week: int, scoring: str, live: bool, now: datetime
) -> list[playoff_pool.Scored]:
    client = app.state.sleeper_client
    try:
        raw = await _read(
            app,
            f"post-stats-{season}-{week}",
            now,
            _LIVE if live else _QUIET,
            partial(client.get_raw_playoff_stats, season, week),
        )
    except (AdapterError, TimeoutError):
        return []  # the players are an extra: the bracket stands without them
    return await asyncio.to_thread(playoff_pool.scored, [raw], scoring)


async def _season(app: FastAPI, now: datetime) -> tuple[int, list[NflGame]]:
    """The season whose playoffs are shown and its first round."""
    async with asyncio.timeout(_READ_SECONDS):
        state = obj(await app.state.sleeper_client.get_raw_nfl_state())
    season = int(str(state.get("season")))
    first = await _round(app, season, 1, now)
    if not first and state.get("season_type") == "off":
        season -= 1  # the league's year has turned: last January's stands until August
        first = await _round(app, season, 1, now)
    return season, first


async def _seeds(request: Request, season: int) -> dict[str, list[str]] | None:
    rows = await get_game_lines(request).rows()
    if rows is None:
        return None
    games = await asyncio.to_thread(nfl_bracket.parse, rows, season)
    return nfl_bracket.seeds(games)


def _game(game: NflGame, players: list[playoff_pool.Scored]) -> PlayoffGameOut:
    started = game.state in ("on", "over")
    return PlayoffGameOut(
        away=game.away,
        home=game.home,
        conference=nfl_playoffs.conference(game),
        kickoff=game.kickoff,
        state=game.state,
        channel=game.channel,
        away_score=game.away_score,
        home_score=game.home_score,
        time=game.time,
        winner=nfl_playoffs.winner(game),
        players=[
            PlayoffStarOut.model_validate(s, from_attributes=True)
            for s in (nfl_playoffs.stars(players, game) if started else [])
        ],
    )


async def _rounds(
    request: Request, season: int, first: list[NflGame], scoring: str, now: datetime
) -> NflPlayoffsOut:
    app = request.app
    seeds = await _seeds(request, season)
    rounds: list[PlayoffRoundOut] = []
    named = zip(nfl_playoffs.ROUND_NAMES, nfl_playoffs.GAMES, strict=True)
    for week, (name, count) in enumerate(named, 1):
        games = first if week == 1 else await _round(app, season, week, now)
        games = nfl_playoffs.ordered(games, seeds)
        players = []
        if any(g.state in ("on", "over") for g in games):
            players = await _players(app, season, week, scoring, _live(games, now), now)
        shown = [_game(g, players) for g in games]
        rounds.append(
            PlayoffRoundOut(name=name, games=shown, to_be_decided=max(0, count - len(shown)))
        )
    final = rounds[-1].games
    champion = final[0].winner if final else None
    byes = [t for order in (seeds or {}).values() for t in order[: len(order) - 6]]
    return NflPlayoffsOut(
        season=season,
        status="open" if champion is None else "over",
        champion=champion,
        week_off=byes,
        rounds=rounds,
        current=_current(rounds),
    )


@router.get("/playoffs", response_model=NflPlayoffsOut)
@not_counted(PLAYOFF_POOL)
async def nfl_playoffs_route(request: Request, scoring: Scoring = "ppr") -> NflPlayoffsOut:
    now = get_game_lines(request).now()
    try:
        season, first = await _season(request.app, now)
        if not first:
            return NflPlayoffsOut(
                season=season, status="waiting", champion=None, week_off=[], rounds=[], current=0
            )
        return await _rounds(request, season, first, scoring, now)
    except (AdapterError, TimeoutError, ValueError) as error:
        _LOG.warning("nfl playoffs: %s", type(error).__name__)
        raise HTTPException(503, "Couldn't read the playoff games. Try again.") from None


class PlayoffMineOut(DomainModel):
    name: str
    position: str
    team: str
    leagues: list[str]


class PlayoffMyPlayersOut(DomainModel):
    players: list[PlayoffMineOut]
    failed: bool
    """Some league couldn't be read: the list may miss players."""


Mine = dict[tuple[str, str, str], list[str]]


def _add(mine: Mine, name: str, position: str | None, team: str | None, league: str) -> None:
    if not team or not position:
        return
    leagues = mine.setdefault((name, position, team), [])
    if league not in leagues:
        leagues.append(league)


async def _sleeper_mine(app: FastAPI, username: str, season: int, mine: Mine) -> bool:
    """The players on ``username``'s Sleeper rosters; ``False`` if any league is missing."""
    client = app.state.sleeper_client
    async with asyncio.timeout(_READ_SECONDS):
        user = await client.get_user(username)
        leagues = (await client.get_user_leagues(user.user_id, str(season)))[:_MOST_LEAGUES]
    slot = asyncio.Semaphore(_AT_ONCE)

    async def rosters(league_id: str) -> Any:
        async with slot, asyncio.timeout(_READ_SECONDS):
            return await client.get_raw(f"/league/{league_id}/rosters")

    read = await asyncio.gather(
        *(rosters(one.league_id) for one in leagues), return_exceptions=True
    )
    catalog = listed_players(app)
    whole = bool(catalog) or not leagues
    for league, rows in zip(leagues, read, strict=True):
        if not isinstance(rows, list):
            whole = False
            continue
        for row in map(obj, rows):
            owners = row.get("co_owners")
            if row.get("owner_id") != user.user_id and not (
                isinstance(owners, list) and user.user_id in owners
            ):
                continue
            held = row.get("players")
            for pid in held if isinstance(held, list) else []:
                player = catalog.get(str(pid))
                if player is not None:
                    position = None if player.position is None else str(player.position)
                    _add(mine, player.name, position, player.team, league.name or "Sleeper league")
    return whole


def _espn_mine(request: Request, season: int, mine: Mine) -> None:
    """The players of the ESPN leagues the extension has sent this season."""
    store = get_lineup_store_of(request.app)
    caller = _caller_key(request)
    for league_id in store.ids(caller):
        week = store.get(caller, league_id)
        if week is None or week.season != season:
            continue
        for pid in (*week.mine.active, *week.mine.ir):
            player = week.players.get(pid)
            if player is not None:
                position = None if player.position is None else str(player.position)
                _add(mine, player.name, position, player.team, f"ESPN {week.mine.label}")


@router.get(
    "/playoffs/mine",
    response_model=PlayoffMyPlayersOut,
    dependencies=[Depends(league_place)],
)
@not_counted(PLAYOFF_POOL)
async def nfl_playoffs_mine(
    request: Request,
    username: Annotated[str | None, Query(pattern=r"^[A-Za-z0-9_]{1,40}$")] = None,
) -> PlayoffMyPlayersOut:
    """The players on the caller's own rosters, from the leagues this browser follows."""
    now = get_game_lines(request).now()
    mine: Mine = {}
    whole = True
    try:
        season, _ = await _season(request.app, now)
        if username:
            try:
                whole = await _sleeper_mine(request.app, username, season, mine)
            except (AdapterError, TimeoutError):
                whole = False
        _espn_mine(request, season, mine)
    except (AdapterError, TimeoutError, ValueError) as error:
        _LOG.warning("nfl playoffs mine: %s", type(error).__name__)
        raise HTTPException(503, "Couldn't read your players. Try again.") from None
    return PlayoffMyPlayersOut(
        players=[
            PlayoffMineOut(name=name, position=position, team=team, leagues=leagues)
            for (name, position, team), leagues in list(mine.items())[:_MOST_MINE]
        ],
        failed=not whole,
    )
