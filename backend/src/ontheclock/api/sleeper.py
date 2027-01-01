"""Read-only Sleeper endpoints.

``/live`` is the server's shared view of a draft it follows (one feed per draft, see
:mod:`ontheclock.sessions`), ``/availability`` the predictions for one team in it and
``/advice`` who that team should take; a client polls them, or uses the websocket
channel for the first two. The others are one-off lookups, mainly for checking the
adapter against real drafts.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Self

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
)
from pydantic import Field, ValidationError, model_validator

from ontheclock.adapters.errors import (
    AdapterError,
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper import SleeperClient, SleeperDraftSource
from ontheclock.api.account import note_draft_reading
from ontheclock.api.draft_clock import DraftClocks, without_no_limit
from ontheclock.api.security import (
    Caller,
    DraftAllowance,
    client_address,
    limit_client,
    require_token,
)
from ontheclock.api.shown_picks import odds_for_others, picks_for_others
from ontheclock.domain.enums import Presence
from ontheclock.domain.events import AuctionBlock, AuctionBlockChanged
from ontheclock.domain.models import DomainModel, DraftContext, DraftPick, ExtensionModel
from ontheclock.engine import DraftEngine, DraftSnapshot
from ontheclock.features import EXPERT_MIX, feature_on
from ontheclock.practice.drafts import search_form
from ontheclock.prediction.live import AvailabilityReport, PredictionUnavailableError
from ontheclock.recommend.auction import AuctionOption
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions import DraftHub, DraftSession, SessionNotReadyError, TooManySessionsError
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceNotSetUpError,
    AdviceService,
    ProjectionsUnavailableError,
    ServedAdvice,
)
from ontheclock.sessions.predictions import (
    PredictionBusyError,
    PredictionService,
    PredictionsNotSetUpError,
)
from ontheclock.sessions.report import ReportService, ServedReport
from ontheclock.usage.features import ON_THE_WAY, UPLOAD, Feature, counts_as, not_counted

router = APIRouter(
    prefix="/api/v1/sleeper",
    tags=["sleeper"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

SleeperIdPath = Annotated[str, Path(pattern=r"^\d{1,25}$")]
"""Sleeper ids are numbers. Anything else never reaches the outbound URL."""


def get_sleeper_client(request: Request) -> SleeperClient:
    client: SleeperClient = request.app.state.sleeper_client
    return client


Client = Annotated[SleeperClient, Depends(get_sleeper_client)]


def get_draft_hub(request: Request) -> DraftHub:
    hub: DraftHub = request.app.state.draft_hub
    return hub


Hub = Annotated[DraftHub, Depends(get_draft_hub)]


def get_predictions(request: Request) -> PredictionService:
    service: PredictionService = request.app.state.predictions
    return service


Predictions = Annotated[PredictionService, Depends(get_predictions)]


def get_advice(request: Request) -> AdviceService:
    service: AdviceService = request.app.state.advice
    return service


Advice = Annotated[AdviceService, Depends(get_advice)]


def get_reports(request: Request) -> ReportService | None:
    service: ReportService | None = getattr(request.app.state, "reports", None)
    return service


Reports = Annotated[ReportService | None, Depends(get_reports)]


async def followed(
    request: Request, hub: DraftHub, draft_id: str
) -> tuple[DraftSession, DraftEngine]:
    """The followed draft, once the caller's account may follow one more (see
    :class:`DraftAllowance`); raises the HTTP error to answer with otherwise."""
    allowance: DraftAllowance | None = getattr(request.app.state, "draft_allowance", None)
    caller = getattr(request.state, "caller", None)
    viewer = caller.key if isinstance(caller, Caller) else None
    if allowance is None or not isinstance(caller, Caller):
        try:
            return await hub.engine(draft_id, viewer=viewer)
        except AdapterError as exc:
            raise _to_http(exc) from exc
    new = not allowance.has(caller, draft_id)
    refused = allowance.use(caller, draft_id)
    if refused is not None:
        raise HTTPException(status_code=429, detail=refused, headers={"Retry-After": "60"})
    try:
        return await hub.engine(draft_id, viewer=viewer)
    except AdapterError as exc:
        if new:
            allowance.forget(caller, draft_id)
        raise _to_http(exc) from exc


def _to_http(exc: Exception) -> HTTPException:
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, UnexpectedPayloadError):
        return HTTPException(status_code=502, detail=f"Unexpected data from Sleeper: {exc}")
    # Ours, not Sleeper's: say so, and say when it is worth asking again.
    if isinstance(exc, TooManySessionsError):
        return HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "60"})
    if isinstance(exc, SessionNotReadyError):
        return HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "2"})
    return HTTPException(status_code=503, detail=f"Sleeper is unavailable: {exc}")


_ADAPTER_ERRORS = (NotFoundError, PlatformUnavailableError, UnexpectedPayloadError)


@router.get("/drafts/{draft_id}/context", response_model=DraftContext)
@not_counted(ON_THE_WAY)
async def draft_context(draft_id: SleeperIdPath, client: Client) -> DraftContext:
    try:
        return await SleeperDraftSource(client, draft_id).load_context()
    except _ADAPTER_ERRORS as exc:
        raise _to_http(exc) from exc


@router.get("/drafts/{draft_id}/picks", response_model=list[DraftPick])
@not_counted(ON_THE_WAY)
async def draft_picks(request: Request, draft_id: SleeperIdPath, client: Client) -> list[DraftPick]:
    held = getattr(request.app.state, "sleeper_players", None)
    try:
        players = None if held is None else held.positions
        source = SleeperDraftSource(client, draft_id, players=players)
        return await source.fetch_picks(await source.load_context())
    except _ADAPTER_ERRORS as exc:
        raise _to_http(exc) from exc


@router.get("/leagues/{league_id}/draft", response_model=DraftContext)
@not_counted(ON_THE_WAY)
async def league_draft_context(league_id: SleeperIdPath, client: Client) -> DraftContext:
    try:
        source = await SleeperDraftSource.for_league(client, league_id)
        return await source.load_context()
    except _ADAPTER_ERRORS as exc:
        raise _to_http(exc) from exc


# ------------------------------------------------------------------ live drafts


class LiveDraft(DomainModel):
    """A draft the server is following, as of its last look at the platform."""

    feed: Literal["following", "finished", "stopped"]
    """``following``: the board is kept up to date (``snapshot.stale`` says if the
    platform can't be reached right now). ``finished``: the draft is over and this is
    the final board. ``stopped``: the server gave up on the platform; this is the last
    board it saw, and asking again in a little while starts a new attempt."""
    feed_error: str | None = None
    """Why the feed stopped, for ``stopped``."""
    snapshot: DraftSnapshot
    pause_start_minute: int | None = None
    """Sleeper's nightly pause of a slow draft, in minutes after midnight UTC: the pick
    clock stands still from here to ``pauseEndMinute`` (which may be the next day). Both
    ``None`` when there is no pause."""
    pause_end_minute: int | None = None


class AuctionBlockNow(DomainModel):
    """Who is up for bids in a Sleeper auction, as the draft's feed last read it."""

    block: AuctionBlock | None
    """``None``: nobody is up (a team is choosing whom to put up, the draft isn't
    running, or it isn't an auction)."""
    nominating_slot: int | None = None
    """With nobody up: the board column of the team choosing whom to put up, when the
    draft says. ``None``: not known."""
    at: datetime | None
    """Sleeper's time for the action that left the block so: of two words on the
    block, the later one holds."""
    sent_at: datetime
    """The server's clock as this was sent. ``block.endsAt`` is Sleeper's clock, which
    the server's keeps close to: count down to it by your own clock less how far that
    runs ahead of this one."""

    @classmethod
    def of(cls, news: AuctionBlockChanged | None) -> Self:
        return cls(
            block=None if news is None else news.block,
            nominating_slot=None if news is None else news.nominating_slot,
            at=None if news is None else news.at,
            sent_at=datetime.now(UTC),
        )


def feed_state(session: DraftSession) -> Literal["following", "finished", "stopped"]:
    if not session.ended:
        return "following"
    return "stopped" if session.stopped_short else "finished"


@router.get(
    "/drafts/{draft_id}/live",
    response_model=LiveDraft,
    responses={204: {"description": "Nothing has changed since version `since`."}},
)
@counts_as(Feature.LIVE_DRAFT)
async def live_draft(
    request: Request,
    draft_id: SleeperIdPath,
    hub: Hub,
    since: Annotated[
        int | None,
        Query(ge=0, description="The `snapshot.version` the client already has."),
    ] = None,
) -> LiveDraft | Response:
    """The draft's board, teams and turn order, from the feed everyone watching this
    draft shares. The first request for a draft starts the feed and waits for its first
    full read; asking keeps it running, and it is dropped after a few minutes without
    requests. Pass ``since`` to get an empty 204 while nothing has changed."""
    session, engine = await followed(request, hub, draft_id)
    feed = feed_state(session)
    if since == engine.version and feed == "following":
        return Response(status_code=204)
    channels = getattr(request.app.state, "live_channels", None)
    clocks: DraftClocks | None = None if channels is None else channels.clocks
    pause = None if clocks is None else await clocks.pause(engine)
    return LiveDraft(
        feed=feed,
        feed_error=None if session.error is None else str(session.error),
        snapshot=without_no_limit(engine.snapshot()),
        pause_start_minute=None if pause is None else pause[0],
        pause_end_minute=None if pause is None else pause[1],
    )


MAX_FEED_BYTES = 1_000_000
"""A snake draft's picks are about 200 KB; an auction's, with its draft, a little more."""


class DraftFeed(DomainModel):
    """What the extension read from Sleeper's API in the person's own browser: the
    answers of ``/draft/<id>/picks`` and, optionally, ``/draft/<id>`` and
    ``/draft/<id>/traded_picks``. Used like the
    server's own reads, checked the same way, and checked against Sleeper itself (see
    :mod:`ontheclock.adapters.sleeper.source`)."""

    picks: list[dict[str, Any]] = Field(default_factory=list, max_length=1000)
    draft: dict[str, Any] | None = None
    traded_picks: list[dict[str, Any]] | None = Field(default=None, max_length=1000)
    unreadable: bool = False
    """The extension could not read Sleeper: no picks, only this (see
    :meth:`SleeperDraftSource.feed_unreadable`)."""

    @model_validator(mode="after")
    def _picks_or_unreadable(self) -> DraftFeed:
        if self.unreadable:
            if self.picks or self.draft is not None or self.traded_picks is not None:
                raise ValueError("an unreadable notice carries no picks")
        elif "picks" not in self.model_fields_set:
            raise ValueError("picks are required")
        return self


class FeedTaken(DomainModel):
    taken: bool
    """False when the server can't use it (the draft is over)."""


@router.post(
    "/drafts/{draft_id}/feed",
    response_model=FeedTaken,
    responses={
        413: {"description": "The body is too large."},
        422: {"description": "Not what Sleeper's API sends for this draft."},
        429: {"description": "The account follows as many drafts as it may."},
        503: {"description": "The server is following as many drafts as it allows."},
    },
)
@not_counted(UPLOAD)
async def feed_draft(
    request: Request,
    draft_id: SleeperIdPath,
    hub: Hub,
    background: BackgroundTasks,
    by: Annotated[
        Literal["page"] | None,
        Query(description="`page`: the draft page read them, not the extension."),
    ] = None,
) -> FeedTaken:
    """The picks of this draft as the extension read them from Sleeper. While they keep
    coming the server makes (almost) no Sleeper calls of its own for the draft, so this is
    what lets many drafts run at once. Starts the draft's feed if there is none; nothing
    in the body is trusted beyond what the server's own reads are."""
    declared = request.headers.get("content-length")
    if declared is not None and (not declared.isdecimal() or int(declared) > MAX_FEED_BYTES):
        raise HTTPException(status_code=413, detail="the body is too large")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_FEED_BYTES:
            raise HTTPException(status_code=413, detail="the body is too large")
    try:
        feed = DraftFeed.model_validate_json(bytes(body))
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="unreadable request") from exc
    caller = getattr(request.state, "caller", None)
    if feed.unreadable:
        # Only about a draft that is already followed: it opens nothing and takes no
        # place, and only the account that feeds it can drop what it fed.
        existing = hub.get(draft_id)
        if existing is None:
            return FeedTaken(taken=False)
        viewer = caller.key if isinstance(caller, Caller) else None
        return FeedTaken(taken=existing.feed_unreadable(viewer))
    allowance: DraftAllowance | None = getattr(request.app.state, "draft_allowance", None)
    held: tuple[DraftAllowance, Caller] | None = None
    if allowance is not None and isinstance(caller, Caller):
        if not allowance.has(caller, draft_id):
            held = (allowance, caller)  # a place this call takes, given back on failure
        refused = allowance.use(caller, draft_id)
        if refused is not None:
            raise HTTPException(status_code=429, detail=refused, headers={"Retry-After": "60"})
    try:
        session = await hub.open(
            draft_id, fed=True, owner=caller.key if isinstance(caller, Caller) else None
        )
        if isinstance(caller, Caller):
            session.watched_by(caller.key)  # before the feed: it may make the draft shared
        taken = session.feed(feed.picks, feed.draft, feed.traded_picks)
        # The note says that the extension works, so the draft page's own reads don't count.
        if taken and feed.picks and by != "page":
            done = isinstance(feed.draft, dict) and feed.draft.get("status") == "complete"
            note_draft_reading(
                request, background, "sleeper", draft_id, len(feed.picks), complete=done
            )
        return FeedTaken(taken=taken)
    except (UnexpectedPayloadError, AdapterError) as exc:
        if held is not None:
            held[0].forget(held[1], draft_id)
        if isinstance(exc, UnexpectedPayloadError):
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        raise _to_http(exc) from exc


