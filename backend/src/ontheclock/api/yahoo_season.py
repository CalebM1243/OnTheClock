"""The League pages for a Yahoo league, read through Yahoo's official API with the
person's own Yahoo sign-in (docs/YAHOO_SEASON.md). Read-only: nothing here, or in the
permission asked for, can change a team.

* ``GET /api/v1/yahoo/account``: whether Yahoo is connected; ``POST .../connect`` starts
  Yahoo's sign-in and ``DELETE`` disconnects. ``GET /auth/yahoo/callback`` is where Yahoo
  sends the browser back to.
* ``GET /api/v1/yahoo/leagues``: the person's football leagues.
* ``/api/v1/yahoo/leagues/{league_id}/...``: the answers the Sleeper routes give, worked
  out by the same code, from the Yahoo league put into Sleeper's shape
  (:mod:`ontheclock.adapters.yahoo.season`).

Everything answers 404 while the ``yahoo_leagues`` feature is off for the caller, and 424
while they haven't connected Yahoo.
"""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal, TypeVar

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from ontheclock.account_data import forget_if_deleted
from ontheclock.accounts import AccountStore
from ontheclock.adapters.errors import NotFoundError, PlatformUnavailableError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.schemas import SleeperDraft, SleeperLeague, SleeperPick
from ontheclock.adapters.yahoo import season
from ontheclock.adapters.yahoo.answers import text, whole
from ontheclock.adapters.yahoo.players import KEY_PREFIX
from ontheclock.adapters.yahoo.season_api import (
    YahooBusyError,
    YahooError,
    YahooPayloadError,
    YahooRefusedError,
    YahooSignedOutError,
)
from ontheclock.adapters.yahoo.season_client import YahooLeagueClient
from ontheclock.alerts_push.store import PushStore
from ontheclock.api import (
    draft_report,
    keepers,
    lineup,
    playoff_odds,
    powerrank,
    rivalries,
    scouting,
    story,
    trades,
    transactions,
    waivers,
)
from ontheclock.api.listed import UNKNOWN_PLAYER
from ontheclock.api.my_team import sleeper_my_team
from ontheclock.api.security import client_address, cookie_session, limit_client, require_token
from ontheclock.api.turns import places_of
from ontheclock.api.waivers import Lines, _caller_account, league_place
from ontheclock.api.yahoo_addable import with_tags
from ontheclock.domain.models import DomainModel
from ontheclock.features import STAND_IN, YAHOO_LEAGUES, feature_on
from ontheclock.lineups.sleeper import LineupService
from ontheclock.playoffodds.service import OddsService
from ontheclock.powerrank.service import PowerService
from ontheclock.recommend.keeper_league import (
    LeagueFormat,
    NotYourLeagueError,
    ReadCandidate,
    costs_of,
    format_of,
    roster_of,
)
from ontheclock.rivalry.service import RivalryService
from ontheclock.saved_league import SavedLeagues
from ontheclock.scouting.report import ScoutingReport
from ontheclock.scouting.service import ScoutingService
from ontheclock.sessions.advice import AdviceService
from ontheclock.trades.league import TradeLeague
from ontheclock.trades.offers import YAHOO
from ontheclock.trades.sleeper import TradeService
from ontheclock.transactions.service import TransactionService
from ontheclock.usage.features import ACCOUNT, ON_THE_WAY, Feature, counts_as, not_counted
from ontheclock.waivers.matchup import GameLines
from ontheclock.waivers.service import WaiverService
from ontheclock.yahoo_accounts import (
    FLOW_COOKIE,
    FLOW_SECONDS,
    Person,
    YahooAccounts,
    YahooSignInError,
)

