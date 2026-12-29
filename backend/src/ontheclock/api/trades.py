"""Trade analyzer (docs/TRADES.md). Read-only: it never proposes or sends a trade.

* ``GET /api/v1/{sleeper|espn}/leagues/{league_id}/trade-league``: every team's roster,
  with each player's expected points over the weeks left, for the page's pickers.
  Sleeper is read by the server (``?user=`` marks the person's own team); ESPN is the
  league the extension last sent (the same snapshot as the waiver helper's, kept in
  memory).
  Once a Sleeper league's season is over, its rosters as they ended with each player's
  points of the season, and ``over``: the analyzer and the ideas stay closed (#2497).
* ``POST /api/v1/{sleeper|espn}/leagues/{league_id}/trade-analysis``: for a swap of
  players between two teams, each side's value over the rest of the regular season:
  the change in its best-lineup points plus a quarter of the players' expected points
  added up (the blend measured best on real trades, docs/TRADES.md), with both parts.
* ``POST /api/v1/{sleeper|espn}/leagues/{league_id}/trade-ideas``: the trades worth
  offering for one team (:mod:`ontheclock.trades.finder`; on ESPN leagues,
  :mod:`ontheclock.trades.espn_finder`). Nothing is sent.
* ``GET|PUT /api/v1/{sleeper|espn}/leagues/{league_id}/trade-offers`` and ``DELETE
  .../trade-offers/{id}``: what the person says they offered or turned down
  (:mod:`ontheclock.trades.offers`), for signed-in accounts on a server with a data key.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Collection, Hashable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Annotated, Any, Literal
from weakref import WeakValueDictionary

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request
from pydantic import Field, model_validator

from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api.espn_finished import EspnFinished, espn_finished
from ontheclock.api.listed import listed_players, read_players, with_defenders, with_names
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.turns import places_of
from ontheclock.api.waivers import (
    OMITTED,
    WEEK_ONE,
    _caller_account,
    _caller_key,
    before_week_one,
    current_league,
    espn_notes,
    get_espn_store_of,
    get_game_lines,
    get_waivers,
    last_read_of,
    league_place,
    news_notes,
    no_espn_read,
)
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import DomainModel
from ontheclock.features import STAND_IN, feature_on
from ontheclock.league_copies import Kind, restored
from ontheclock.trades.analysis import (
    MAX_TRADE_PLAYERS,
    SideResult,
    TradeError,
    TradeResult,
    analyze_trade,
    shown,
)
from ontheclock.trades.espn import espn_trade_league as as_trade_league
from ontheclock.trades.espn_finder import (
    UNMATCHED,
    espn_finder_league,
    espn_ideas,
    match_players,
    scoring_of,
)
from ontheclock.trades.finder import Idea, blocked, find_trades, hidden, unavailable
from ontheclock.trades.keeping import KeepingTradeLeague
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.offers import (
    YAHOO,
    Marked,
    Offer,
    OfferStore,
    Status,
)
from ontheclock.trades.points import PlayerPoints
from ontheclock.trades.sleeper import TRADES_OFF, Finished, TradeService
from ontheclock.trades.store import get_trade_store_of
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.player_list import NONE_PLAYED, Played, played_totals
from ontheclock.waivers.rules import IDP_SLOTS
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
    unrated: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra={"x-omitted": True}
    )
    """A player we have no numbers for in a league that starts individual defenders: the
    pages say so instead of showing 0 (issue #1538)."""
    season_points: float | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """A finished league's: what he scored over the season in its scoring (``None``: not
    known). ``ros_points`` is 0 then."""


class TradeTeamOut(DomainModel):
    team_id: str
    label: str
    mine: bool
    record: str
    points_for: float = Field(default=0.0, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """Points scored so far: what Standings breaks equal records by."""
    players: list[TradePlayerOut]
    """Best expected points first; injured-reserve players last."""
    reserve: list[str]
    """Ids of the players in an injured-reserve or taxi slot."""
    tendency: str | None = None
    """"More likely to trade" or "Less likely to trade" (the likeliest and least likely third
    of the league by trades and moves so far), else ``None``. Not a chance of yes."""


class TradeLeagueOut(DomainModel):
    week: int
    weeks_counted: int
    teams: list[TradeTeamOut]
    projections_at: datetime | None
    weekly_source: str = "sleeper"
    """As for waiver advice: where this week's numbers came from."""
    max_players: int = MAX_TRADE_PLAYERS
    deadline_at: datetime | None = None
    """When trades close (ESPN, Yahoo); ``None``: no deadline or not known."""
    deadline_week: int | None = None
    """Trades close after this week's last game (Sleeper)."""
    trades_off: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED)
    """The league has trades switched off now (Sleeper): the page says so, and offers no
    ideas."""
    keeps_players: bool = False
    """The league keeps players from year to year: the numbers count this season only."""
    notes: list[str] = Field(
        default_factory=list, exclude_if=lambda v: not v, json_schema_extra=OMITTED
    )
    """What to know about the numbers before going by them: no injury news, or an older read."""
    over: str | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The season is over, in the server's words: the rosters are as they ended, and the
    analyzer and the ideas stay closed."""


class TradeRequest(DomainModel):
    team_a: Annotated[str, Field(pattern=r"^\d{1,4}$")]
    team_b: Annotated[str, Field(pattern=r"^\d{1,4}$")]
    a_gives: Annotated[list[Annotated[str, Field(max_length=40)]], Field(max_length=20)]
    b_gives: Annotated[list[Annotated[str, Field(max_length=40)]], Field(max_length=20)]


class StartOut(DomainModel):
    """A player whose starts change with the trade."""

    player: TradePlayerOut
    before: float
    """Share of the weeks counted (0 to 1) he is in the team's best lineup before the trade."""
    after: float


class WeekOut(DomainModel):
    week: int
    change: float
    """The week's change in best-lineup points, scaled like ``lineupDelta`` (the weeks
    add up to it, within rounding)."""
    bye: list[str]
    """Names of players in the trade whose team is on a bye that week."""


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
    """The side's number: the change in its best lineup's projected points, scaled
    (equal to ``lineupDelta``)."""
    starts: list[StartOut]
    """Who starts more or less: players whose share of the weeks counted in the best
    lineup changes by 0.1 or more, biggest change first."""
    weekly: list[WeekOut]
    """The lineup change in each week counted."""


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
    byes_known: bool
    """Whether the schedule's byes are in the numbers (false: only next week's bye is
    known, or none)."""


def _player(points: PlayerPoints, player_id: str) -> TradePlayerOut:
    known: LivePlayer | None = points.league.players.get(player_id)
    return TradePlayerOut(
        player_id=player_id,
        name=player_id if known is None else known.name,
        position=None if known is None or known.position is None else known.position.value,
        team=None if known is None else known.team,
        injury=None if known is None else known.injury,
        ros_points=round(points.of(player_id), 1),
        unrated=_unrated(points.league, player_id),
    )


def trades_off(league: TradeLeague) -> bool:
    """Whether the league has trades switched off now."""
    return league.deadline_week == TRADES_OFF


def _unrated(league: TradeLeague, player_id: str) -> bool:
    """ESPN sends its own numbers for defenders, so there they are among ``players``. Someone
    this week's projections leave out (a bye) but the season's hold is rated too."""
    return (
        player_id not in league.players
        and league.unseated.get(player_id) is None
        and not IDP_SLOTS.isdisjoint(league.seats)
    )


def _for_a_trade(notes: list[str]) -> list[str]:
    """The Lineup page's notes, for players of both sides and no kickoff."""
    return [
        note.replace("Check your players", "Check the players").replace(
            "before kickoff", "before you trade"
        )
        for note in notes
    ]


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
                points_for=team.points_for,
                players=[_player(points, p) for p in ordered],
                reserve=sorted(away),
                tendency=league.tendency.get(team.team_id),
            )
        )
    return TradeLeagueOut(
        week=league.week,
        weeks_counted=points.window(),
        teams=teams,
        projections_at=league.projections_at,
        weekly_source=league.weekly_source,
        deadline_at=league.deadline_at,
        deadline_week=None if trades_off(league) else league.deadline_week,
        trades_off=trades_off(league),
        keeps_players=isinstance(league, KeepingTradeLeague),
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
            starts=[
                StartOut(player=_player(points, t.player_id), before=t.before, after=t.after)
                for t in sorted(s.starts, key=lambda t: (-abs(t.after - t.before), t.player_id))
            ],
            weekly=[
                WeekOut(
                    week=week,
                    change=round(shown(change), 2),
                    bye=_on_bye(league, week, (*s.gives, *s.gets)),
                )
                for week, change in zip(points.weeks, s.weekly, strict=False)
            ],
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
        byes_known=byes_known(league),
    )