@router.get("/drafts/{draft_id}/block", response_model=AuctionBlockNow)
@counts_as(Feature.LIVE_DRAFT)
async def auction_block(request: Request, draft_id: SleeperIdPath, hub: Hub) -> AuctionBlockNow:
    """In an auction: who is up for bids, the high bid and which team holds it, from the
    feed everyone watching this draft shares (it reads an auction's draft every couple
    of seconds). Starts the feed like ``/live``. The live channel sends the same body
    as each change comes in (``type: "block"``)."""
    session, _engine = await followed(request, hub, draft_id)
    return AuctionBlockNow.of(session.block)


# ------------------------------------------------------------------ predictions


@router.get(
    "/drafts/{draft_id}/availability",
    response_model=AvailabilityReport,
    responses={
        204: {"description": "The draft has not changed since version `since`."},
        409: {"description": "This draft can't be predicted; the detail says why."},
        503: {
            "description": "Predictions are not set up on this server, or (with "
            "`Retry-After`) the report is not ready yet or the queue is full."
        },
    },
)
@counts_as(Feature.LIVE_DRAFT)
async def draft_availability(
    request: Request,
    draft_id: SleeperIdPath,
    hub: Hub,
    predictions: Predictions,
    slot: Annotated[int, Query(ge=1, le=64, description="The team's column on the board.")],
    since: Annotated[
        int | None,
        Query(ge=0, description="The `engineVersion` of the report the client already has."),
    ] = None,
    top: Annotated[
        int, Query(ge=1, le=1000, description="Players to return, best ADP first.")
    ] = 150,
) -> AvailabilityReport | Response:
    """For the team in ``slot``: the chance each player on the board is still there at
    its next pick and at the one after, the likeliest pick of the team on the clock, and
    how each opponent has been drafting. Worked out from the shared feed of the draft
    (see ``/live``), once per pick however many people ask."""
    session, engine = await followed(request, hub, draft_id)
    manager_id = engine.context.slot_to_manager_id.get(slot)
    if manager_id is None:
        raise HTTPException(status_code=404, detail=f"no team in slot {slot} of this draft")
    if since == engine.version:
        return Response(status_code=204)
    try:
        report = await predictions.availability(session, manager_id, client=client_address(request))
    except PredictionsNotSetUpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PredictionUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PredictionBusyError as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "2"}) from exc
    return await odds_for_others(report, session.engine, picks_for_others(request), top)


