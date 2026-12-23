"""Trade analyzer (docs/TRADES.md). Read-only: it never proposes or sends a trade.

* ``GET /api/v1/{sleeper|espn}/leagues/{league_id}/trade-league``: every team's roster,
  with each player's expected points over the weeks left, for the page's pickers.
  Sleeper is read by the server (``?user=`` marks the person's own team); ESPN is the
  league the extension last sent (the same snapshot as the waiver helper's, kept in
  memory).
* ``POST /api/v1/{sleeper|espn}/leagues/{league_id}/trade-analysis``: for a swap of
  players between two teams, each side's value over the rest of the regular season:
  the change in its best-lineup points plus a quarter of the players' expected points
  added up (the blend measured best on real trades, docs/TRADES.md), with both parts.
* ``POST /api/v1/{sleeper|espn}/leagues/{league_id}/trade-ideas``: the trades worth
  offering for one team (:mod:`ontheclock.trades.finder`; on ESPN leagues,
  :mod:`ontheclock.trades.espn_finder`). Nothing is sent.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterator
from contextlib import contextmanager
from datetime import datetime
from functools import partial
from typing import Annotated
from weakref import WeakValueDictionary

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request
from pydantic import Field

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.security import is_owner, limit_client, require_token
from ontheclock.api.turns import places_of
from ontheclock.api.waivers import (
    _caller_key,
    current_league,
    get_espn_store_of,
    get_game_lines,
    get_waivers,
    league_place,
)
from ontheclock.domain.enums import RosterSlot
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Kind, restored
from ontheclock.trades.analysis import (
    MAX_TRADE_PLAYERS,
    SUM_WEIGHT,
    SideResult,
    TradeError,
    TradeResult,
    analyze_trade,
    shown,
)
from ontheclock.trades.espn import espn_trade_league as as_trade_league
from ontheclock.trades.espn_finder import (
    espn_finder_league,
    espn_ideas,
    match_players,
    scoring_of,
)
from ontheclock.trades.finder import Idea, blocked, find_trades, hidden, unavailable
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.points import PlayerPoints
from ontheclock.trades.sleeper import TradeService
from ontheclock.trades.store import get_trade_store_of
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.service import LeagueNotReadyError, WaiverService

router = APIRouter(
    prefix="/api/v1",
    tags=["trades"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
ANALYSIS_SECONDS = 30.0
"""The longest an analysis may take before the client is told to try again."""
MAX_AT_ONCE = 2
"""Analyses worked out at the same moment."""


class TradePlayerOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    injury: str | None
    ros_points: float
    """Expected points over the weeks counted, if he started every week."""


class TradeTeamOut(DomainModel):
    team_id: str
    label: str
    mine: bool
    record: str
    players: list[TradePlayerOut]
    """Best expected points first; injured-reserve players last."""
    reserve: list[str]
    """Ids of the players in an injured-reserve or taxi slot."""


class TradeLeagueOut(DomainModel):
    week: int
    weeks_counted: int
    teams: list[TradeTeamOut]
    projections_at: datetime | None
    weekly_source: str = "sleeper"
    """As for waiver advice: where this week's numbers came from."""
    max_players: int = MAX_TRADE_PLAYERS
    deadline_at: datetime | None = None
    """When trades close (ESPN); ``None``: no deadline or not known."""
    deadline_week: int | None = None
    """Trades close after this week's last game (Sleeper)."""


class TradeRequest(DomainModel):
    team_a: Annotated[str, Field(pattern=r"^\d{1,4}$")]
    team_b: Annotated[str, Field(pattern=r"^\d{1,4}$")]
    a_gives: Annotated[list[Annotated[str, Field(max_length=40)]], Field(max_length=20)]
    b_gives: Annotated[list[Annotated[str, Field(max_length=40)]], Field(max_length=20)]


