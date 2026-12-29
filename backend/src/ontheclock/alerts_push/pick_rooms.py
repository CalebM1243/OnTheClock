"""Where :mod:`.pick_near` finds the drafts in the running app."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator, Callable, Coroutine
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI

from ontheclock.account_data import caller_key
from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper import SleeperDraftSource
from ontheclock.adapters.sleeper.client import redacting_logs
from ontheclock.alerts_push.draft_day import AppDraftFinder, Upcoming
from ontheclock.alerts_push.pick_near import PickNear, Room, room_name, running, sleeper_url
from ontheclock.alerts_push.store import PushStore
from ontheclock.alerts_push.webpush import Sender
from ontheclock.api.security import Caller
from ontheclock.domain.events import ContextLoaded, DraftEvent, PickMade
from ontheclock.domain.models import DraftContext, DraftPick
from ontheclock.sessions import DraftSession
from ontheclock.sessions.advice import ServedAdvice

log = logging.getLogger(__name__)

READ_SECONDS = 20.0


class ReadOnce:
    """A draft's board as it is now, sent once, and then nothing: a slow draft holds none
    of the places for followed drafts and is not read every two seconds."""

    def __init__(self, source: SleeperDraftSource) -> None:
        self._source = source
        self._sent = asyncio.Event()

    async def load_context(self) -> DraftContext:
        return await self._source.load_context()

    async def fetch_picks(self, context: DraftContext) -> list[DraftPick]:
        return await self._source.fetch_picks(context)

    async def events(self) -> AsyncIterator[DraftEvent]:
        context = await self.load_context()
        picks = await self.fetch_picks(context)
        yield ContextLoaded(context=context)
        for pick in picks:
            yield PickMade(pick=pick)
        self._sent.set()
        await asyncio.Event().wait()  # until the session stops the feed

    @property
    def synced(self) -> bool:
        return self._sent.is_set()

    async def wait_synced(self) -> None:
        await self._sent.wait()


def _manager(team_id: int | None) -> str | None:
    """The feed's own team as the board names it; ``None`` when ESPN didn't say."""
    return None if team_id is None else str(team_id)


class AppRooms:
    def __init__(
        self,
        app: FastAPI,
        sleeper_drafts: Callable[[str], Coroutine[Any, Any, list[Upcoming] | None]],
    ) -> None:
        self.app = app
        self.sleeper_drafts = sleeper_drafts

    async def sleeper_room(self, key: str, draft: Upcoming) -> Room | None:
        hub = getattr(self.app.state, "draft_hub", None)
        if hub is None:
            return None
        try:
            session = await hub.open(draft.draft_id, owner=key)
        except AdapterError as exc:  # every place taken, or Sleeper is down
            log.warning("phone alerts: a draft isn't followed (%s)", type(exc).__name__)
            return None
        session.touch(key)
        name = room_name(draft.name, "Sleeper")
        return Room("sleeper", session, name, sleeper_url(draft.draft_id), slot=draft.slot)

    async def slow_room(self, draft: Upcoming) -> Room | None:
        hub = getattr(self.app.state, "draft_hub", None)
        name, url = room_name(draft.name, "Sleeper"), sleeper_url(draft.draft_id)
        followed = None if hub is None else hub.get(draft.draft_id)
        if followed is not None and followed.is_ready and not followed.ended:
            # Somebody has it open: that board is the newest there is.
            return Room("sleeper", followed, name, url, slot=draft.slot)
        client = getattr(self.app.state, "sleeper_client", None)
        if client is None:
            return None
        players = getattr(self.app.state, "sleeper_players", None)
        source = SleeperDraftSource(
            client, draft.draft_id, players=None if players is None else players.positions
        )
        session = DraftSession(
            draft.draft_id, ReadOnce(source), monotonic=time.monotonic, feed_scope=redacting_logs
        )
        session.start()
        try:
            await session.ready(READ_SECONDS)
        except AdapterError as exc:
            log.warning("phone alerts: a slow draft wasn't read (%s)", type(exc).__name__)
            await session.stop()
            return None
        return Room("sleeper", session, name, url, slot=draft.slot, once=True)

    async def let_go(self, room: Room) -> None:
        if room.once:
            await room.session.stop()

    async def espn_rooms(self, key: str) -> list[Room]:
        feeds = getattr(self.app.state, "espn_feeds", None)
        hub = getattr(self.app.state, "espn_hub", None)
        if feeds is None or hub is None:
            return []
        out = []
        for feed in feeds.open_feeds():
            owner = feed.owner
            if not isinstance(owner, Caller) or owner.key != key:
                continue
            try:
                session = await hub.open(feed.feed_id, fed=True)
            except AdapterError as exc:
                log.warning("phone alerts: a draft isn't followed (%s)", type(exc).__name__)
                continue
            session.touch(key)
            league = feed.source.context.league_name
            url = f"/app/#draft/espn/{quote(feed.source.context.league_id or '', safe='')}"
            out.append(
                Room("espn", session, room_name(league, "ESPN"), url, _manager(feed.team_id))
            )
        return out

    def on_screen(self, key: str, room: Room) -> bool:
        which = "live_channels" if room.platform == "sleeper" else "espn_channels"
        channels = getattr(self.app.state, which, None)
        return channels is not None and channels.on_screen(key, room.session.draft_id)

    async def advice(self, account: int, room: Room, manager_id: str) -> ServedAdvice | None:
        channels = getattr(self.app.state, "live_channels", None)
        service = None if channels is None else channels.advice
        if channels is None or service is None:
            return None
        key = caller_key(account)
        accounts = getattr(self.app.state, "accounts", None)
        found = (
            None if accounts is None else await asyncio.to_thread(accounts.account_by_id, account)
        )
        # As the live page asks it: the server's owner gets the expert ranks mixed in.
        owner = found is not None and channels.is_owner(Caller(key, found))
        # A slow draft's message never starts the whole-draft check: live drafts go first.
        served: ServedAdvice = await service.advice(
            room.session, manager_id, client=key, owner=owner, plan=not room.once
        )
        return served


def near_watcher(
    app: FastAPI,
    store: PushStore,
    sender: Sender,
    finder: AppDraftFinder,
    active: Callable[[int], bool],
    delivered: Callable[[int], None] | None,
) -> contextlib.AbstractAsyncContextManager[None]:
    """The look for near picks, running while the app does."""
    rooms = AppRooms(app, finder.sleeper)
    return running(
        PickNear(store, sender, rooms, active=active, clock=time.time, delivered=delivered)
    )
