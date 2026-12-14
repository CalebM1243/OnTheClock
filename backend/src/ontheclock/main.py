"""FastAPI application entry point (``uvicorn ontheclock.main:app``)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sqlite3
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request

from ontheclock import __version__
from ontheclock.accounts import AccountStore
from ontheclock.adapters.espn.source import EspnFeed, EspnFeeds, FeedLimits
from ontheclock.adapters.ratelimit import Limiter, LimiterChain, RateLimiter
from ontheclock.adapters.sleeper import SleeperClient, SleeperDraftSource
from ontheclock.adapters.sleeper.client import redacting_logs
from ontheclock.adapters.sleeper.source import PollingConfig
from ontheclock.api import admin, admin_models, channel, espn, imports, sleeper, stats, web
from ontheclock.api.channel import ChannelLimits, LiveChannels, channels_for
from ontheclock.api.security import Caller, ClientRateLimit, DraftAllowance, Gate
from ontheclock.config import Settings, get_settings
from ontheclock.domain.enums import Platform
from ontheclock.imports import IMPORTS_FILE, ImportStore
from ontheclock.model_upload import ModelSwapper
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.sealing import DataKey, SealError
from ontheclock.sessions import DraftHub, SessionLimits
from ontheclock.sessions.advice import AdviceLimits, AdviceService, ProjectionStore
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.sessions.findings import FindingsLimits, FindingsSource
from ontheclock.sessions.history import (
    EspnHistory,
    HistorySettings,
    PlatformHistory,
    SleeperHistory,
)
from ontheclock.sessions.predictions import (
    ModelStore,
    PredictionLimits,
    PredictionService,
)
from ontheclock.sessions.room_list import EspnRoomList, RoomLists, SleeperRoomList

log = logging.getLogger(__name__)

BACKGROUND_BURST = 20
"""Calls outside live polling that may go without waiting on each other."""


def create_app(
    settings: Settings | None = None, *, polling: PollingConfig | None = None
) -> FastAPI:
    """``polling`` sets how the server follows live drafts (the defaults suit Sleeper;
    tests pass faster ones)."""
    settings = settings or get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx logs every outgoing URL at INFO: one line per poll, and some URLs hold
    # account ids. The Sleeper client redacts those lines; the server doesn't want the
    # rest either.
    # httpx2 is the same library under its new name (the model SDK and the test
    # client use it); it logs the same line per request.
    for noisy in ("httpx", "httpcore", "httpx2", "httpcore2"):
        logging.getLogger(noisy).setLevel(max(logging.WARNING, logging.getLogger().level))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with (
            (
                AccountStore(settings.accounts_db)
                if settings.accounts_db is not None
                else contextlib.nullcontext()
            ) as accounts,
            _import_store(settings) as imported,
        ):
            app.state.accounts = app.state.gate.accounts = accounts
            app.state.imports = imported
            try:
                async with serving(app):
                    yield
            finally:
                app.state.accounts = app.state.gate.accounts = None
                app.state.imports = None

    @asynccontextmanager
    async def serving(app: FastAPI) -> AsyncIterator[None]:
        # One budget for every Sleeper call this process makes, whoever asked for it.
        limiter = RateLimiter(
            settings.sleeper_calls_per_minute,
            max_wait_seconds=settings.sleeper_max_wait_seconds,
        )
        # Following live drafts is what must not fall behind, so everything else takes a
        # turn at a slower limiter first and can only ever use its share of the budget.
        # A lookup is a handful of calls: they go together (the shared limiter still
        # spaces them), and the share is what holds over a minute.
        background = RateLimiter(
            settings.sleeper_background_calls_per_minute,
            burst=BACKGROUND_BURST,
            max_wait_seconds=settings.sleeper_max_wait_seconds,
        )

        # Reading a draft's past drafts is up to about 130 calls in no hurry. It waits
        # its turn at a limiter of its own, at half the background share and with no
        # time limit on the wait, so it neither fails for queueing nor crowds out
        # lookups. (A league's own history is a dozen calls: those go together.)
        patient = RateLimiter(
            settings.sleeper_background_calls_per_minute / 2, burst=BACKGROUND_BURST
        )

        async with (
            _sleeper_client(settings, limiter) as live,
            _sleeper_client(settings, LimiterChain(background, limiter)) as client,
            _sleeper_client(settings, LimiterChain(patient, background, limiter)) as reader,
        ):
            hub = DraftHub(
                lambda draft_id: SleeperDraftSource(live, draft_id, config=polling),
                SessionLimits(
                    max_sessions=settings.live_drafts_limit,
                    idle_seconds=settings.live_idle_seconds,
                    ready_timeout_seconds=settings.live_ready_timeout_seconds,
                ),
                # A feed's error text is sent to clients (`feedError`) and logged.
                feed_scope=redacting_logs,
            )
            projections = _projection_store(settings, client)
            predictions = await _predictions(app, settings, reader, projections)
            advice = _advice_service(settings, projections, predictions)
            app.state.advice = advice
            app.state.sleeper_client = client
            app.state.sleeper_limiter = limiter
            app.state.sleeper_background_limiter = background
            app.state.draft_hub = hub
            app.state.predictions = predictions
            channels = channels_for(
                hub,
                predictions,
                app.state.gate,
                _channel_limits(settings),
                advice=advice,
                drafts=app.state.draft_allowance,
            )
            app.state.live_channels = channels
            # ESPN drafts: fed by the extension in the draft room, so they cost no
            # platform calls; only matching their players reads Sleeper (once a day).
            espn_feeds, espn_hub, espn_channels, sleeper_players = espn_parts(
                settings,
                client,
                predictions,
                advice,
                gate=app.state.gate,
                drafts=app.state.draft_allowance,
            )
            app.state.espn_feeds = espn_feeds
            app.state.espn_hub = espn_hub
            app.state.espn_channels = espn_channels
            app.state.sleeper_players = sleeper_players
            try:
                yield
            finally:
                # First the people watching: they are told, then nothing asks any more.
                await channels.close()
                await espn_channels.close()
                await advice.close()
                await predictions.close()
                espn_feeds.close()
                await espn_hub.close()
                await sleeper_players.close()
                # Before the clients close: a feed must not poll with a closed client.
                await hub.close()

    if problem := settings.api_token_problem:
        # Refuse to start with a token that could be guessed; the message has no token.
        raise RuntimeError(problem)
    production = settings.environment == "production"
    # The interactive docs and the schema are for development; a deployed server keeps
    # its surface to what the clients use. (Scripts read app.openapi() directly.)
    app = FastAPI(
        title="OnTheClock",
        version=__version__,
        lifespan=lifespan,
        docs_url=None if production else "/docs",
        redoc_url=None if production else "/redoc",
        openapi_url=None if production else "/openapi.json",
    )
    app.state.settings = settings
    # The accounts file is opened when the server starts (the lifespan): until then the
    # gate has no accounts, which in production means closed.
    app.state.accounts = None
    app.state.imports = None
    app.state.gate = Gate(settings, None)
    app.state.client_limit = ClientRateLimit(settings.api_requests_per_minute)
    app.state.draft_allowance = DraftAllowance(
        settings.live_drafts_per_account, settings.live_idle_seconds
    )
    if production and settings.api_token is None and settings.accounts_db is None:
        logging.getLogger(__name__).warning(
            "neither ONTHECLOCK_ACCOUNTS_DB nor ONTHECLOCK_API_TOKEN is set: "
            "the API answers 503 until one is"
        )
    web.add_security_headers(app, hsts=production)
    for router in (
        sleeper.router,
        channel.router,
        espn.router,
        imports.router,
        espn.channel_router,
    ):
        app.include_router(router)
    stats.add_routes(app)
    _include_admin(app, settings)
    if settings.dashboard_dir is not None:
        web.mount_dashboard(app, settings.dashboard_dir)

    _add_healthz(app, settings)

    return app


def _add_healthz(app: FastAPI, settings: Settings) -> None:
    """The liveness probe, which also tells a deploy which commit answers and whether
    it has its models."""
    # "present", "missing" or "unreadable" once a deployed server has read its models
    # at startup; None: not read yet (/healthz then looks for the files).
    app.state.models_status = None

    @app.get("/healthz", tags=["ops"])
    async def healthz(request: Request) -> dict[str, str]:
        """Liveness probe for Railway / Docker."""
        return {
            "status": "ok",
            "version": __version__,
            "environment": settings.environment,
            # For the deploy's own check (deploy/ci-deploy.sh): is the new server the
            # one answering, and did it find its models. Both are public facts (the
            # repository is public); no path is shown.
            "commit": settings.deployed_commit or "unknown",
            "models": request.app.state.models_status
            or ("present" if _models_present(settings.models_dir) else "missing"),
            # Whether managers start from their past drafts (league history and
            # profiles): off when no exclusion list is configured or seasons is 0.
            "history": "on" if _history_on(settings) else "off",
        }


async def _predictions(
    app: FastAPI, settings: Settings, reader: SleeperClient, projections: ProjectionStore | None
) -> PredictionService:
    """The prediction service. A deployed server reads its models now, not at the first
    prediction: code and models are deployed separately (docs/DEPLOY.md), and the
    deploy's check (/healthz) must see a models folder this code can't read."""
    store = _model_store(settings)
    if settings.environment == "production" or settings.deployed_commit:
        app.state.models_status = await _check_models(store, settings.models_dir)
    if store is not None and settings.models_dir is not None and _uploads_on(settings):
        app.state.model_swapper = ModelSwapper(settings.models_dir, store)
    return _prediction_service(
        settings, reader, projections, store, lambda: getattr(app.state, "espn_feeds", None)
    )


def _import_store(settings: Settings) -> contextlib.AbstractContextManager[ImportStore | None]:
    """Imported league drafts are kept beside the accounts, for accounts only.

    In production only sealed, with the data key and the hashing salt from the host's
    variables (security review H1); without them, or if the key can't open what is
    stored, nothing new is kept or read and the server still runs (imports are a bonus,
    never what a draft needs). What is already stored can still be deleted then
    (:meth:`ImportStore.for_deletion`). The reason is logged, never a secret."""
    if settings.accounts_db is None:
        return contextlib.nullcontext()
    path = settings.accounts_db.with_name(IMPORTS_FILE)
    salt = (
        None
        if settings.import_salt is None
        else bytes.fromhex(settings.import_salt.get_secret_value())
    )
    missing = [
        name
        for name, value in (
            ("ONTHECLOCK_DATA_KEY", settings.data_key),
            ("ONTHECLOCK_IMPORT_SALT", settings.import_salt),
        )
        if value is None
    ]
    if settings.environment == "production" and missing:
        log.warning("imported league drafts are not kept: %s not set", " and ".join(missing))
        return _imports_for_deletion(path, salt)
    key = None if settings.data_key is None else DataKey(settings.data_key.get_secret_value())
    try:
        return ImportStore(path, salt=salt, key=key)
    except SealError as exc:
        log.error("imported league drafts are not kept: %s", exc)
        return _imports_for_deletion(path, salt)


def _imports_for_deletion(
    path: Path, salt: bytes | None
) -> contextlib.AbstractContextManager[ImportStore | None]:
    """What is stored stays deletable while imports are off. No file: nothing to do."""
    if not path.exists():
        return contextlib.nullcontext()
    try:
        return ImportStore.for_deletion(path, salt=salt)
    except (sqlite3.Error, RuntimeError) as exc:
        log.error("imported league drafts can't even be deleted (%s)", type(exc).__name__)
        return contextlib.nullcontext()


def _history_on(settings: Settings) -> bool:
    """Whether past drafts are read for the drafts followed (models are needed too)."""
    return settings.profile_exclusions_file is not None and settings.history_seasons > 0


def _uploads_on(settings: Settings) -> bool:
    """Whether the models may be replaced through the API: the folder is the one kept on
    the volume (the entrypoint says so) and a token that may do it is set."""
    return (
        settings.model_uploads
        and settings.models_dir is not None
        and (settings.models_token is not None or settings.admin_token is not None)
    )


def _include_admin(app: FastAPI, settings: Settings) -> None:
    """The operator's routes, each only when its token is set."""
    if settings.admin_token is not None:
        app.include_router(admin.router)
    if _uploads_on(settings):
        app.include_router(admin_models.router)
    # Set once the server has started (the models' store exists only then).
    app.state.model_swapper = None