def byes_known(league: TradeLeague) -> bool:
    """Whether the season's schedule was read, so every bye is in the numbers."""
    return any(p.bye_week is not None for p in league.players.values())


def _on_bye(league: TradeLeague, week: int, players: Collection[str]) -> list[str]:
    return [
        known.name
        for p in players
        if (known := league.players.get(p)) is not None and known.bye_week == week
    ]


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
@counts_as(Feature.TRADES)
async def sleeper_trade_league(
    request: Request,
    league_id: SleeperId,
    service: Annotated[TradeService, Depends(get_trades)],
    user: SleeperUser | None = None,
) -> TradeLeagueOut:
    try:
        return await open_trade_league(request, league_id, service, user)
    except HTTPException as refused:
        if refused.status_code != 409:
            raise
        finished = await service.finished(league_id, user)
        if finished is None:
            raise
    from ontheclock.api.player import _sleeper_stats  # player reads lineup, which reads this

    season, stats, *_ = await _sleeper_stats(service.waivers, league_id)
    totals = {} if season is None or stats is None else played_totals(stats, 1)
    known = await read_players(request.app)
    return await asyncio.to_thread(finished_out, finished, known, totals)


def finished_out(
    finished: Finished, known: Mapping[str, SleeperPlayer], totals: Mapping[str, Played]
) -> TradeLeagueOut:
    """A finished league's teams, each with the season's scorers first."""

    def player(player_id: str) -> TradePlayerOut:
        entry, played = known.get(player_id), totals.get(player_id)
        position = None if entry is None or entry.position is None else entry.position.value
        return TradePlayerOut(
            player_id=player_id,
            name=(None if entry is None else entry.name) or player_id,
            position=position,
            team=None if entry is None else entry.team,
            injury=None,
            ros_points=0.0,
            season_points=None if played is None else round(played.points, 1),
        )

    teams = []
    for team in finished.teams:
        ordered = sorted(
            team.players, key=lambda p: (p not in totals, -totals.get(p, NONE_PLAYED).points, p)
        )
        teams.append(
            TradeTeamOut(
                team_id=team.team_id,
                label=team.label,
                mine=team.mine,
                record=team.record,
                points_for=team.points_for,
                players=[player(p) for p in ordered],
                reserve=sorted(set(team.reserve)),
            )
        )
    return TradeLeagueOut(
        week=finished.final_week,
        weeks_counted=0,
        teams=teams,
        projections_at=None,
        over=finished.over,
    )