# ------------------------------------------------- the user's word on a team


class SayPresence(ExtensionModel):
    """Who is making a team's picks, as the user sees it."""

    presence: Presence
    """``autopick``: the platform is picking for the team. ``present``: its manager
    is at the keyboard. ``auto``: take the word back and let the model judge."""


class TeamPresence(DomainModel):
    slot: int
    presence: Presence


class SaidPresence(DomainModel):
    """What has been said about the draft's teams; teams left to the model are not
    listed."""

    teams: list[TeamPresence]


def say_presence(
    session: DraftSession,
    engine: DraftEngine,
    predictions: PredictionService,
    slot: int,
    presence: Presence,
    client: str | None = None,
) -> SaidPresence:
    """Record the word on the team in ``slot`` for the caller's account (``client``) and
    answer with what now holds for it (shared by the Sleeper and ESPN routes)."""
    slots = engine.context.slot_to_manager_id
    manager_id = slots.get(slot)
    if manager_id is None:
        raise HTTPException(status_code=404, detail=f"no team in slot {slot} of this draft")
    said = predictions.set_presence(session, manager_id, presence, client)
    return SaidPresence(
        teams=[
            TeamPresence(slot=team, presence=said[manager])
            for team, manager in sorted(slots.items())
            if manager in said
        ]
    )


