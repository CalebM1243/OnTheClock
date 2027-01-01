"""FastAPI application entry point (``uvicorn ontheclock.main:app``)."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import logging
import secrets
import shutil
import sqlite3
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, TypedDict

import httpx
from fastapi import FastAPI, Request

from ontheclock import (
    __version__,
    depth_changes,
    disk_stores,
    outside,
    outside_ask,
    route_times,
    unused_accounts,
    watched,
    yahoo_wiring,
)
from ontheclock.account_data import AccountDataHolders, caller_key
from ontheclock.accounts import AccountStore
from ontheclock.adapters.espn import rankers as espn_rankers
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.espn.projections import EspnProjections
from ontheclock.adapters.espn.source import EspnFeed, EspnFeeds, FeedLimits
from ontheclock.adapters.fair import AccountScope, FairTurns
from ontheclock.adapters.hrrr import Hrrr
from ontheclock.adapters.ratelimit import (
    MAX_ALLOWED_PER_MINUTE,
    SHARED_BURST,
    Headroom,
    Limiter,
    LimiterChain,
    RateLimiter,
    WhileQuiet,
)
from ontheclock.adapters.read_status import NOT_TRIED
from ontheclock.adapters.sleeper import SharedSleeperClient, SleeperClient, SleeperDraftSource
from ontheclock.adapters.sleeper.client import redacting_logs
from ontheclock.adapters.sleeper.source import PollingConfig
from ontheclock.adapters.sleeper.whole import SeasonSleeperClient
from ontheclock.adapters.yahoo.source import YahooFeed, YahooFeeds
from ontheclock.alerts_push import espn as espn_alerts
from ontheclock.alerts_push import loop as alert_loop
from ontheclock.alerts_push import yahoo as yahoo_alerts
from ontheclock.alerts_push.all_leagues import AppFinder
from ontheclock.alerts_push.deadline_day import DeadlineAlerts, SleeperDeadlines, espn_deadlines
from ontheclock.alerts_push.draft_day import AppDraftFinder, DraftReminders
from ontheclock.alerts_push.news_day import NewsAlerts
from ontheclock.alerts_push.pick_rooms import near_watcher
from ontheclock.alerts_push.recap_day import RecapAlerts, RecapReader, Weekly, weekly_of
from ontheclock.alerts_push.score_espn import espn_score_view
from ontheclock.alerts_push.scores import EspnView
from ontheclock.alerts_push.store import PUSH_FILE, League, PushStore, opened_push_store
from ontheclock.alerts_push.webpush import Delivery, Sender
from ontheclock.alerts_push.yahoo_drafts import YahooDraftReminders
from ontheclock.api import (
    access,
    account,
    admin,
    admin_captures,
    admin_copied,
    admin_espn_numbers,
    admin_live_day,
    admin_models,
    admin_problems,
    admin_usage,
    admin_wednesday,
    advice_record,
    alerts,
    auth,
    board,
    called,
    chance_line,
    counts,
    earlier_assets,
    followed,
    grade,
    include_routers,
    last_season,
    lineup_orders,
    monday,
    near_goal,
    offenses,
    past_year,
    phone_orders,
    picks,
    pickup_record,
    playoff_odds,
    powerrank,
    prizes,
    rewind,
    rivalries,
    scouting,
    season_preview,
    sheet,
    trade_chart,
    trades,
    transactions,
    usage,
    waivers,
    watching,
    web,
    yahoo_season,
)
from ontheclock.api import handcuffs as handcuffs_api
from ontheclock.api.channel import ChannelLimits, LiveChannels, channels_for
from ontheclock.api.draft_clock import DraftClocks
from ontheclock.api.espn_count import checks_of
from ontheclock.api.league_news import read_espn_week, read_week
from ontheclock.api.lineup import game_clock_of, hrrr_of
from ontheclock.api.listed import listed_players
from ontheclock.api.restore import release_league, restore_read
from ontheclock.api.search import SearchListing
from ontheclock.api.security import (
    Caller,
    ClientRateLimit,
    DraftAllowance,
    Gate,
    bearer,
    may_read_owned,
)
from ontheclock.api.stat_lines import stat_lines_of
from ontheclock.board import shown_picks
from ontheclock.board.adp_history import ADP_FILE, AdpHistory
from ontheclock.board.early_picks import EARLY_FILE, EarlyPicks
from ontheclock.board.notes import NOTES_FILE, NoteStore
from ontheclock.board.shown_picks import ShownPicks
from ontheclock.board.snapshots import AdpSnapshotLoop
from ontheclock.called import CALLED_FILE, CalledService, CalledStore
from ontheclock.career.store import CareerStore
from ontheclock.club_changes import CLUBS_FILE, ClubChanges
from ontheclock.config import Settings, get_settings
from ontheclock.connector import wiring as connector
from ontheclock.damaged import (
    DataHealth,
    highest_account_number,
    is_damage,
    move_aside,
    opened_or_replaced,
    recent_damage,
    remove_damaged,
)
from ontheclock.depth_changes import DEPTH_FILE, DepthChanges
from ontheclock.domain.enums import Platform
from ontheclock.domain.models import DraftContext
from ontheclock.draft_readings import DraftReadings, pruning
from ontheclock.dynasty.value_history import VALUES_FILE, ValueHistory, keep_today
from ontheclock.features import EXPERT_MIX, HEADLINES, STAND_IN, YAHOO_LEAGUES, Features
from ontheclock.ffc import snapshot as ffc
from ontheclock.followed import FOLLOWED_FILE, FollowStore
from ontheclock.gone_accounts import forget_gone
from ontheclock.headlines import HEADLINES_FILE, HeadlineKeeper, Headlines
from ontheclock.imports import IMPORTS_FILE, ImportStore
from ontheclock.injury_changes import INJURY_FILE, InjuryChanges
from ontheclock.inseason import live_day
from ontheclock.inseason import service as captures
from ontheclock.inseason.capture import Prices
from ontheclock.inseason.copied import CopyMarker
from ontheclock.inseason.schedule import kickoffs_from
from ontheclock.inseason.store import CaptureStore
from ontheclock.league_copies import COPIES_FILE, Kind, Restorer, opened_copies
from ontheclock.lineup_orders import ORDERS_FILE, LineupOrderStore
from ontheclock.lineups.chance_store import CHANCE_FILE, ChanceStore
from ontheclock.lineups.corrections import Corrections
from ontheclock.lineups.espn import LineupStore, get_lineup_store_of
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.moments import Stats
from ontheclock.lineups.playoffs import with_espn_playoffs
from ontheclock.lineups.record_store import RECORD_FILE, RecordStore
from ontheclock.lineups.sleeper import LineupService
from ontheclock.lineups.stat_lines import numbers_of
from ontheclock.log_privacy import redact_server_logs
from ontheclock.model_upload import ModelSwapper
from ontheclock.monitor import Monitor, counting_errors
from ontheclock.past_year import kept as past_year_kept
from ontheclock.past_year.data import FOLDER as PAST_YEAR_FOLDER
from ontheclock.picks import PICKS_FILE, PickStore
from ontheclock.playoffodds.champions import CHAMPIONS_FILE, ChampionStore
from ontheclock.playoffodds.espn_title import get_lines_store_of
from ontheclock.powerrank.store import PowerStore
from ontheclock.practice.drafts import PracticeDrafts, PracticeLimits
from ontheclock.practice.espn import KeptLeague
from ontheclock.practice.many import FirstRounds
from ontheclock.practice.monday_store import MONDAY_FILE, MondayStore
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prize_store import PRIZES_FILE, PrizeStore
from ontheclock.problems.store import PROBLEMS_FILE, AddressLimit, ProblemStore
from ontheclock.recommend.plan_process import planning_in_a_process
from ontheclock.rewind.service import RewindService
from ontheclock.rivalry.store import RivalryStore
from ontheclock.route_times import RouteTimes, TimeRoutes
from ontheclock.saved_league import SavedLeagues
from ontheclock.scouting.service import Models as ScoutingModels
from ontheclock.scouting.service import ScoutingService
from ontheclock.scouting.store import ReportStore
from ontheclock.sealing import DataKey, SealError
from ontheclock.season_preview_store import PREVIEWS_FILE, SeasonPreviewStore
from ontheclock.sessions import DraftHub, SessionLimits
from ontheclock.sessions.advice import (
    AdviceLimits,
    AdviceService,
    ProjectionStore,
    advice_cores,
    current_date,
    current_draft_season,
)
from ontheclock.sessions.consensus import ConsensusSource, ExpertMix, http_fetch
from ontheclock.sessions.espn_players import LIST_FIELDS, FeedMatcher, SleeperPlayerList
from ontheclock.sessions.findings import FindingsLimits, FindingsSource
from ontheclock.sessions.history import (
    EspnHistory,
    HistorySettings,
    PlatformHistory,
    SleeperHistory,
)
from ontheclock.sessions.kept import KeptCopies
from ontheclock.sessions.news import checks_from_settings
from ontheclock.sessions.places import AdvicePlaces
from ontheclock.sessions.planning import Planning, memory_mb
from ontheclock.sessions.predictions import (
    ModelStore,
    PredictionLimits,
    PredictionService,
)
from ontheclock.sessions.report import ReportService
from ontheclock.sessions.room_list import EspnRoomList, RoomLists, SleeperRoomList, YahooRoomList
from ontheclock.signin import SignIn
from ontheclock.story.shared import SHARED_FILE, SharedStore
from ontheclock.story.writer import writer_from_settings
from ontheclock.trades.chart import CHART_COPIES_FILE, ChartCopies
from ontheclock.trades.offers import OFFERS_FILE, OfferStore
from ontheclock.trades.store import TradeLeagueStore, get_trade_store_of
from ontheclock.transactions.espn_changes import ChangeStore
from ontheclock.transactions.store import CardStore
from ontheclock.trydraft.build import PackBuilder
from ontheclock.trydraft.keeper import PackKeeper, builder_make, models_fingerprint
from ontheclock.trydraft.pack import PackStore
from ontheclock.waivers import past_seasons, steady_past
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.espn_news import News
from ontheclock.waivers.espn_numbers import FOLDER as ESPN_NUMBERS_FOLDER
from ontheclock.waivers.espn_numbers import EspnNumbers
from ontheclock.waivers.espn_store import EspnWaiverStore, Kept
from ontheclock.waivers.matchup import GameLines
from ontheclock.waivers.practice_days import PracticeDays
from ontheclock.waivers.record_store import PICKUP_FILE, PickupStore
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.stand_in import StandIn
from ontheclock.waivers.wednesday import WednesdayStore
from ontheclock.yahoo_accounts import YahooAccounts

log = logging.getLogger(__name__)

BACKGROUND_BURST = 20
"""Calls outside live polling that may go without waiting on each other."""
PAGE_HEADROOM_SECONDS = 1.0
"""While no draft is followed, pages leave this much of the shared queue's time limit
free, so a draft that starts meanwhile finds its first poll a turn inside the limit."""


@asynccontextmanager
async def _warming(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """Once after a start, in the regular season: read in the background what the first
    League page would (:meth:`WaiverService.warm`), when ``league_warm_up`` is on. Never
    raises, never holds the start up, and ends with the server."""

    async def warm() -> None:
        try:
            await waivers.get_waivers_of(app).warm()
        except Exception as exc:  # an extra: a page reads for itself
            log.info("warm-up stopped (%s)", type(exc).__name__)

    task = asyncio.create_task(warm(), name="league-warm-up") if settings.league_warm_up else None
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@asynccontextmanager
async def _trying_drafts(
    app: FastAPI, settings: Settings, predictions: PredictionService, advice: AdviceService
) -> AsyncIterator[None]:
    """Keep the try-draft pack made, when switched on (:mod:`ontheclock.trydraft`)."""
    app.state.try_draft = None
    if not settings.try_draft_pack or settings.kept_dir is None:
        yield
        return
    keeper = PackKeeper(
        PackStore(settings.kept_dir / "try"),
        builder_make(
            lambda between: PackBuilder(
                predictions, advice, planner=settings.planner_seconds > 0, between=between
            )
        ),
        busy=lambda: _drafts_under_way(app) + _practice_in_use(app) > 0,
        season=advice.upcoming_season,
        models=lambda: models_fingerprint(settings.models_dir),
    )
    app.state.try_draft = keeper
    task = asyncio.create_task(keeper.run(), name="try-draft-pack")
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


PROBE_DELAY_SECONDS = 20.0
"""How long after a start the server waits before it tries its outside reads once."""


@asynccontextmanager
async def _public_files_kept(app: FastAPI) -> AsyncIterator[None]:
    """Read a little after a start and then on their own clocks: the depth charts for the
    handcuffs page, each finished season for the player view, and the practice report,
    whose earlier days are gone at the source (issue #2197); the draft class (#2234); and
    the news headlines (#3107)."""
    app.state.practice_days = PracticeDays(app.state.settings.kept_dir)
    app.state.headline_keeper = HeadlineKeeper(
        getattr(app.state, "headlines", None) or Headlines(),
        lambda: listed_players(app),
        lambda: app.state.features.level(HEADLINES) != "off",
    )
    tasks = [
        asyncio.create_task(app.state.handcuffs.run(), name="handcuff-list"),
        asyncio.create_task(app.state.practice_days.run(), name="practice-days"),
        asyncio.create_task(app.state.headline_keeper.run(), name="headlines"),
        asyncio.create_task(app.state.past_seasons.run(), name="past-seasons"),
        asyncio.create_task(app.state.steady_past.run(), name="steady-past"),
        asyncio.create_task(app.state.draft_class.run(), name="draft-class"),
    ]
    try:
        async with (
            _corrections_kept(app, app.state.settings),
            near_goal.counting_nightly(app),
            offenses.counting_nightly(app),
        ):
            yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@asynccontextmanager
async def _corrections_kept(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """Keep what the NFL corrects after a week is over (:mod:`ontheclock.lineups.
    corrections`), where the server keeps files."""
    if settings.kept_dir is None:
        yield
        return

    async def state() -> object:
        return await app.state.sleeper_client.get_raw_nfl_state()

    async def stats(season: int, week: int) -> object:
        return await app.state.sleeper_client.get_raw_week_stats(str(season), week, fresh=True)

    keeper = Corrections(settings.kept_dir / "corrections", state, stats, game_clock_of(app).games)
    app.state.corrections = keeper
    task = asyncio.create_task(keeper.run(), name="score-corrections")
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@asynccontextmanager
async def _messages_to_the_owner(app: FastAPI) -> AsyncIterator[None]:
    """The owner's phone messages: sign-ups, and that nobody checks the server."""
    async with usage.telling_the_owner(app), watching.watching_the_watcher(app):
        yield


@asynccontextmanager
async def _probing(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """Soon after a start, try once the two outside reads that fail without a sign
    (NOAA's rain forecast, one small field; ESPN's projections for Sleeper lineups, in
    season), so ``/healthz`` can say whether they work (``rain``, ``espnProjections``).
    Never raises, never holds the start up, one after the other, and ends with the server."""

    async def probe() -> None:
        try:
            await asyncio.sleep(PROBE_DELAY_SECONDS)
            forecast = hrrr_of(app)
            if forecast is not None:
                await forecast.probe()
            if settings.sleeper_projection_average:
                waivers.get_waivers_of(app)  # makes the ESPN read (app.state.espn_projections)
                slate = await waivers.game_lines_of(app).upcoming()
                espn: EspnProjections | None = getattr(app.state, "espn_projections", None)
                if slate is not None and espn is not None:
                    await espn.week(slate.season, slate.week)
        except Exception as exc:  # an extra
            log.info("the start-up check of outside reads stopped (%s)", type(exc).__name__)

    asking = asyncio.create_task(
        outside_ask.keep_asking(
            app.state.outside,
            lambda: getattr(app.state, "sleeper_client", None),
            after=PROBE_DELAY_SECONDS,
        ),
        name="outside-ask",
    )
    task = asyncio.create_task(probe(), name="outside-reads-probe")
    try:
        with outside.listening(app.state.outside):
            yield
    finally:
        for running in (task, asking):
            running.cancel()
        await asyncio.gather(task, asking, return_exceptions=True)


def _keep_client(
    app: FastAPI,
    settings: Settings,
    client: SleeperClient,
    advice: AdviceService,
    reports: ReportService,
    hub: DraftHub,
) -> None:
    """Keeps the Sleeper client, and grading of pasted drafts on it (#2108), which waits
    while many live drafts are followed."""
    most = max(1, settings.live_drafts_limit // 2)
    app.state.sleeper_client = client
    app.state.grades = grade.GradeService(
        client,
        advice,
        reports,
        players=lambda: app.state.sleeper_players.positions(),
        busy=lambda: hub.polled >= most,
    )


def _page_limits(limiter: RateLimiter, background: RateLimiter, drafts: list[DraftHub]) -> Limiter:
    """The limiter for League pages and lookups. They take the lookups' share
    (``background``) only while the server follows a Sleeper draft itself
    (``drafts[0].polled > 0``, decided at each call); with none followed they use the
    whole budget, leaving :data:`PAGE_HEADROOM_SECONDS` of the queue's limit free."""

    def following_a_draft() -> bool:
        return bool(drafts) and drafts[0].polled > 0

    return WhileQuiet(
        Headroom(limiter, PAGE_HEADROOM_SECONDS),
        LimiterChain(background, limiter),
        following_a_draft,
    )


def _sleeper_limits(
    settings: Settings,
) -> tuple[RateLimiter, RateLimiter, Limiter, list[DraftHub]]:
    """The process-wide limiter, the lookups' share of it, the pages' limiter, and the
    list the draft hub is put in once it exists. The rate plus the burst may not pass the
    ceiling."""
    if settings.sleeper_calls_per_minute + SHARED_BURST > MAX_ALLOWED_PER_MINUTE:
        raise ValueError(
            f"sleeper_calls_per_minute + {SHARED_BURST} (the burst) may not pass "
            f"{MAX_ALLOWED_PER_MINUTE}"
        )
    limiter = RateLimiter(
        settings.sleeper_calls_per_minute,
        burst=SHARED_BURST,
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
    drafts: list[DraftHub] = []
    pages = FairTurns(
        _page_limits(limiter, background, drafts),
        max_wait_seconds=settings.sleeper_page_wait_seconds,
        finish_wait_seconds=2 * settings.sleeper_page_wait_seconds,
    )
    return limiter, background, pages, drafts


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
    # No league, draft or account id or email in any line the server writes (the notice
    # promises no log of the drafts people follow): see ontheclock.log_privacy.
    redact_server_logs()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        redact_server_logs()  # again: handlers set up since create_app are covered too
        with (
            # Errors logged anywhere count toward the server's health alert.
            counting_errors(_started_monitor(app)),
            _account_store(settings, app.state.data_health) as accounts,
            _import_store(settings, app.state.data_health) as imported,
            _problem_store(settings, app.state.data_health) as reports,
            _board_stores(app, settings),
            _league_copies(app, settings),
            # Auction sheets' roster plans, off this process's interpreter lock.
            planning_in_a_process(),
        ):
            app.state.accounts = app.state.gate.accounts = accounts
            app.state.imports, app.state.problems = imported, reports
            try:
                async with (
                    _counting(app, settings),
                    _phone_alerts(app, settings),
                    _messages_to_the_owner(app),
                    _connected_accounts(app, settings),
                    serving(app),
                    _warming(app, settings),
                    _probing(app, settings),
                    _public_files_kept(app),
                    _both(phone_orders.watching(app), _alert_loop(app)),
                    pruning(accounts),
                    earlier_assets.keeping(settings.dashboard_dir, settings.earlier_assets_dir),
                    _tidying(app, settings, accounts),
                ):
                    yield
            finally:
                app.state.accounts = app.state.gate.accounts = None
                app.state.imports = app.state.problems = None

    @asynccontextmanager
    async def serving(app: FastAPI) -> AsyncIterator[None]:
        # One budget for every Sleeper call this process makes, whoever asked for it.
        limiter, background, pages, drafts = _sleeper_limits(settings)

        # Reading a draft's past drafts is up to about 130 calls in no hurry. It waits
        # its turn at a limiter of its own, at half the background share and with no
        # time limit on the wait, so it neither fails for queueing nor crowds out
        # lookups. (A league's own history is a dozen calls: those go together.)
        patient = RateLimiter(
            settings.sleeper_background_calls_per_minute / 2, burst=BACKGROUND_BURST
        )

        async with (
            _sleeper_client(settings, limiter) as live,
            _sleeper_client(settings, pages, _pages_client(settings)) as client,
            _sleeper_client(settings, LimiterChain(patient, background, limiter)) as reader,
            # In-season captures of Sleeper for waiver backtests (docs/CAPTURES.md),
            # at the back of the queue like the history reads.
            captures.running(_capture_loop(app, settings, reader)),
            live_day.running(_live_day(app, settings, reader)),
            _standing_in(app, client),
        ):
            hub = DraftHub(
                lambda draft_id: SleeperDraftSource(
                    live,
                    draft_id,
                    config=polling,
                    players=app.state.sleeper_players.positions,
                ),
                SessionLimits(
                    max_sessions=settings.max_live_drafts + settings.max_fed_drafts,
                    max_polled=settings.live_drafts_limit,
                    max_fed=settings.max_fed_drafts,
                    idle_seconds=settings.live_idle_seconds,
                    ready_timeout_seconds=settings.live_ready_timeout_seconds,
                ),
                # A feed's error text is sent to clients (`feedError`) and logged.
                feed_scope=redacting_logs,
                on_refused=app.state.monitor.places_full,
            )
            drafts.append(hub)
            projections = _projection_store(settings, client)
            predictions = await _predictions(app, settings, reader, projections)
            advice, reports = _advice_parts(
                app, settings, projections, predictions, client, timed=app.state.monitor.advice
            )
            _keep_client(app, settings, client, advice, reports, hub)
            app.state.sleeper_limiter = limiter
            app.state.sleeper_background_limiter = background
            app.state.draft_hub = hub
            app.state.predictions = predictions
            channels = channels_for(
                hub,
                predictions,
                app.state.gate,
                _channel_limits(settings),
                picks=_picks_of(app),
                advice=advice,
                reports=reports,
                drafts=app.state.draft_allowance,
                clocks=DraftClocks(client),
            )
            app.state.live_channels = channels
            # ESPN drafts: fed by the extension in the draft room, so they cost no
            # platform calls; only matching their players reads Sleeper (once a day).
            espn_feeds, espn_hub, espn_channels, sleeper_players = _start_espn(
                app, settings, predictions, advice, reports
            )
            practice = _start_practice(app, settings, predictions, advice, client, reports)
            try:
                async with (
                    _trying_drafts(app, settings, predictions, advice),
                    _counting_calls(app, predictions),
                    monday.playing(app),
                ):
                    yield
            finally:
                # First the people watching: they are told, then nothing asks any more.
                await channels.close()
                await _close_channels(app, espn_channels)
                await _close_practice(app, practice)
                await _close_advice(app, advice, reports)
                await predictions.close()
                await app.state.espn_matcher.close()
                espn_feeds.close()
                await _close_hubs(app, espn_hub)
                await sleeper_players.close()
                # Before the clients close: a feed must not poll with a closed client.
                await hub.close()

    if problem := (
        settings.api_token_problem
        or settings.signup_problem
        or settings.consensus_problem
        or settings.search_problem
    ):
        # Refuse to start with a token that could be guessed, sign-up open without the
        # data key, the expert ranks for everyone on an open server, or search engines
        # let in without the site's own address; the message has no secret.
        raise RuntimeError(problem)
    production = settings.environment == "production"
    # The interactive docs and the schema are for development; a deployed server keeps
    # its surface to what the clients use. (Scripts read app.openapi() directly.)
    app = FastAPI(
        title="Handcuff",
        version=__version__,
        lifespan=lifespan,
        docs_url=None if production else "/docs",
        redoc_url=None if production else "/redoc",
        openapi_url=None if production else "/openapi.json",
    )
    app.state.settings = settings
    _add_request_notes(app)
    # The accounts file is opened when the server starts (the lifespan): until then the
    # gate has no accounts, which in production means closed.
    _start_without_accounts(app, settings)
    app.state.client_limit = ClientRateLimit(settings.api_requests_per_minute)
    app.state.draft_allowance = DraftAllowance(
        settings.live_drafts_per_account, settings.live_idle_seconds
    )
    _warn_if_closed(settings)
    _add_signin(app, settings)
    listing = SearchListing(settings)
    web.add_security_headers(
        app, hsts=production, listing=listing, pictures=settings.player_pictures
    )
    include_routers(app, settings)
    _add_kept_reads(app, settings)
    _include_admin(app, settings)
    _add_pages(app, settings, listing)
    _add_healthz(app, settings)

    return _timed(app)


def _timed(app: FastAPI) -> FastAPI:
    """Added after every other layer, so outermost: it times all of an answer."""
    app.add_middleware(TimeRoutes)
    return app


def _add_kept_reads(app: FastAPI, settings: Settings) -> None:
    """What is read in the background and kept: the handcuffs list, past seasons and last
    season's Steady lists."""
    handcuffs_api.add_public_routes(app, settings.kept_dir)
    app.state.past_seasons = past_seasons.PastSeasons(
        settings.kept_dir, lambda: getattr(app.state, "sleeper_client", None)
    )
    app.state.steady_past = steady_past.SteadyPast(
        settings.kept_dir, lambda: getattr(app.state, "sleeper_client", None)
    )


def _add_pages(app: FastAPI, settings: Settings, listing: SearchListing) -> None:
    """The dashboard's files, where this server has them."""
    if settings.dashboard_dir is not None:
        web.mount_dashboard(
            app,
            settings.dashboard_dir,
            listing,
            settings,
            handcuffs_api.page_fill(app.state.handcuffs),
            settings.earlier_assets_dir,
            forget_after_days=settings.forget_after_days,
        )


def _warn_if_closed(settings: Settings) -> None:
    production = settings.environment == "production"
    if production and settings.api_token is None and settings.accounts_db is None:
        logging.getLogger(__name__).warning(
            "neither ONTHECLOCK_ACCOUNTS_DB nor ONTHECLOCK_API_TOKEN is set: "
            "the API answers 503 until one is"
        )


def _add_request_notes(app: FastAPI) -> None:
    """The innermost layers, which note who a request is from."""
    app.add_middleware(usage.CountUse)  # first: it reads the route and the caller
    # Gives each request a place to say who it is from, so Sleeper calls can take turns.
    app.add_middleware(AccountScope)


@asynccontextmanager
async def _counting(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """What the server counts while it runs, kept beside the accounts: how the app is used,
    and how long each page's answer takes (ontheclock.route_times)."""
    beside = settings.accounts_db
    times = RouteTimes(None if beside is None else beside.with_name(route_times.FILE_NAME))
    app.state.route_times, app.state.monitor.pages_slow = times, times.slow
    async with usage.counting(app, settings), route_times.keeping(times):
        yield


def _data_key(settings: Settings) -> DataKey | None:
    """The key that seals what is kept about people, if the host set one."""
    if settings.data_key is None:
        return None
    return DataKey(settings.data_key.get_secret_value())


def _open_followed(app: FastAPI, beside: Path | None, key: DataKey | None) -> FollowStore:
    """Who each person follows in their leagues: a file beside the accounts file, as the
    notes are kept (else memory only)."""
    if beside is None:
        return FollowStore(None, key=key)
    path = beside.with_name(FOLLOWED_FILE)
    return opened_or_replaced(
        lambda: FollowStore(path, key=key), path, "followed players", app.state.data_health
    ) or FollowStore(None, key=key)


def _open_champions(app: FastAPI, beside: Path | None, key: DataKey | None) -> ChampionStore:
    """Who won each ESPN league's title: a file beside the accounts file, as the followed
    players are kept (else memory only)."""
    if beside is None:
        return ChampionStore(None, key=key)
    path = beside.with_name(CHAMPIONS_FILE)
    return opened_or_replaced(
        lambda: ChampionStore(path, key=key), path, "champions", app.state.data_health
    ) or ChampionStore(None, key=key)


def _open_shared_recaps(app: FastAPI, beside: Path | None) -> SharedStore:
    """The recaps people made links to: a file beside the accounts file (else memory only)."""
    if beside is None:
        return SharedStore(None)
    path = beside.with_name(SHARED_FILE)
    return opened_or_replaced(
        lambda: SharedStore(path), path, "shared recaps", app.state.data_health
    ) or SharedStore(None)


def _open_picks(app: FastAPI, beside: Path | None, key: DataKey | None) -> PickStore:
    """Each person's picks of NFL winners, a file beside the accounts file (else memory
    only)."""
    if beside is None:
        return PickStore(None, key=key)
    path = beside.with_name(PICKS_FILE)
    return opened_or_replaced(
        lambda: PickStore(path, key=key), path, "game picks", app.state.data_health
    ) or PickStore(None, key=key)


def _open_record(app: FastAPI, beside: Path | None, key: DataKey | None) -> RecordStore:
    """The lineup advice kept for each person's own teams (lineups/record.py)."""
    if beside is None:
        return RecordStore(None, key=key)
    path = beside.with_name(RECORD_FILE)
    return opened_or_replaced(
        lambda: RecordStore(path, key=key), path, "lineup advice record", app.state.data_health
    ) or RecordStore(None, key=key)


def _open_chances(app: FastAPI, beside: Path | None, key: DataKey | None) -> ChanceStore:
    """How each person's chance to win went during their games (lineups/chance_line.py)."""
    if beside is None:
        return ChanceStore(None, key=key)
    path = beside.with_name(CHANCE_FILE)
    return opened_or_replaced(
        lambda: ChanceStore(path, key=key), path, "chance lines", app.state.data_health
    ) or ChanceStore(None, key=key)


@contextlib.contextmanager
def _called_held(app: FastAPI, beside: Path | None, key: DataKey | None) -> Iterator[None]:
    """The "Did we call it?" cards (ontheclock.called), open while the server runs."""
    path = None if beside is None else beside.with_name(CALLED_FILE)
    store = None
    if path is not None:
        store = opened_or_replaced(
            lambda: CalledStore(path, key=key), path, "called picks", app.state.data_health
        )
    store = app.state.called = store or CalledStore(None, key=key)
    try:
        yield
    finally:
        app.state.called = None
        store.close()


@asynccontextmanager
async def _counting_calls(app: FastAPI, predictions: PredictionService) -> AsyncIterator[None]:
    """Count how many picks we called once a followed draft is over (ontheclock.called)."""
    service = app.state.called_service = CalledService(
        predictions,
        lambda: called.get_called_of(app),
        busy=lambda: _drafts_under_way(app) > 0,
    )
    try:
        yield
    finally:
        app.state.called_service = None
        await service.close()


def _open_pickups(app: FastAPI, beside: Path | None, key: DataKey | None) -> PickupStore:
    """The pickups advised for each person's own teams (waivers/record.py)."""
    if beside is None:
        return PickupStore(None, key=key)
    path = beside.with_name(PICKUP_FILE)
    return opened_or_replaced(
        lambda: PickupStore(path, key=key), path, "advised pickups", app.state.data_health
    ) or PickupStore(None, key=key)


def _open_moves(app: FastAPI, beside: Path | None) -> None:
    """Who changed clubs, moved on a depth chart or got a new injury word, and the news
    headlines: public, one small file each."""
    app.state.club_changes = ClubChanges(None if beside is None else beside.with_name(CLUBS_FILE))
    app.state.depth_changes = DepthChanges(None if beside is None else beside.with_name(DEPTH_FILE))
    app.state.injury_changes = InjuryChanges(
        None if beside is None else beside.with_name(INJURY_FILE)
    )
    app.state.headlines = Headlines(None if beside is None else beside.with_name(HEADLINES_FILE))


def _open_notes(app: FastAPI, beside: Path | None, key: DataKey | None) -> NoteStore:
    """The prep board's notes, beside the accounts file when there is one. A damaged
    file is moved aside; a locked one or a full disk keeps notes in memory for now
    (#860)."""
    if beside is None:
        return NoteStore(None, key=key)
    path = beside.with_name(NOTES_FILE)
    notes = opened_or_replaced(
        lambda: NoteStore(path, key=key), path, "notes", app.state.data_health
    )
    return notes or NoteStore(None, key=key)


def _open_prizes(app: FastAPI, beside: Path | None, key: DataKey | None) -> PrizeStore:
    """Each person's prizes and who has paid: a file beside the accounts file, as the
    followed players are kept (else memory only)."""
    if beside is None:
        return PrizeStore(None, key=key)
    path = beside.with_name(PRIZES_FILE)
    return opened_or_replaced(
        lambda: PrizeStore(path, key=key), path, "prizes", app.state.data_health
    ) or PrizeStore(None, key=key)


@contextlib.contextmanager
def _prizes_held(app: FastAPI, beside: Path | None, key: DataKey | None) -> Iterator[None]:
    """The prizes' store, open while the server runs."""
    store = app.state.prizes = _open_prizes(app, beside, key)
    try:
        yield
    finally:
        app.state.prizes = None
        store.close()


@contextlib.contextmanager
def _monday_mocks_held(app: FastAPI, beside: Path | None, key: DataKey | None) -> Iterator[None]:
    """The leagues drafted every Monday, and their drafts."""
    path = None if beside is None else beside.with_name(MONDAY_FILE)
    store = None
    if path is not None:
        store = opened_or_replaced(
            lambda: MondayStore(path, key=key), path, "Monday mocks", app.state.data_health
        )
    store = app.state.monday_mocks = store or MondayStore(None, key=key)
    try:
        yield
    finally:
        app.state.monday_mocks = None
        store.close()


@contextlib.contextmanager
def _lineup_orders_held(app: FastAPI, beside: Path | None, key: DataKey | None) -> Iterator[None]:
    """The ESPN lineup changes people asked for (#2010), open while the server runs."""
    path = None if beside is None else beside.with_name(ORDERS_FILE)
    opened = (
        None
        if path is None
        else opened_or_replaced(
            lambda: LineupOrderStore(path, key=key), path, "lineup orders", app.state.data_health
        )
    )
    store = app.state.lineup_orders = opened or LineupOrderStore(None, key=key)
    try:
        yield
    finally:
        app.state.lineup_orders = None
        store.close()


def _open_average_picks(app: FastAPI, beside: Path | None) -> None:
    """Sleeper's average picks day by day, and the other list shown to everyone but the
    owner (#2918), each with its file in the data folder."""
    app.state.adp_history = AdpHistory(None if beside is None else beside.with_name(ADP_FILE))
    app.state.shown_picks = ShownPicks(
        None if beside is None else beside.with_name(shown_picks.FILE_NAME)
    )


def _picks_of(app: FastAPI) -> Callable[[], ShownPicks | None]:
    """What the live channels read :data:`~ontheclock.board.shown_picks` from, once it is made."""
    return lambda: getattr(app.state, "shown_picks", None)


@contextlib.contextmanager
def _season_previews_held(app: FastAPI, beside: Path | None, key: DataKey | None) -> Iterator[None]:
    """The season previews kept from before week 1, and the worker that makes them."""
    path = None if beside is None else beside.with_name(PREVIEWS_FILE)
    store = None
    if path is not None:
        store = opened_or_replaced(
            lambda: SeasonPreviewStore(path, key=key),
            path,
            "season previews",
            app.state.data_health,
        )
    store = app.state.season_previews = store or SeasonPreviewStore(None, key=key)
    try:
        yield
    finally:
        app.state.season_previews = None
        store.close()
        if (service := getattr(app.state, "season_preview_service", None)) is not None:
            app.state.season_preview_service = None
            service.close()


@contextlib.contextmanager
def _past_years_held(app: FastAPI, beside: Path | None, key: DataKey | None) -> Iterator[None]:
    """The past years to draft (#3108), and what each account drafted of them."""
    path = None if beside is None else beside.with_name(past_year_kept.PAST_FILE)
    drafts = None
    if path is not None:
        drafts = opened_or_replaced(
            lambda: past_year_kept.PastDrafts(path, key=key),
            path,
            "past years drafted",
            app.state.data_health,
        )
    folder = None if beside is None else beside.with_name(PAST_YEAR_FOLDER)
    with past_year.held(app, folder, drafts or past_year_kept.PastDrafts(None, key=key)):
        yield


@contextlib.contextmanager
def _board_stores(app: FastAPI, settings: Settings) -> Iterator[None]:
    """The prep board's per-account notes, the followed players, trade offers and the
    public ADP history: files beside the accounts file when there is one (else memory
    only), open while the server runs."""
    beside = settings.accounts_db
    key = _data_key(settings)
    notes = _open_notes(app, beside, key)
    app.state.notes = notes
    offers_path = None if beside is None else beside.with_name(OFFERS_FILE)
    if offers_path is None:
        offers = OfferStore(None, key=key)
    else:
        # Without its file nothing is kept (no key), so the page shows no offer buttons.
        offers = opened_or_replaced(
            lambda: OfferStore(offers_path, key=key),
            offers_path,
            "trade offers",
            app.state.data_health,
        ) or OfferStore(None)
    app.state.trade_offers = offers
    _open_average_picks(app, beside)
    app.state.early_picks = EarlyPicks(None if beside is None else beside.with_name(EARLY_FILE))
    app.state.value_history = ValueHistory(
        None if beside is None else beside.with_name(VALUES_FILE)
    )
    app.state.trade_chart_copies = ChartCopies(
        None if beside is None else beside.with_name(CHART_COPIES_FILE)
    )
    _open_moves(app, beside)
    followed_store = app.state.followed = _open_followed(app, beside, key)
    shared_recaps = app.state.shared_recaps = _open_shared_recaps(app, beside)
    picks_store = app.state.picks = _open_picks(app, beside, key)

    champion_store = app.state.champions = _open_champions(app, beside, key)
    record_store = app.state.advice_record = _open_record(app, beside, key)
    chance_store = app.state.chance_lines = _open_chances(app, beside, key)
    pickup_store = app.state.pickup_record = _open_pickups(app, beside, key)
    try:
        with (
            _prizes_held(app, beside, key),
            _season_previews_held(app, beside, key),
            _called_held(app, beside, key),
            _monday_mocks_held(app, beside, key),
            _past_years_held(app, beside, key),
            _lineup_orders_held(app, beside, key),
        ):
            yield
    finally:
        app.state.followed = None
        followed_store.close()
        app.state.shared_recaps = None
        shared_recaps.close()
        app.state.picks = None
        picks_store.close()
        app.state.champions = None
        champion_store.close()
        app.state.advice_record = None
        record_store.close()
        app.state.chance_lines = None
        chance_store.close()
        app.state.pickup_record = None
        pickup_store.close()
        app.state.notes = None
        app.state.trade_offers = None
        app.state.adp_history = app.state.shown_picks = None
        app.state.early_picks = None
        app.state.value_history = None
        app.state.club_changes = app.state.depth_changes = app.state.injury_changes = None
        notes.close()
        offers.close()


@contextlib.asynccontextmanager
async def _phone_alerts(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """Phone alerts (:mod:`ontheclock.alerts_push`): off without the accounts file and
    the data key. The signing key is made here on the first start and kept."""
    beside = settings.accounts_db
    path = None if beside is None else beside.with_name(PUSH_FILE)
    with opened_push_store(path, _data_key(settings), app.state.data_health) as store:
        async with httpx.AsyncClient(follow_redirects=False) as client:
            app.state.alerts = app.state.alerts_store = None
            app.state.alerts_store = store
            if store is not None and store.usable:
                try:
                    signing = await asyncio.to_thread(store.signing_key)
                except (sqlite3.Error, OSError) as exc:
                    log.error("phone alerts are off (%s)", type(exc).__name__)
                except SealError:
                    log.error("phone alerts are off: the data key can't open what is stored")
                    app.state.data_health.off.add("phone alerts")
                else:
                    app.state.alerts = alerts.Alerts(
                        store,
                        Sender(
                            signing,
                            _push_subject(settings),
                            client=client,
                            origin=settings.public_origin,
                        ),
                    )
            try:
                yield
            finally:
                app.state.alerts = app.state.alerts_store = None


def _start_without_accounts(app: FastAPI, settings: Settings) -> None:
    """No accounts until the lifespan opens the file; the feature switches read them
    from ``app.state`` once it has."""
    app.state.accounts = app.state.imports = app.state.problems = None
    app.state.problem_address_limit = AddressLimit()
    app.state.gate = Gate(settings, None)
    app.state.features = app.state.gate.features
    app.state.page_error_limit = AddressLimit(counts.PER_ADDRESS_HOUR, most=counts.MOST_ADDRESSES)
    app.state.share_allowance = counts.DayAllowance()


def _alert_loop(app: FastAPI) -> contextlib.AbstractAsyncContextManager[None]:
    """The kickoff alerts (:mod:`ontheclock.alerts_push.loop`), once the Sleeper client
    is up. Nothing runs when phone alerts are off."""
    ready: alerts.Alerts | None = app.state.alerts
    if ready is None:
        return alert_loop.running(None)
    service = waivers.get_waivers_of(app)
    lines = waivers.game_lines_of(app)

    features: Features = app.state.features

    def owner(account_id: int) -> bool:
        """Who may be given the stand-in's numbers: the same rule as a request's."""
        return features.on_for_id(account_id, STAND_IN)

    def active(account_id: int) -> bool:
        accounts: AccountStore | None = app.state.accounts
        account = None if accounts is None else accounts.account_by_id(account_id)
        return account is not None and not account.disabled

    async def espn_kept(account_id: int) -> list[Kept]:
        restorer: Restorer | None = app.state.league_restorer
        async with _reading(app, restorer, account_id, None):
            return waivers.get_espn_store_of(app).leagues(caller_key(account_id))

    # "Alert me for all my leagues": the card and the daily look find leagues with this.
    finder = AppFinder(service, espn_kept)
    delivered = _delivered(app)
    drafts_found = AppDraftFinder(service, _espn_pages(app), time.time)
    reminders = DraftReminders(
        ready.store,
        ready.sender,
        drafts_found,
        active=active,
        delivered=delivered,
    )
    app.state.alerts = replace(ready, finder=finder, drafts=reminders)
    yahoo = _yahoo_alert_reader(app, service, lines)
    sleeper_waivers = alert_loop.SleeperWaiverReader(service, lines, owner)
    espn_waivers = _espn_waiver_reader(app)
    loop = alert_loop.running(
        alert_loop.AlertLoop(
            ready.store,
            ready.sender,
            lines,
            {
                "sleeper": alert_loop.SleeperReader(
                    service,
                    LineupService(service, espn_for_all=app.state.settings.signup != "open"),
                    operator=owner,
                ),
                "espn": _espn_alert_reader(app),
                "yahoo": yahoo,
            },
            active=active,
            waiver_readers={
                "sleeper": sleeper_waivers,
                "espn": espn_waivers,
            },
            late_readers={"sleeper": sleeper_waivers.late},
            evening_readers={"sleeper": sleeper_waivers.evening, "espn": espn_waivers.evening},
            midweek_readers={"sleeper": sleeper_waivers.midweek, "espn": espn_waivers},
            follows=followed.get_followed_of(app),
            follow_key=caller_key,
            record=advice_record.alert_keeper(app),
            chances=chance_line.alert_keeper(app),
            over_teams=_over_teams(app),
            score_stats=_score_stats(app),
            espn_view=_espn_view(app),
            rain=hrrr_of(app),
            finder=finder,
            drafts=reminders,
            delivered=delivered,
            yahoo_drafts=YahooDraftReminders(
                ready.store, ready.sender, yahoo, active=active, delivered=delivered
            ),
            yahoo_saturday=yahoo.saturday,
            deadlines=DeadlineAlerts(
                ready.store,
                ready.sender,
                lines,
                {
                    "sleeper": SleeperDeadlines(service.client),
                    "espn": espn_deadlines(_espn_kept(app)),
                    "yahoo": yahoo_alerts.YahooDeadlines(yahoo, ready.store),
                },
                active=active,
                delivered=delivered,
            ),
            recaps=RecapAlerts(
                ready.store,
                ready.sender,
                lines,
                {**_recap_readers(app), "yahoo": yahoo_alerts.YahooRecaps(yahoo)},
                active=active,
                delivered=delivered,
            ),
            news=NewsAlerts(
                ready.store,
                ready.sender,
                functools.partial(read_week, app),
                active=active,
                delivered=delivered,
                espn=functools.partial(read_espn_week, app),
            ),
        )
    )
    near = near_watcher(app, ready.store, ready.sender, drafts_found, active, delivered)
    return _both(near, loop)


@contextlib.asynccontextmanager
async def _both(
    first: contextlib.AbstractAsyncContextManager[None],
    second: contextlib.AbstractAsyncContextManager[None],
) -> AsyncIterator[None]:
    async with first, second:
        yield


def _recap_readers(app: FastAPI) -> dict[str, RecapReader]:
    """The last finished week of a league, from the reads the Week recap page uses."""

    async def sleeper(account_id: int, league: League) -> Weekly | None:
        service = transactions.get_service_of(app)
        return weekly_of(await service.report(league.league_id))

    async def espn(account_id: int, league: League) -> Weekly | None:
        restorer: Restorer | None = app.state.league_restorer
        async with _reading(app, restorer, account_id, league.league_id, Kind.HISTORY):
            store = transactions.get_card_store_of(app)
            kept = store.get(caller_key(account_id), league.league_id)
        return None if kept is None else weekly_of(kept.card)

    return {"sleeper": sleeper, "espn": espn}


def _espn_pages(app: FastAPI) -> Callable[[int], Awaitable[list[tuple[KeptLeague, float]]]]:
    """The account's kept ESPN league pages with their ages, for the draft reminders."""

    async def pages(account_id: int) -> list[tuple[KeptLeague, float]]:
        restorer: Restorer | None = app.state.league_restorer
        async with _reading(app, restorer, account_id, None, Kind.PRACTICE):
            leagues = app.state.practice_drafts.espn_leagues
            return [(k, leagues.age(k)) for k in leagues.leagues(caller_key(account_id))]

    return pages


def _delivered(app: FastAPI) -> Callable[[int], None]:
    def note(account_id: int) -> None:
        accounts: AccountStore | None = app.state.accounts
        if accounts is not None:
            accounts.note_delivery(account_id)

    return note


def _forget_gone(app: FastAPI, settings: Settings, accounts: AccountStore | None) -> None:
    """:mod:`ontheclock.gone_accounts`, once everything that keeps data is open."""
    holders: AccountDataHolders | None = getattr(app.state, "account_data", None)
    if accounts is None or holders is None or settings.accounts_db is None:
        return
    try:
        forget_gone(accounts, holders, settings.accounts_db)
    except Exception:  # never stops the server
        logging.getLogger(__name__).exception("deleted accounts' data wasn't looked over")


@contextlib.asynccontextmanager
async def _forgetting_unused(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """Removes unused accounts once a day, in a quiet hour
    (:mod:`ontheclock.unused_accounts`). Off unless ``ONTHECLOCK_FORGET_AFTER_DAYS``."""
    app.state.unused_accounts = None
    if not settings.forget_after_days or app.state.accounts is None:
        yield
        return

    async def loop() -> None:
        while True:
            accounts: AccountStore | None = app.state.accounts
            if accounts is not None and accounts.now().hour == unused_accounts.QUIET_HOUR_UTC:
                outcome = await unused_accounts.check(
                    accounts,
                    getattr(app.state, "account_data", None),
                    settings.forget_after_days,
                    notify=_unused_notice(app),
                    healthy=_data_status(app, settings) == "ok",
                )
                if outcome.status != "waiting":
                    app.state.unused_accounts = outcome.status
            await asyncio.sleep(unused_accounts.LOOK_EVERY_SECONDS)

    task = asyncio.create_task(loop(), name="unused-accounts")
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def _unused_notice(app: FastAPI) -> unused_accounts.Notify:
    """The one message before removal, to each phone with alerts on. Not noted as a
    delivery: it must not count as use."""

    async def notify(account_id: int) -> bool:
        ready: alerts.Alerts | None = getattr(app.state, "alerts", None)
        if ready is None:
            return False
        payload = json.dumps(unused_accounts.NOTICE).encode()
        reached = False
        for device in await asyncio.to_thread(ready.store.devices, account_id):
            outcome = await ready.sender.send(device, payload, ttl=7 * 24 * 3600)
            reached = reached or outcome is Delivery.SENT
            if outcome is Delivery.GONE:
                await asyncio.to_thread(ready.store.drop_gone, account_id, device.endpoint)
        return reached

    return notify


@contextlib.asynccontextmanager
async def _reading(
    app: FastAPI,
    restorer: Restorer | None,
    account_id: int,
    league_id: str | None,
    kind: Kind = Kind.WAIVERS,
) -> AsyncIterator[None]:
    """A phone alert's read of saved ESPN leagues: brought back as the server's own read,
    and kept until the read is done."""
    if restorer is None:
        yield
        return
    async with restorer.reading(app, account_id, league_id, (kind,), background=True):
        yield


def _yahoo_alert_reader(
    app: FastAPI, service: WaiverService, lines: GameLines
) -> yahoo_alerts.YahooReader:
    features: Features = app.state.features

    def accounts() -> YahooAccounts | None:
        found: YahooAccounts | None = getattr(app.state, "yahoo_accounts", None)
        return found

    reader = app.state.yahoo_alert_reader = yahoo_alerts.YahooReader(
        accounts,
        service,
        lambda person: yahoo_season.services_for(app, person, lines).lineups,
        allowed=lambda account_id: features.on_for_id(account_id, YAHOO_LEAGUES),
        clock=lines.now,
    )
    return reader


def _espn_kept(app: FastAPI) -> espn_alerts.KeptReader:
    """An ESPN league as the account's extension last sent it."""

    async def kept(account_id: int, league_id: str) -> Kept | None:
        restorer: Restorer | None = app.state.league_restorer
        async with _reading(app, restorer, account_id, league_id):
            return waivers.get_espn_store_of(app).get(caller_key(account_id), league_id)

    return kept


def _score_stats(app: FastAPI) -> alert_loop.StatsRead:
    """The week's stats for the touchdown alerts: the same read the pages share."""

    async def stats(season: int, week: int) -> tuple[Mapping[str, Stats], datetime | None]:
        got = await stat_lines_of(app).stats(season, week)
        return numbers_of(got.rows), got.at

    return stats


def _espn_view(app: FastAPI) -> alert_loop.EspnViewer:
    async def view(account_id: int, league: League, week: LineupWeek) -> EspnView | None:
        kept = await _espn_kept(app)(account_id, league.league_id)
        if kept is None or not kept.upload:
            return None
        snapshot = EspnWaiverSnapshot.model_validate_json(kept.sent())
        news = waivers.get_espn_news(app)
        index = None if news is None else await news.player_index()
        games = await waivers.game_lines_of(app).week(week.season, week.week)
        return espn_score_view(snapshot, index, games)

    return view


def _over_teams(app: FastAPI) -> Callable[[int, int], Awaitable[set[str]]]:
    """The teams whose game the scores feed says is over (none when it can't be read)."""

    async def over(season: int, week: int) -> set[str]:
        clocks = await game_clock_of(app).week(season, week)
        return {team for team, clock in clocks.items() if clock.state == "over"}

    return over


def _espn_alert_reader(app: FastAPI) -> espn_alerts.EspnReader:
    async def news(season: int, week: int, max_age: float) -> News | None:
        service = waivers.get_espn_news(app)
        return None if service is None else await service.read(season, week, max_age)

    async def week_of(
        snapshot: EspnWaiverSnapshot, read_at: datetime, told: News | None
    ) -> tuple[LineupWeek, datetime | None]:
        return await waivers.espn_alert_week(app, snapshot, read_at, told)

    async def label(account_id: int, league_id: str, week: LineupWeek) -> LineupWeek:
        restorer: Restorer | None = app.state.league_restorer
        async with _reading(app, restorer, account_id, league_id, Kind.HISTORY):
            store = playoff_odds.get_odds_store_of(app)
            return with_espn_playoffs(week, store.get(caller_key(account_id), league_id))

    async def ended(account_id: int, league_id: str) -> int:
        restorer: Restorer | None = app.state.league_restorer
        async with _reading(app, restorer, account_id, league_id, Kind.HISTORY):
            found = waivers.finished_season(app, caller_key(account_id), league_id)
        return 0 if found is None else found[0] * 100 + found[1]

    return espn_alerts.EspnReader(
        _espn_kept(app), news, week_of, label=label, pages=_espn_pages(app), ended=ended
    )


def _espn_waiver_reader(app: FastAPI) -> espn_alerts.EspnWaiverReader:
    async def tab(account_id: int, league_id: str) -> tuple[waivers.WaiverAdvice, Kept] | None:
        restorer: Restorer | None = app.state.league_restorer
        async with _reading(app, restorer, account_id, league_id):
            return await waivers.espn_tab(app, caller_key(account_id), league_id)

    return espn_alerts.EspnWaiverReader(tab, lines=waivers.game_lines_of(app))


def _push_subject(settings: Settings) -> str:
    """Who the push services are told is sending: this server, else the project."""
    origin = settings.public_origin
    if origin is not None and origin.startswith("https://"):
        return origin
    return "https://github.com/CalebM1243/OnTheClock"


@asynccontextmanager
async def _connected_accounts(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """What people connect to their account: Claude, and their Yahoo account."""
    async with connector.running(app, settings), yahoo_wiring.running(app, settings):
        yield


def _add_phone_and_connector_holders(app: FastAPI, holders: AccountDataHolders) -> None:
    _add_alerts_holder(app, holders)
    connector.add_holder(app, holders)
    yahoo_wiring.add_holder(app, holders)
    _add_saved_league_holder(app, holders)
    _add_career_holder(app, holders)
    _add_draft_readings_holder(app, holders)


def _add_saved_league_holder(app: FastAPI, holders: AccountDataHolders) -> None:
    def held() -> SavedLeagues | None:
        accounts: AccountStore | None = app.state.accounts
        return None if accounts is None else SavedLeagues(accounts)

    def count(account_id: int) -> int:
        store = held()
        return 0 if store is None else store.count(account_id)

    def forget(account_id: int) -> int:
        store = held()
        return 0 if store is None else store.forget(account_id)

    holders.register(
        "saved-league",
        "The league you follow, so your other devices know it",
        count=count,
        forget=forget,
    )


def _add_career_holder(app: FastAPI, holders: AccountDataHolders) -> None:
    settings: Settings = app.state.settings
    directory = None if settings.kept_dir is None else settings.kept_dir / "career"
    store = app.state.career = CareerStore(directory, _data_key(settings))
    holders.register(
        "career",
        "Your career: your past Sleeper leagues and how you did in them",
        count=store.count,
        forget=store.forget,
    )


def _add_draft_readings_holder(app: FastAPI, holders: AccountDataHolders) -> None:
    def held() -> DraftReadings | None:
        accounts: AccountStore | None = app.state.accounts
        return None if accounts is None else DraftReadings(accounts)

    def count(account_id: int) -> int:
        store = held()
        return 0 if store is None else store.count(account_id)

    def forget(account_id: int) -> int:
        store = held()
        return 0 if store is None else store.forget(account_id)

    holders.register(
        "draft-reading",
        "When your browser last read a draft room, and how many picks",
        count=count,
        forget=forget,
    )


def _add_alerts_holder(app: FastAPI, holders: AccountDataHolders) -> None:
    def store() -> PushStore | None:
        held: PushStore | None = getattr(app.state, "alerts_store", None)
        settings: Settings = app.state.settings
        beside = settings.accounts_db
        # As for imports: a file that can't be opened may hold the account's phones.
        if held is None and beside is not None and beside.with_name(PUSH_FILE).exists():
            raise RuntimeError("the phone alerts file can't be opened")
        return held

    def alerts_count(account_id: int) -> int:
        held = store()
        return 0 if held is None else held.kept(account_id)

    def alerts_forget(account_id: int) -> int:
        reader: yahoo_alerts.YahooReader | None = getattr(app.state, "yahoo_alert_reader", None)
        if reader is not None:
            reader.forget(account_id)
        held = store()
        return 0 if held is None else held.delete_account(account_id)

    holders.register(
        "phone-alerts",
        "Phone alerts: your phones, your leagues and the last two weeks of messages, encrypted",
        count=alerts_count,
        forget=alerts_forget,
    )


def _add_lineup_data(app: FastAPI, holders: AccountDataHolders) -> None:
    """The ESPN weeks kept for the Lineup tab (docs/LINEUP.md)."""
    app.state.espn_lineups = LineupStore()

    def count(account_id: int) -> int:
        key = caller_key(account_id)
        return get_lineup_store_of(app).count(key) + checks_of(app).count(key)

    def forget(account_id: int) -> int:
        gone = get_lines_store_of(app).forget(caller_key(account_id))
        gone += checks_of(app).forget(caller_key(account_id))
        return get_lineup_store_of(app).forget(caller_key(account_id)) + gone

    holders.register(
        "espn-lineups",
        "ESPN leagues read for lineup advice",
        count=count,
        forget=forget,
    )


@contextlib.contextmanager
def _league_copies(app: FastAPI, settings: Settings) -> Iterator[None]:
    """The last ESPN league reads, sealed beside the accounts file, so a restart doesn't
    empty the League page (:mod:`ontheclock.league_copies`)."""
    beside = settings.accounts_db
    path = None if beside is None else beside.with_name(COPIES_FILE)
    with opened_copies(
        path,
        _data_key(settings),
        max_total_bytes=settings.league_copies_limit_mb * 1_000_000,
        health=app.state.data_health,
    ) as store:
        app.state.league_restorer = (
            None
            if store is None
            else Restorer(
                store,
                restore_read,
                release=lambda caller, league_id, kinds: release_league(
                    app, caller, league_id, kinds
                ),
                limit=settings.espn_leagues_in_memory,
                memory_bytes=settings.espn_leagues_memory_mb * 1_000_000,
            )
        )
        try:
            yield
        finally:
            app.state.league_restorer = None


def _add_league_copies_holder(app: FastAPI, holders: AccountDataHolders) -> None:
    def copies() -> Restorer | None:
        restorer: Restorer | None = getattr(app.state, "league_restorer", None)
        settings: Settings = app.state.settings
        beside = settings.accounts_db
        # As for imports: a file that can't even be opened may hold the account's reads.
        if restorer is None and beside is not None and beside.with_name(COPIES_FILE).exists():
            raise RuntimeError("the ESPN league reads file can't be opened")
        return restorer

    def copies_count(account_id: int) -> int:
        restorer = copies()
        return 0 if restorer is None else restorer.store.count(account_id)

    def copies_forget(account_id: int) -> int:
        restorer = copies()
        return 0 if restorer is None else restorer.forget(account_id)

    holders.register(
        "espn-league-copies",
        "Your last ESPN league page reads, encrypted (kept up to two weeks)",
        count=copies_count,
        forget=copies_forget,
    )


def _operator_check(app: FastAPI) -> Callable[[int], bool]:
    """Whether an account is the operator's. Once sign-up is open the dated copies of
    ESPN's numbers are kept for these accounts only (they are there to check ESPN's
    projections later, one league is enough), and on any server their files never give
    way to other accounts' reads."""

    def operator(account_id: int) -> bool:
        accounts: AccountStore | None = app.state.accounts
        account = None if accounts is None else accounts.account_by_id(account_id)
        return account is not None and account.email in app.state.settings.admin_email_set

    return operator


def _add_espn_numbers(app: FastAPI, holders: AccountDataHolders) -> None:
    """The weekly copies of ESPN's numbers, beside the accounts file
    (:mod:`ontheclock.waivers.espn_numbers`). The store is there whenever accounts are,
    so deleting an account always finds its copies; new ones are written only while
    the in-season captures are on."""
    settings: Settings = app.state.settings
    beside = settings.accounts_db
    app.state.espn_numbers = (
        None
        if beside is None
        else EspnNumbers(
            beside.with_name(ESPN_NUMBERS_FOLDER),
            max_bytes=settings.espn_numbers_total_mb * 1_000_000,
            min_free_bytes=settings.captures_min_free_mb * 1_000_000,
            keeping=settings.captures_dir is not None,
            keep_for=_operator_check(app) if settings.signup == "open" else None,
            protect=_operator_check(app),
        )
    )

    def numbers_count(account_id: int) -> int:
        store: EspnNumbers | None = app.state.espn_numbers
        return 0 if store is None else store.count(account_id)

    def numbers_forget(account_id: int) -> int:
        store: EspnNumbers | None = app.state.espn_numbers
        return 0 if store is None else store.forget(account_id)

    holders.register(
        "espn-season-numbers",
        "Weekly copies of ESPN's player projections from your league reads",
        count=numbers_count,
        forget=numbers_forget,
    )


def _add_trade_data(app: FastAPI, holders: AccountDataHolders) -> None:
    """The ESPN leagues kept for the trade analyzer (docs/TRADES.md)."""
    app.state.espn_trades = TradeLeagueStore()

    def trades_count(account_id: int) -> int:
        return get_trade_store_of(app).count(caller_key(account_id))

    def trades_forget(account_id: int) -> int:
        trades.forget_ideas(app, caller_key(account_id))
        return get_trade_store_of(app).forget(caller_key(account_id))

    holders.register(
        "espn-trades",
        "ESPN leagues read for the trade analyzer",
        count=trades_count,
        forget=trades_forget,
    )


def _add_practice_data(app: FastAPI, holders: AccountDataHolders) -> None:
    """A practice draft keeps its board (and a league's names) in memory while held."""

    def practice() -> PracticeDrafts | None:
        return getattr(app.state, "practice_drafts", None)

    def practice_count(account_id: int) -> int:
        held = practice()
        return 0 if held is None else len(held.of_client(caller_key(account_id)))

    def practice_forget(account_id: int) -> int:
        held = practice()
        return 0 if held is None else held.end_client(caller_key(account_id))

    def leagues_count(account_id: int) -> int:
        held = practice()
        return 0 if held is None else held.espn_leagues.count(caller_key(account_id))

    def leagues_forget(account_id: int) -> int:
        held = practice()
        return 0 if held is None else held.espn_leagues.forget(caller_key(account_id))

    holders.register(
        "practice-drafts",
        "Practice drafts being held",
        count=practice_count,
        forget=practice_forget,
    )
    holders.register(
        "practice-espn-leagues",
        "ESPN leagues sent for practice drafts",
        count=leagues_count,
        forget=leagues_forget,
    )


def _add_odds_data(app: FastAPI, holders: AccountDataHolders) -> None:
    """ESPN leagues' weekly playoff odds, kept in memory per person and league."""

    def odds_count(account_id: int) -> int:
        return playoff_odds.get_odds_store_of(app).count(caller_key(account_id))

    def odds_forget(account_id: int) -> int:
        return playoff_odds.get_odds_store_of(app).forget(caller_key(account_id))

    holders.register(
        "espn-playoff-odds",
        "ESPN league playoff odds by week",
        count=odds_count,
        forget=odds_forget,
    )


def _add_prediction_marks(app: FastAPI, holders: AccountDataHolders) -> None:
    """Who is picking for a team, as the account said it, per draft (in memory)."""

    def marks_count(account_id: int) -> int:
        service = getattr(app.state, "predictions", None)
        return 0 if service is None else service.count(account_id)

    def marks_forget(account_id: int) -> int:
        service = getattr(app.state, "predictions", None)
        return 0 if service is None else service.forget(account_id)

    holders.register(
        "autopick-marks",
        "Which teams you marked as on autopick in drafts (gone when we restart)",
        count=marks_count,
        forget=marks_forget,
    )


@contextlib.asynccontextmanager
async def _tidying(
    app: FastAPI, settings: Settings, accounts: AccountStore | None
) -> AsyncIterator[None]:
    """What clears old things away, once everything that keeps data is open (together,
    because Python takes at most 20 blocks inside one another)."""
    async with (
        _pruning_reports(app),
        disk_stores.keeping(_disk_keeper(app, settings)),
        _forgetting_unused(app, settings),
        _dropping_old(app),
        _making_last_seasons(app),
        _closing_story(app),
    ):
        _forget_gone(app, settings, accounts)
        yield


TIDY_EVERY_SECONDS = 24 * 3600.0
LAST_SEASONS_AFTER_SECONDS = 60.0
"""The first minute after a start belongs to the people already waiting."""


@contextlib.asynccontextmanager
async def _dropping_old(app: FastAPI) -> AsyncIterator[None]:
    """At the start and then once a day, drops what is past its time in the files that
    otherwise clear it only as something is saved or opened, so a quiet server keeps to
    the times too."""

    async def loop() -> None:
        while True:  # once at the start too: a server may restart more than once a day
            restorer: Restorer | None = app.state.league_restorer
            alerts_store: PushStore | None = app.state.alerts_store
            imported: ImportStore | None = app.state.imports
            jobs = [
                ("league copies", restorer.store.purge if restorer else None),
                ("sent alerts", alerts_store.drop_old_sent if alerts_store else None),
                ("imported drafts", imported.expire if imported else None),
            ]
            for what, job in jobs:
                if job is None:
                    continue
                try:
                    await asyncio.to_thread(job)
                except (sqlite3.Error, OSError) as exc:
                    log.warning("old %s could not be dropped (%s)", what, type(exc).__name__)
            last_season.drop_old_reads(app)
            await asyncio.sleep(TIDY_EVERY_SECONDS)

    task = asyncio.create_task(loop(), name="drop-old")
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


@contextlib.asynccontextmanager
async def _making_last_seasons(app: FastAPI) -> AsyncIterator[None]:
    """Shortly after a start, keeps the finished ESPN leagues whose reads are still here for
    August, and from then on works their teams' styles out again for a new pick model
    (:mod:`ontheclock.api.last_season`)."""
    styles = last_season.StyleRework(app, busy=lambda: _drafts_under_way(app) > 0)

    async def keep() -> None:
        await asyncio.sleep(LAST_SEASONS_AFTER_SECONDS)
        try:
            await last_season.make_all(app)
        except Exception:  # the pages work without the copies; the next start tries again
            log.exception("last season: the copies could not be made")
        while True:
            try:
                await styles.look()
            except Exception:  # a page that asks works them out itself
                log.exception("last season: the styles could not be worked out")
            await asyncio.sleep(last_season.REWORK_LOOK_SECONDS)

    task = asyncio.create_task(keep(), name="last-seasons")
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def _register_story(app: FastAPI, holders: AccountDataHolders) -> None:
    """Claude's week recaps (story/writer.py): the texts of ESPN leagues are one
    account's own."""
    writer = app.state.story_writer = writer_from_settings(app.state.settings)

    def count(account_id: int) -> int:
        return 0 if writer is None else writer.kept_for(caller_key(account_id))

    def forget(account_id: int) -> int:
        return 0 if writer is None else writer.forget(caller_key(account_id))

    holders.register("week-recaps", "Written week recaps of ESPN leagues", count=count,
                     forget=forget)  # fmt: skip
    _register_shared_recaps(app, holders)  # and the ones a person made links to


@asynccontextmanager
async def _closing_story(app: FastAPI) -> AsyncIterator[None]:
    try:
        yield
    finally:
        writer = getattr(app.state, "story_writer", None)
        if writer is not None:
            await writer.close()


def _register_rivalries(app: FastAPI, holders: AccountDataHolders) -> None:
    """The ESPN head-to-head records kept per account (rivalry/store.py)."""
    app.state.espn_rivalries = RivalryStore()

    def rivalry_count(account_id: int) -> int:
        return rivalries.get_rivalry_store_of(app).count(caller_key(account_id))

    def rivalry_forget(account_id: int) -> int:
        return rivalries.get_rivalry_store_of(app).forget(caller_key(account_id))

    holders.register(
        "espn-rivalries",
        "ESPN league head-to-head records",
        count=rivalry_count,
        forget=rivalry_forget,
    )


def _register_scouting(app: FastAPI, holders: AccountDataHolders) -> None:
    """The ESPN scouting reports kept per account (scouting/store.py)."""
    app.state.espn_scouting = ReportStore()

    def scouting_count(account_id: int) -> int:
        return scouting.get_report_store_of(app).count(caller_key(account_id))

    def scouting_forget(account_id: int) -> int:
        return scouting.get_report_store_of(app).forget(caller_key(account_id))

    holders.register(
        "espn-scouting",
        "ESPN leagues' scouting reports",
        count=scouting_count,
        forget=scouting_forget,
    )


def _register_board_notes(app: FastAPI, holders: AccountDataHolders) -> None:
    """The prep board's per-account notes (board/notes.py)."""

    def notes_count(account_id: int) -> int:
        return board.get_notes_of(app).count(caller_key(account_id))

    def notes_forget(account_id: int) -> int:
        gone = board.get_notes_of(app).delete_account(caller_key(account_id))
        # A file moved aside as damaged (damaged.py) may still hold this account's data
        # and can't be searched for it: they all go, here, with the account.
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)
        return gone

    holders.register(
        "board-notes",
        "Your notes on players and leaguemates, tags, your own calls, draft plans, goals and "
        "preparation",
        count=notes_count,
        forget=notes_forget,
    )


def _register_shared_recaps(app: FastAPI, holders: AccountDataHolders) -> None:
    """The week recaps a person made links to (story/shared.py)."""

    def recaps_count(account_id: int) -> int:
        store: SharedStore | None = getattr(app.state, "shared_recaps", None)
        return 0 if store is None else store.count(caller_key(account_id))

    def recaps_forget(account_id: int) -> int:
        store: SharedStore | None = getattr(app.state, "shared_recaps", None)
        gone = 0 if store is None else store.delete_account(caller_key(account_id))
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)  # as for the notes, above
        return gone

    holders.register(
        "shared-recaps",
        "Week recaps you made a link to",
        count=recaps_count,
        forget=recaps_forget,
    )


def _register_followed(app: FastAPI, holders: AccountDataHolders) -> None:
    """The players a person follows in their leagues (followed.py)."""

    def followed_count(account_id: int) -> int:
        return followed.get_followed_of(app).count(caller_key(account_id))

    def followed_forget(account_id: int) -> int:
        gone = followed.get_followed_of(app).delete_account(caller_key(account_id))
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)  # as for the notes, above
        return gone

    holders.register(
        "followed-players",
        "Players you follow in your leagues",
        count=followed_count,
        forget=followed_forget,
    )


def _register_picks(app: FastAPI, holders: AccountDataHolders) -> None:
    """A person's picks of NFL winners (picks.py)."""

    def picks_count(account_id: int) -> int:
        return picks.get_picks_of(app).count(caller_key(account_id))

    def picks_forget(account_id: int) -> int:
        gone = picks.get_picks_of(app).delete_account(caller_key(account_id))
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)  # as for the notes, above
        return gone

    holders.register(
        "game-picks",
        "Your picks of NFL winners, by week",
        count=picks_count,
        forget=picks_forget,
    )


def _register_champions(app: FastAPI, holders: AccountDataHolders) -> None:
    """Who won each ESPN league's title (playoffodds/champions.py)."""

    def champions_count(account_id: int) -> int:
        return playoff_odds.get_champion_store_of(app).count(caller_key(account_id))

    def champions_forget(account_id: int) -> int:
        gone = playoff_odds.get_champion_store_of(app).delete_account(caller_key(account_id))
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)  # as for the notes, above
        return gone

    holders.register(
        "espn-champions",
        "Who won your ESPN leagues' titles",
        count=champions_count,
        forget=champions_forget,
    )


def _register_advice_record(app: FastAPI, holders: AccountDataHolders) -> None:
    """The lineup advice kept for a person's own teams (lineups/record_store.py)."""

    def record_count(account_id: int) -> int:
        return advice_record.get_record_of(app).count(caller_key(account_id))

    def record_forget(account_id: int) -> int:
        gone = advice_record.get_record_of(app).delete_account(caller_key(account_id))
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)  # as for the notes, above
        return gone

    holders.register(
        "advice-record",
        "Lineup advice kept for your teams",
        count=record_count,
        forget=record_forget,
    )


def _register_chance_lines(app: FastAPI, holders: AccountDataHolders) -> None:
    """A person's chance to win over their game days (lineups/chance_store.py)."""

    def lines_count(account_id: int) -> int:
        return chance_line.get_chances_of(app).count(caller_key(account_id))

    def lines_forget(account_id: int) -> int:
        gone = chance_line.get_chances_of(app).delete_account(caller_key(account_id))
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)  # as for the notes, above
        return gone

    holders.register(
        "chance-lines",
        "Your chance to win over your game days",
        count=lines_count,
        forget=lines_forget,
    )


def _register_called(app: FastAPI, holders: AccountDataHolders) -> None:
    """How many picks we called in a person's drafts (ontheclock.called)."""

    def called_count(account_id: int) -> int:
        return called.get_called_of(app).count(caller_key(account_id))

    def called_forget(account_id: int) -> int:
        key = caller_key(account_id)
        if (service := called.service_of(app)) is not None:
            service.forget(key)
        gone = called.get_called_of(app).delete_account(key)
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)  # as for the notes, above
        return gone

    holders.register(
        "called-picks",
        "How many picks we called in your drafts",
        count=called_count,
        forget=called_forget,
    )


def _register_pickup_record(app: FastAPI, holders: AccountDataHolders) -> None:
    """The pickups advised for a person's own teams (waivers/record_store.py)."""

    def pickup_count(account_id: int) -> int:
        return pickup_record.get_pickups_of(app).count(caller_key(account_id))

    def pickup_forget(account_id: int) -> int:
        gone = pickup_record.get_pickups_of(app).delete_account(caller_key(account_id))
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)  # as for the notes, above
        return gone

    holders.register(
        "pickup-record",
        "Pickups advised for your teams",
        count=pickup_count,
        forget=pickup_forget,
    )


def _register_prizes(app: FastAPI, holders: AccountDataHolders) -> None:
    """The prizes and who has paid that a person typed (prize_store.py)."""

    def prizes_count(account_id: int) -> int:
        return prizes.get_prizes_of(app).count(caller_key(account_id))

    def prizes_forget(account_id: int) -> int:
        gone = prizes.get_prizes_of(app).delete_account(caller_key(account_id))
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)  # as for the notes, above
        return gone

    holders.register(
        "prizes",
        "Your leagues' prizes and who has paid",
        count=prizes_count,
        forget=prizes_forget,
    )


