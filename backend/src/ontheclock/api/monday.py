"""The Monday mock (:mod:`ontheclock.practice.monday`).

* ``PUT /api/v1/practice/monday``: have a league drafted every Monday.
* ``GET /api/v1/practice/monday``: this week's draft and what changed since the last one.
* ``DELETE /api/v1/practice/monday``: switch it off and delete its drafts.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator, Callable
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from pydantic import Field, model_validator

from ontheclock.account_data import AccountDataHolders, caller_key, forget_if_deleted
from ontheclock.accounts import Account, AccountStore
from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.api import last_season
from ontheclock.api.practice import espn_styles
from ontheclock.api.security import Caller, limit_client, require_token
from ontheclock.config import Settings
from ontheclock.damaged import remove_damaged
from ontheclock.domain.models import DomainModel
from ontheclock.features import SITE_AVERAGE_PICKS, feature_on_for
from ontheclock.league_copies import Kind, Restorer
from ontheclock.practice import monday
from ontheclock.practice.drafts import PracticeDrafts
from ontheclock.practice.espn import KeptLeague
from ontheclock.practice.league import Order
from ontheclock.practice.monday import (
    MANY_LEAGUES,
    SHORT_ROUNDS,
    Changes,
    Follow,
    League,
    MondayDraft,
    MondayPick,
    Mondays,
    Seat,
    difference,
    listed,
    next_play,
    week_of,
)
from ontheclock.practice.monday_store import MondayLimitError, MondayStore
from ontheclock.usage.features import Feature, counts_as

log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/practice/monday",
    tags=["practice"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

LOOK_EVERY_SECONDS = 600.0
RETRY_SECONDS = 3600.0
START_AFTER_SECONDS = 120.0
"""The first minutes after a start belong to the people already waiting."""
NO_ACCOUNT = "Sign in with your account to have your league drafted every Monday."


def get_store_of(app: FastAPI) -> MondayStore:
    store: MondayStore | None = getattr(app.state, "monday_mocks", None)
    if store is None:
        store = app.state.monday_mocks = MondayStore(None)
    return store


# --------------------------------------------------------------------------- the worker


class Worker:
    """Plays every league's draft that is due, one after another."""

    def __init__(
        self,
        app: FastAPI,
        mondays: Mondays,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._app = app
        self._mondays = mondays
        self._now = now
        self._monotonic = monotonic
        self._asked = asyncio.Event()
        self.playing: tuple[int, str] | None = None
        """The account and league whose draft is being played."""
        self._trouble: dict[tuple[int, str], tuple[float, str]] = {}

    def ask(self, account_id: int, tag: str) -> None:
        """A league was switched on or changed: look now."""
        self._trouble.pop((account_id, tag), None)
        self._asked.set()

    def trouble(self, account_id: int, tag: str) -> str | None:
        """Why the newest draft of a league could not be played."""
        found = self._trouble.get((account_id, tag))
        return None if found is None else found[1]

    async def run(self) -> None:
        await self._asked_within(START_AFTER_SECONDS)
        while True:
            self._asked.clear()
            try:
                await self.round()
            except Exception:
                log.exception("monday mocks: a round failed")
            await self._asked_within(LOOK_EVERY_SECONDS)

    async def _asked_within(self, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._asked.wait(), seconds)

    async def round(self) -> int:
        """Play what is due. How many drafts were kept."""
        store, week = get_store_of(self._app), week_of(self._now())
        follows = await asyncio.to_thread(store.follows)
        on = sum(follow.ended is None for _, follow in follows)
        known = {(a, store.tag(f.platform, f.league)) for a, f in follows}
        self._trouble = {key: found for key, found in self._trouble.items() if key in known}
        kept = 0
        for account_id, listed_as in follows:
            # As it is now: earlier drafts of this round took a while.
            follow = await asyncio.to_thread(
                store.followed, account_id, listed_as.platform, listed_as.league
            )
            if follow is None:
                continue
            key = (account_id, store.tag(follow.platform, follow.league))
            failed = self._trouble.get(key)
            if follow.ended is not None or (
                failed is not None and self._monotonic() - failed[0] < RETRY_SECONDS
            ):
                continue
            weeks = await asyncio.to_thread(store.weeks, account_id, follow.platform, follow.league)
            if weeks and weeks[0] >= week:
                continue
            self.playing = key
            try:
                rounds = SHORT_ROUNDS if on > MANY_LEAGUES else None
                kept += await self._one(store, account_id, follow, week, rounds)
                self._trouble.pop(key, None)
            except Exception as exc:
                if isinstance(exc, monday.TROUBLE):
                    log.info("monday mocks: not played (%s)", type(exc).__name__)
                else:
                    log.exception("monday mocks: a draft failed")
                self._trouble[key] = (self._monotonic(), monday.said(exc))
            finally:
                self.playing = None
        return kept

    async def _one(
        self, store: MondayStore, account_id: int, follow: Follow, week: date, rounds: int | None
    ) -> bool:
        async with read_league(self._app, account_id, follow, self._mondays.season) as league:
            if league.drafted:
                await asyncio.to_thread(store.end, account_id, follow, self._mondays.season)
                return False
            client = caller_key(account_id)
            played = await self._mondays.play(follow, client, league, week, rounds=rounds)
            draft = played.draft
            made_from = listed(played)
            before = await asyncio.to_thread(
                store.listed, account_id, follow.platform, follow.league, week
            )
            was = None
            if before is not None:
                kept = await asyncio.to_thread(
                    store.drafts, account_id, follow.platform, follow.league, [before.week]
                )
                was = kept[0] if kept and kept[0].season == draft.season else None
            if was is not None and before is not None:
                replayed = before.mark != made_from.mark
                if replayed:
                    again = await self._mondays.play(
                        follow, client, league, was.week, rounds=rounds, places=before.room_list()
                    )
                    was = again.draft
                changes = difference(draft, was, made_from.places, before.places, replayed=replayed)
                draft = draft.model_copy(update={"changes": changes})
        return await asyncio.to_thread(store.save, account_id, follow, draft, made_from)


@contextlib.asynccontextmanager
async def read_league(
    app: FastAPI, account_id: int, follow: Follow, season: str
) -> AsyncIterator[League]:
    """A followed league as it is now; an ESPN one stays in memory until the block ends."""
    if follow.platform == "sleeper":
        yield await _sleeper(app.state.sleeper_client, follow.league, season)
        return
    who = last_season.Who.account(app, account_id)
    restorer: Restorer | None = getattr(app.state, "league_restorer", None)
    kinds = (Kind.PRACTICE, Kind.SCOUTING)
    reading = (
        contextlib.nullcontext()
        if restorer is None
        else restorer.reading(app, account_id, follow.league, kinds, background=True)
    )
    async with reading:
        drafts: PracticeDrafts = app.state.practice_drafts
        kept: KeptLeague | None = drafts.espn_leagues.get(who.client, follow.league)
        last = await last_season.practice_league(who, follow.league)
        copy = await last_season.saved(who, follow.league)
        order = () if copy is None else copy.league.settings.draft_settings.pick_order or ()
        yield League(
            styles=await espn_styles(who, follow.settings(), last),
            last=last,
            last_order=tuple(str(team) for team in order),
            drafted=kept is not None
            and str(kept.season) == season
            and kept.league.draft_detail.drafted,
        )


async def _sleeper(client: SleeperClient, league_id: str, season: str) -> League:
    drafts = await client.get_league_drafts(league_id)
    newest = max(drafts, key=lambda d: (d.start_time or 0, d.season), default=None)
    drafted = newest is not None and str(newest.season) == season and newest.status == "complete"
    return League(last_order=await _order_before(client, league_id), drafted=drafted)


async def _order_before(client: SleeperClient, league_id: str) -> tuple[str, ...]:
    """The first-round order of the league's season before, by roster number (a renewed
    league keeps its numbers); empty when there is none."""
    before = (await client.get_league(league_id)).previous_league_id
    if not before or before == "0":
        return ()
    try:
        return await monday.sleeper_order(client, before)
    except AdapterError:
        return ()


# --------------------------------------------------------------------------- the routes


LeagueId = Annotated[str, Field(pattern=r"^\d{1,20}$")]
Where = Annotated[Literal["sleeper", "espn"], Query()]


class MondayIn(DomainModel):
    platform: Literal["sleeper", "espn"]
    league: LeagueId
    team: Annotated[str, Field(pattern=r"^\d{1,4}$")] | None = None
    """Sleeper: the person's roster number."""
    slot: int | None = Field(default=None, ge=1, le=20)

    @model_validator(mode="after")
    def _team_named(self) -> MondayIn:
        if self.platform == "sleeper" and self.team is None:
            raise ValueError("say which team is yours")
        return self


class MondayDraftOut(DomainModel):
    week: date
    played_at: datetime
    rounds: int
    order: Order
    """Where the first-round order is from; anything but ``set`` is said on the page."""
    points_season: str | None
    """The season whose points the advice went by, when it isn't the coming one."""
    me: str
    seats: list[Seat]
    picks: list[MondayPick]
    left_out: list[str]


class PlayerWeek(DomainModel):
    week: date
    pick: MondayPick | None
    """``None``: nobody took him that week."""


class MondayOut(DomainModel):
    state: Literal["off", "waiting", "playing", "ready", "failed", "ended"]
    """``waiting``: due, and another draft or a live one goes first. ``ended``: the league
    has drafted, and the last mock stays."""
    message: str | None = None
    next_play: datetime | None = None
    draft: MondayDraftOut | None = None
    changes: Changes | None = None
    """Against the Monday before; ``None`` in the first week."""
    weeks: list[date] = Field(default_factory=list)
    """The Mondays kept, newest first."""
    player: list[PlayerWeek] = Field(default_factory=list)
    """Where the asked player went each week, newest first."""


def _account(request: Request) -> Account:
    caller = getattr(request.state, "caller", None)
    if not isinstance(caller, Caller) or caller.account is None:
        raise HTTPException(status_code=403, detail=NO_ACCOUNT)
    return caller.account


def _worker(app: FastAPI) -> Worker | None:
    worker: Worker | None = getattr(app.state, "monday_worker", None)
    return worker


@router.put("", response_model=MondayOut)
@counts_as(Feature.PRACTICE)
async def switch_on(request: Request, body: MondayIn) -> MondayOut:
    """Have this league drafted now, and then every Monday. Another team or spot has this
    week's draft played again."""
    account, store = _account(request), get_store_of(request.app)
    worker = _worker(request.app)
    if worker is None:
        raise HTTPException(status_code=503, detail="practice drafts are not available here")
    follow = Follow(
        platform=body.platform,
        league=body.league,
        team=body.team if body.platform == "sleeper" else None,
        slot=body.slot,
        since=datetime.now(UTC).date(),
    )
    try:
        await asyncio.to_thread(store.follow, account.id, follow, week_of(datetime.now(UTC)))
    except MondayLimitError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await forget_if_deleted(request.app, account)
    worker.ask(account.id, store.tag(body.platform, body.league))
    return await _answer(request.app, account.id, body.platform, body.league)


@router.get("", response_model=MondayOut)
@counts_as(Feature.PRACTICE)
async def monday_mock(
    request: Request,
    platform: Where,
    league: Annotated[str, Query(pattern=r"^\d{1,20}$")],
    week: Annotated[date | None, Query()] = None,
    player: Annotated[str | None, Query(pattern=r"^[A-Za-z0-9]{1,20}$")] = None,
) -> MondayOut:
    """The league's newest Monday mock (or ``week``'s), and what changed in it."""
    return await _answer(request.app, _account(request).id, platform, league, week, player)


@router.delete("", status_code=204)
@counts_as(Feature.PRACTICE)
async def switch_off(
    request: Request,
    platform: Where,
    league: Annotated[str, Query(pattern=r"^\d{1,20}$")],
) -> None:
    """Stop drafting this league, and delete its drafts."""
    store = get_store_of(request.app)
    await asyncio.to_thread(store.drop, _account(request).id, platform, league)


def changes_for(app: FastAPI, account_id: int, changes: Changes | None) -> Changes | None:
    """The changes as this account may see them."""
    if changes is None or feature_on_for(app.state.features, account_id, SITE_AVERAGE_PICKS):
        return changes
    return changes.without_places()


async def _answer(
    app: FastAPI,
    account_id: int,
    platform: Literal["sleeper", "espn"],
    league: str,
    week: date | None = None,
    player: str | None = None,
) -> MondayOut:
    store, now = get_store_of(app), datetime.now(UTC)
    follow = await asyncio.to_thread(store.followed, account_id, platform, league)
    if follow is None:
        return MondayOut(state="off")
    weeks = await asyncio.to_thread(store.weeks, account_id, platform, league)
    wanted = weeks if player is not None else [week or weeks[0]] if weeks else []
    drafts = await asyncio.to_thread(store.drafts, account_id, platform, league, wanted)
    shown = next((d for d in drafts if d.week == (week or weeks[0])), None) if weeks else None
    state, message = _state(app, follow, account_id, store.tag(platform, league), weeks, now)
    return MondayOut(
        state=state,
        message=message,
        next_play=None if follow.ended else next_play(now),
        draft=None if shown is None else _out(shown),
        changes=None if shown is None else changes_for(app, account_id, shown.changes),
        weeks=weeks,
        player=[
            PlayerWeek(week=d.week, pick=next((p for p in d.picks if p.player_id == player), None))
            for d in (drafts if player is not None else ())
        ],
    )


def _state(
    app: FastAPI, follow: Follow, account_id: int, tag: str, weeks: list[date], now: datetime
) -> tuple[Literal["waiting", "playing", "ready", "failed", "ended"], str | None]:
    if follow.ended is not None:
        return "ended", None
    if weeks and weeks[0] >= week_of(now):
        return "ready", None
    worker = _worker(app)
    if worker is not None and worker.playing == (account_id, tag):
        return "playing", None
    message = None if worker is None else worker.trouble(account_id, tag)
    return ("waiting", None) if message is None else ("failed", message)


def _out(draft: MondayDraft) -> MondayDraftOut:
    stand_in = draft.points_season if draft.points_season != draft.season else None
    fields = draft.model_dump(include=set(MondayDraftOut.model_fields) - {"points_season"})
    return MondayDraftOut.model_validate({**fields, "points_season": stand_in})


# ------------------------------------------------------------------- the account's data


def register(app: FastAPI, holders: AccountDataHolders) -> None:
    def forget(account_id: int) -> int:
        gone = get_store_of(app).delete_account(account_id)
        settings: Settings = app.state.settings
        if settings.accounts_db is not None:
            remove_damaged(settings.accounts_db.parent)
        return gone

    holders.register(
        "monday-mocks",
        "Your Monday mocks: the leagues that are on, and each week's draft",
        count=lambda account_id: get_store_of(app).count(account_id),
        forget=forget,
    )


@contextlib.asynccontextmanager
async def playing(app: FastAPI) -> AsyncIterator[None]:
    """The worker, while the server runs. Off without practice drafts or accounts."""
    accounts: AccountStore | None = getattr(app.state, "accounts", None)
    jobs = getattr(app.state, "first_rounds", None)
    if jobs is None or accounts is None:
        yield
        return
    mondays = Mondays(jobs, app.state.practice_drafts, jobs.advice)
    worker = app.state.monday_worker = Worker(app, mondays)
    task = asyncio.create_task(worker.run(), name="monday-mocks")
    try:
        yield
    finally:
        app.state.monday_worker = None
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