async def open_trade_league(
    request: Request, league_id: str, service: TradeService, user: str | None
) -> TradeLeagueOut:
    """The teams of a league still being played, with what each player is expected to do."""
    league = await _sleeper_league(service, league_id, user, owner=feature_on(request, STAND_IN))
    out = await asyncio.to_thread(league_out, league)
    if notes := news_notes(service.waivers, league.season, league.week):
        out = out.model_copy(update={"notes": _for_a_trade(notes)})
    out = await _with_defender_places(request, league, out)
    return with_names(out, listed_players(request.app))


@router.post(
    "/sleeper/leagues/{league_id}/trade-analysis",
    response_model=TradeAnalysisOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.TRADES)
async def sleeper_trade_analysis(
    request: Request,
    league_id: SleeperId,
    body: TradeRequest,
    service: Annotated[TradeService, Depends(get_trades)],
) -> TradeAnalysisOut:
    league = await _sleeper_league(service, league_id, None, owner=feature_on(request, STAND_IN))
    out = await _analyze(request.app, league, body)
    out = await _with_defender_places(request, league, out)
    return with_names(out, listed_players(request.app))


async def _with_defender_places[T](request: Request, league: TradeLeague, out: T) -> T:
    """Sleeper says where each defender plays, in a league that starts some."""
    if IDP_SLOTS.isdisjoint(league.seats):
        return out
    found = await get_waivers(request).defenders(str(league.season), league.week)
    return with_defenders(out, found)


# ----------------------------------------------------------------- trade ideas

IDEAS_KEPT = 64


class TradeIdeasRequest(DomainModel):
    team: Annotated[str, Field(pattern=r"^\d{1,4}$")]
    get: Annotated[str, Field(min_length=1, max_length=40)] | None = None
    """Only offers that get this player (he is on another team)."""
    give: Annotated[str, Field(min_length=1, max_length=40)] | None = None
    """Only offers that give this player (he is on the person's team)."""
    wants: Literal["QB", "RB", "WR", "TE"] | None = None
    """Only offers that bring a starter at this position."""
    keep: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=40)]], Field(max_length=5)
    ] = Field(default_factory=list)
    """Players of the person's team no offer may give away."""

    @model_validator(mode="after")
    def _one_player(self) -> TradeIdeasRequest:
        if self.get is not None and self.give is not None:
            raise ValueError("name a player to get or to give, not both")
        return self


