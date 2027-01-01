"""ESPN drafts: the browser extension feeds them, everyone else watches them.

ESPN keeps a draft's picks to itself until the draft is over, so the server follows an
ESPN draft through the extension in the user's draft room (see
:mod:`ontheclock.adapters.espn.source`):

1. ``POST /api/v1/espn/feeds`` with the league as the extension read it from ESPN (the
   user's login stays in their browser). The answer holds the feed's id, a write key
   and the draft's context.
2. ``POST /api/v1/espn/feeds/{feedId}/frames`` with the write key and the draft room's
   lines as they arrive (at least every 10 seconds; an empty batch is a heartbeat).
   When the draft tab goes away the extension says so once with
   ``POST .../goodbye``, and the board is marked stale within seconds.
3. ``GET .../live`` and ``WS .../channel`` work like Sleeper's: the board, and with a
   team's slot its predictions and advice, from one shared session per feed.

Another of the account's devices (a phone) finds the draft with
``GET /api/v1/espn/feeds/mine``; when the draft room is reloaded, the old feed's channel
says which new one took over.

Request bodies are read with a size limit before they are parsed (the web server sets
none), and every route needs the API token and counts against the client's limit.
"""

from __future__ import annotations

import asyncio
import logging
import math
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    FastAPI,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
    WebSocket,
)
from fastapi.responses import JSONResponse
from pydantic import Field, ValidationError

from ontheclock.account_data import forget_if_deleted
from ontheclock.accounts import Account
from ontheclock.adapters.errors import AdapterError, NotFoundError, UnexpectedPayloadError
from ontheclock.adapters.espn.history import MAX_PAST_SEASONS, EspnPastSeason
from ontheclock.adapters.espn.schemas import EspnLeague, EspnPlayer
from ontheclock.adapters.espn.source import (
    FEED_ID_PATTERN,
    EspnFeed,
    EspnFeeds,
    TooManyFeedsError,
)
from ontheclock.api.account import note_draft_reading
from ontheclock.api.channel import LiveChannels
from ontheclock.api.imports import keep_history
from ontheclock.api.security import (
    Caller,
    ClientRateLimit,
    DraftAllowance,
    client_address,
    limit_client,
    may_read_owned,
    request_address,
    require_token,
    websocket_session,
)
from ontheclock.api.sleeper import (
    SLOT_SAID,
    LiveDraft,
    Predictions,
    SaidPresence,
    SayPresence,
    feed_state,
    say_presence,
)
from ontheclock.domain.models import DomainModel, DraftContext, ExtensionModel
from ontheclock.sessions import DraftHub, SessionNotReadyError, TooManySessionsError
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.usage.features import UPLOAD, Feature, counts_as, not_counted

log = logging.getLogger(__name__)

MAX_START_BYTES = 2_000_000
"""A league with its settings and a list of every player is a few hundred KB."""
MAX_FRAMES_BYTES = 1_000_000
"""500 lines; an INIT line is tens of KB."""

FeedIdPath = Annotated[str, Path(pattern=FEED_ID_PATTERN)]
LeagueId = Annotated[str, Field(pattern=r"^\d{1,12}$")]
Season = Annotated[str, Field(pattern=r"^\d{4}$")]


class StartFeed(ExtensionModel):
    """What the extension sends to start following a draft."""

    league_id: LeagueId
    season: Season
    league: EspnLeague
    """ESPN's league JSON (``mSettings``, ``mTeam``, ``mDraftDetail``), account ids
    stripped. Unknown fields are ignored."""
    players: list[EspnPlayer] = Field(default_factory=list, max_length=6000)
    """ESPN's player list (``players_wl``): id, name, position and team, used to match
    players ESPN and Sleeper don't share an id for."""
    history: list[EspnPastSeason] = Field(default_factory=list, max_length=MAX_PAST_SEASONS)
    """The league's earlier seasons, read by the extension with the person's ESPN login,
    so each manager starts from their own past drafts. Empty for a new league (or an
    older extension)."""
    team_id: int | None = Field(default=None, ge=1, le=10_000)
    """The person's own ESPN team, from the draft room's address (an older extension
    leaves it out)."""