class TradeSideOut(DomainModel):
    team_id: str
    label: str
    gives: list[TradePlayerOut]
    gets: list[TradePlayerOut]
    dropped: list[TradePlayerOut]
    """Players this side must drop to fit its roster after the trade."""
    points_given: float
    points_got: float
    """Raw expected points, like each player's ``rosPoints``."""
    points_delta: float
    """The players' expected points added up, gets minus gives, scaled to what past
    trades delivered (``SHOWN_SCALE``), as are ``lineupDelta``, ``value``, the
    confidence's ``gap`` and an idea's weekly changes."""
    lineup_before: float
    lineup_after: float
    """Raw best-lineup points, before and after: their difference is not scaled."""
    lineup_delta: float
    """Change in best-lineup points over the weeks counted, scaled."""
    value: float
    """The side's number: ``lineupDelta`` + ``sumWeight`` x ``pointsDelta``."""


class ConfidenceOut(DomainModel):
    """How often real trades like this one (gap, weeks left, players moved) went the way
    the number says."""

    favoured: str
    """Team id of the side ahead on ``value`` (the first side on an exact tie)."""
    gap: float
    rate: float
    """Share of real trades with a gap like this one, for the weeks left and the players
    in the trade, that went the favoured side's way."""


class TradeAnalysisOut(DomainModel):
    week: int
    weeks_counted: int
    sides: list[TradeSideOut]
    projections_at: datetime | None
    confidence: ConfidenceOut
    sum_weight: float = SUM_WEIGHT


def _player(points: PlayerPoints, player_id: str) -> TradePlayerOut:
    known: LivePlayer | None = points.league.players.get(player_id)
    return TradePlayerOut(
        player_id=player_id,
        name=player_id if known is None else known.name,
        position=None if known is None or known.position is None else known.position.value,
        team=None if known is None else known.team,
        injury=None if known is None else known.injury,
        ros_points=round(points.of(player_id), 1),
    )


def league_out(league: TradeLeague) -> TradeLeagueOut:
    points = PlayerPoints(league)
    teams = []
    for team in league.teams:
        away = set(team.reserve)
        ordered = sorted(team.players, key=lambda p: (p in away, -points.of(p), p))
        teams.append(
            TradeTeamOut(
                team_id=team.team_id,
                label=team.label,
                mine=team.mine,
                record=team.record,
                players=[_player(points, p) for p in ordered],
                reserve=sorted(away),
            )
        )
    return TradeLeagueOut(
        week=league.week,
        weeks_counted=points.window(),
        teams=teams,
        projections_at=league.projections_at,
        weekly_source=league.weekly_source,
        deadline_at=league.deadline_at,
        deadline_week=league.deadline_week,
    )


def analysis_out(league: TradeLeague, result: TradeResult) -> TradeAnalysisOut:
    points = PlayerPoints(league)

    def side(s: SideResult) -> TradeSideOut:
        return TradeSideOut(
            team_id=s.team_id,
            label=s.label,
            gives=[_player(points, p) for p in s.gives],
            gets=[_player(points, p) for p in s.gets],
            dropped=[_player(points, p) for p in s.dropped],
            points_given=round(s.points_given, 1),
            points_got=round(s.points_got, 1),
            points_delta=round(shown(s.points_delta), 1),
            lineup_before=round(s.lineup_before, 1),
            lineup_after=round(s.lineup_after, 1),
            lineup_delta=round(shown(s.lineup_delta), 1),
            value=round(shown(s.value), 1),
        )

    return TradeAnalysisOut(
        week=result.week,
        weeks_counted=result.weeks_counted,
        sides=[side(s) for s in result.sides],
        confidence=ConfidenceOut(
            favoured=result.favoured.team_id,
            gap=round(shown(result.gap), 1),
            rate=result.confidence,
        ),
        projections_at=league.projections_at,
    )


def _slot(app: FastAPI) -> asyncio.Semaphore:
    slot: asyncio.Semaphore | None = getattr(app.state, "trade_slot", None)
    if slot is None:
        slot = asyncio.Semaphore(MAX_AT_ONCE)
        app.state.trade_slot = slot
    return slot