NO_MATCH = (
    "That player couldn't be matched to Sleeper's player list, so no offers can be worked "
    "out for him."
)


def _named_finder(
    find: Any,
    get: str | None,
    give: str | None,
    wants: str | None = None,
    keep: Collection[str] = (),
) -> Any:
    """``find`` asked for one named player, a position or players to keep; asked for
    nothing, ``find`` itself (so nothing changes)."""
    asked: dict[str, Any] = {}
    if get is not None:
        asked["get"] = get
    if give is not None:
        asked["give"] = give
    if wants is not None:
        asked["wants"] = Position(wants)
    if keep:
        asked["keep"] = frozenset(keep)
    return partial(find, **asked) if asked else find


def _asked(body: TradeIdeasRequest) -> tuple[str | None, str | None, str | None, tuple[str, ...]]:
    """What was asked for, as the kept ideas are told apart."""
    return body.get, body.give, body.wants, tuple(sorted(set(body.keep)))


def _check_named(league: TradeLeague, body: TradeIdeasRequest) -> None:
    """422 unless the named player is where he has to be: on another team to get him, on
    the person's own to give him."""
    if body.get is None and body.give is None:
        return
    me = league.team(body.team)
    if me is None:
        raise HTTPException(status_code=422, detail="that team is not in the league")
    mine = {*me.players, *me.reserve}
    if body.give is not None and body.give not in mine:
        raise HTTPException(status_code=422, detail="that player is not on your team")
    if body.get is not None:
        theirs = {p for t in league.teams if t is not me for p in (*t.players, *t.reserve)}
        if body.get not in theirs:
            raise HTTPException(status_code=422, detail="that player is not on another team")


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
    tendency: str | None = None
    """The other team's label, as on :class:`TradeTeamOut`."""


class OfferOut(DomainModel):
    """An idea the person marked (:mod:`ontheclock.trades.offers`)."""

    id: str
    team_id: str
    label: str
    gives: list[TradePlayerOut]
    gets: list[TradePlayerOut]
    week: int
    your_weekly: float
    their_weekly: float
    status: Status
    at: datetime


class OffersOut(DomainModel):
    available: bool = False
    """The page may show the offer buttons: a signed-in account on a server that keeps
    them (it has a data key)."""
    offers: list[OfferOut] = Field(default_factory=list)


class OfferIn(DomainModel):
    team_id: Annotated[str, Field(pattern=r"^\d{1,4}$")]
    label: Annotated[str, Field(max_length=60)]
    gives: Annotated[list[Annotated[str, Field(max_length=40)]], Field(max_length=10)]
    gets: Annotated[list[Annotated[str, Field(max_length=40)]], Field(max_length=10)]
    week: Annotated[int, Field(ge=1, le=30)]
    your_weekly: Annotated[float, Field(ge=-1000, le=1000)]
    their_weekly: Annotated[float, Field(ge=-1000, le=1000)]
    status: Status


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
    offers: OffersOut = Field(default_factory=OffersOut)
    """What the person marked in this league."""


def _offer_player(points: PlayerPoints, player_id: str, offer: Offer) -> TradePlayerOut:
    """The player as the league has him; a player it no longer holds keeps the name and
    position saved with the mark."""
    saved = offer.names.get(player_id)
    if player_id in points.league.players or saved is None:
        return _player(points, player_id)
    return TradePlayerOut(
        player_id=player_id,
        name=saved[0],
        position=saved[1],
        team=None,
        injury=None,
        ros_points=0.0,
    )


def _offer_team(teams: Mapping[str, str], offer: Offer) -> str:
    """The team as it was named when the offer was marked; one kept without a name goes by
    the league's."""
    plain = f"Team {offer.team_id}"
    return teams.get(offer.team_id, plain) if offer.label in ("", plain) else offer.label


def offers_out(league: TradeLeague, found: list[Offer]) -> list[OfferOut]:
    points = PlayerPoints(league)
    teams = {t.team_id: t.label for t in league.teams}
    return [
        OfferOut(
            id=o.idea,
            team_id=o.team_id,
            label=_offer_team(teams, o),
            gives=[_offer_player(points, p, o) for p in o.gives],
            gets=[_offer_player(points, p, o) for p in o.gets],
            week=o.week,
            your_weekly=o.yours,
            their_weekly=o.theirs,
            status=o.status,
            at=o.at,
        )
        for o in found
    ]