MODEL_FILES = ("archetypes.json", "adp.json")
"""What :class:`ModelStore` (its default model) reads from the models folder."""


def _models_present(models_dir: Path | None) -> bool:
    """Whether the models folder has the files predictions load (a cheap look, no
    parsing: a folder that can't be parsed still shows up as failed predictions)."""
    if models_dir is None:
        return False
    return all((models_dir / name).is_file() for name in MODEL_FILES)


MODEL_CHECK_SECONDS = 60.0
"""How long startup waits for the models to load (about a second for the real ones);
Railway's health check allows 120 s for the whole start."""


async def _check_models(store: ModelStore | None, models_dir: Path | None) -> str:
    """Loads the models once, off the event loop: "present" if they load, "missing"
    without the files, "unreadable" if they don't load. The loaded models stay in
    ``store`` for the predictions. Never raises: a server without models still serves
    everything else."""
    if store is None or not _models_present(models_dir):
        return "missing"
    try:
        await asyncio.wait_for(asyncio.to_thread(store.loaded), MODEL_CHECK_SECONDS)
    except Exception as exc:  # a boundary: any bad file means "unreadable"
        # A wrong-shaped file can raise anything (AttributeError for a list, ...); a
        # server that can't read its models must still start and say so.
        logging.getLogger(__name__).warning(
            "the models folder could not be read at startup (%s)", type(exc).__name__
        )
        return "unreadable"
    return "present"