SLOT_SAID = Query(ge=1, le=64, description="The column of the team the word is about.")


@router.put("/drafts/{draft_id}/presence", response_model=SaidPresence)
@counts_as(Feature.LIVE_DRAFT)
async def draft_presence(
    request: Request,
    draft_id: SleeperIdPath,
    hub: Hub,
    predictions: Predictions,
    body: SayPresence,
    slot: Annotated[int, SLOT_SAID],
) -> SaidPresence:
    """Tell the predictions who is making a team's picks, over what they read from the
    picks themselves: a seat you can see is on autopick, or a manager you know is
    there. It holds for the caller's own account only, until it is set back to ``auto``:
    nobody else's odds or advice change. The next ``/availability`` and ``/advice`` (and
    the channel, by itself) reflect it.
    """
    session, engine = await followed(request, hub, draft_id)
    return say_presence(session, engine, predictions, slot, body.presence, client_address(request))


# ----------------------------------------------------------------------- advice


async def _advised(
    request: Request, session: DraftSession, advice: AdviceService, manager_id: str
) -> ServedAdvice:
    """The advice for a team, with what can go wrong said as HTTP."""
    try:
        served = await advice.advice(
            session,
            manager_id,
            client=client_address(request),
            owner=feature_on(request, EXPERT_MIX),
        )
    except AdviceNotSetUpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AdviceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ProjectionsUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail=str(exc), headers={"Retry-After": "60"}
        ) from exc
    except (AdviceBusyError, PredictionBusyError) as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "2"}) from exc
    return served