SWITCHED_OFF = "Your league has trades switched off."


def ideas_out(
    league: TradeLeague,
    ideas: list[Idea],
    why: str | None,
    offers: OffersOut | None = None,
) -> TradeIdeasOut:
    """``why``: why there can be no ideas, or ``None``."""
    points = PlayerPoints(league)
    return TradeIdeasOut(
        week=league.week,
        weeks_counted=points.window(),
        hidden=hidden(league),
        unavailable=SWITCHED_OFF if why is not None and trades_off(league) else why,
        ideas=[
            TradeIdeaOut(
                team_id=i.team_id,
                label=i.label,
                gives=[_player(points, p) for p in i.gives],
                gets=[_player(points, p) for p in i.gets],
                drops=[_player(points, p) for p in i.sides[0].dropped],
                your_weekly=round(shown(i.mine_per_week), 1),
                their_weekly=round(shown(i.theirs_per_week), 1),
                tendency=league.tendency.get(i.team_id),
            )
            for i in ideas
        ],
        projections_at=league.projections_at,
        offers=offers or OffersOut(),
    )


def _kept_ideas(app: FastAPI) -> OrderedDict[Hashable, list[Idea]]:
    kept: OrderedDict[Hashable, list[Idea]] | None = getattr(app.state, "trade_ideas", None)
    if kept is None:
        kept = app.state.trade_ideas = OrderedDict()
    return kept


def forget_ideas(app: FastAPI, caller: str) -> int:
    """Drop the ideas kept for an account's ESPN leagues (their key starts with it) and
    Yahoo leagues (:func:`private_ideas`)."""
    kept = _kept_ideas(app)
    mine = [
        key
        for key in list(kept)  # a copy: pages add to it while this runs in a thread
        if isinstance(key, tuple)
        and (
            key[0] == caller
            or (
                isinstance(key[0], tuple)
                and isinstance(key[0][0], tuple)
                and key[0][0][0] == caller
            )
        )
    ]
    for key in mine:
        kept.pop(key, None)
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


def _ideas_key(league_id: Hashable, team: str, league: TradeLeague) -> Hashable:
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
@counts_as(Feature.TRADES)
async def sleeper_trade_ideas(
    request: Request,
    league_id: SleeperId,
    body: TradeIdeasRequest,
    service: Annotated[TradeService, Depends(get_trades)],
) -> TradeIdeasOut:
    # Only while the league is read: the search below has turns of its own.
    async with places_of(request.app).place(_caller_key(request)):
        league = await _sleeper_league(
            service, league_id, None, owner=feature_on(request, STAND_IN)
        )
    return await _ideas_in(
        request,
        league,
        body,
        league_id,
        lambda: _marks(request, "sleeper", league_id, league, body.team),
    )


async def _ideas_in(
    request: Request,
    league: TradeLeague,
    body: TradeIdeasRequest,
    kept_as: Hashable,
    marked: Callable[[], Awaitable[_Marks]],
) -> TradeIdeasOut:
    """The ideas for a league the server read itself. ``kept_as``: what its worked-out
    ideas are kept by, with everything that changes them."""
    app = request.app
    if league.team(body.team) is None:
        raise HTTPException(status_code=422, detail="that team is not in the league")
    _check_named(league, body)
    marks = await marked()
    if (why := unavailable(league)) is not None:
        return ideas_out(league, [], why, marks.view)
    key = (_ideas_key(kept_as, body.team, league), marks.blocked, *_asked(body))
    named = _named_finder(find_trades, body.get, body.give, body.wants, body.keep)
    named = None if named is find_trades else named
    async with _account_lock(app, _caller_key(request)):
        ideas = await _worked_out(app, key, league, body.team, find=_worked_with(marks, named))
    return await asyncio.to_thread(ideas_out, league, ideas, None, marks.view)


async def private_ideas(
    request: Request, league: TradeLeague, body: TradeIdeasRequest, league_id: str
) -> TradeIdeasOut:
    """Ideas for a league read with the caller's own sign-in (Yahoo): kept for the caller
    alone, like the marks (:func:`mark_private`)."""
    return await _ideas_in(
        request,
        league,
        body,
        (_caller_key(request), league_id),
        lambda: _marks(request, YAHOO, league_id, league, body.team),
    )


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