def _model_store(settings: Settings) -> ModelStore | None:
    """The models folder's store (none without a folder)."""
    if settings.models_dir is None:
        return None
    return ModelStore(settings.models_dir, runs=settings.prediction_runs)


def _sleeper_client(settings: Settings, limit: Limiter) -> SleeperClient:
    """A Sleeper client that waits its turn at ``limit``."""
    return SleeperClient(
        base_url=settings.sleeper_base_url,
        projections_url=settings.sleeper_projections_url,
        timeout_seconds=settings.sleeper_timeout_seconds,
        backoff_seconds=settings.sleeper_retry_backoff_seconds,
        limiter=limit,
    )


def _advice_limits(settings: Settings) -> AdviceLimits:
    return AdviceLimits(
        timeout_seconds=settings.advice_timeout_seconds,
        per_client=settings.advice_per_client,
        projections_ttl_seconds=settings.advice_projections_hours * 3600,
    )


def _projection_store(settings: Settings, client: SleeperClient) -> ProjectionStore | None:
    """Sleeper's season projections (when set), held for the advice and for the draft
    room's own list: one call every few hours, from the share that is not live polling
    (``client`` uses the background share)."""
    if settings.advice_projections != "sleeper":
        return None
    return ProjectionStore(client.get_season_projections, _advice_limits(settings))


