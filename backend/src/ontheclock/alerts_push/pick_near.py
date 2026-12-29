"""The phone message two picks before yours (issue #1492, docs/ALERTS.md).

Every few seconds the drafts of the people who switched it on are looked at: a Sleeper
draft of their league is followed even with no page open, an ESPN one while the extension
feeds it. When their turn is two picks away (three on a clock of 30 seconds or less) and
no page of theirs has the draft on a screen, one message goes. The turn is saved before
it is sent, so a restart or an undone pick can't send it again. It names the first two of
the advice for this board, asked for once a turn (kept advice is reused), and goes without
them when that takes over :data:`NAMES_SECONDS` or can't be had. No log line names a
league, a person or a draft.

In a slow draft (over ten minutes a pick) the message goes when their turn comes instead,
and never in their night (:mod:`.slow_draft`).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from dataclasses import dataclass, replace
from typing import Any, Protocol
from urllib.parse import quote

from ontheclock.account_data import caller_key
from ontheclock.alerts_push import kept_messages
from ontheclock.alerts_push.draft_day import Upcoming
from ontheclock.alerts_push.names import clean_title
from ontheclock.alerts_push.slow_draft import (
    HELD_SECONDS,
    SLOW_CLOCK,
    SlowDrafts,
    Turn,
    is_slow,
)
from ontheclock.alerts_push.slow_draft import words as slow_words
from ontheclock.alerts_push.store import PushStore, Setting
from ontheclock.alerts_push.webpush import Delivery, Sender
from ontheclock.domain.enums import DraftStatus
from ontheclock.recommend.picks import Option
from ontheclock.sessions import DraftSession
from ontheclock.sessions.advice import ServedAdvice

log = logging.getLogger(__name__)

EVERY_SECONDS = 3.0
LOOK_SECONDS = 120.0
"""How often an account's Sleeper drafts are looked up."""
SOON_SECONDS = 600.0
"""A draft is followed from this long before its time."""
STALE_SECONDS = 86_400.0
"""... and no longer once its time, or its last pick, is this long past (it was never
run, or it was left)."""
READ_SECONDS = 25.0
NAMES_SECONDS = 10.0
"""The longest a message waits for its two names."""
FAST_CLOCK = 30
LIKELY_GONE_UNDER = 0.05
"""As the live page's plan leaves a player out (clients/src/core/view.ts)."""
MOST_TOLD = 60
MOST_FOLLOWED = 3
"""Server limits: Sleeper drafts followed for one account, as for its live pages."""
MINE = 2
WORDS = {1: "One pick", 2: "Two picks", 3: "Three picks"}


@dataclass(frozen=True)
class Room:
    """A draft of one person, being followed, and their place in it."""

    platform: str
    session: DraftSession
    name: str
    url: str
    manager_id: str | None = None
    slot: int = 0
    once: bool = False
    """The board as read once (a slow draft), not one that is followed."""


class Rooms(Protocol):
    async def sleeper_drafts(self, username: str) -> list[Upcoming] | None: ...

    async def sleeper_room(self, key: str, draft: Upcoming) -> Room | None:
        """The draft, followed from now on if it wasn't; ``None`` when it can't be."""

    async def slow_room(self, draft: Upcoming) -> Room | None:
        """The draft's board as it is now, without following it; ``None`` when it can't
        be read. To be let go of (:meth:`let_go`)."""

    async def let_go(self, room: Room) -> None: ...

    async def espn_rooms(self, key: str) -> list[Room]:
        """The account's ESPN drafts the extension is feeding."""

    def on_screen(self, key: str, room: Room) -> bool: ...

    async def advice(self, account: int, room: Room, manager_id: str) -> ServedAdvice | None:
        """The advice the live page would show this person for this board."""


def planned_names(options: tuple[Option, ...]) -> list[str]:
    """The first two rows of the live page's plan: the first three options, or, when one
    of those is all but sure to be gone, the first three who aren't."""
    reach = [o for o in options if o.p_here >= LIKELY_GONE_UNDER]
    top = options[:3]
    rows = top if all(o in reach for o in top) else tuple(reach[:3])
    return [o.name for o in rows[:MINE]]