def _register_lineup_orders(app: FastAPI, holders: AccountDataHolders) -> None:
    """The ESPN lineup changes a person asked for, and their agreement (lineup_orders.py)."""

    def orders_count(account_id: int) -> int:
        return lineup_orders.get_orders_of(app).count(caller_key(account_id))

    def orders_forget(account_id: int) -> int:
        gone = lineup_orders.get_orders_of(app).delete_account(caller_key(account_id))
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)  # as for the notes, above
        return gone

    holders.register(
        "lineup-orders",
        "ESPN lineup changes you made here",
        count=orders_count,
        forget=orders_forget,
    )


def _register_season_previews(app: FastAPI, holders: AccountDataHolders) -> None:
    """The season previews kept from before week 1 (season_preview_store.py)."""

    def previews_count(account_id: int) -> int:
        return season_preview.get_preview_store_of(app).count(caller_key(account_id))

    def previews_forget(account_id: int) -> int:
        store = season_preview.get_preview_store_of(app)
        gone = store.delete_account(caller_key(account_id))
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)  # as for the notes, above
        return gone

    holders.register(
        "season-previews",
        "Your leagues' season previews",
        count=previews_count,
        forget=previews_forget,
    )


def _register_past_years(app: FastAPI, holders: AccountDataHolders) -> None:
    """The past years a person has drafted (past_year/kept.py)."""

    def drafts_count(account_id: int) -> int:
        return past_year.get_past_years_of(app).drafts.count(caller_key(account_id))

    def drafts_forget(account_id: int) -> int:
        gone = past_year.get_past_years_of(app).drafts.delete_account(caller_key(account_id))
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)  # as for the notes, above
        return gone

    holders.register(
        "past-years",
        "Past years you drafted",
        count=drafts_count,
        forget=drafts_forget,
    )