class FeedStarted(DomainModel):
    feed_id: str
    write_key: str
    """Only the extension that started the feed holds it; every batch must carry it."""
    context: DraftContext
    scoring_not_read: list[int]
    """ESPN scoring stat ids with points that could not be translated: pick advice
    leaves them out."""


class MyFeed(DomainModel):
    """One open ESPN draft of the caller's, for another of their devices."""

    feed_id: str
    league_name: str | None
    season: str
    teams: int
    slot: int | None
    """The person's own team's column, if the draft room's address named their team and
    the draft order is set."""
    picks: int


class MyFeeds(DomainModel):
    feeds: list[MyFeed]
    """Newest first."""


class FrameBatch(ExtensionModel):
    write_key: str = Field(max_length=128)
    lines: list[str] = Field(default_factory=list, max_length=500)


class Goodbye(ExtensionModel):
    write_key: str = Field(max_length=128)


class FramesApplied(DomainModel):
    lines: int
    """Lines read (lines the server refuses to read, such as ``TOKEN``, are not)."""
    picks: int
    missing: list[int]
    """Picks the room skipped over that no line has filled yet."""
    complete: bool


def get_feeds(request: Request) -> EspnFeeds:
    feeds: EspnFeeds = request.app.state.espn_feeds
    return feeds


def get_espn_hub(request: Request) -> DraftHub:
    hub: DraftHub = request.app.state.espn_hub
    return hub


Feeds = Annotated[EspnFeeds, Depends(get_feeds)]
Hub = Annotated[DraftHub, Depends(get_espn_hub)]

router = APIRouter(
    prefix="/api/v1/espn",
    tags=["espn"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


async def _body(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None and (not declared.isdecimal() or int(declared) > limit):
        raise HTTPException(status_code=413, detail=f"the body may be at most {limit} bytes")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise HTTPException(status_code=413, detail=f"the body may be at most {limit} bytes")
    return bytes(body)


def _parse[M: DomainModel](model: type[M], raw: bytes) -> M:
    try:
        return model.model_validate_json(raw)
    except ValidationError as exc:
        # Where the problems are and of what kind, never the values: the body holds a
        # league's names.
        errors = exc.errors(include_input=False, include_url=False, include_context=False)
        shown = "; ".join(
            f"{'.'.join(str(p) for p in error['loc'])} {error['type']}" for error in errors[:5]
        )
        raise HTTPException(status_code=422, detail=f"unreadable request: {shown}") from None


def _allowance(request: Request) -> tuple[DraftAllowance | None, Caller | None]:
    allowance: DraftAllowance | None = getattr(request.app.state, "draft_allowance", None)
    caller = getattr(request.state, "caller", None)
    return allowance, caller if isinstance(caller, Caller) else None


def _check_reader(request: Request, feeds: EspnFeeds, feed_id: str) -> None:
    """A feed is a private league's live board: only the account that started it (or
    the operator's shared token) may read or change it. Anyone else is told it doesn't
    exist, the same answer as for an id that was never used."""
    caller = getattr(request.state, "caller", None)
    # A feed's session outlives it for some minutes: it stays its owner's.
    if isinstance(caller, Caller) and not may_read_owned(feeds.owner_of(feed_id), caller):
        raise HTTPException(status_code=404, detail="no such ESPN draft feed (it may have ended)")


def _leader_of(
    request: Request, feeds: EspnFeeds, feed_id: str, *, heard: bool = False
) -> EspnFeed | None:
    """The open feed of the same caller that replaced ``feed_id``, if its page is still
    plainly feeding it (see :meth:`EspnDraftSource.leading`); else None, and the page
    that asked starts a feed of its own.

    Heartbeats alone never keep the lead: a page whose room connection died still
    beats. The lead changes hands only when the leader has had no line for
    ``quiet_seconds`` AND the asking page carries a line it just heard (``heard``).
    Two live tabs, or a paused room (no lines anywhere), change nothing. The line itself
    is never applied to the leader's feed."""
    newer = feeds.moved_to(feed_id)
    if newer is None or not newer.source.leading():
        return None
    if heard and newer.source.lines_quiet():
        return None
    caller = getattr(request.state, "caller", None)
    if isinstance(caller, Caller) and not may_read_owned(newer.owner, caller):
        return None
    return newer


def _unavailable(exc: AdapterError) -> HTTPException:
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, TooManySessionsError | TooManyFeedsError):
        return HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "60"})
    if isinstance(exc, SessionNotReadyError):
        return HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "2"})
    return HTTPException(status_code=503, detail=str(exc))