# ------------------------------------------------------------------ offers (issue #780)

Platform = Literal["sleeper", "espn"]


def get_offers_of(app: FastAPI) -> OfferStore:
    store: OfferStore | None = getattr(app.state, "trade_offers", None)
    if store is None:
        store = app.state.trade_offers = OfferStore(None)
    return store


@dataclass(frozen=True)
class _Marks:
    """What the person marked in one league, for this request."""

    view: OffersOut
    blocked: frozenset[Marked]
    """Ideas the finder must skip."""


NO_MARKS = _Marks(OffersOut(), frozenset())


def _offer_target(
    request: Request, platform: str, league_id: str
) -> tuple[OfferStore, str, str] | None:
    """The store, account and league tag when this caller may keep offers: a signed-in
    account on a server with a data key. ``None`` otherwise."""
    store = get_offers_of(request.app)
    account = _caller_account(request)
    if account is None or not store.enabled:
        return None
    return store, _caller_key(request), store.league_tag(platform, league_id)


def rosters_of(
    league: TradeLeague, me: TradeTeam
) -> tuple[tuple[str, ...], dict[str, tuple[str, ...]]]:
    """Everyone on the person's team, and on each other team, reserve included."""
    others = {t.team_id: (*t.players, *t.reserve) for t in league.teams if t is not me}
    return (*me.players, *me.reserve), others


async def _marks(
    request: Request, platform: str, league_id: str, league: TradeLeague, team: str
) -> _Marks:
    """The person's marked ideas in this league. An ``offered`` idea the rosters now show
    as done becomes ``accepted`` first."""
    target = _offer_target(request, platform, league_id)
    me = league.team(team)
    if target is None or me is None:
        return NO_MARKS
    store, account, tag = target

    def work() -> _Marks:
        mine, others = rosters_of(league, me)
        store.settle(account, tag, mine, others)
        found = store.offers(account, tag)
        view = OffersOut(available=True, offers=offers_out(league, found))
        return _Marks(view, store.blocked(account, tag))

    return await asyncio.to_thread(work)


def _worked_with(
    marks: _Marks, find: Callable[..., list[Idea]] | None
) -> Callable[..., list[Idea]] | None:
    """The finder to run: as it is, or told to skip what the person marked."""
    if not marks.blocked:
        return find
    return partial(find or find_trades, exclude=marks.blocked)


@router.get("/{platform}/leagues/{league_id}/trade-offers", response_model=OffersOut)
@counts_as(Feature.TRADES)
async def trade_offers(
    request: Request,
    platform: Platform,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    team: Annotated[str, Query(pattern=r"^\d{1,4}$")],
    service: Annotated[TradeService, Depends(get_trades)],
) -> OffersOut:
    """What the person marked in this league, newest first."""
    if _offer_target(request, platform, league_id) is None:
        return OffersOut()
    league = await _league_of(request, platform, league_id, service)
    return (await _marks(request, platform, league_id, league, team)).view


async def _league_of(
    request: Request, platform: Platform, league_id: str, service: TradeService
) -> TradeLeague:
    """The league as the page reads it. A Sleeper read waits for its place first, so that
    one account can't keep the league pages busy for everyone."""
    if platform == "espn":
        return await _kept(request, league_id)
    async with places_of(request.app).place(_caller_key(request)):
        return await _sleeper_league(service, league_id, None, owner=feature_on(request, STAND_IN))


@router.put("/{platform}/leagues/{league_id}/trade-offers", response_model=OfferIn)
@counts_as(Feature.TRADES)
async def mark_trade_offer(
    request: Request,
    platform: Platform,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    body: OfferIn,
    service: Annotated[TradeService, Depends(get_trades)],
) -> OfferIn:
    """Say what happened to an idea (``offered``, ``accepted``, ``refused`` or
    ``not_interested``). The same players on both sides replace the earlier mark."""
    target = _may_mark(request, platform, league_id, body)
    names = await _names_of(request, platform, league_id, service, [*body.gives, *body.gets])
    await _save(request, target, body, label=body.label, names=names)
    return body


def _may_mark(
    request: Request, platform: str, league_id: str, body: OfferIn
) -> tuple[OfferStore, str, str]:
    target = _offer_target(request, platform, league_id)
    if target is None:
        raise HTTPException(status_code=403, detail=NO_OFFERS)
    if not body.gives and not body.gets:
        raise HTTPException(status_code=422, detail="name at least one player")
    return target