def _prediction_service(
    settings: Settings,
    reader: SleeperClient,
    projections: ProjectionStore | None,
    store: ModelStore | None,
    espn_feeds: Callable[[], EspnFeeds | None] = lambda: None,
) -> PredictionService:
    """Pick predictions from the models folder (none without one), starting each manager
    from the league's past drafts when the exclusion list is set; ``reader`` is the
    client with the patient limiter, for reading past drafts. The draft room's own
    list is read from ``projections`` (unless turned off)."""
    history = None
    exclusions = settings.profile_exclusions_file
    if store is not None and exclusions is not None and _history_on(settings):
        history_settings = HistorySettings(
            exclusions_file=exclusions,
            salt_file=settings.profile_salt_file,
            seasons=settings.history_seasons,
        )
        history = PlatformHistory(
            {
                Platform.SLEEPER: SleeperHistory(reader, store.loaded, history_settings),
                Platform.ESPN: EspnHistory(
                    _feed_history(espn_feeds), store.loaded, history_settings
                ),
            }
        )
    return PredictionService(
        store.predictor_for if store is not None else None,
        PredictionLimits(
            runs=settings.prediction_runs,
            workers=settings.prediction_workers,
            timeout_seconds=settings.prediction_timeout_seconds,
            max_drafts=2 * settings.live_drafts_limit,
            per_client=settings.prediction_per_client,
            history_timeout_seconds=settings.history_timeout_seconds,
        ),
        history=history,
        room_list=_room_lists(settings, projections, espn_feeds),
    )