def lead_of(timer: int | None) -> int:
    """How many picks before theirs the message goes."""
    return 3 if timer and timer <= FAST_CLOCK else 2


def words(name: str, away: int, names: list[str]) -> str:
    first = f"{WORDS[away]} away in {name}."
    if not names:
        return f"{first} Open the draft to see who to take."
    return f"{first} First on your list: {', then '.join(names)}."


class PickNear:
    def __init__(
        self,
        store: PushStore,
        sender: Sender,
        rooms: Rooms,
        *,
        active: Callable[[int], bool],
        clock: Callable[[], float],
        delivered: Callable[[int], None] | None = None,
    ) -> None:
        self.store = store
        self.sender = sender
        self.rooms = rooms
        self.active = active
        self.clock = clock
        self.delivered = delivered
        self._found: dict[int, tuple[float, list[Upcoming]]] = {}
        self.names_seconds = NAMES_SECONDS
        self._due: list[Coroutine[Any, Any, None]] = []
        self.slow = SlowDrafts(store, rooms, clock)

    async def tick(self) -> None:
        accounts = await asyncio.to_thread(self.store.near_accounts)
        self._found = {a: v for a, v in self._found.items() if a in accounts}
        self.slow.keep_only(accounts)
        for account in accounts:
            try:
                if self.active(account):
                    await self._account(account)
            except Exception:
                log.exception("phone alerts: an account's pick wasn't looked at")
        # Side by side, so one slow calculation doesn't hold up another's message.
        due, self._due = self._due, []
        for failed in await asyncio.gather(*due, return_exceptions=True):
            if isinstance(failed, Exception):
                log.error("phone alerts: a near pick wasn't sent (%s)", type(failed).__name__)

    async def _sleeper(self, account: int, setting: Setting) -> list[Upcoming]:
        now = self.clock()
        at, drafts = self._found.get(account, (0.0, []))
        if now - at < LOOK_SECONDS:
            return drafts
        username = setting.username
        if not username:
            leagues = await asyncio.to_thread(self.store.leagues, account)
            username = next((x.username for x in leagues if x.username), "")
        self._found[account] = (now, drafts)  # a read that fails waits for the next look
        if username:
            async with asyncio.timeout(READ_SECONDS):
                found = await self.rooms.sleeper_drafts(username)
            if found is not None:
                self._found[account] = (now, found)
        return self._found[account][1]

    async def _rooms(self, account: int) -> list[Room]:
        setting = await asyncio.to_thread(self.store.setting, account)
        key = caller_key(account)
        out = await self.rooms.espn_rooms(key)
        espn = len(out)
        now = self.clock()
        drafts = await self._sleeper(account, setting)
        await self._slow(account, key, setting, [d for d in drafts if is_slow(d)])
        for draft in drafts:
            if is_slow(draft):
                continue
            # Once a draft runs its ``start`` is 0: what counts then is its last pick.
            at = draft.moved or draft.start
            due = now - STALE_SECONDS <= at <= now + SOON_SECONDS
            if draft.draft_id and draft.slot and due:
                room = await self.rooms.sleeper_room(key, draft)
                if room is not None:
                    out.append(room)
                if len(out) - espn >= MOST_FOLLOWED:
                    break
        return out

    async def _slow(self, account: int, key: str, setting: Setting, drafts: list[Upcoming]) -> None:
        for turn in await self.slow.turns(account, key, setting, drafts):
            if await self._mark(account, turn.mark):
                self._due.append(self._tell_slow(account, key, turn))
            else:
                await self.rooms.let_go(turn.room)

    async def _tell_slow(self, account: int, key: str, turn: Turn) -> None:
        try:
            names = await self._names(account, turn.room, turn.manager)
        finally:
            await self.rooms.let_go(turn.room)
        if await self.slow.still_up(key, turn):
            body = slow_words(turn.room.name, names)
            ttl = min(HELD_SECONDS, turn.draft.timer)
            await self._send(account, turn.room, turn.mark, body, title="Your pick", ttl=ttl)

    async def _account(self, account: int) -> None:
        for room in await self._rooms(account):
            await self._look(account, room)

    async def _look(self, account: int, room: Room) -> None:
        session = room.session
        if not session.is_ready:
            return
        engine = session.engine
        timer = engine.context.settings.pick_timer_seconds
        if not engine.has_pick_order or (timer is not None and timer > SLOW_CLOCK):
            return
        manager = room.manager_id or engine.context.slot_to_manager_id.get(room.slot)
        if manager is None:
            return
        near = self._near(account, room, manager, lead_of(timer))
        if near is None:
            return
        turn = f"{self.store.tag_of(room.platform, session.draft_id)}:{near[0]}"
        if await self._mark(account, turn):
            self._due.append(self._tell(account, room, manager, turn, near[0]))

    def _near(self, account: int, room: Room, manager: str, lead: int) -> tuple[int, int] | None:
        """``(their pick, picks before it)`` when a message is due on the board as it is."""
        engine = room.session.engine
        if engine.status is not DraftStatus.DRAFTING:
            return None
        until = engine.picks_until_next_turn(manager)
        away = len(until.picks)
        if until.next_pick_no is None or not 1 <= away <= lead:
            return None
        if self.rooms.on_screen(caller_key(account), room):
            return None
        return until.next_pick_no, away

    async def _names(self, account: int, room: Room, manager: str) -> list[str]:
        """The plan's first two for the board as it is; none when it moved meanwhile."""
        version = room.session.engine.version
        try:
            async with asyncio.timeout(self.names_seconds):
                served = await self.rooms.advice(account, room, manager)
        except Exception as exc:  # late or none to be had: the message goes without names
            log.info("phone alerts: a message goes without names (%s)", type(exc).__name__)
            return []
        if served is None or room.session.engine.version != version:
            return []
        return planned_names(served.advice.advice.options)

    async def _tell(self, account: int, room: Room, manager: str, turn: str, pick: int) -> None:
        names = await self._names(account, room, manager)
        # The calculation took a while: the turn may have come, or a page been opened.
        near = self._near(account, room, manager, max(WORDS))
        if near is not None and near[0] == pick:
            await self._send(account, room, turn, words(room.name, near[1], names))

    async def _mark(self, account: int, turn: str) -> bool:
        """Saved before anything is sent; ``False``: already told, or switched off."""
        setting = await asyncio.to_thread(self.store.setting, account)
        if not setting.near or turn in setting.near_told:
            return False

        def told(now: Setting) -> Setting:
            return replace(now, near_told=(*now.near_told, turn)[-MOST_TOLD:])

        await asyncio.to_thread(self.store.update_setting, account, told)
        return True

    async def _send(
        self,
        account: int,
        room: Room,
        turn: str,
        body: str,
        *,
        title: str = "Your pick is near",
        ttl: int = 120,
    ) -> None:
        until = int(self.clock() + max(SOON_SECONDS, ttl))
        told = {
            "title": title,
            "body": body,
            "url": room.url,
            "tag": f"near-{turn}",
            "until": until,
        }
        payload = json.dumps(told, ensure_ascii=False).encode()
        sent = False
        for device in await asyncio.to_thread(self.store.devices, account):
            # A short life: a message that arrives after the turn helps nobody.
            outcome = await self.sender.send(device, payload, ttl=ttl)
            sent = sent or outcome is Delivery.SENT
            if outcome is Delivery.GONE:
                await asyncio.to_thread(self.store.drop_gone, account, device.endpoint)
        await kept_messages.keep(
            self.store, account, told, sent=sent, about=[f"near:{turn}"], yahoo=False
        )
        if sent and self.delivered is not None:
            await asyncio.to_thread(self.delivered, account)


def sleeper_url(draft_id: str) -> str:
    return f"/app/?draft={quote(draft_id, safe='')}"


def room_name(raw: str | None, platform: str) -> str:
    return clean_title(raw or "") or f"your {platform} draft"


@contextlib.asynccontextmanager
async def running(
    watcher: PickNear | None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> AsyncIterator[None]:
    if watcher is None:
        yield
        return

    async def rounds() -> None:
        while True:
            await sleep(EVERY_SECONDS)
            try:
                await watcher.tick()
            except Exception:
                log.exception("phone alerts: the look for near picks failed")

    task = asyncio.create_task(rounds(), name="pick-near")
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