async def _save(
    request: Request,
    target: tuple[OfferStore, str, str],
    body: OfferIn,
    *,
    label: str,
    names: dict[str, tuple[str, str | None]],
    platform: str = "",
) -> None:
    store, account, tag = target
    await asyncio.to_thread(
        lambda: store.mark(
            account,
            tag,
            team_id=body.team_id,
            label=label,
            gives=body.gives,
            gets=body.gets,
            week=body.week,
            yours=body.your_weekly,
            theirs=body.their_weekly,
            status=body.status,
            names=names,
            platform=platform,
        )
    )
    # A request let in just before the account was deleted must not leave a mark.
    await forget_if_deleted(request.app, _caller_account(request))


async def mark_private(request: Request, league_id: str, body: OfferIn) -> OfferIn:
    """The same in a league read with the caller's own sign-in (Yahoo). What is kept is
    what the person said: the players' ids, the team's number and our own points. The
    league's words, its team names, are left out and read again when the mark is shown."""
    target = _may_mark(request, YAHOO, league_id, body)
    await _save(request, target, body, label="", names={}, platform=YAHOO)
    return body


async def private_offers(
    request: Request, league_id: str, league: TradeLeague, team: str
) -> OffersOut:
    return (await _marks(request, YAHOO, league_id, league, team)).view


def count_private_offers(request: Request) -> int:
    """How many marks the caller has in Yahoo leagues."""
    return get_offers_of(request.app).count_platform(_caller_key(request), YAHOO)


def forget_private_offers(request: Request) -> int:
    """Remove every mark the caller made in a Yahoo league."""
    return get_offers_of(request.app).delete_platform(_caller_key(request), YAHOO)


async def _names_of(
    request: Request,
    platform: Platform,
    league_id: str,
    service: TradeService,
    players: list[str],
) -> dict[str, tuple[str, str | None]]:
    """Name and position of these players from the league the server holds (never from
    the request), kept with the mark for the day the league no longer lists them. Empty
    when the league can't be read now."""
    try:
        league = await _league_of(request, platform, league_id, service)
    except HTTPException:
        return {}
    named: dict[str, tuple[str, str | None]] = {}
    for p in players:
        if (known := league.players.get(p)) is not None:
            named[p] = (known.name, None if known.position is None else known.position.value)
    return named


@router.delete("/{platform}/leagues/{league_id}/trade-offers/{idea}", status_code=204)
@counts_as(Feature.TRADES)
async def undo_trade_offer(
    request: Request,
    platform: Platform,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    idea: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
) -> None:
    """Take a mark back: the idea can be shown again."""
    await undo_mark(request, platform, league_id, idea)


async def undo_mark(request: Request, platform: str, league_id: str, idea: str) -> None:
    target = _offer_target(request, platform, league_id)
    if target is None:
        raise HTTPException(status_code=403, detail=NO_OFFERS)
    store, account, tag = target
    await asyncio.to_thread(store.undo, account, tag, idea)


NO_OFFERS = "Offers are kept for signed-in accounts only."


# ----------------------------------------------------------------------------- ESPN

EspnId = Annotated[str, Path(pattern=r"^\d{1,12}$")]


async def _kept(request: Request, league_id: str, *, rosters: bool = False) -> TradeLeague:
    # Today's injury news. A league read in an earlier week is still shown: rosters and
    # values over the weeks left are not last week's moves.
    # ``rosters``: who is on which team outlives the season; a trade doesn't.
    if rosters:
        await last_read_of(request, league_id)
    else:
        await current_league(request, league_id, this_week_only=False)
    league = get_trade_store_of(request.app).get(_caller_key(request), league_id)
    if league is None:
        if await before_week_one(request, league_id):
            raise HTTPException(status_code=409, detail=WEEK_ONE)
        raise await no_espn_read(request, league_id)
    return league


@router.get(
    "/espn/leagues/{league_id}/trade-league",
    response_model=TradeLeagueOut,
    dependencies=[restored(Kind.WAIVERS, Kind.HISTORY, Kind.RULES)],
)
@counts_as(Feature.TRADES)
async def espn_trade_league(
    request: Request,
    league_id: EspnId,
    service: Annotated[TradeService, Depends(get_trades)],
    rosters: bool = False,
) -> TradeLeagueOut:
    """``rosters``: the asker only wants who is on which team, so a finished season's
    teams are given too, as they ended."""
    if rosters and (back := await espn_finished(request, league_id, service.waivers)):
        return await asyncio.to_thread(_espn_finished_out, back)
    league = await _kept(request, league_id, rosters=rosters)
    out = await asyncio.to_thread(league_out, league)
    read = get_espn_store_of(request.app).get(_caller_key(request), league_id)
    notes = [] if read is None else espn_notes(request.app, _caller_key(request), read)
    update: dict[str, Any] = {"notes": _for_a_trade(notes)} if notes else {}
    if read is not None and read.shape is not None and read.shape.keepers:
        update["keeps_players"] = True
    return out.model_copy(update=update) if update else out