def _feed_history(
    espn_feeds: Callable[[], EspnFeeds | None],
) -> Callable[[str], tuple[Sequence[CorpusDraft], Sequence[str]] | None]:
    """The past drafts an ESPN feed was started with, by feed id (see EspnHistory)."""

    def sent(feed_id: str) -> tuple[Sequence[CorpusDraft], Sequence[str]] | None:
        feeds = espn_feeds()
        feed = feeds.get(feed_id) if feeds is not None else None
        return None if feed is None else (feed.history, feed.history_notes)

    return sent


def _room_lists(
    settings: Settings,
    projections: ProjectionStore | None,
    espn_feeds: Callable[[], EspnFeeds | None],
) -> RoomLists | None:
    """The draft room's own list: Sleeper's from its projections (when held), ESPN's
    ranking as the extension sent it with the feed (``espn_feeds`` gives the feeds,
    which are made after the prediction service). None when turned off."""
    if not settings.prediction_room_list:
        return None
    sleeper = [SleeperRoomList(projections)] if projections is not None else []
    return RoomLists(*sleeper, EspnRoomList(espn_feeds))


def _advice_service(
    settings: Settings, projections: ProjectionStore | None, predictions: PredictionService
) -> AdviceService:
    """Pick advice from Sleeper's projections (when held) and the research folder's
    checked findings (when there is one)."""
    return AdviceService(
        projections,
        predictions,
        _advice_limits(settings),
        findings=FindingsSource(
            settings.research_dir,
            FindingsLimits(max_age_days=settings.research_max_age_days),
        )
        if settings.research_dir is not None
        else None,
    )


def _channel_limits(settings: Settings) -> ChannelLimits:
    """Live channel limits, the same for Sleeper and ESPN drafts."""
    return ChannelLimits(
        max_connections=settings.channel_connections,
        per_client=settings.channel_connections_per_client,
        per_account=settings.channel_connections_per_account,
    )


def espn_parts(
    settings: Settings,
    client: SleeperClient,
    predictions: PredictionService,
    advice: AdviceService,
    *,
    gate: Gate,
    drafts: DraftAllowance,
) -> tuple[EspnFeeds, DraftHub, LiveChannels, SleeperPlayerList]:
    """The ESPN side of the server: the feeds the extension writes to, one hub
    following them (one session per feed, like Sleeper's per draft), the live channel
    on that hub, and Sleeper's player list for matching ESPN players. The same keys
    (``gate``) and the same per-account allowance of live drafts (``drafts``) as
    Sleeper's: an ESPN feed is one of the account's drafts."""
    limits = FeedLimits(
        max_feeds=settings.espn_max_feeds,
        per_client=settings.espn_feeds_per_client,
        give_up_seconds=settings.espn_give_up_seconds,
    )

    def given_back(feed: EspnFeed) -> None:
        # A feed that ended (replaced by a reload, timed out, finished) stops counting
        # as one of its account's drafts, unless a channel of that account holds it.
        if isinstance(feed.owner, Caller):
            drafts.forget(feed.owner, feed.feed_id)

    feeds = EspnFeeds(limits, on_end=given_back)
    hub = DraftHub(
        feeds.source_for,
        SessionLimits(
            # A replaced or ended feed's session takes a moment to notice; the feeds
            # themselves are capped by the registry.
            max_sessions=2 * settings.espn_max_feeds,
            idle_seconds=max(settings.live_idle_seconds, limits.quiet_seconds * 2),
            ready_timeout_seconds=settings.live_ready_timeout_seconds,
        ),
    )
    channels = channels_for(
        hub, predictions, gate, _channel_limits(settings), advice=advice, drafts=drafts
    )
    players = SleeperPlayerList(client.get_raw_players if settings.espn_player_list else None)
    return feeds, hub, channels, players


app = create_app()