def _register_players_marked(app: FastAPI, holders: AccountDataHolders) -> None:
    """What a person keeps about players: their notes, and whom they follow."""
    _register_board_notes(app, holders)
    _register_followed(app, holders)
    _register_picks(app, holders)
    _register_advice_record(app, holders)
    _register_chance_lines(app, holders)
    _register_called(app, holders)
    _register_pickup_record(app, holders)
    _register_prizes(app, holders)
    _register_lineup_orders(app, holders)
    _register_season_previews(app, holders)
    _register_past_years(app, holders)


def _register_trade_offers(app: FastAPI, holders: AccountDataHolders) -> None:
    """The trade ideas a person marked offered or turned down (trades/offers.py)."""

    def offers_count(account_id: int) -> int:
        return trades.get_offers_of(app).count(caller_key(account_id))

    def offers_forget(account_id: int) -> int:
        return trades.get_offers_of(app).delete_account(caller_key(account_id))

    holders.register(
        "trade-offers",
        "Trade ideas you marked as offered or not interested",
        count=offers_count,
        forget=offers_forget,
    )


def _add_yahoo_data(app: FastAPI, holders: AccountDataHolders) -> None:
    """Yahoo drafts being followed, an account's own (in memory only)."""

    def yahoo_feeds() -> YahooFeeds | None:
        return getattr(app.state, "yahoo_feeds", None)

    def yahoo_count(account_id: int) -> int:
        live = yahoo_feeds()
        return 0 if live is None else len(live.of_client(caller_key(account_id)))

    def yahoo_forget(account_id: int) -> int:
        live = yahoo_feeds()
        return 0 if live is None else live.end_client(caller_key(account_id))

    holders.register(
        "yahoo-live-drafts",
        "Yahoo drafts being followed live (gone when we restart)",
        count=yahoo_count,
        forget=yahoo_forget,
    )