@router.get(
    "/drafts/{draft_id}/advice",
    response_model=ServedAdvice,
    responses={
        204: {"description": "The draft has not changed since version `since`."},
        409: {"description": "There is no advice for this draft; the detail says why."},
        503: {
            "description": "Advice is not set up on this server, or (with `Retry-After`) "
            "it is not ready yet, the queue is full, or the projections can't be read."
        },
    },
)
@counts_as(Feature.LIVE_DRAFT)
async def draft_advice(
    request: Request,
    draft_id: SleeperIdPath,
    hub: Hub,
    advice: Advice,
    slot: Annotated[int, Query(ge=1, le=64, description="The team's column on the board.")],
    since: Annotated[
        int | None,
        Query(ge=0, description="The `advice.engineVersion` the client already has."),
    ] = None,
    top: Annotated[int, Query(ge=1, le=200, description="Options to return, best first.")] = 30,
) -> ServedAdvice | Response:
    """Who the team in ``slot`` should take at its next pick: every player left, by
    what he adds to this team now plus what the team can expect from its following
    pick if he is taken. It uses projected season points in the league's own scoring
    and, when the draft can be predicted, the chances from ``/availability``. Without
    them players are ranked by what they add today and ``noOddsBecause`` says why."""
    session, engine = await followed(request, hub, draft_id)
    manager_id = engine.context.slot_to_manager_id.get(slot)
    if manager_id is None:
        raise HTTPException(status_code=404, detail=f"no team in slot {slot} of this draft")
    if since == engine.version:
        return Response(status_code=204)
    served = await _advised(request, session, advice, manager_id)
    return served.top(top)


