"""Where :mod:`.pick_near` finds the drafts in the running app."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable, Coroutine
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI

from ontheclock.account_data import caller_key
from ontheclock.adapters.errors import AdapterError
from ontheclock.alerts_push.draft_day import AppDraftFinder, Upcoming
from ontheclock.alerts_push.pick_near import PickNear, Room, room_name, running, sleeper_url
from ontheclock.alerts_push.store import PushStore
from ontheclock.alerts_push.webpush import Sender
from ontheclock.api.security import Caller
from ontheclock.sessions.advice import ServedAdvice

log = logging.getLogger(__name__)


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
        served: ServedAdvice = await service.advice(
            room.session, manager_id, client=key, owner=owner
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