def _espn_finished_out(back: EspnFinished) -> TradeLeagueOut:
    """:func:`finished_out`, with the season's points under ESPN's ids."""
    totals = {} if back.stats is None else played_totals(back.stats, 1)
    by_espn = {espn_id: totals[key] for espn_id, key in back.keys.items() if key in totals}
    return finished_out(back.finished, back.players, by_espn)


@router.post(
    "/espn/leagues/{league_id}/trade-analysis",
    response_model=TradeAnalysisOut,
    dependencies=[restored(Kind.WAIVERS)],
)
@counts_as(Feature.TRADES)
async def espn_trade_analysis(
    request: Request, league_id: EspnId, body: TradeRequest
) -> TradeAnalysisOut:
    return await _analyze(request.app, await _kept(request, league_id), body)


NO_SCORING = "Open your league on ESPN with the newest extension first."
NO_PLAYER_LIST = "Sleeper's player list couldn't be read. Try later."


@router.post(
    "/espn/leagues/{league_id}/trade-ideas",
    response_model=TradeIdeasOut,
    dependencies=[restored(Kind.WAIVERS, Kind.HISTORY)],
)
@counts_as(Feature.TRADES)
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
        raise await no_espn_read(request, league_id)
    snapshot = read.snapshot
    lines = get_game_lines(request)
    byes = await lines.byes(snapshot.season)
    games = await lines.week(snapshot.season, snapshot.period)
    # The same numbers as the Trades tab shows (``_keep_for_other_tabs`` in api/waivers.py).
    news, sleeper = read.inputs.statuses, read.inputs.sleeper
    made_of = as_trade_league(snapshot, read.read_at, news, byes, games=games, sleeper=sleeper)
    league = get_trade_store_of(app).labelled(caller, league_id, made_of)
    if league.team(body.team) is None:
        raise HTTPException(status_code=422, detail="that team is not in the league")
    _check_named(league, body)
    scoring = scoring_of(snapshot)
    marks = await _marks(request, "espn", league_id, league, body.team)
    if (why := blocked(league)) is not None or scoring is None:
        return ideas_out(league, [], why or NO_SCORING, marks.view)
    # Kept per account: two people's reads of one ESPN league are not shared.
    key = (
        caller,
        read.read_at,
        # Ideas made on ESPN's numbers alone (Sleeper was down) go once Sleeper's are in.
        bool(sleeper),
        _ideas_key(league_id, body.team, league),
        marks.blocked,
        *_asked(body),
    )
    async with _account_lock(app, caller):
        if (ideas := _kept_ideas(app).get(key)) is None:
            advice = getattr(app.state, "advice", None)
            index = None if advice is None else await advice.players.index()
            if index is None:
                return ideas_out(league, [], NO_PLAYER_LIST, marks.view)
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
            if any(p is not None and p not in matches.ids for p in (body.get, body.give)):
                return ideas_out(league, [], NO_MATCH, marks.view)
            made = espn_finder_league(league, matches, board, adp)
            if (why := unavailable(made.league, made.board)) is not None:
                return ideas_out(league, [], why, marks.view)
            # The marks hold ESPN's ids; the finder works on its own.
            skip = frozenset(
                (
                    frozenset(matches.ids.get(p, UNMATCHED + p) for p in gives),
                    frozenset(matches.ids.get(p, UNMATCHED + p) for p in gets),
                )
                for gives, gets in marks.blocked
            )
            ideas = await _worked_out(
                app,
                key,
                made.league,
                body.team,
                partial(espn_ideas, matches=matches),
                _worked_with(
                    _Marks(marks.view, skip),
                    _named_finder(
                        partial(find_trades, board=made.board, untradeable=made.untradeable),
                        None if body.get is None else matches.ids[body.get],
                        None if body.give is None else matches.ids[body.give],
                        body.wants,
                        [matches.ids.get(p, UNMATCHED + p) for p in body.keep],
                    ),
                ),
            )
    return await asyncio.to_thread(ideas_out, league, ideas, None, marks.view)