NOT_HERE = "Yahoo leagues are not available here."
NOT_CONNECTED = "Connect your Yahoo account first."
SIGN_IN_AGAIN = "Yahoo no longer lets us read your leagues. Connect Yahoo again."
UNAVAILABLE = "Yahoo is unavailable. Try again in a few minutes."
BUSY = "We're busy right now. Try again in a minute."
TOO_SLOW = "This took too long. Try again in a minute."
UNEXPECTED = "Unexpected data from Yahoo"
NO_ACCOUNT = "Sign in to your own account to connect Yahoo."
CONNECT_YAHOO = 424
"""The status of the two sentences about connecting. Every 409 of these pages already means
a week that has not been played."""
ACCOUNT_PAGE = "/app/account/"
LEAGUE_PAGE = "/app/league/"
"""Where a connection started on the League page ends: its own list of leagues."""

ME = season.ME

router = APIRouter(
    prefix="/api/v1/yahoo",
    tags=["yahoo leagues"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
callback_router = APIRouter(include_in_schema=False)


# ------------------------------------------------------------------------ who may ask


def accounts_of(request: Request) -> YahooAccounts:
    """The connected accounts; a 404 while the feature is off for this caller."""
    found: YahooAccounts | None = getattr(request.app.state, "yahoo_accounts", None)
    if found is None or not feature_on(request, YAHOO_LEAGUES):
        raise HTTPException(status_code=404, detail=NOT_HERE)
    return found


Accounts = Annotated[YahooAccounts, Depends(accounts_of)]


def account_id(request: Request) -> int:
    account = _caller_account(request)
    if account is None:
        raise HTTPException(status_code=409, detail=NO_ACCOUNT)
    return account.id


AccountId = Annotated[int, Depends(account_id)]


async def person_of(accounts: Accounts, account: AccountId) -> Person:
    if await asyncio.to_thread(accounts.connected_at, account) is None:
        raise HTTPException(status_code=CONNECT_YAHOO, detail=NOT_CONNECTED)
    return accounts.person(account)


Me = Annotated[Person, Depends(person_of)]


@contextmanager
def yahoo_words() -> Iterator[None]:
    """An error that came from Yahoo, in words that name Yahoo. The shared code calls
    every platform Sleeper; an error that is Sleeper's (its projections) keeps its words."""
    try:
        yield
    except HTTPException as exc:
        if isinstance(exc.__cause__, YahooError):
            raise _said(exc.__cause__) from exc
        if isinstance(exc.__cause__, TimeoutError):  # whose fault it was isn't known
            raise HTTPException(status_code=503, detail=TOO_SLOW) from exc
        raise
    except YahooError as exc:
        raise _said(exc) from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


def _said(error: YahooError) -> HTTPException:
    if isinstance(error, YahooSignedOutError):
        return HTTPException(status_code=CONNECT_YAHOO, detail=SIGN_IN_AGAIN)
    if isinstance(error, NotFoundError):
        return HTTPException(status_code=404, detail="Yahoo has no such league for your account.")
    if isinstance(error, YahooBusyError):
        return HTTPException(status_code=503, detail=BUSY)
    if isinstance(error, YahooPayloadError):
        return HTTPException(status_code=502, detail=UNEXPECTED)
    if isinstance(error, YahooRefusedError):
        return HTTPException(status_code=503, detail="Yahoo does not let us read leagues yet.")
    return HTTPException(status_code=503, detail=UNAVAILABLE)


# ------------------------------------------------------------------------- connecting


class YahooAccountOut(DomainModel):
    available: bool
    """Whether this account may connect Yahoo at all (else the page says nothing of it)."""
    connected: bool
    connected_at: datetime | None = None
    saved_marks: int = 0
    """Marks on trade ideas still kept. They outlast a permission that Yahoo ended, so the
    page can offer to delete them (``DELETE`` on this address) without connecting again."""


class YahooConnect(DomainModel):
    url: str
    """Yahoo's own page, to send the browser to."""


@router.get("/account", response_model=YahooAccountOut)
@not_counted(ACCOUNT)
def yahoo_account(request: Request) -> YahooAccountOut:
    found: YahooAccounts | None = getattr(request.app.state, "yahoo_accounts", None)
    account = _caller_account(request)
    if found is None or account is None or not feature_on(request, YAHOO_LEAGUES):
        return YahooAccountOut(available=False, connected=False)
    at = found.connected_at(account.id)
    return YahooAccountOut(
        available=True,
        connected=at is not None,
        connected_at=at,
        saved_marks=trades.count_private_offers(request),
    )


@router.post("/account/connect", response_model=YahooConnect)
@not_counted(ACCOUNT)
def connect_yahoo(
    response: Response,
    accounts: Accounts,
    account: AccountId,
    back: Literal["account", "league"] = "account",
) -> YahooConnect:
    """``back``: which of our two pages a yes at Yahoo leads to."""
    url, binding = accounts.start(account, back)
    response.set_cookie(
        FLOW_COOKIE,
        binding,
        max_age=int(FLOW_SECONDS),
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return YahooConnect(url=url)


@router.delete("/account", response_model=YahooAccountOut)
@not_counted(ACCOUNT)
def disconnect_yahoo(request: Request, account: AccountId) -> YahooAccountOut:
    """Works with the feature switched off too: what was kept can always be removed."""
    found: YahooAccounts | None = getattr(request.app.state, "yahoo_accounts", None)
    if found is None:
        raise HTTPException(status_code=404, detail=NOT_HERE)
    found.forget(account)
    store: AccountStore | None = request.app.state.accounts
    if store is not None:
        SavedLeagues(store).forget_platform(account, "yahoo")
    alerts: PushStore | None = getattr(request.app.state, "alerts_store", None)
    if alerts is not None and alerts.usable:
        alerts.unwatch_platform(account, "yahoo")
    reader = getattr(request.app.state, "yahoo_alert_reader", None)
    if reader is not None:
        reader.forget(account)  # what was read with this connection goes with it
    # After the sign-in, so a mark being saved now finds it gone (yahoo_mark_offer).
    trades.forget_private_offers(request)
    trades.forget_ideas(request.app, waivers._caller_key(request))
    return YahooAccountOut(available=feature_on(request, YAHOO_LEAGUES), connected=False)


def _signed_in(request: Request) -> int | None:
    """The account this browser is signed in to; ``None`` without a session (someone who
    uses an access key has none, and Yahoo's way back can't carry the key)."""
    store, token = request.app.state.accounts, cookie_session(request)
    session = None if store is None or token is None else store.session_for(token)
    return None if session is None else session.account_id


@callback_router.get("/auth/yahoo/callback")
async def yahoo_callback(
    request: Request,
    state: Annotated[str | None, Query(max_length=128)] = None,
    code: Annotated[str | None, Query(max_length=2048)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> Response:
    """Where Yahoo sends the browser back. It says nothing but how it went, by a word in
    the account page's address. A yes asked for on the League page goes to that page."""
    accounts: YahooAccounts | None = getattr(request.app.state, "yahoo_accounts", None)
    if accounts is None:
        raise HTTPException(status_code=404, detail=NOT_HERE)
    if request.app.state.signin_limit.retry_after(client_address(request)) is not None:
        raise HTTPException(status_code=429, detail="Too many tries. Wait a minute.")
    page = f"{ACCOUNT_PAGE}?yahoo=connected"
    try:
        connected, back = await accounts.finish(
            state,
            request.cookies.get(FLOW_COOKIE),
            code,
            refused=error is not None,
            signed_in=await asyncio.to_thread(_signed_in, request),
        )
        store = request.app.state.accounts
        account = None if store is None else store.account_by_id(connected)
        if account is None:  # deleted while they were at Yahoo
            accounts.forget(connected)
            raise YahooSignInError("failed")
        await forget_if_deleted(request.app, account)
        if back == "league":
            page = LEAGUE_PAGE
    except YahooSignInError as exc:
        page = f"{ACCOUNT_PAGE}?yahoo={exc.code}"
    answer = RedirectResponse(page, status_code=303)
    answer.delete_cookie(FLOW_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    answer.headers["Cache-Control"] = "no-store"
    answer.headers["Referrer-Policy"] = "no-referrer"  # the code is in this address
    return answer


# ---------------------------------------------------------------------------- services


class _YahooWaivers(WaiverService):
    """The server's waiver service on another league reader. The projections, stats and
    trending lists it keeps are nobody's in particular and stay shared; what it keeps of a
    league is this person's own."""

    def __init__(self, shared: WaiverService, client: SleeperClient) -> None:
        self.__dict__.update(copy.copy(shared.__dict__))
        self._client = client
        self._moves_kept = type(self._moves_kept)()
        self._best_ball_kept = type(self._best_ball_kept)()
        self._league_read = type(self._league_read)()


Answer = TypeVar("Answer", bound=BaseModel)


@dataclass(frozen=True)
class Services:
    """The season pages' services for one person: each keeps worked-out answers."""

    client: YahooLeagueClient
    waivers: WaiverService
    lineups: LineupService
    trades: TradeService
    power: PowerService
    odds: OddsService
    transactions: TransactionService
    rivalries: RivalryService

    def named(self, answer: Answer) -> Answer:
        """``answer`` with the players only Yahoo knows under Yahoo's names: the shared
        code can only call them by their id."""
        told = answer.model_dump(by_alias=False)
        return type(answer).model_validate(told) if self._name(told) else answer

    def _name(self, node: Any) -> bool:
        """Name them in ``node``. Whether there were any."""
        if isinstance(node, list | tuple):
            return sum(self._name(part) for part in node) > 0
        if not isinstance(node, dict):
            return False
        found = sum(self._name(part) for part in node.values()) > 0
        player = node.get("player_id")
        if (
            isinstance(player, str)
            and player.isdecimal()
            and node.get("name") in (player, UNKNOWN_PLAYER)
        ):
            # Marked in a trade idea, and no longer among the players we have numbers for.
            node["name"] = self.client.name_of(player) or UNKNOWN_PLAYER
            return True
        if "name" in node and isinstance(player, str) and player.startswith(KEY_PREFIX):
            node["name"] = self.client.name_of(player) or "A player Yahoo doesn't name"
            return True
        return found


async def with_my_team[
    Ranked: (powerrank.PowerRankings, draft_report.SeasonDraftReport, rivalries.RivalriesOut)
](own: Services, league_id: str, answer: Ranked) -> Ranked:
    """``answer`` saying which team is the reader's, from Yahoo's own answer."""
    mine = await sleeper_my_team(own.client, league_id, ME)
    return answer.model_copy(update={"my_team": mine})


async def services_of(request: Request, me: Me, lines: Lines) -> Services:
    return services_for(request.app, me, lines)


def services_for(app: FastAPI, me: Person, lines: GameLines) -> Services:
    """The season pages' services for ``me``, made on first use and kept with them."""
    found = me.services.get("season")
    if found is None:
        own = _YahooWaivers(waivers.get_waivers_of(app), me.client)
        lineups = LineupService(own)
        found = me.services["season"] = Services(
            client=me.client,
            waivers=own,
            lineups=lineups,
            trades=TradeService(own, lines),
            power=PowerService(me.points),
            odds=OddsService(me.points, lines=playoff_odds._lines_of(lineups, lines, app)),
            transactions=TransactionService(me.client, name_of=me.client.name_of),
            rivalries=RivalryService(me.points),
        )
    return found


Season = Annotated[Services, Depends(services_of)]
LeagueId = Annotated[str, Path(pattern=r"^\d{10,13}$", description="from the league list")]
place = Depends(league_place)


# ----------------------------------------------------------------------------- leagues


class YahooLeagueListed(DomainModel):
    league_id: str
    name: str
    """Other people's text: cut short, never logged."""
    teams: int | None
    season: str | None
    status: str
    """``pre_draft``, ``drafting``, ``in_season`` or ``complete``."""


@router.get("/leagues", response_model=list[YahooLeagueListed], dependencies=[place])
@not_counted(ON_THE_WAY)
async def yahoo_leagues(me: Me) -> list[YahooLeagueListed]:
    with yahoo_words():
        found = await me.client.my_leagues()
    return [
        YahooLeagueListed(
            league_id=season.league_number(text(league, "league_key")) or "",
            name=(text(league, "name") or "Yahoo league")[: waivers.MAX_LEAGUE_NAME],
            teams=whole(league, "num_teams"),
            season=text(league, "season"),
            status=season.status_of(league),
        )
        for league in found
    ]


Unread = Literal["slot", "draft_date", "budget"]


class YahooSetupOut(DomainModel):
    """A Yahoo league for the draft prep pages."""

    league: LeagueFormat
    league_name: str
    team_name: str | None = None
    """What the person called their team. Other people's text to the page."""
    status: Literal["pre_draft", "drafting", "in_season", "complete"]
    """How far the league has got."""
    unread: list[Unread]
    """What Yahoo didn't say: the person's draft spot, the draft's date, an auction's
    budget. The pages keep their usual value and say so."""
    scoring_not_read: int
    """Scoring rules of the league our numbers leave out."""


@router.get("/leagues/{league_id}/setup", response_model=YahooSetupOut, dependencies=[place])
@not_counted(ON_THE_WAY)
async def yahoo_setup(league_id: LeagueId, me: Me) -> YahooSetupOut:
    with yahoo_words():
        raw_league, fmt = await _format_of(me, league_id)
        unread: list[Unread] = []
        if fmt.draft_type == "auction":
            unread.append("budget")  # Yahoo's settings don't name it
        elif fmt.slot is None and not fmt.drafted:
            unread.append("slot")
        if fmt.draft_date is None and not fmt.drafted:
            unread.append("draft_date")
        return YahooSetupOut(
            league=fmt,
            league_name=raw_league["name"],
            team_name=raw_league.get("my_team_name"),
            status=raw_league["status"],
            unread=unread,
            scoring_not_read=len(raw_league["scoring_not_read"]),
        )


async def _format_of(me: Person, league_id: str) -> tuple[dict[str, Any], LeagueFormat]:
    """The league as read, and its format for the draft prep pages."""
    raw_league, raw_draft = await me.client.setup_facts(league_id)
    league = SleeperLeague.model_validate(raw_league)
    draft = SleeperDraft.model_validate(raw_draft)
    return raw_league, format_of(league, draft, season.ME, drafted=draft.status != "pre_draft")


@router.get(
    "/leagues/{league_id}/keepers",
    response_model=keepers.LeagueReadOut,
    dependencies=[place],
)
@not_counted(ON_THE_WAY)
async def yahoo_keepers(
    league_id: LeagueId,
    me: Me,
    advice: Annotated[AdviceService, Depends(keepers.get_advice)],
) -> keepers.LeagueReadOut:
    """The person's own players, for the keeper calculator. Yahoo doesn't say what a
    keeper costs, so none is given for a team that has players. Before the draft the new
    season's team is empty: then last season's team is read, each player with the round
    (or price) it drafted him at. Nothing is kept."""
    with yahoo_words():
        raw_league, fmt = await _format_of(me, league_id)
        try:
            mine = roster_of(await me.client.get_league_rosters(league_id), season.ME)
        except NotYourLeagueError as exc:
            raise HTTPException(status_code=404, detail="You have no team in this league.") from exc
        held = list(dict.fromkeys(mine.players or ()))
        cost_season, candidates = None, costs_of(held, [], False, 0)
        if not held and raw_league["status"] == "pre_draft":
            previous = raw_league["previous_league_id"]
            cost_season, candidates = await _last_season(me, previous, fmt)
    return keepers.LeagueReadOut(
        league=fmt,
        league_name=raw_league["name"][: waivers.MAX_LEAGUE_NAME],
        players=await keepers.read_players(advice, fmt, candidates),
        cost_season=cost_season,
        rounds_earlier=0,
    )


NO_EARLIER = "This league has no earlier season to read."
NOT_IN_IT = "You had no team in this league last season."


async def _last_season(
    me: Person, previous: str | None, fmt: LeagueFormat
) -> tuple[str, tuple[ReadCandidate, ...]]:
    if previous is None:
        raise HTTPException(status_code=404, detail=NO_EARLIER)
    auction = fmt.draft_type == "auction"
    try:
        found = await me.client.team_of_a_past_season(previous, auction=auction)
    except NotFoundError as exc:  # Yahoo shows a league only to those in it
        raise HTTPException(status_code=404, detail=NOT_IN_IT) from exc
    if found is None:
        raise HTTPException(status_code=404, detail=NOT_IN_IT)
    year, held, made = found
    picks = [SleeperPick.model_validate(p | {"draft_id": previous, "draft_slot": 0}) for p in made]
    return year, costs_of(list(dict.fromkeys(held)), picks, auction, 0)


class YahooLeagueFormat(waivers.SleeperLeagueFormat):
    unmatched: list[str]
    """Rostered players we have no numbers for, by name."""
    scoring_not_read: int
    """Scoring rules of the league our numbers leave out."""


@router.get("/leagues/{league_id}/format", response_model=YahooLeagueFormat, dependencies=[place])
@not_counted(ON_THE_WAY)
async def yahoo_format(league_id: LeagueId, me: Me) -> YahooLeagueFormat:
    with yahoo_words():
        league: dict[str, Any] = await me.client.get_raw(f"/league/{league_id}")
        drafted = league["status"] in ("in_season", "complete")
        return YahooLeagueFormat(
            guillotine=False,
            name=league["name"],
            status=league["status"],
            unmatched=await me.client.unmatched(league_id) if drafted else [],
            scoring_not_read=len(league["scoring_not_read"]),
        )


@router.get(
    "/leagues/{league_id}/waivers", response_model=waivers.WaiverAdvice, dependencies=[place]
)
@counts_as(Feature.WAIVERS)
async def yahoo_waivers(
    request: Request, league_id: LeagueId, own: Season, lines: Lines, refresh: bool = False
) -> waivers.WaiverAdvice:
    with yahoo_words():
        advice = await waivers.sleeper_waivers(request, league_id, ME, own.waivers, lines, refresh)
        # Yahoo lists the claims that went through only: the lost ones would be missing.
        advice = advice.model_copy(update={"claims": None})
        return own.named(await with_tags(advice, own.client, league_id))


@router.get("/leagues/{league_id}/lineup", response_model=lineup.LineupOut, dependencies=[place])
@counts_as(Feature.LINEUP)
async def yahoo_lineup(request: Request, league_id: LeagueId, own: Season) -> lineup.LineupOut:
    with yahoo_words():
        _, out = await lineup.sleeper_advice(request, league_id, ME, own.lineups)
        return own.named(out)


@router.get(
    "/leagues/{league_id}/lineup/matchup", response_model=lineup.MatchupOut, dependencies=[place]
)
@counts_as(Feature.LINEUP)
async def yahoo_matchup(
    request: Request, league_id: LeagueId, own: Season, team: lineup.OtherTeam = None
) -> lineup.MatchupOut:
    with yahoo_words():
        return own.named(await lineup.sleeper_matchup(request, league_id, ME, own.lineups, team))


@router.get(
    "/leagues/{league_id}/trade-league", response_model=trades.TradeLeagueOut, dependencies=[place]
)
@counts_as(Feature.TRADES)
async def yahoo_trade_league(
    request: Request, league_id: LeagueId, own: Season
) -> trades.TradeLeagueOut:
    with yahoo_words():
        return own.named(await trades.open_trade_league(request, league_id, own.trades, ME))


@router.post(
    "/leagues/{league_id}/trade-analysis",
    response_model=trades.TradeAnalysisOut,
    dependencies=[place],
)
@counts_as(Feature.TRADES)
async def yahoo_trade_analysis(
    request: Request, league_id: LeagueId, body: trades.TradeRequest, own: Season
) -> trades.TradeAnalysisOut:
    with yahoo_words():
        return own.named(await trades.sleeper_trade_analysis(request, league_id, body, own.trades))


@router.post("/leagues/{league_id}/trade-ideas", response_model=trades.TradeIdeasOut)
@counts_as(Feature.TRADES)
async def yahoo_trade_ideas(
    request: Request, league_id: LeagueId, body: trades.TradeIdeasRequest, own: Season
) -> trades.TradeIdeasOut:
    league = await _trade_league(request, league_id, own)
    return own.named(await trades.private_ideas(request, league, body, league_id))


async def _trade_league(request: Request, league_id: str, own: Services) -> TradeLeague:
    # A place only while the league is read: the search for ideas has turns of its own.
    async with places_of(request.app).place(waivers._caller_key(request)):
        with yahoo_words():
            return await trades._sleeper_league(
                own.trades, league_id, None, owner=feature_on(request, STAND_IN)
            )


@router.get("/leagues/{league_id}/trade-offers", response_model=trades.OffersOut)
@counts_as(Feature.TRADES)
async def yahoo_trade_offers(
    request: Request,
    league_id: LeagueId,
    team: Annotated[str, Query(pattern=r"^\d{1,4}$")],
    own: Season,
) -> trades.OffersOut:
    """What the person marked in this league. Nothing is ever sent to Yahoo."""
    league = await _trade_league(request, league_id, own)
    return own.named(await trades.private_offers(request, league_id, league, team))


@router.put("/leagues/{league_id}/trade-offers", response_model=trades.OfferIn)
@counts_as(Feature.TRADES)
async def yahoo_mark_offer(
    request: Request,
    league_id: LeagueId,
    body: trades.OfferIn,
    accounts: Accounts,
    account: AccountId,
    _me: Me,
) -> trades.OfferIn:
    saved = await trades.mark_private(request, league_id, body)
    # Disconnected while it was being saved: the marks go with the connection.
    if await asyncio.to_thread(accounts.connected_at, account) is None:
        trades.forget_private_offers(request)
        raise HTTPException(status_code=CONNECT_YAHOO, detail=NOT_CONNECTED)
    return saved


@router.delete("/leagues/{league_id}/trade-offers/{idea}", status_code=204)
@counts_as(Feature.TRADES)
async def yahoo_undo_offer(
    request: Request,
    league_id: LeagueId,
    idea: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
    _accounts: Accounts,
) -> None:
    await trades.undo_mark(request, YAHOO, league_id, idea)


@router.get(
    "/leagues/{league_id}/power", response_model=powerrank.PowerRankings, dependencies=[place]
)
@counts_as(Feature.POWER_RANKINGS)
async def yahoo_power(
    request: Request, league_id: LeagueId, own: Season
) -> powerrank.PowerRankings:
    with yahoo_words():
        out = await powerrank.sleeper_power(league_id, own.power, request)
        return own.named(await with_my_team(own, league_id, out))


@router.get(
    "/leagues/{league_id}/playoff-odds",
    response_model=playoff_odds.PlayoffOdds,
    dependencies=[place],
)
@counts_as(Feature.PLAYOFF_ODDS)
async def yahoo_playoff_odds(league_id: LeagueId, own: Season) -> playoff_odds.PlayoffOdds:
    with yahoo_words():
        return own.named(await playoff_odds.sleeper_playoff_odds(league_id, own.odds, ME))


@router.get(
    "/leagues/{league_id}/transactions",
    response_model=transactions.TransactionCard,
    dependencies=[place],
)
@counts_as(Feature.REPORT_CARDS)
async def yahoo_transactions(league_id: LeagueId, own: Season) -> transactions.TransactionCard:
    with yahoo_words():
        return own.named(
            await transactions.sleeper_transactions(league_id, own.transactions, own.odds, ME)
        )


@router.get(
    "/leagues/{league_id}/draft-report",
    response_model=draft_report.SeasonDraftReport,
    dependencies=[place],
)
@counts_as(Feature.DRAFT_REPORT)
async def yahoo_draft_report(
    request: Request, league_id: LeagueId, own: Season
) -> draft_report.SeasonDraftReport:
    with yahoo_words():
        out = await draft_report.sleeper_draft_report(league_id, own.transactions, request)
        return own.named(await with_my_team(own, league_id, out))


@router.get(
    "/leagues/{league_id}/rivalries", response_model=rivalries.RivalriesOut, dependencies=[place]
)
@counts_as(Feature.RIVALRIES)
async def yahoo_rivalries(
    request: Request, league_id: LeagueId, own: Season
) -> rivalries.RivalriesOut:
    with yahoo_words():
        out = await with_my_team(
            own, league_id, await rivalries.sleeper_rivalries(league_id, own.rivalries, request)
        )
        known = out if out.my_team in out.teams else out.model_copy(update={"my_team": None})
        return own.named(known)


@router.get(
    "/leagues/{league_id}/rivalries/{team}/games",
    response_model=rivalries.RivalGamesOut,
    dependencies=[place],
)
@counts_as(Feature.RIVALRIES)
async def yahoo_rival_games(
    league_id: LeagueId,
    own: Season,
    team: rivalries.TeamNumber,
    rival: rivalries.RivalNumber,
) -> rivalries.RivalGamesOut:
    with yahoo_words():
        return await rivalries.sleeper_rival_games(league_id, own.rivalries, team, rival)


@router.get("/leagues/{league_id}/story", response_model=story.WeekStory, dependencies=[place])
@counts_as(Feature.WEEK_RECAP)
async def yahoo_story(
    request: Request,
    league_id: LeagueId,
    own: Season,
    week: Annotated[int | None, Query(ge=1, le=22)] = None,
) -> story.WeekStory:
    with yahoo_words():
        out = await story.sleeper_story(
            request, league_id, own.transactions, own.rivalries, own.odds, week, ME
        )
        # No recap written by a model for a Yahoo league: its data is this person's own.
        return own.named(out.model_copy(update={"written": None}))


@router.get(
    "/leagues/{league_id}/last-week", response_model=story.LastWeekAnswer, dependencies=[place]
)
@not_counted(ON_THE_WAY)
async def yahoo_last_week(
    request: Request, league_id: LeagueId, own: Season
) -> story.LastWeekAnswer:
    with yahoo_words():
        return await story.sleeper_last_week(request, league_id, ME, own.waivers)


@router.get("/leagues/{league_id}/scouting", response_model=ScoutingReport, dependencies=[place])
@counts_as(Feature.SCOUTING)
async def yahoo_scouting(
    league_id: LeagueId,
    me: Me,
    shared: Annotated[ScoutingService, Depends(scouting.get_scouting)],
) -> ScoutingReport:
    """How the league's managers drafted in the seasons the person can see. Kept in
    memory with the rest of what was read for them; it feeds no pick prediction."""
    own: ScoutingService | None = me.services.get("scouting")
    if own is None:
        own = me.services["scouting"] = shared.for_client(me.client)
    with yahoo_words():
        return await own.yahoo(league_id, lambda: me.left_out)


ROUTERS = (router, callback_router)
ORDER = -1  # its {platform} routes match /yahoo too, so they come before trades