async def _analyze(app: FastAPI, league: TradeLeague, body: TradeRequest) -> TradeAnalysisOut:
    async with _slot(app):
        try:
            result = await asyncio.wait_for(
                asyncio.to_thread(
                    analyze_trade, league, body.team_a, body.team_b, body.a_gives, body.b_gives
                ),
                ANALYSIS_SECONDS,
            )
        except TradeError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except TimeoutError as exc:
            raise HTTPException(status_code=503, detail="The analysis took too long") from exc
    return analysis_out(league, result)


# -------------------------------------------------------------------------- Sleeper

SleeperId = Annotated[str, Path(pattern=r"^\d{1,25}$")]
SleeperUser = Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,40}$")]


def get_trades(request: Request) -> TradeService:
    service: TradeService | None = getattr(request.app.state, "trades", None)
    if service is None:
        waivers: WaiverService = get_waivers(request)
        service = TradeService(waivers, get_game_lines(request))
        request.app.state.trades = service
    return service


@contextmanager
def _sleeper_reads() -> Iterator[None]:
    try:
        yield
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LeagueNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


async def _sleeper_league(
    service: TradeService, league_id: str, user: str | None, *, owner: bool
) -> TradeLeague:
    with _sleeper_reads():
        return await service.league(league_id, user, owner=owner)


@router.get(
    "/sleeper/leagues/{league_id}/trade-league",
    response_model=TradeLeagueOut,
    dependencies=[Depends(league_place)],
)
async def sleeper_trade_league(
    request: Request,
    league_id: SleeperId,
    service: Annotated[TradeService, Depends(get_trades)],
    user: SleeperUser | None = None,
) -> TradeLeagueOut:
    league = await _sleeper_league(service, league_id, user, owner=is_owner(request))
    return await asyncio.to_thread(league_out, league)


@router.post(
    "/sleeper/leagues/{league_id}/trade-analysis",
    response_model=TradeAnalysisOut,
    dependencies=[Depends(league_place)],
)
async def sleeper_trade_analysis(
    request: Request,
    league_id: SleeperId,
    body: TradeRequest,
    service: Annotated[TradeService, Depends(get_trades)],
) -> TradeAnalysisOut:
    league = await _sleeper_league(service, league_id, None, owner=is_owner(request))
    return await _analyze(request.app, league, body)


# ----------------------------------------------------------------- trade ideas

IDEAS_KEPT = 64


class TradeIdeasRequest(DomainModel):
    team: Annotated[str, Field(pattern=r"^\d{1,4}$")]


class TradeIdeaOut(DomainModel):
    team_id: str
    label: str
    gives: list[TradePlayerOut]
    gets: list[TradePlayerOut]
    drops: list[TradePlayerOut]
    """Players the person would have to drop to fit the roster after the trade."""
    your_weekly: float
    """Planned change for the person's team, points a week, by the analyzer's value."""
    their_weekly: float


class TradeIdeasOut(DomainModel):
    week: int
    weeks_counted: int
    hidden: bool
    """The page shows no ideas section at all (keeper or dynasty league, deadline
    passed, season nearly over)."""
    unavailable: str | None
    """Why there are no ideas, when the league can't have them now."""
    ideas: list[TradeIdeaOut]
    projections_at: datetime | None


def ideas_out(league: TradeLeague, ideas: list[Idea], why: str | None) -> TradeIdeasOut:
    """``why``: why there can be no ideas, or ``None``."""
    points = PlayerPoints(league)
    return TradeIdeasOut(
        week=league.week,
        weeks_counted=points.window(),
        hidden=hidden(league),
        unavailable=why,
        ideas=[
            TradeIdeaOut(
                team_id=i.team_id,
                label=i.label,
                gives=[_player(points, p) for p in i.gives],
                gets=[_player(points, p) for p in i.gets],
                drops=[_player(points, p) for p in i.sides[0].dropped],
                your_weekly=round(shown(i.mine_per_week), 1),
                their_weekly=round(shown(i.theirs_per_week), 1),
            )
            for i in ideas
        ],
        projections_at=league.projections_at,
    )