@router.post(
    "/feeds",
    response_model=FeedStarted,
    status_code=201,
    responses={
        413: {"description": "The body is too large."},
        422: {"description": "The league can't be read or followed; the detail says why."},
        503: {"description": "The server is following as many drafts as it allows."},
    },
)
@not_counted(UPLOAD)
async def start_feed(
    request: Request, feeds: Feeds, hub: Hub, background: BackgroundTasks
) -> FeedStarted:
    """Start following an ESPN draft for the extension in its draft room."""
    start = _parse(StartFeed, await _body(request, MAX_START_BYTES))
    player_list: SleeperPlayerList = request.app.state.sleeper_players
    index = await player_list.index()
    try:
        feed = feeds.create(
            start.league,
            league_id=start.league_id,
            season=start.season,
            players=start.players,
            index=index,
            client=client_address(request),
            history=start.history,
        )
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:  # the league's settings break a rule of the draft model
        raise HTTPException(
            status_code=422, detail="the league's settings can't be followed"
        ) from exc
    except TooManyFeedsError as exc:
        raise _unavailable(exc) from exc
    request.app.state.espn_matcher.wake()
    allowance, caller = _allowance(request)
    feed.owner = caller
    feed.team_id = start.team_id
    if allowance is not None and caller is not None:
        # An ESPN feed is one of the account's live drafts, like a Sleeper draft. (A
        # feed it replaced, such as the one from before a reload, gave its place back.)
        refused = allowance.use(caller, feed.feed_id)
        if refused is not None:
            feeds.end(feed.feed_id)
            raise HTTPException(status_code=429, detail=refused, headers={"Retry-After": "60"})
    try:
        await hub.open(feed.feed_id)
    except BaseException as exc:
        # Refused, cancelled (the client went away) or anything else: the feed's place
        # and the account's are given back, not held until they time out.
        feeds.end(feed.feed_id)  # gives the allowance place back (see espn_parts)
        if isinstance(exc, AdapterError):
            raise _unavailable(exc) from exc
        raise
    # The account keeps the league's past drafts (without names) for the data set.
    await keep_history(request, "espn", start.league_id, feed.history)
    if await forget_if_deleted(request.app, caller.account if caller is not None else None):
        # Deleted while this started: the feed and the drafts it kept are gone again.
        raise HTTPException(status_code=401, detail="This account no longer exists.")
    if caller is not None and caller.account is not None and start.players:
        # After the response: saving ESPN's numbers never delays or fails a draft.
        background.add_task(_keep_draft_list, request.app, caller.account, start)
    return FeedStarted(
        feed_id=feed.feed_id,
        write_key=feed.write_key,
        context=feed.source.context,
        scoring_not_read=list(feed.unmapped_scoring),
    )


async def _keep_draft_list(app: FastAPI, account: Account, start: StartFeed) -> None:
    """Keep a dated copy of ESPN's list, average picks and projections as of today
    (:mod:`ontheclock.waivers.espn_numbers`, issue #761). Runs after the response and
    never raises."""
    try:
        from ontheclock.api.waivers import game_lines_of  # waivers imports this module

        store = getattr(app.state, "espn_numbers", None)
        if store is None or not store.keeping:
            return
        season = int(start.season)
        # The season's first kickoff: week 1's earliest game. Unknown if it can't be read.
        week = await asyncio.wait_for(game_lines_of(app).week(season, 1), timeout=20)
        first = min((game.kickoff for game in week.games.values()), default=None) if week else None
        await asyncio.to_thread(
            store.keep_draft_list, account.id, season, start.players, datetime.now(UTC), first
        )
        await forget_if_deleted(app, account)
    except Exception as exc:  # a boundary: a copy is never worth a failed draft
        log.warning("espn draft list: not saved (%s)", type(exc).__name__)