def _register_cards(app: FastAPI, holders: AccountDataHolders) -> None:
    def card_count(account_id: int) -> int:
        return transactions.get_card_store_of(app).count(caller_key(account_id))

    def card_forget(account_id: int) -> int:
        return transactions.get_card_store_of(app).forget(caller_key(account_id))

    holders.register(
        "espn-transactions",
        "ESPN league trades and pickups graded",
        count=card_count,
        forget=card_forget,
    )


def _add_history_stores(app: FastAPI, holders: AccountDataHolders) -> None:
    """What an ESPN history read leaves in memory: the report cards, and ESPN's scores
    of each league with what it changed since (#2270)."""
    app.state.espn_transactions = CardStore()
    app.state.espn_changes = ChangeStore()

    def count(account_id: int) -> int:
        return transactions.get_change_store_of(app).count(caller_key(account_id))

    def forget(account_id: int) -> int:
        return transactions.get_change_store_of(app).forget(caller_key(account_id))

    holders.register(
        "espn-score-changes",
        "ESPN matchup scores and what ESPN changed in them",
        count=count,
        forget=forget,
    )


def _add_off_season_data(app: FastAPI, holders: AccountDataHolders) -> None:
    """What is kept from one season to the next draft."""
    last_season.register(app, holders)
    monday.register(app, holders)