def _kept_ideas(app: FastAPI) -> OrderedDict[Hashable, list[Idea]]:
    kept: OrderedDict[Hashable, list[Idea]] | None = getattr(app.state, "trade_ideas", None)
    if kept is None:
        kept = app.state.trade_ideas = OrderedDict()
    return kept


def forget_ideas(app: FastAPI, caller: str) -> int:
    """Drop the ideas kept for an account's ESPN leagues (their key starts with it)."""
    kept = _kept_ideas(app)
    mine = [key for key in kept if isinstance(key, tuple) and key[0] == caller]
    for key in mine:
        del kept[key]
    return len(mine)


def _account_lock(app: FastAPI, key: str) -> asyncio.Lock:
    """One lock per account while a request holds or waits for it; then it is dropped."""
    locks: WeakValueDictionary[str, asyncio.Lock] | None = getattr(
        app.state, "trade_idea_locks", None
    )
    if locks is None:
        locks = app.state.trade_idea_locks = WeakValueDictionary()
    if (lock := locks.get(key)) is None:
        lock = locks[key] = asyncio.Lock()
    return lock


def _ideas_key(league_id: str, team: str, league: TradeLeague) -> Hashable:
    """What ideas are kept by: they are worked out again when the week, a roster or a
    rostered player's injury tag changes."""
    rostered = sorted({p for t in league.teams for p in t.players})
    return (
        league_id,
        team,
        league.week,
        # Ideas from a stand-in's numbers are the owner's alone.
        league.weekly_source,
        tuple((t.team_id, t.players, t.reserve) for t in league.teams),
        tuple((p, league.players[p].injury) for p in rostered if p in league.players),
    )


@router.post(
    "/sleeper/leagues/{league_id}/trade-ideas",
    response_model=TradeIdeasOut,
)
async def sleeper_trade_ideas(
    request: Request,
    league_id: SleeperId,
    body: TradeIdeasRequest,
    service: Annotated[TradeService, Depends(get_trades)],
) -> TradeIdeasOut:
    app = request.app
    # Only while the league is read: the search below has turns of its own.
    async with places_of(app).place(_caller_key(request)):
        league = await _sleeper_league(service, league_id, None, owner=is_owner(request))
    if league.team(body.team) is None:
        raise HTTPException(status_code=422, detail="that team is not in the league")
    if (why := unavailable(league)) is not None:
        return ideas_out(league, [], why)
    key = _ideas_key(league_id, body.team, league)
    async with _account_lock(app, _caller_key(request)):
        ideas = await _worked_out(app, key, league, body.team)
    return await asyncio.to_thread(ideas_out, league, ideas, None)


async def _worked_out(
    app: FastAPI,
    key: Hashable,
    league: TradeLeague,
    team: str,
    finish: Callable[[list[Idea]], list[Idea]] | None = None,
    find: Callable[..., list[Idea]] | None = None,
) -> list[Idea]:
    """The kept ideas for ``key``, else worked out from ``league``, passed through
    ``finish`` and kept. The caller holds the account's lock."""
    kept = _kept_ideas(app)
    if (ideas := kept.get(key)) is None:
        async with _slot(app):
            # ``until`` ends the thread too: a wait that is given up doesn't.
            until = time.monotonic() + ANALYSIS_SECONDS
            try:
                ideas = await asyncio.wait_for(
                    asyncio.to_thread(find or find_trades, league, team, until=until),
                    ANALYSIS_SECONDS,
                )
            except TimeoutError as exc:
                raise HTTPException(
                    status_code=503, detail="Looking for trades took too long"
                ) from exc
        if finish is not None:
            ideas = finish(ideas)
        kept[key] = ideas
        while len(kept) > IDEAS_KEPT:
            kept.popitem(last=False)
    else:
        kept.move_to_end(key)
    return ideas


