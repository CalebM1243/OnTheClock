"""Yahoo drafts: the browser extension feeds them, everyone else watches them.

Yahoo keeps a draft's picks to itself while it is under way, so the server follows a
Yahoo draft through the extension in the user's draft room (see
:mod:`ontheclock.adapters.yahoo.source`). The routes are ESPN's (:mod:`ontheclock.api.espn`)
under ``/api/v1/yahoo``, with the same limits, body caps and rate:

1. ``POST /api/v1/yahoo/feeds`` with the league as the extension read it from Yahoo (the
   user's login stays in their browser). The answer holds the feed's id, a write key and
   the draft's context. An auction, or a draft with no room, is refused with a message.
2. ``POST .../frames`` with the write key and the draft room's frames as they arrive (at
   least every 10 seconds; an empty batch is a heartbeat). ``POST .../goodbye`` when the
   draft tab goes away.
3. ``GET .../live`` and ``WS .../channel`` work like Sleeper's and ESPN's.

Another of the account's devices finds the draft with ``GET /api/v1/yahoo/feeds/mine``.
"""

from __future__ import annotations

import logging
import math
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
    WebSocket,
)
from pydantic import Field

from ontheclock.adapters.errors import AdapterError, NotFoundError, UnexpectedPayloadError
from ontheclock.adapters.live_feed import TooManyFeedsError
from ontheclock.adapters.yahoo.schemas import MAX_PLAYERS_SENT, YahooLeague, YahooPlayer
from ontheclock.adapters.yahoo.source import FEED_ID_PATTERN, YahooFeeds
from ontheclock.api.channel import LiveChannels
from ontheclock.api.espn import (  # the routes' shared parts are the same for every platform
    FeedStarted,
    FrameBatch,
    FramesApplied,
    Goodbye,
    LeagueId,
    MyFeed,
    MyFeeds,
    Season,
    _allowance,
    _body,
    _parse,
    _started_by,
    _unavailable,
)
from ontheclock.api.security import (
    Caller,
    ClientRateLimit,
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
from ontheclock.domain.models import ExtensionModel
from ontheclock.sessions import DraftHub
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.usage.features import UPLOAD, Feature, counts_as, not_counted

log = logging.getLogger(__name__)

MAX_START_BYTES = 2_000_000
"""A league with its settings and a list of every player is a few hundred KB."""
MAX_FRAMES_BYTES = 1_000_000
"""500 frames; ``R`` and ``P`` list every pick of the draft."""
GONE = "no such Yahoo draft feed (it may have ended)"

FeedIdPath = Annotated[str, Path(pattern=FEED_ID_PATTERN)]


class StartFeed(ExtensionModel):
    """What the extension sends to start following a Yahoo draft."""

    league_id: LeagueId
    season: Season
    league: YahooLeague
    """The league's settings and teams, account ids left out. Unknown fields are ignored."""
    players: list[YahooPlayer] = Field(default_factory=list, max_length=MAX_PLAYERS_SENT)
    """Yahoo's player list: id, name, position, team and its own rank, used to match
    players Yahoo and Sleeper don't share an id for, and as the room's list."""
    team_id: int | None = Field(default=None, ge=1, le=10_000)
    """The person's own Yahoo team, from the draft room's address."""


def get_feeds(request: Request) -> YahooFeeds:
    feeds: YahooFeeds = request.app.state.yahoo_feeds
    return feeds


def get_yahoo_hub(request: Request) -> DraftHub:
    hub: DraftHub = request.app.state.yahoo_hub
    return hub


Feeds = Annotated[YahooFeeds, Depends(get_feeds)]
Hub = Annotated[DraftHub, Depends(get_yahoo_hub)]

router = APIRouter(
    prefix="/api/v1/yahoo",
    tags=["yahoo"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


def _check_reader(request: Request, feeds: YahooFeeds, feed_id: str) -> None:
    """A feed is a private league's live board: only the account that started it (or
    the operator's shared token) may read or change it. Anyone else is told it doesn't
    exist, the same answer as for an id that was never used."""
    caller = getattr(request.state, "caller", None)
    # A feed's session outlives it for some minutes: it stays its owner's.
    if isinstance(caller, Caller) and not may_read_owned(feeds.owner_of(feed_id), caller):
        raise HTTPException(status_code=404, detail=GONE)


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
async def start_feed(request: Request, feeds: Feeds, hub: Hub) -> FeedStarted:
    """Start following a Yahoo draft for the extension in its draft room."""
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
        # A Yahoo feed is one of the account's live drafts, like a Sleeper draft. (A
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
        feeds.end(feed.feed_id)
        if isinstance(exc, AdapterError):
            raise _unavailable(exc) from exc
        raise
    return FeedStarted(
        feed_id=feed.feed_id,
        write_key=feed.write_key,
        context=feed.source.context,
        scoring_not_read=list(feed.unmapped_scoring),
    )


@router.get("/feeds/mine", response_model=MyFeeds)
@not_counted(UPLOAD)
async def my_feeds(request: Request, response: Response, feeds: Feeds) -> MyFeeds:
    """The Yahoo drafts this account's extension is following now. Read from memory:
    it costs no call to Yahoo or Sleeper."""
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
    marked stale if no batch follows within a few seconds; the feed does not end."""
    batch = _parse(Goodbye, await _body(request, 1024))
    feed = feeds.get(feed_id)
    if feed is None:
        raise HTTPException(status_code=404, detail=GONE)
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
        413: {"description": "The body is too large."},
    },
)
@not_counted(UPLOAD)
async def push_frames(
    request: Request, feed_id: FeedIdPath, feeds: Feeds, hub: Hub
) -> FramesApplied:
    """The draft room's frames, in the order they arrived, from the extension that
    started the feed."""
    batch = _parse(FrameBatch, await _body(request, MAX_FRAMES_BYTES))
    feed = feeds.get(feed_id)
    if feed is None:
        raise HTTPException(status_code=404, detail=GONE)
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
        allowance.use(caller, feed_id)
    try:
        # Keeps the session followed while its draft room talks, viewers or not.
        await hub.open(feed_id)
    except AdapterError as exc:
        log.info("Yahoo feed %s: the hub would not follow it (%s)", feed_id, type(exc).__name__)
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
    """The board of a followed Yahoo draft (the same body as Sleeper's ``/live``)."""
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
    """Who is making a team's picks in a followed Yahoo draft, as the user sees it (the
    same as Sleeper's ``/presence``)."""
    _check_reader(request, feeds, feed_id)
    try:
        session, engine = await hub.engine(feed_id)
    except AdapterError as exc:
        raise _unavailable(exc) from exc
    return say_presence(session, engine, predictions, slot, body.presence)


# The channel takes its token in its first message, so it is not under the router's
# token dependency.
channel_router = APIRouter(prefix="/api/v1/yahoo", tags=["yahoo"])


@channel_router.websocket("/feeds/{feed_id}/channel")
async def feed_channel(
    websocket: WebSocket, feed_id: Annotated[str, Path(pattern=FEED_ID_PATTERN)]
) -> None:
    """The live channel of a followed Yahoo draft: the same messages as Sleeper's."""
    channels: LiveChannels = websocket.app.state.yahoo_channels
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