def _add_account_data(app: FastAPI) -> None:
    """What the server keeps per account outside the accounts file, so deleting an
    account (the person's own ``DELETE /api/v1/account`` or the operator's) drops it
    too. A new per-account store registers here (:mod:`ontheclock.account_data`)."""
    holders = AccountDataHolders()
    settings: Settings = app.state.settings
    _register_story(app, holders)
    app.state.espn_waivers = EspnWaiverStore(
        max_upload_bytes=settings.espn_uploads_total_mb * 1_000_000
    )

    def espn_count(account_id: int) -> int:
        return len(waivers.get_espn_store_of(app).leagues(caller_key(account_id)))

    def espn_forget(account_id: int) -> int:
        return waivers.get_espn_store_of(app).forget(caller_key(account_id))

    _add_espn_numbers(app, holders)
    _add_trade_data(app, holders)
    _add_lineup_data(app, holders)

    _add_history_stores(app, holders)
    _register_rivalries(app, holders)
    _register_scouting(app, holders)
    app.state.power_store = PowerStore()

    def power_count(account_id: int) -> int:
        return powerrank.get_store_of(app).count(caller_key(account_id))

    def power_forget(account_id: int) -> int:
        return powerrank.get_store_of(app).forget(caller_key(account_id))

    holders.register(
        "espn-power-rankings",
        "ESPN league weekly team points for the power rankings",
        count=power_count,
        forget=power_forget,
    )

    _register_players_marked(app, holders)
    _register_champions(app, holders)
    usage.add_holder(app, holders)
    _register_trade_offers(app, holders)
    _register_cards(app, holders)

    holders.register(
        "espn-waivers",
        "ESPN leagues read for waiver advice",
        count=espn_count,
        forget=espn_forget,
    )

    # A live ESPN draft keeps the room's board in memory while it is followed.
    def feeds() -> EspnFeeds | None:
        return getattr(app.state, "espn_feeds", None)

    def drafts_count(account_id: int) -> int:
        live = feeds()
        return 0 if live is None else len(live.of_client(caller_key(account_id)))

    def drafts_forget(account_id: int) -> int:
        live = feeds()
        return 0 if live is None else live.end_client(caller_key(account_id))

    _add_practice_data(app, holders)
    _add_odds_data(app, holders)
    _add_prediction_marks(app, holders)

    holders.register(
        "espn-live-drafts",
        "ESPN drafts being followed live",
        count=drafts_count,
        forget=drafts_forget,
    )

    _add_yahoo_data(app, holders)
    _add_rewind_holder(app, holders)
    _add_league_copies_holder(app, holders)
    _add_off_season_data(app, holders)
    _add_phone_and_connector_holders(app, holders)

    # Imported league drafts (:mod:`ontheclock.imports`), kept on disk.
    def imported() -> ImportStore | None:
        return getattr(app.state, "imports", None)

    def unopened() -> int:
        """No store: nothing kept, unless there is a file this server couldn't open
        even to delete from (see the log). Then an account must not be deleted without
        its drafts, which nobody could name afterwards: raising makes the delete answer
        503 and keep the account (security review, PR 156)."""
        settings: Settings = app.state.settings
        if settings.accounts_db is not None and (
            settings.accounts_db.with_name(IMPORTS_FILE).exists()
        ):
            raise RuntimeError("the imported drafts file can't be opened")
        return 0

    def imports_count(account_id: int) -> int:
        store = imported()
        return unopened() if store is None else store.count(str(account_id))

    def imports_forget(account_id: int) -> int:
        store = imported()
        return unopened() if store is None else store.delete_account(str(account_id))

    holders.register(
        "league-imports",
        "Past league drafts your extension sent, without names or ids",
        count=imports_count,
        forget=imports_forget,
    )
    _add_problems_holder(app, holders)
    app.state.account_data = holders