def _started_by(owner: object | None, caller: Caller | None) -> bool:
    """Whether ``caller`` started the feed. Stricter than :func:`may_read_owned`: the
    operator's shared token may read any feed, but is only listed its own."""
    account_of_owner = owner if isinstance(owner, Caller) and owner.account is not None else None
    if caller is None or caller.account is None:
        return account_of_owner is None
    return account_of_owner is not None and account_of_owner.key == caller.key


@router.get("/feeds/mine", response_model=MyFeeds)
@not_counted(UPLOAD)
async def my_feeds(request: Request, response: Response, feeds: Feeds) -> MyFeeds:
    """The ESPN drafts this account's extension is following now. Read from memory:
    it costs no call to ESPN or Sleeper."""
    response.headers["Cache-Control"] = "no-store"
    _, caller = _allowance(request)
    found: list[MyFeed] = []
    for feed in reversed(feeds.open_feeds()):
        if not _started_by(feed.owner, caller) or feed.source.tracker.complete:
            continue
        context = feed.source.context
        slot = next(
            (m.draft_slot for m in context.managers if m.platform_id == str(feed.team_id)),
            None,
        )
        found.append(
            MyFeed(
                feed_id=feed.feed_id,
                league_name=context.league_name,
                season=context.season,
                teams=context.settings.teams,
                slot=slot,
                picks=len(feed.source.tracker.picks),
            )
        )
    return MyFeeds(feeds=found)


@router.post(
    "/feeds/{feed_id}/goodbye",
    status_code=204,
    responses={
        403: {"description": "Wrong write key."},
        404: {"description": "No such feed, or it has ended."},
        413: {"description": "The body is too large."},
    },
)
@not_counted(UPLOAD)
async def say_goodbye(request: Request, feed_id: FeedIdPath, feeds: Feeds) -> Response:
    """The extension's word that the draft tab's connection to it closed. The board is
    marked stale if no batch follows within a few seconds; the feed does not end (a
    reload's new feed, or the next batch, clears it). Repeats are harmless."""
    batch = _parse(Goodbye, await _body(request, 1024))
    feed = feeds.get(feed_id)
    if feed is None:
        raise HTTPException(status_code=404, detail="no such ESPN draft feed (it may have ended)")
    if not feed.allows(batch.write_key):
        raise HTTPException(status_code=403, detail="wrong write key for this feed")
    feed.source.goodbye()
    return Response(status_code=204)


@router.post(
    "/feeds/{feed_id}/frames",
    response_model=FramesApplied,
    responses={
        403: {"description": "Wrong write key."},
        429: {"description": "Too many batches for this feed; `Retry-After` says when."},
        404: {"description": "No such feed, or it has ended: start a new one."},
        409: {
            "description": "A newer page of the same account leads this draft: the body "
            'is `{"movedTo": <feed id>}`; follow that feed, don\'t start another.'
        },
        413: {"description": "The body is too large."},
    },
)
@not_counted(UPLOAD)
async def push_frames(
    request: Request, feed_id: FeedIdPath, feeds: Feeds, hub: Hub, background: BackgroundTasks
) -> FramesApplied | Response:
    """The draft room's lines, in the order they arrived, from the extension that
    started the feed."""
    batch = _parse(FrameBatch, await _body(request, MAX_FRAMES_BYTES))
    feed = feeds.get(feed_id)
    if feed is None:
        newer = _leader_of(request, feeds, feed_id, heard=bool(batch.lines))
        if newer is not None:
            # Two tabs of one account for one league: the newest leads, this older one
            # follows its feed. Only the feed id is sent, never its write key.
            return JSONResponse(status_code=409, content={"movedTo": newer.feed_id})
        raise HTTPException(status_code=404, detail="no such ESPN draft feed (it may have ended)")
    if not feed.allows(batch.write_key):
        raise HTTPException(status_code=403, detail="wrong write key for this feed")
    wait = feeds.take_batch(feed)
    if wait is not None:
        raise HTTPException(
            status_code=429,
            detail="too many batches for this feed; slow down",
            headers={"Retry-After": str(max(1, math.ceil(wait)))},
        )
    try:
        result = feed.source.push(batch.lines)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    allowance, caller = _allowance(request)
    if allowance is not None and caller is not None:
        # Keeps the feed counted as one of the account's drafts while its room talks.
        # Never refused here: the feed was counted when it started.
        allowance.use(caller, feed_id)
    if batch.lines and result.picks > 0:
        note_draft_reading(
            request, background, "espn", feed_id, result.picks, complete=result.complete
        )
    try:
        # Keeps the session followed while its draft room talks, viewers or not.
        await hub.open(feed_id)
    except AdapterError as exc:
        log.info("ESPN feed %s: the hub would not follow it (%s)", feed_id, type(exc).__name__)
    return FramesApplied(
        lines=result.lines,
        picks=result.picks,
        missing=list(result.missing),
        complete=result.complete,
    )


