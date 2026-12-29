"""``GET /api/v1/sleeper/career`` (issue #2224) and ``/espn/career`` (#2537): the caller's
own record over every league and season on Sleeper, and in the ESPN leagues whose games are
saved for their account. The Sleeper name is the one their account follows a league with; only the
operator's key, which is no account, may name one. It is not a page to look anyone up."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from ontheclock.accounts import AccountStore
from ontheclock.adapters.errors import AdapterError, NotFoundError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.playoff_odds import get_champion_store_of
from ontheclock.api.powerrank import get_store_of
from ontheclock.api.security import Caller, limit_client, require_token
from ontheclock.api.sleeper import Client
from ontheclock.api.waivers import _caller_key, get_espn_store_of
from ontheclock.career.espn import Season, my_seasons
from ontheclock.career.read import MOST_LEAGUES, read_more
from ontheclock.career.store import OWNER, CareerStore
from ontheclock.career.summary import totals
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restore_each
from ontheclock.playoffodds.champions import Titled
from ontheclock.rivalry.service import LeagueRivalries
from ontheclock.saved_league import USERNAME, SavedLeagues
from ontheclock.usage.features import PAST_SEASONS, not_counted

router = APIRouter(
    prefix="/api/v1/sleeper",
    tags=["career"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

espn_router = APIRouter(
    prefix="/api/v1/espn",
    tags=["career"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

_locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)


class SeasonRecord(DomainModel):
    season: str
    wins: int
    losses: int
    ties: int


class TakenPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None
    times: int


class CareerTotals(DomainModel):
    seasons: list[SeasonRecord]
    leagues: int
    wins: int
    losses: int
    ties: int
    playoffs: int
    titles: int
    best: str | None
    worst: str | None
    apart: int
    left_out: int
    taken: list[TakenPlayer]


class CareerLeague(DomainModel):
    league_id: str
    season: str
    name: str
    kind: Literal["counted", "apart", "playing", "left_out"]
    wins: int = 0
    losses: int = 0
    ties: int = 0
    points: float = 0.0
    teams: int = 0
    place: int = 0
    points_place: int = 0
    playoffs: bool = False
    title: bool = False


class Career(DomainModel):
    name: str | None
    """``None``: the account has followed no Sleeper league, so there is no name to read."""
    read: int = 0
    total: int = 0
    older: int = 0
    """Leagues past the newest ``total``, which are never read or counted."""
    stopped: bool = False
    """Sleeper stopped answering part way; ask again later."""
    totals: CareerTotals | None = None
    leagues: list[CareerLeague] = Field(default_factory=list)


async def _who(request: Request, named: str | None) -> tuple[int, str | None]:
    """The account (or the operator) and the Sleeper name that is theirs."""
    caller: Caller = request.state.caller
    accounts: AccountStore | None = request.app.state.accounts
    if caller.account is None or accounts is None:
        return OWNER, named
    name = await asyncio.to_thread(SavedLeagues(accounts).sleeper_name, caller.account.id)
    return caller.account.id, name


async def _read(client: SleeperClient, held: dict[str, Any] | None, name: str) -> Any:
    if held is None or str(held.get("username", "")).lower() != name.lower():
        user = await client.get_user(name)
        held = {"username": name, "userId": user.user_id}
    state = obj(await client.get_raw_nfl_state())
    current = str(state.get("league_season") or state.get("season"))
    if not current.isdecimal():
        raise HTTPException(503, "Sleeper isn't answering. Try again.")
    leagues, stopped = await read_more(client, held, current, datetime.now(UTC))
    return held, leagues, stopped


@router.get("/career", response_model=Career)
@not_counted(PAST_SEASONS)
async def career(
    request: Request,
    client: Client,
    username: Annotated[str | None, Query(pattern=USERNAME)] = None,
) -> Career:
    account, name = await _who(request, username)
    if name is None:
        return Career(name=None)
    store: CareerStore = request.app.state.career
    async with _locks[account]:
        held = await asyncio.to_thread(store.get, account)
        try:
            held, leagues, stopped = await _read(client, held, name)
        except NotFoundError:
            raise HTTPException(404, "No Sleeper user by that name.") from None
        except AdapterError:
            raise HTTPException(503, "Sleeper isn't answering. Try again.") from None
        # An account deleted while it was being read keeps nothing.
        accounts: AccountStore | None = request.app.state.accounts
        if account == OWNER or (accounts and accounts.account_by_id(account)):
            await asyncio.to_thread(store.save, account, held)
    records = [
        held["leagues"][str(lg["league_id"])]
        for lg in leagues
        if str(lg["league_id"]) in held["leagues"]
    ]
    return Career(
        name=held["username"],
        read=len(records),
        total=min(len(leagues), MOST_LEAGUES),
        older=max(0, sum(map(len, held.get("lists", {}).values())) - MOST_LEAGUES),
        stopped=stopped,
        totals=CareerTotals.model_validate(totals(records)),
        leagues=[
            CareerLeague.model_validate({k: v for k, v in r.items() if k != "taken"})
            for r in records
        ],
    )


class EspnSeason(DomainModel):
    season: str
    wins: int
    losses: int
    ties: int
    points_per_game: float
    games: int
    champion: bool | None = None
    """``None``: who won that season isn't known."""