def _add_problems_holder(app: FastAPI, holders: AccountDataHolders) -> None:
    """Problem reports the account sent (:mod:`ontheclock.problems`), kept on disk."""

    def reports() -> ProblemStore | None:
        return getattr(app.state, "problems", None)

    def unopened() -> int:
        """No store: nothing kept, unless there is a file this server couldn't open
        (see the log). Then an account must not be deleted without its reports (as for
        imported drafts): raising makes the delete answer 503 and keep the account."""
        settings: Settings = app.state.settings
        if settings.accounts_db is not None and (
            settings.accounts_db.with_name(PROBLEMS_FILE).exists()
        ):
            raise RuntimeError("the problem reports file can't be opened")
        return 0

    def reports_count(account_id: int) -> int:
        store = reports()
        return unopened() if store is None else store.count(account_id)

    def reports_forget(account_id: int) -> int:
        store = reports()
        return unopened() if store is None else store.delete_account(account_id)

    holders.register(
        "problem-reports",
        "Problem reports you sent",
        count=reports_count,
        forget=reports_forget,
    )


def _add_rewind_holder(app: FastAPI, holders: AccountDataHolders) -> None:
    """Draft rewinds asked for (:mod:`ontheclock.rewind`), kept in memory."""

    def rewinds() -> RewindService | None:
        return getattr(app.state, "rewind", None)

    def rewind_count(account_id: int) -> int:
        service = rewinds()
        return 0 if service is None else service.count(caller_key(account_id))

    def rewind_forget(account_id: int) -> int:
        service = rewinds()
        return 0 if service is None else service.forget(caller_key(account_id))

    holders.register(
        "draft-rewinds",
        "Past drafts you rewound against the advice",
        count=rewind_count,
        forget=rewind_forget,
    )


def _add_signin(app: FastAPI, settings: Settings) -> None:
    """Sign in with Google and the admin page (:mod:`ontheclock.api.auth`), the key
    check a client's setup page makes (:mod:`ontheclock.api.access`), and a person's own
    account page (:mod:`ontheclock.api.account`). The routes
    are always there; without Google set up they say so."""
    app.state.signin_limit = ClientRateLimit(auth.SIGNIN_REQUESTS_PER_MINUTE)
    problem = settings.signin_problem
    app.state.signin = SignIn(settings) if problem is None else None
    if problem is not None and settings.google_client_id is not None:
        logging.getLogger(__name__).warning("Sign in with Google is off: %s", problem)
    app.include_router(auth.router)
    app.include_router(admin_problems.router)
    app.include_router(admin_usage.router)
    app.include_router(access.router)
    _add_account_data(app)
    app.include_router(account.router)
    connector.add(app, settings)  # the Claude connector needs sign-in


def _add_healthz(app: FastAPI, settings: Settings) -> None:
    """The liveness probe, which also tells a deploy which commit answers and whether
    it has its models."""
    # "present", "missing" or "unreadable" once a deployed server has read its models
    # at startup; None: not read yet (/healthz then looks for the files).
    app.state.models_status = None
    app.state.outside = outside.Outside(
        None if settings.accounts_db is None else settings.accounts_db.parent
    )
    app.state.watched = watched.Watched(
        None if settings.accounts_db is None else settings.accounts_db.parent,
        settings.deployed_commit or "unknown",
    )

    @app.get("/healthz", tags=["ops"])
    async def healthz(request: Request) -> dict[str, Any]:
        """Liveness probe for Railway / Docker. With ``ONTHECLOCK_STATUS_TOKEN`` set, only
        a reader with that token (or the admin or models token) gets the details."""
        if not _may_see_health_details(request, settings):
            return {"status": "ok"}
        # In a thread: it reads the whole record of captures, about a second late in the
        # season, which must not hold up every other page (#1298).
        captured = await asyncio.to_thread(_captures_health, request.app)
        watcher = await _watched_health(request)
        return {
            # Drafts under way that someone follows: an automatic deploy waits for none
            # (deploy/ci-deploy.sh), as a restart would cut them off mid-draft. A count
            # only, which says nothing of whose.
            "liveDrafts": _drafts_under_way(request.app) + _practice_in_use(request.app),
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
            # Live news checks between picks (#307): "on" only while they may spend.
            "liveNews": _live_news(request.app),
            # Claude's week recaps (docs/STORY.md): "on" only while they may spend.
            "storyWriting": _story_writing(request.app),
            **captured,
            **_monitor_health(request.app),
            # Leagues whose ESPN count was checked, and how many were off (docs/LINEUP.md).
            "espnCount": checks_of(request.app).summary(),
            # The weekly files (#859): off, ok, or late when the last full refresh is
            # over 36 hours old. A fact about the server only; names no one.
            "weeklyFiles": _weekly_files(request.app),
            # Whether a side file was damaged lately or a store is off because its file
            # can't be opened, and whether any account exists (#860). No names or counts.
            "data": _data_status(request.app, settings),
            "accounts": _accounts_status(request.app),
            # Since when this server runs, how often this commit started today, and
            # whether memory has stayed nearly full (#1665).
            **watcher,
            # Numbers for the owner's alert (accounts near the cap, the day's cap
            # reached): counts only, and only for readers of the details.
            **_signup_health(request.app),
            **_unused_health(request.app),
            **_disk_health(settings),
            # What each store on the volume holds, counted now and then in the
            # background (docs/CAPACITY.md, "What is on the volume").
            **_disk_use(request.app),
            **_live_day_health(request.app),
            # The day-by-day keepers that have stopped: what they miss is gone.
            **_keepers_health(request.app),
            # How full the ESPN stores are against their totals (docs/CAPACITY.md).
            # The uploads are read here, on the event loop that changes them; the two
            # stores on disk are read in a thread.
            "storeUse": {
                **_store_use(request.app, memory=True),
                **await asyncio.to_thread(_store_use, request.app, memory=False),
            },
            # ESPN leagues in memory against their limit, and how many reads came back
            # from the file since the start (#1122): counts only.
            **_leagues_in_memory(request.app),
            # Whether the whole-draft planner finishes its plans in time (#931): counts
            # and seconds since the server started, nothing about a draft or a person.
            **_planner_health(request.app),
            # The try-draft pack (#1184): off, when it was made, or why there is none.
            "tryDraftPack": _pack_status(request.app),
            # How much memory this container may use and the most it has used: plain
            # numbers about the machine, left out where it can't tell (#1020).
            **memory_mb(),
            # Whether the server's own outside reads last worked (off, ok, failed, or
            # not tried yet) and when they last did. They fail without a sign otherwise.
            **_outside_reads(request.app, settings),
            # The same and more, for the alerts: each site we depend on (#1663).
            "outside": request.app.state.outside.shown(),
        }


async def _watched_health(request: Request) -> dict[str, str | int]:
    keeper: watched.Watched = request.app.state.watched
    memory = memory_mb()
    if request.headers.get("user-agent") == watched.AGENT:
        await asyncio.to_thread(keeper.checked, memory)
    out: dict[str, str | int] = {
        "startedAt": keeper.started_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "startsToday": keeper.starts_today(),
    }
    if keeper.memory_high:
        out["memory"] = "high"
    return out


def _data_status(app: FastAPI, settings: Settings) -> str:
    health: DataHealth | None = getattr(app.state, "data_health", None)
    if health is not None and health.off:
        return "damaged"
    folder = None if settings.accounts_db is None else settings.accounts_db.parent
    return "damaged" if folder is not None and recent_damage(folder) else "ok"


def _planner_health(app: FastAPI) -> dict[str, str | int]:
    advice: AdviceService | None = getattr(app.state, "advice", None)
    return Planning(0).health() if advice is None else advice.planning.health()


def _pack_status(app: FastAPI) -> str:
    keeper: PackKeeper | None = getattr(app.state, "try_draft", None)
    return "off" if keeper is None else keeper.status()


def _accounts_status(app: FastAPI) -> str:
    """``none``: an accounts file with no account in it, so every key is refused."""
    accounts: AccountStore | None = getattr(app.state, "accounts", None)
    return "none" if accounts is not None and len(accounts) == 0 else "present"


def _store_use(app: FastAPI, *, memory: bool) -> dict[str, dict[str, float]]:
    """How full each ESPN store is, as a share of its total (``storeUse``): numbers only,
    for the owner's alert at 80%. ``memory``: the store kept in memory only, otherwise the two
    on disk. A store that can't be read is left out."""
    use: dict[str, dict[str, float]] = {}
    restorer: Restorer | None = getattr(app.state, "league_restorer", None)
    parts: dict[str, Callable[[], tuple[int, int]]] = {}
    if restorer is not None and not memory:
        parts["leagueCopies"] = lambda: (
            restorer.store.used_bytes(),
            restorer.store.max_total_bytes,
        )
    uploads: EspnWaiverStore | None = getattr(app.state, "espn_waivers", None)
    if uploads is not None and memory:
        parts["espnUploads"] = lambda: (uploads.upload_bytes(), uploads.max_upload_bytes)
    imports: ImportStore | None = getattr(app.state, "imports", None)
    if imports is not None and imports.readable and not memory:
        parts["sharedDrafts"] = lambda: (imports.used_bytes(), imports.max_total_bytes)
    numbers: EspnNumbers | None = getattr(app.state, "espn_numbers", None)
    if numbers is not None and not memory:
        parts["espnNumbers"] = lambda: (numbers.used_bytes(), numbers.max_bytes)
    for name, read in parts.items():
        try:
            used, most = read()
        except Exception as exc:  # a count for an alert is never worth failing the probe
            log.warning("store use: %s not read (%s)", name, type(exc).__name__)
            continue
        use[name] = {"usedMb": round(used / 1e6, 2), "share": round(used / most, 3)}
    return use


def _leagues_in_memory(app: FastAPI) -> dict[str, int]:
    restorer: Restorer | None = getattr(app.state, "league_restorer", None)
    if restorer is None:
        return {}
    return {
        "espnLeaguesInMemory": restorer.in_memory(),
        "espnLeaguesLimit": restorer.limit,
        "espnLeaguesMemoryMb": round(restorer.estimated_bytes() / 1e6),
        "espnLeaguesMemoryLimitMb": round(restorer.memory_bytes / 1e6),
        "espnLeaguesReleased": restorer.let_go_count,
        "espnReadsRestored": restorer.restored_count,
    }


def _disk_keeper(app: FastAPI, settings: Settings) -> disk_stores.DiskKeeper | None:
    """What counts the volume (``diskUse``); none without an accounts file to find it by."""
    app.state.disk_keeper = None
    if settings.accounts_db is None:
        return None
    keeper = disk_stores.DiskKeeper(
        settings.accounts_db.parent,
        earlier=settings.earlier_assets_dir,
        kept=settings.kept_dir,
        limits={
            "captures": settings.captures_max_mb,
            "espnNumbers": settings.espn_numbers_total_mb,
            "leagueCopies": settings.league_copies_limit_mb,
            "sharedDrafts": settings.imports_total_limit_mb,
        },
    )
    app.state.disk_keeper = keeper
    return keeper


def _disk_use(app: FastAPI) -> dict[str, object]:
    keeper: disk_stores.DiskKeeper | None = getattr(app.state, "disk_keeper", None)
    return {} if keeper is None or keeper.shown is None else {"diskUse": keeper.shown}