@router.get(
    "/feeds/{feed_id}/live",
    response_model=LiveDraft,
    responses={204: {"description": "Nothing has changed since version `since`."}},
)
@counts_as(Feature.LIVE_DRAFT)
async def live_feed(
    request: Request,
    feed_id: FeedIdPath,
    feeds: Feeds,
    hub: Hub,
    since: Annotated[
        int | None,
        Query(ge=0, description="The `snapshot.version` the client already has."),
    ] = None,
) -> LiveDraft | Response:
    """The board of a followed ESPN draft (the same body as Sleeper's ``/live``)."""
    _check_reader(request, feeds, feed_id)
    allowance, caller = _allowance(request)
    new = allowance is not None and caller is not None and not allowance.has(caller, feed_id)
    if allowance is not None and caller is not None:
        refused = allowance.use(caller, feed_id)
        if refused is not None:
            raise HTTPException(status_code=429, detail=refused, headers={"Retry-After": "60"})
    try:
        session, engine = await hub.engine(feed_id)
    except AdapterError as exc:
        if new and allowance is not None and caller is not None:
            allowance.forget(caller, feed_id)
        raise _unavailable(exc) from exc
    feed: Literal["following", "finished", "stopped"] = feed_state(session)
    if since == engine.version and feed == "following":
        return Response(status_code=204)
    return LiveDraft(
        feed=feed,
        feed_error=None if session.error is None else str(session.error),
        snapshot=engine.snapshot(),
    )


@router.put("/feeds/{feed_id}/presence", response_model=SaidPresence)
@counts_as(Feature.LIVE_DRAFT)
async def feed_presence(
    request: Request,
    feed_id: FeedIdPath,
    feeds: Feeds,
    hub: Hub,
    predictions: Predictions,
    body: SayPresence,
    slot: Annotated[int, SLOT_SAID],
) -> SaidPresence:
    """Who is making a team's picks in a followed ESPN draft, as the user sees it (the
    same as Sleeper's ``/presence``)."""
    _check_reader(request, feeds, feed_id)
    try:
        session, engine = await hub.engine(feed_id)
    except AdapterError as exc:
        raise _unavailable(exc) from exc
    return say_presence(session, engine, predictions, slot, body.presence, client_address(request))


# The channel takes its token in its first message, so it is not under the router's
# token dependency.
channel_router = APIRouter(prefix="/api/v1/espn", tags=["espn"])


@channel_router.websocket("/feeds/{feed_id}/channel")
async def feed_channel(
    websocket: WebSocket, feed_id: Annotated[str, Path(pattern=FEED_ID_PATTERN)]
) -> None:
    """The live channel of a followed ESPN draft: the same messages as Sleeper's."""
    channels: LiveChannels = websocket.app.state.espn_channels
    limit: ClientRateLimit = websocket.app.state.client_limit
    client = request_address(websocket)
    await channels.serve(
        websocket,
        feed_id,
        client,
        limited=limit.retry_after(client) is not None,
        cookie_token=websocket_session(websocket),
    )


ROUTERS = (router, channel_router)