# ----------------------------------------------------------------------- report


@router.get(
    "/drafts/{draft_id}/report",
    response_model=ServedReport,
    responses={
        409: {
            "description": "There is no report for this draft (it is not over yet, or "
            "there is no advice for it); the detail says why."
        },
        503: {
            "description": "Reports are not set up on this server, or (with `Retry-After`) "
            "the report is still being worked out or the projections can't be read."
        },
    },
)
@counts_as(Feature.DRAFT_REPORT)
async def draft_report(
    request: Request, draft_id: SleeperIdPath, hub: Hub, reports: Reports
) -> ServedReport:
    """Once the draft is over: every team graded and the league power-ranked, from the
    league's season played out a couple of thousand times (projected points, weekly
    win rate, playoff and title odds), each team's lineup slot by slot against the
    league, and the same picks against the platform's ADP."""
    if reports is None:
        raise HTTPException(status_code=503, detail="draft reports are not set up on this server")
    session, _engine = await followed(request, hub, draft_id)
    try:
        return await reports.report(
            session, owner=feature_on(request, EXPERT_MIX), others=picks_for_others(request)
        )
    except AdviceNotSetUpError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AdviceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ProjectionsUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail=str(exc), headers={"Retry-After": "60"}
        ) from exc
    except AdviceBusyError as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "2"}) from exc


FOUND_ROWS = 8
"""Rows one look-up past the sheet's list returns at most."""


class AuctionFoundRows(DomainModel):
    """Players of an auction's sheet found by name, those past its list included."""

    engine_version: int
    """The board these rows were worked out on (``advice.engineVersion``)."""
    rows: tuple[AuctionOption, ...]


@router.get(
    "/drafts/{draft_id}/find",
    response_model=AuctionFoundRows,
    responses={
        409: {"description": "There is no auction advice for this draft."},
        503: {"description": "Advice is not set up or not ready yet."},
    },
)
@not_counted(ON_THE_WAY)
async def auction_sheet_rows(
    request: Request,
    draft_id: SleeperIdPath,
    hub: Hub,
    advice: Advice,
    slot: Annotated[int, Query(ge=1, le=64, description="The team's column on the board.")],
    name: Annotated[str, Query(min_length=3, max_length=60, description="Part of a name.")],
) -> AuctionFoundRows:
    """In an auction: up to eight players still for sale whose name holds ``name``, from
    the whole of the team's sheet. ``/advice`` and the live channel send only its first
    players. Nothing is worked out that ``/advice`` would not."""
    session, engine = await followed(request, hub, draft_id)
    manager_id = engine.context.slot_to_manager_id.get(slot)
    if manager_id is None:
        raise HTTPException(status_code=404, detail=f"no team in slot {slot} of this draft")
    served = await _advised(request, session, advice, manager_id)
    sheet = served.advice.auction
    if sheet is None:
        raise HTTPException(status_code=409, detail="this draft is not an auction")
    wanted = search_form(name)
    return AuctionFoundRows(
        engine_version=served.advice.engine_version,
        rows=sheet.named(lambda other: wanted != "" and wanted in search_form(other), FOUND_ROWS),
    )