def _disk_health(settings: Settings) -> dict[str, int]:
    """Free space on the volume the accounts file is on (``diskFreeMb``), for the alert
    that fires before the stores' floors stop saving."""
    if settings.accounts_db is None:
        return {}
    try:
        return {"diskFreeMb": shutil.disk_usage(settings.accounts_db.parent).free // 1_000_000}
    except OSError as exc:
        log.warning("disk space not read (%s)", type(exc).__name__)
        return {}


def _signup_health(app: FastAPI) -> dict[str, str | int]:
    accounts: AccountStore | None = getattr(app.state, "accounts", None)
    if accounts is None:
        return {}
    stats = accounts.signup_stats()
    return {
        "signup": stats.state,
        "accountCount": stats.accounts,
        "accountMax": stats.max_accounts,
        "newToday": stats.new_today,
        "newTodayMax": stats.new_per_day,
    }


def _unused_health(app: FastAPI) -> dict[str, str]:
    """Only when the last daily check for unused accounts refused to act."""
    status = getattr(app.state, "unused_accounts", None)
    return {"unusedAccounts": "stopped"} if status in unused_accounts.TROUBLE else {}


def _outside_reads(app: FastAPI, settings: Settings) -> dict[str, str]:
    """``schedule`` (the NFL schedule file), ``rain`` (NOAA's forecast, docs/LINEUP.md
    "Rain") and ``espnProjections`` (ESPN's numbers for Sleeper lineups), each with
    ``...LastOk``. Shown with the other details of ``/healthz``; it names no one."""
    forecast: Hrrr | None = getattr(app.state, "hrrr", None)
    espn: EspnProjections | None = getattr(app.state, "espn_projections", None)
    out: dict[str, str] = {}
    schedule: GameLines | None = getattr(app.state, "game_lines", None)
    if schedule is not None:  # the NFL schedule file every alert starts from
        out["schedule"] = schedule.status.state
        out["scheduleLastOk"] = schedule.status.last_ok
    else:
        out["schedule"], out["scheduleLastOk"] = NOT_TRIED, ""
    for name, on, status in (
        ("rain", settings.rain, None if forecast is None else forecast.status),
        (
            "espnProjections",
            settings.sleeper_projection_average,
            None if espn is None else espn.status,
        ),
    ):
        out[name] = "off" if not on else NOT_TRIED if status is None else status.state
        out[f"{name}LastOk"] = "" if status is None else status.last_ok
    return out


def _weekly_files(app: FastAPI) -> str:
    stand_in: StandIn | None = getattr(app.state, "stand_in", None)
    return "off" if stand_in is None else stand_in.health()


def _story_writing(app: FastAPI) -> str:
    writer = getattr(app.state, "story_writer", None)
    return "on" if writer is not None and writer.on else "off"


def _live_news(app: FastAPI) -> str:
    advice = getattr(app.state, "advice", None)
    news = advice.news if advice is not None else None
    return "on" if news is not None and news.on else "off"


def _may_see_health_details(request: Request, settings: Settings) -> bool:
    """Whether /healthz may show this reader more than its status (issue #225): always
    while no status token is set; otherwise only to the status, admin or models token,
    compared in constant time."""
    if settings.status_token is None:
        return True
    sent = bearer(request)
    if not sent:
        return False
    tokens = (settings.status_token, settings.admin_token, settings.models_token)
    return any(
        token is not None
        and secrets.compare_digest(sent.encode(), token.get_secret_value().encode())
        for token in tokens
    )


def _started_monitor(app: FastAPI) -> Monitor:
    """A fresh watch on this server (ontheclock.monitor), kept on the app, with the record
    of which stores are off (ontheclock.damaged)."""
    app.state.data_health = DataHealth()
    app.state.monitor = Monitor()
    return app.state.monitor  # type: ignore[no-any-return]


def _monitor_health(app: FastAPI) -> dict[str, str | list[str]]:
    """Whether the last hour went well (ontheclock.monitor): "ok" or "degraded", and why,
    as short names (errors, slowAdvice). Never counts or messages: /healthz is public. A
    workflow polls it and opens an issue for the owner (.github/workflows/server-health.yml,
    docs/MONITORING.md)."""
    found = app.state.monitor.health()
    return {"health": found.status, "alerts": list(found.alerts)}


_CAPTURES_HEALTH = threading.Lock()
"""One reader at a time: the loop keeps its answer in several steps."""


def _captures_health(app: FastAPI) -> dict[str, str]:
    """Whether the in-season captures keep up (off, ok, late, full; "disabled" when
    the server keeps none), why, the record's chain head and when player lines were last
    read. A daily workflow fails on "late" or "full" in season
    (.github/workflows/captures-health.yml). Public: it names no one."""
    loop: captures.CaptureLoop | None = app.state.captures
    if loop is None:
        return dict.fromkeys(
            (
                "capturesNote",
                "capturesHead",
                "capturesLinesAt",
                "capturesRankersAt",
                "capturesPricesAt",
                "capturesCopiedAt",
                "capturesWatchedSince",
            ),
            "",
        ) | {"captures": "disabled"}
    with _CAPTURES_HEALTH:
        found = loop.health()
        head, lines_at, rankers_at = loop.head, loop.lines_at, loop.rankers_at
        prices_at = loop.prices_at
        marker: CopyMarker | None = getattr(app.state, "copy_marker", None)
        since, copied = ("", "") if marker is None else marker.read()
    # The record's chain head (a hash; it names no one): the workflow logs it daily, so
    # the record up to each logged head can't be rebuilt unnoticed (docs/CAPTURES.md).
    return {
        "captures": found.status,
        "capturesNote": found.note,
        "capturesHead": head,
        "capturesLinesAt": lines_at,
        "capturesRankersAt": rankers_at,
        "capturesPricesAt": prices_at,
        # When the operator's PC last finished copying the server's irreplaceable files,
        # and since when the server has been looking (#862).
        "capturesWatchedSince": since,
        "capturesCopiedAt": copied,
    }


def _drafts_under_way(app: FastAPI) -> int:
    return rewind.drafts_under_way(app)


def _practice_in_use(app: FastAPI) -> int:
    """Practice drafts and by-hand boards in use, for ``/healthz`` only: the captures'
    ``busy`` test must not count them. 0 before the service exists and after it closes."""
    held = getattr(app.state, "practice_drafts", None)
    return held.in_use() if held is not None else 0


async def _predictions(
    app: FastAPI, settings: Settings, reader: SleeperClient, projections: ProjectionStore | None
) -> PredictionService:
    """The prediction service. A deployed server reads its models now, not at the first
    prediction: code and models are deployed separately (docs/DEPLOY.md), and the
    deploy's check (/healthz) must see a models folder this code can't read."""
    store = _model_store(settings)
    # Before the models are read: it puts back a folder that a stop left renamed (#1298).
    if store is not None and settings.models_dir is not None and _uploads_on(settings):
        app.state.model_swapper = ModelSwapper(settings.models_dir, store)
    if settings.environment == "production" or settings.deployed_commit:
        app.state.models_status = await _check_models(store, settings.models_dir)
    # The scouting report reads past drafts at the same patient pace, from the same models.
    app.state.scouting = _scouting_service(settings, reader, store, projections)
    return _prediction_service(
        settings,
        reader,
        projections,
        store,
        lambda: getattr(app.state, "espn_feeds", None),
        lambda: getattr(app.state, "yahoo_feeds", None),
    )


def _account_store(
    settings: Settings, health: DataHealth
) -> contextlib.AbstractContextManager[AccountStore | None]:
    """The accounts file. A file that is not a database is moved aside (docs/DEPLOY.md,
    "If something goes wrong") and the server starts with a new empty one: nobody can
    sign in until the operator makes an account or signs in with an admin email, so
    nothing opens up. A newer schema or a full disk still stops the start. At every
    start new accounts are numbered above any number the files beside this one still
    hold (#860); files put back after a lost disk count too (#1294)."""
    path = settings.accounts_db
    if path is None:
        return contextlib.nullcontext()

    def make() -> AccountStore:
        return AccountStore(
            path,
            always_allowed=settings.admin_email_set,
            key=_data_key(settings),
            first_number=highest_account_number(path.parent),
            signup_open=settings.signup == "open",
            max_accounts=settings.max_accounts,
            new_per_day=settings.new_accounts_per_day,
        )

    try:
        return make()
    except sqlite3.DatabaseError as exc:
        if not is_damage(exc):
            raise
        aside = move_aside(path)
        log.error(
            "accounts: the file was damaged (%s) and was moved aside as %s; starting with a "
            "new empty one, so every key is refused until an account is made",
            type(exc).__name__,
            aside.name,
        )
        return make()


def _import_store(
    settings: Settings, health: DataHealth
) -> contextlib.AbstractContextManager[ImportStore | None]:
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
        return _imports_for_deletion(path, salt, settings)
    try:
        found = opened_or_replaced(
            lambda: ImportStore(
                path, salt=salt, key=_data_key(settings), **_import_limits(settings)
            ),
            path,
            "imports",
            health,
        )
    except SealError as exc:
        log.error("imported league drafts are not kept: %s", exc)
        return _imports_for_deletion(path, salt, settings)
    return contextlib.nullcontext() if found is None else found


class _ImportLimits(TypedDict):
    max_account_bytes: int
    max_total_bytes: int
    min_free_bytes: int


def _import_limits(settings: Settings) -> _ImportLimits:
    """The size limits of the shared past drafts (``imports_*_mb``)."""
    return {
        "max_account_bytes": settings.imports_account_limit_mb * 1_000_000,
        "max_total_bytes": settings.imports_total_limit_mb * 1_000_000,
        "min_free_bytes": settings.imports_min_free_mb * 1_000_000,
    }


def _problem_store(
    settings: Settings, health: DataHealth
) -> contextlib.AbstractContextManager[ProblemStore | None]:
    """Problem reports (:mod:`ontheclock.problems`): a file beside the accounts file. Without
    the data key the store only deletes and prunes (reports are switched off); a file
    that can't be opened leaves reports off and the server running."""
    if settings.accounts_db is None:
        return contextlib.nullcontext()
    path = settings.accounts_db.with_name(PROBLEMS_FILE)
    found = opened_or_replaced(
        lambda: ProblemStore(path, key=_data_key(settings)), path, "problem reports", health
    )
    return contextlib.nullcontext() if found is None else found


@contextlib.asynccontextmanager
async def _pruning_reports(app: FastAPI) -> AsyncIterator[None]:
    """Once a day, drop the reports past their time (also done as the store opens)."""

    async def loop() -> None:
        while True:
            await asyncio.sleep(24 * 3600)
            store: ProblemStore | None = app.state.problems
            if store is None:
                continue
            try:
                await asyncio.to_thread(store.expire)
            except (sqlite3.Error, OSError) as exc:
                log.error("old problem reports could not be dropped (%s)", type(exc).__name__)

    task = asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def _imports_for_deletion(
    path: Path, salt: bytes | None, settings: Settings
) -> contextlib.AbstractContextManager[ImportStore | None]:
    """What is stored stays deletable while imports are off. No file: nothing to do."""
    if not path.exists():
        return contextlib.nullcontext()
    try:
        return ImportStore.for_deletion(path, salt=salt, **_import_limits(settings))
    except (sqlite3.Error, RuntimeError) as exc:
        log.error("imported league drafts can't even be deleted (%s)", type(exc).__name__)
        return contextlib.nullcontext()


def _scouting_service(
    settings: Settings,
    reader: SleeperClient,
    store: ModelStore | None,
    projections: ProjectionStore | None,
) -> ScoutingService:
    """Pre-draft scouting reports (docs/SCOUTING.md): past drafts only with the
    exclusion list, as the predictions' history."""
    history = None
    if settings.profile_exclusions_file is not None and settings.history_seasons > 0:
        history = HistorySettings(
            exclusions_file=settings.profile_exclusions_file,
            salt_file=settings.profile_salt_file,
            seasons=settings.history_seasons,
        )
    models = None if store is None else ScoutingModels(store.loaded, store.predictor_for)
    room_list = None
    if settings.prediction_room_list and projections is not None:
        room_list = SleeperRoomList(projections)
    return ScoutingService(reader, history, models, room_list=room_list)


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
    app.state.copy_marker = (
        None if settings.captures_dir is None else CopyMarker(settings.captures_dir.parent)
    )
    if settings.admin_token is not None:
        app.include_router(admin.router)
    if _uploads_on(settings):
        app.include_router(admin_models.router)
    if settings.rewind_dir is not None and (
        settings.admin_token is not None or settings.models_token is not None
    ):
        app.include_router(rewind.admin_router)
    if settings.captures_dir is not None and (
        settings.admin_token is not None or settings.models_token is not None
    ):
        app.include_router(admin_captures.router)
        app.include_router(admin_copied.router)
        app.include_router(admin_live_day.router)
    if settings.accounts_db is not None and (
        settings.admin_token is not None or settings.models_token is not None
    ):
        app.include_router(admin_espn_numbers.router)
    if settings.own_week_dir is not None and (
        settings.admin_token is not None or settings.models_token is not None
    ):
        app.include_router(admin_wednesday.router)
    # Set once the server has started.
    app.state.captures = None
    # Set once the server has started (the models' store exists only then).
    app.state.model_swapper = None


def _wednesday(settings: Settings, client: SleeperClient) -> WednesdayStore | None:
    """The Wednesday forecast (#723), if the server keeps the files and reads the
    season's weekly stats."""
    if settings.own_week_dir is None or not settings.in_season_form:
        return None
    return WednesdayStore(settings.own_week_dir, client)


def _stand_in(
    settings: Settings, client: SleeperClient, wednesday: WednesdayStore | None = None
) -> StandIn | None:
    """The stand-in for Sleeper's weekly numbers, if the server keeps its files. Its
    background thread also runs the Wednesday forecast's job, so with that it is built
    even when the stand-in itself is switched off."""
    if settings.own_week_dir is None:
        return None
    if settings.weekly_source == "sleeper" and wednesday is None:
        return None
    return StandIn(
        settings.own_week_dir,
        client,
        mode=settings.weekly_source,
        kept=KeptCopies(settings.kept_dir),
        also=None if wednesday is None else wednesday.refresh,
    )


@asynccontextmanager
async def _standing_in(app: FastAPI, client: SleeperClient) -> AsyncIterator[None]:
    """Keep the stand-in's and the Wednesday forecast's files fresh while the server
    runs."""
    settings: Settings = app.state.settings
    wednesday = _wednesday(settings, client)
    stand_in = _stand_in(settings, client, wednesday)
    app.state.wednesday = wednesday
    app.state.stand_in = stand_in
    if wednesday is not None:
        wednesday.bind(asyncio.get_running_loop())
    if stand_in is not None:
        stand_in.start()
    try:
        yield
    finally:
        if stand_in is not None:
            stand_in.stop()


def _capture_loop(
    app: FastAPI, settings: Settings, reader: SleeperClient
) -> captures.CaptureLoop | None:
    """The in-season capture loop, if the server keeps captures (``captures_dir``)."""
    if settings.captures_dir is None:
        return None
    store = CaptureStore(
        settings.captures_dir,
        max_bytes=settings.captures_max_mb * 1_000_000,
        min_free_bytes=settings.captures_min_free_mb * 1_000_000,
    )
    loop = captures.CaptureLoop(
        reader,
        store,
        busy=lambda: _drafts_under_way(app),
        kickoffs=kickoffs_from(waivers.game_lines_of(app)),
        rankers=espn_rankers.http_fetch(),
        prices=Prices(ffc.http_fetch),
    )
    app.state.captures = loop
    return loop


def _live_day(app: FastAPI, settings: Settings, reader: SleeperClient) -> live_day.LiveDay | None:
    """The kept Sundays of live scores, beside the captures (``live_day_dates``)."""
    if settings.captures_dir is None:
        return None
    loop = live_day.LiveDay(
        reader,
        settings.captures_dir / live_day.FOLDER,
        live_day.days_from(settings.live_day_dates),
        min_free_bytes=settings.captures_min_free_mb * 1_000_000,
    )
    app.state.live_day = loop
    return loop


def _live_day_health(app: FastAPI) -> dict[str, dict[str, str | int]]:
    """``liveDay``: the next Sunday of live scores and how it is going. ``liveDayShort``:
    only when one due today or tomorrow has no room. ``liveDayFailing``: only while the
    day due now is not being saved (from its midnight, before kickoff)."""
    loop: live_day.LiveDay | None = getattr(app.state, "live_day", None)
    if loop is None:
        return {}
    status = loop.status()
    found: dict[str, dict[str, str | int]] = {} if status is None else {"liveDay": status}
    lost = loop.failing()
    if lost is not None:
        found["liveDayFailing"] = {"day": lost[0].isoformat(), "why": lost[1]}
    try:
        short = loop.short_of_room()
    except OSError as exc:
        log.warning("live day: room not read (%s)", type(exc).__name__)
        return found
    if short is not None:
        found["liveDayShort"] = {"day": short[0].isoformat(), "freeMb": short[1]}
    return found


KEEPER_STALE_DAYS = 3
"""A keeper that compares lists looks every day; past this it has stopped."""


def _keepers_health(app: FastAPI) -> dict[str, list[str]]:
    """``keepersStopped``: only when one of the day-by-day keepers
    (:mod:`ontheclock.board.snapshots`) isn't keeping up."""
    loop: AdpSnapshotLoop | None = getattr(app.state, "keepers", None)
    if loop is None:
        return {}
    stopped = set(loop.failing())
    today = datetime.now(UTC).date()
    for name, attribute in (
        ("club changes", "club_changes"),
        ("depth chart moves", "depth_changes"),
        ("injury changes", "injury_changes"),
    ):
        store = getattr(app.state, attribute, None)
        day = None if store is None else store.last_day()
        if day is not None and (today - day).days > KEEPER_STALE_DAYS:
            stopped.add(name)
    return {"keepersStopped": sorted(stopped)} if stopped else {}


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


def _pages_client(settings: Settings) -> type[SleeperClient]:
    return SharedSleeperClient if settings.sleeper_share_reads else SeasonSleeperClient


def _sleeper_client(
    settings: Settings, limit: Limiter, kind: type[SleeperClient] = SleeperClient
) -> SleeperClient:
    """A Sleeper client that waits its turn at ``limit``. ``kind``: the season
    pages' and alerts' client takes only whole answers
    (:mod:`ontheclock.adapters.sleeper.whole`) and keeps repeated ones for a short time
    (:mod:`ontheclock.adapters.sleeper.shared`); the others read straight."""
    return kind(
        base_url=settings.sleeper_base_url,
        projections_url=settings.sleeper_projections_url,
        timeout_seconds=settings.sleeper_timeout_seconds,
        backoff_seconds=settings.sleeper_retry_backoff_seconds,
        limiter=limit,
    )


def _advice_limits(settings: Settings) -> AdviceLimits:
    return AdviceLimits(
        workers=settings.advice_workers or advice_cores(),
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
    store = ProjectionStore(
        client.get_season_projections,
        _advice_limits(settings),
        kept=KeptCopies(settings.kept_dir),
    )
    store.load_kept(current_date())
    return store


def _prediction_service(
    settings: Settings,
    reader: SleeperClient,
    projections: ProjectionStore | None,
    store: ModelStore | None,
    espn_feeds: Callable[[], EspnFeeds | None] = lambda: None,
    yahoo_feeds: Callable[[], YahooFeeds | None] = lambda: None,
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
            # Every draft the server can follow, Sleeper's and ESPN's: one dropped
            # while followed loses its odds and is simulated again at every ask.
            max_drafts=2
            * (settings.max_live_drafts + settings.max_fed_drafts + settings.espn_max_feeds),
            # ... and none kept once its feed would be dropped as idle (memory).
            idle_seconds=settings.live_idle_seconds,
            per_client=settings.prediction_per_client,
            history_timeout_seconds=settings.history_timeout_seconds,
        ),
        history=history,
        room_list=_room_lists(settings, projections, espn_feeds, yahoo_feeds),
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
    yahoo_feeds: Callable[[], YahooFeeds | None] = lambda: None,
) -> RoomLists | None:
    """The draft room's own list: Sleeper's from its projections (when held), ESPN's
    ranking as the extension sent it with the feed (``espn_feeds`` gives the feeds,
    which are made after the prediction service). None when turned off."""
    if not settings.prediction_room_list:
        return None
    sleeper = [SleeperRoomList(projections)] if projections is not None else []
    # ESPN's own ranking first: a feed that sent one beats any other list.
    return RoomLists(EspnRoomList(espn_feeds), YahooRoomList(yahoo_feeds), *sleeper)


def _espn_places(feeds: EspnFeeds) -> Callable[[DraftContext], Mapping[str, float] | None]:
    """ESPN's own ranking of the players for a feed's draft, which prices its auction."""

    def places(context: DraftContext) -> Mapping[str, float] | None:
        feed = feeds.get(context.draft_id)
        if feed is None:
            return None
        return {player.player_id: player.place for player in feed.room_list.players}

    return places


def _advice_service(
    settings: Settings,
    projections: ProjectionStore | None,
    predictions: PredictionService,
    client: SleeperClient,
    timed: Callable[[float], None] | None = None,
) -> AdviceService:
    """Pick advice from Sleeper's projections (when held) and the research folder's
    checked findings (when there is one). It holds Sleeper's player list (read at most
    once a day): dynasty advice reads ages from it, and ESPN players are matched on it."""
    players = SleeperPlayerList(
        functools.partial(client.get_raw_players, LIST_FIELDS)
        if settings.espn_player_list
        else None,
        kept=KeptCopies(settings.kept_dir),
    )
    players.load_kept()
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
        players=players,
        timed=timed,
        news=checks_from_settings(settings),
        planner_seconds=settings.planner_seconds,
        experts=_expert_mix(settings) if projections is not None else None,
        places=AdvicePlaces(advised_drafts_limit(settings), settings.kept_dir),
    )