class EspnCareerLeague(DomainModel):
    league_id: str
    name: str | None
    left_out: bool
    """Games against managers who have since left the league aren't counted."""
    seasons: list[EspnSeason]


class EspnCareer(DomainModel):
    leagues: list[EspnCareerLeague] = Field(default_factory=list)


@dataclass(frozen=True)
class _Mine:
    """What one league's saved games say about you."""

    league_id: str
    my_team: int
    latest_season: int
    left_out: bool
    seasons: tuple[Season, ...]


def _mine(league_id: str, value: LeagueRivalries) -> _Mine | None:
    if value.my_team is None:
        return None
    seasons = tuple(my_seasons(value.games, value.my_team))
    if not seasons:
        return None
    return _Mine(league_id, value.my_team, value.latest_season, value.left_out > 0, seasons)


async def _espn_mine(request: Request, caller: str) -> list[_Mine]:
    """Your seasons league by league, holding one league's games at a time."""
    store = request.app.state.espn_rivalries

    def look(league_id: str) -> _Mine | None:
        kept = store.get(caller, league_id)
        return None if kept is None else _mine(league_id, kept.value)

    def in_memory() -> dict[str, _Mine]:
        all_of = (_mine(league_id, kept.value) for league_id, kept in store.leagues(caller))
        return {one.league_id: one for one in all_of if one is not None}

    found = in_memory()
    on_file = await restore_each(request, Kind.RIVALRIES, look, name="career", exact=False)
    found = {one.league_id: one for one in on_file} | found | in_memory()
    return [found[league_id] for league_id in sorted(found)]


async def _espn_names(request: Request, caller: str, leagues: list[str]) -> dict[str, str]:
    """Each league's name, from its waivers read or else its history."""
    waivers = get_espn_store_of(request.app)
    histories = get_store_of(request.app)

    def current(league_id: str) -> tuple[str, str] | None:
        kept = waivers.get(caller, league_id)
        if kept is None or kept.shape is None or not kept.shape.name:
            return None
        return league_id, kept.shape.name

    def past(league_id: str) -> tuple[str, str] | None:
        history = histories.get(caller, league_id)
        if history is None or history.name is None:
            return None
        return league_id, history.name

    names: dict[str, str] = {}
    for kind, look, name in (
        (Kind.HISTORY, past, "career-past"),
        (Kind.WAIVERS, current, "career-current"),  # the newer name, so it comes last
    ):
        names |= dict(await restore_each(request, kind, look, name=name, exact=False))
        names |= {one[0]: one[1] for one in map(look, leagues) if one is not None}
    return names


def _titles(champions: list[Titled], my_team: int, latest: int) -> dict[int, bool]:
    """Season -> whether you won it, where that is known. A champion kept without saying
    whose it was is matched by team number only in the newest season, whose numbers are
    the ones ``my_team`` uses."""
    out: dict[int, bool] = {}
    for one in champions:
        if one.mine is not None:
            out[one.season] = one.mine
        elif one.season == latest:
            out[one.season] = one.team == my_team
    return out


@espn_router.get("/career", response_model=EspnCareer)
@not_counted(PAST_SEASONS)
async def espn_career(request: Request) -> EspnCareer:
    """Your seasons in the ESPN leagues whose games are saved for your account. Nothing
    is asked of ESPN, and nobody else's saved copy is read."""
    caller = _caller_key(request)
    mine = await _espn_mine(request, caller)
    names = await _espn_names(request, caller, [one.league_id for one in mine])
    leagues = []
    for one in mine:
        champions = get_champion_store_of(request.app).of_league(caller, one.league_id)
        won = _titles(champions, one.my_team, one.latest_season)
        leagues.append(
            EspnCareerLeague(
                league_id=one.league_id,
                name=names.get(one.league_id),
                left_out=one.left_out,
                seasons=[
                    EspnSeason(
                        season=str(s.season),
                        wins=s.wins,
                        losses=s.losses,
                        ties=s.ties,
                        points_per_game=s.points_per_game,
                        games=s.games,
                        champion=won.get(s.season),
                    )
                    for s in one.seasons
                ],
            )
        )
    return EspnCareer(leagues=leagues)


ROUTERS = (router, espn_router)