# ----------------------------------------------------------------------------- ESPN

EspnId = Annotated[str, Path(pattern=r"^\d{1,12}$")]
NO_ESPN_READ = "No ESPN read of this league yet: open the league on ESPN with the extension."


async def _kept(request: Request, league_id: str) -> TradeLeague:
    # Today's injury news. A league read in an earlier week is still shown: rosters and
    # values over the weeks left are not last week's moves.
    await current_league(request, league_id, this_week_only=False)
    league = get_trade_store_of(request.app).get(_caller_key(request), league_id)
    if league is None:
        raise HTTPException(status_code=404, detail=NO_ESPN_READ)
    return league


@router.get(
    "/espn/leagues/{league_id}/trade-league",
    response_model=TradeLeagueOut,
    dependencies=[restored(Kind.WAIVERS)],
)
async def espn_trade_league(request: Request, league_id: EspnId) -> TradeLeagueOut:
    return await asyncio.to_thread(league_out, await _kept(request, league_id))


@router.post(
    "/espn/leagues/{league_id}/trade-analysis",
    response_model=TradeAnalysisOut,
    dependencies=[restored(Kind.WAIVERS)],
)
async def espn_trade_analysis(
    request: Request, league_id: EspnId, body: TradeRequest
) -> TradeAnalysisOut:
    return await _analyze(request.app, await _kept(request, league_id), body)


NO_SCORING = "Open your league on ESPN with the newest extension first."
NO_PLAYER_LIST = "Sleeper's player list couldn't be read. Try later."


@router.post(
    "/espn/leagues/{league_id}/trade-ideas",
    response_model=TradeIdeasOut,
    dependencies=[restored(Kind.WAIVERS)],
)
async def espn_trade_ideas(
    request: Request,
    league_id: EspnId,
    body: TradeIdeasRequest,
    service: Annotated[TradeService, Depends(get_trades)],
) -> TradeIdeasOut:
    app = request.app
    caller = _caller_key(request)
    await current_league(request, league_id, this_week_only=False)  # today's injury news
    read = get_espn_store_of(app).get(caller, league_id)
    if read is None or read.snapshot is None:
        raise HTTPException(status_code=404, detail=NO_ESPN_READ)
    snapshot = read.snapshot
    byes = await get_game_lines(request).byes(snapshot.season)
    league = as_trade_league(snapshot, read.read_at, read.statuses, byes)
    if league.team(body.team) is None:
        raise HTTPException(status_code=422, detail="that team is not in the league")
    scoring = scoring_of(snapshot)
    if (why := blocked(league)) is not None or scoring is None:
        return ideas_out(league, [], why or NO_SCORING)
    # Kept per account: two people's reads of one ESPN league are not shared.
    key = (caller, read.read_at, _ideas_key(league_id, body.team, league))
    async with _account_lock(app, caller):
        if (ideas := _kept_ideas(app).get(key)) is None:
            advice = getattr(app.state, "advice", None)
            index = None if advice is None else await advice.players.index()
            if index is None:
                return ideas_out(league, [], NO_PLAYER_LIST)
            matches = await asyncio.to_thread(match_players, snapshot, index)
            superflex = sum(s in (RosterSlot.QB, RosterSlot.SUPER_FLEX) for s in league.seats) > 1
            with _sleeper_reads():
                board, adp = await service.board(
                    snapshot.season,
                    snapshot.period,
                    scoring,
                    matches.sleeper,
                    superflex=superflex,
                )
            made = espn_finder_league(league, matches, board, adp)
            if (why := unavailable(made.league, made.board)) is not None:
                return ideas_out(league, [], why)
            ideas = await _worked_out(
                app,
                key,
                made.league,
                body.team,
                partial(espn_ideas, matches=matches),
                partial(find_trades, board=made.board, untradeable=made.untradeable),
            )
    return await asyncio.to_thread(ideas_out, league, ideas, None)