def advised_drafts_limit(settings: Settings) -> int:
    """Drafts advised at once (0: no limit): the setting, else 100 per advice worker,
    at most 300 (docs/CAPACITY.md)."""
    if settings.max_advised_drafts is not None:
        return settings.max_advised_drafts
    return min(300, 100 * (settings.advice_workers or advice_cores()))


def _expert_mix(settings: Settings) -> ExpertMix | None:
    """FantasyPros' expert ranks mixed into draft advice, only when switched on (they
    are for personal, non-commercial use)."""
    if settings.advice_consensus == "off" or settings.feature_levels[EXPERT_MIX] == "off":
        return None
    return ExpertMix(ConsensusSource(http_fetch()), settings.advice_consensus_weight)


def _advice_parts(
    app: FastAPI,
    settings: Settings,
    projections: ProjectionStore | None,
    predictions: PredictionService,
    client: SleeperClient,
    *,
    timed: Callable[[float], None] | None = None,
) -> tuple[AdviceService, ReportService]:
    """The advice service and the draft reports worked out from its numbers, both
    kept on the app (with the projections, which the dynasty trade chart reads too).
    ``timed`` is told how long each piece of advice took."""
    advice = _advice_service(settings, projections, predictions, client, timed)
    if advice.experts is not None:
        advice.experts.source.latest()  # read them now, ahead of the first draft
    reports = ReportService(advice)
    app.state.projections = projections
    app.state.advice = advice
    app.state.reports = reports
    # The prep board's daily ADP copy, from the projections advice already holds.
    keepers = (
        None
        if projections is None
        else AdpSnapshotLoop(
            advice,
            lambda: getattr(app.state, "adp_history", None),
            dynasty=functools.partial(_keep_dynasty_values, app, projections),
            clubs=functools.partial(_keep_club_changes, app, advice.players),
            depth=functools.partial(_keep_depth_changes, app, advice.players),
            early=lambda: getattr(app.state, "early_picks", None),
        )
    )
    app.state.keepers = keepers
    app.state.adp_snapshots = (
        None if keepers is None else asyncio.create_task(keepers.run(), name="adp-snapshots")
    )
    return advice, reports


async def _keep_dynasty_values(app: FastAPI, projections: ProjectionStore, today: date) -> None:
    """The day's dynasty values, beside the ADP copy (:mod:`ontheclock.dynasty.value_history`)."""
    history: ValueHistory | None = getattr(app.state, "value_history", None)
    if history is not None:
        await keep_today(history, projections, today)
    await trade_chart.keep_week(app, waivers.game_lines_of(app))


async def _keep_club_changes(app: FastAPI, players: SleeperPlayerList, today: date) -> None:
    """The day's club changes, beside the ADP copy (:mod:`ontheclock.club_changes`)."""
    held: ClubChanges | None = getattr(app.state, "club_changes", None)
    if held is None or held.looked(today):
        return
    index = await players.todays()
    if index is not None:
        await asyncio.to_thread(held.look, index.players, today)


async def _keep_depth_changes(app: FastAPI, players: SleeperPlayerList, today: date) -> None:
    """The day's depth chart moves and injury words, beside the ADP copy
    (:mod:`ontheclock.depth_changes`, :mod:`ontheclock.injury_changes`)."""
    moves: DepthChanges | None = getattr(app.state, "depth_changes", None)
    injuries: InjuryChanges | None = getattr(app.state, "injury_changes", None)
    if moves is None or injuries is None or (moves.looked(today) and injuries.looked(today)):
        return
    index = await players.todays()
    if index is None:
        return
    conditions = players.conditions()
    chart = await asyncio.to_thread(
        depth_changes.chart_of, index.players, players.depth(), conditions
    )
    await asyncio.to_thread(moves.look, chart, today)
    await asyncio.to_thread(injuries.look, index.players, conditions, today)


async def _close_advice(app: FastAPI, advice: AdviceService, reports: ReportService) -> None:
    """The advice, the draft reports and the draft rewinds' worker process."""
    task: asyncio.Task[None] | None = getattr(app.state, "adp_snapshots", None)
    if task is not None:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    # The cheat sheet's made-up drafts first: they are advised like the others.
    await sheet.get_sheet_sessions_of(app).close()
    await reports.close()
    await advice.close()
    rewind.close_service(app)


def _channel_limits(settings: Settings) -> ChannelLimits:
    """Live channel limits, the same for Sleeper and ESPN drafts."""
    return ChannelLimits(
        max_connections=settings.channel_connections,
        per_client=settings.channel_connections_per_client,
        per_account=settings.channel_connections_per_account,
    )


def _followed_hub(
    feeds: EspnFeeds | YahooFeeds,
    settings: Settings,
    predictions: PredictionService,
    advice: AdviceService,
    *,
    gate: Gate,
    picks: Callable[[], ShownPicks | None],
    drafts: DraftAllowance,
    reports: ReportService | None,
) -> tuple[DraftHub, LiveChannels]:
    """One hub following a platform's feeds (one session per feed, like Sleeper's per
    draft) and the live channel on it. The same keys (``gate``) and the same per-account
    allowance of live drafts (``drafts``) as Sleeper's."""
    limits = feeds.limits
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

    def may_read(caller: Caller, feed_id: str) -> bool:
        # A feed's session outlives it for some minutes: it stays its owner's.
        return may_read_owned(feeds.owner_of(feed_id), caller)

    def moved_to(
        caller: Caller, draft_id: str, manager_id: str | None
    ) -> tuple[str, int | None] | None:
        newer = feeds.moved_to(draft_id)
        if newer is None or not may_read_owned(newer.owner, caller):
            return None
        team = manager_id if manager_id is not None else str(newer.team_id)
        columns = newer.source.context.slot_to_manager_id
        return newer.feed_id, next((s for s, m in columns.items() if m == team), None)

    channels = channels_for(
        hub,
        predictions,
        gate,
        _channel_limits(settings),
        picks=picks,
        advice=advice,
        reports=reports,
        drafts=drafts,
        may_read=may_read,
        moved_to=moved_to,
    )
    return hub, channels


def _feed_limits(settings: Settings) -> FeedLimits:
    return FeedLimits(
        max_feeds=settings.espn_max_feeds,
        per_client=settings.espn_feeds_per_client,
        give_up_seconds=settings.espn_give_up_seconds,
    )


def _given_back(drafts: DraftAllowance) -> Callable[[EspnFeed | YahooFeed], None]:
    def given_back(feed: EspnFeed | YahooFeed) -> None:
        # A feed that ended (replaced by a reload, timed out, finished) stops counting
        # as one of its account's drafts, unless a channel of that account holds it.
        if isinstance(feed.owner, Caller):
            drafts.forget(feed.owner, feed.feed_id)
            # Still held by a viewer's channel (a phone about to be sent on to the
            # feed that replaced this one): it no longer counts either.
            drafts.end(feed.owner, feed.feed_id)

    return given_back


def espn_parts(
    settings: Settings,
    predictions: PredictionService,
    advice: AdviceService,
    *,
    gate: Gate,
    picks: Callable[[], ShownPicks | None],
    drafts: DraftAllowance,
    reports: ReportService | None = None,
) -> tuple[EspnFeeds, DraftHub, LiveChannels, SleeperPlayerList]:
    """The ESPN side of the server: the feeds the extension writes to, one hub
    following them, the live channel on that hub, and Sleeper's player list for matching
    ESPN players (the advice's own, shared). An ESPN feed is one of the account's
    drafts (see :func:`_followed_hub`)."""
    feeds = EspnFeeds(_feed_limits(settings), on_end=_given_back(drafts))
    hub, channels = _followed_hub(
        feeds, settings, predictions, advice, gate=gate, picks=picks, drafts=drafts, reports=reports
    )
    return feeds, hub, channels, advice.players


def yahoo_parts(
    settings: Settings,
    predictions: PredictionService,
    advice: AdviceService,
    *,
    gate: Gate,
    picks: Callable[[], ShownPicks | None],
    drafts: DraftAllowance,
    reports: ReportService | None = None,
) -> tuple[YahooFeeds, DraftHub, LiveChannels]:
    """The Yahoo side of the server, as :func:`espn_parts` is ESPN's. It has its own
    feeds, hub and channel, and shares Sleeper's player list and the same limits."""
    feeds = YahooFeeds(_feed_limits(settings), on_end=_given_back(drafts))
    hub, channels = _followed_hub(
        feeds, settings, predictions, advice, gate=gate, picks=picks, drafts=drafts, reports=reports
    )
    return feeds, hub, channels


def _start_espn(
    app: FastAPI,
    settings: Settings,
    predictions: PredictionService,
    advice: AdviceService,
    reports: ReportService,
) -> tuple[EspnFeeds, DraftHub, LiveChannels, SleeperPlayerList]:
    """ESPN drafts: fed by the extension in the draft room, so they cost no platform
    calls; only matching their players reads Sleeper (once a day)."""
    espn_feeds, espn_hub, espn_channels, sleeper_players = espn_parts(
        settings,
        predictions,
        advice,
        reports=reports,
        gate=app.state.gate,
        picks=_picks_of(app),
        drafts=app.state.draft_allowance,
    )
    app.state.espn_feeds = espn_feeds
    advice.espn_places = _espn_places(espn_feeds)
    app.state.espn_matcher = FeedMatcher(sleeper_players, espn_feeds, rematched=predictions.reread)
    app.state.espn_hub = espn_hub
    app.state.espn_channels = espn_channels
    app.state.sleeper_players = sleeper_players
    # Yahoo's drafts are followed the same way, from the same player list.
    _start_yahoo(app, settings, predictions, advice, reports)
    return espn_feeds, espn_hub, espn_channels, sleeper_players


async def _close_channels(app: FastAPI, espn_channels: LiveChannels) -> None:
    """The people watching ESPN and Yahoo drafts are told first."""
    await espn_channels.close()
    await app.state.yahoo_channels.close()


async def _close_hubs(app: FastAPI, espn_hub: DraftHub) -> None:
    app.state.yahoo_feeds.close()
    await espn_hub.close()
    await app.state.yahoo_hub.close()


def _start_yahoo(
    app: FastAPI,
    settings: Settings,
    predictions: PredictionService,
    advice: AdviceService,
    reports: ReportService,
) -> None:
    """Yahoo drafts: fed by the extension in the draft room like ESPN's, so they cost
    no platform calls. Their players are matched on the same Sleeper list, and the
    ESPN matcher gives it to Yahoo feeds that started without it."""
    yahoo_feeds, yahoo_hub, yahoo_channels = yahoo_parts(
        settings,
        predictions,
        advice,
        reports=reports,
        gate=app.state.gate,
        picks=_picks_of(app),
        drafts=app.state.draft_allowance,
    )
    app.state.yahoo_feeds = yahoo_feeds
    app.state.yahoo_hub = yahoo_hub
    app.state.yahoo_channels = yahoo_channels
    app.state.espn_matcher = FeedMatcher(
        app.state.sleeper_players,
        app.state.espn_feeds,
        rematched=predictions.reread,
        also=(yahoo_feeds,),
    )


PracticeParts = tuple[PracticeDrafts, DraftHub, LiveChannels]


def _start_practice(
    app: FastAPI,
    settings: Settings,
    predictions: PredictionService,
    advice: AdviceService,
    sleeper: SleeperClient,
    reports: ReportService,
) -> PracticeParts:
    parts = practice_parts(
        settings, predictions, advice, sleeper, reports=reports, gate=app.state.gate,
        picks=_picks_of(app), espn_players=app.state.sleeper_players.index_now,
    )  # fmt: skip
    app.state.practice_drafts, _hub, app.state.practice_channels = parts
    app.state.first_rounds = FirstRounds(
        app.state.practice_drafts, advice, busy=lambda: _drafts_under_way(app) > 0
    )
    usage.watch_channels(app)  # the last of the channels to be made
    return parts


async def _close_practice(app: FastAPI, parts: PracticeParts) -> None:
    drafts, hub, channels = parts
    await app.state.first_rounds.close()
    await channels.close()
    drafts.close()
    await hub.close()


def practice_parts(
    settings: Settings,
    predictions: PredictionService,
    advice: AdviceService,
    sleeper: SleeperClient,
    *,
    gate: Gate,
    picks: Callable[[], ShownPicks | None],
    reports: ReportService | None = None,
    espn_players: Callable[[], SleeperIndex | None] = lambda: None,
) -> PracticeParts:
    """The practice side of the server: the drafts the server holds and plays the
    computer seats of, one hub following them (one session per draft, like Sleeper's),
    and the live channel on that hub. ``sleeper`` reads a league's settings and
    leaguemates when the person practices with one."""
    limits = PracticeLimits(
        max_drafts=settings.practice_max_drafts, per_client=settings.practice_per_client
    )
    drafts = PracticeDrafts(
        predictions,
        sleeper,
        season=current_draft_season,
        limits=limits,
        extra_players=advice.projected_players,
        espn_players=espn_players,
    )
    hub = DraftHub(
        drafts.source_for,
        SessionLimits(
            max_sessions=settings.practice_max_drafts,
            idle_seconds=settings.live_idle_seconds,
            ready_timeout_seconds=settings.live_ready_timeout_seconds,
        ),
    )

    def may_read(caller: Caller, draft_id: str) -> bool:
        draft = drafts.get(draft_id)
        # An ended draft's session outlives it for some minutes: nobody reads that.
        return draft is not None and may_read_owned(draft.owner, caller)

    channels = channels_for(
        hub,
        predictions,
        gate,
        _channel_limits(settings),
        picks=picks,
        advice=advice,
        reports=reports,
        may_read=may_read,
    )
    return drafts, hub, channels


app = create_app()
