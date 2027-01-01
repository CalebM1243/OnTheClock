"""The week recap alert (docs/ALERTS.md): one a week for each league that asked, on
Tuesday from 9 AM the person's time, once the week is finished and its facts are ready.

Which week was last told is saved before the message goes out, so a restart can't send
it twice. It only says the built-in headline, never a paid writing. No log line names a
league or a person.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol

from ontheclock.adapters.fair import alert_turn
from ontheclock.alerts_push import kept_messages
from ontheclock.alerts_push.loop import PLATFORMS, NotYetError, in_zone, link_to
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.turns import Turns
from ontheclock.alerts_push.webpush import Delivery, Sender
from ontheclock.story.builtin import recap_of
from ontheclock.transactions.report import Card
from ontheclock.waivers.matchup import Slate

log = logging.getLogger(__name__)

DAYS = (1, 2)
"""Tuesday, and Wednesday for a week with a Tuesday game or facts that came late."""
FROM_HOUR, TO_HOUR = 9, 21
READ_SECONDS = 60.0
RUN_SECONDS = 150.0
TTL_SECONDS = 2 * 24 * 3600
WAIT_SECONDS = 3300.0
"""Leagues ready to be told wait this long for the account's others whose reads were put
off, so they are told in one message."""
LOOK_AGAIN = {
    "sleeper": timedelta(hours=1),
    "espn": timedelta(minutes=15),
    "yahoo": timedelta(hours=1),
}
"""How long after a read a league that had nothing to tell may be read again."""
READS_A_CHECK = 5
"""A check starts no more accounts once it has read this many Sleeper leagues; the next goes
on from there. A recap is a whole season of calls, and every league is due at 9 AM."""


@dataclass(frozen=True)
class Weekly:
    season: int
    week: int
    headline: str
    """Empty when the week isn't read for one (Yahoo: it would take dozens of calls)."""
    name: str = field(default="", repr=False)
    """The league's name, when the store doesn't keep it."""


class Schedule(Protocol):
    async def upcoming(self) -> Slate | None: ...

    async def ended(self) -> Slate | None: ...


RecapReader = Callable[[int, League], Awaitable["Weekly | None"]]


def weekly_of(card: Card) -> Weekly | None:
    """The last finished week the card can tell."""
    book = card.story
    if book is None or not book.weeks:
        return None
    week = max(book.weeks)
    return Weekly(book.season, week, recap_of(book.weeks[week]).headline)


def is_time(now: datetime, zone: str) -> bool:
    local, _ = in_zone(now, zone)
    return local.weekday() in DAYS and FROM_HOUR <= local.hour < TO_HOUR


def stamp(season: int, week: int) -> int:
    return season * 100 + week


class RecapAlerts:
    def __init__(
        self,
        store: PushStore,
        sender: Sender,
        lines: Schedule,
        readers: dict[str, RecapReader],
        *,
        active: Callable[[int], bool],
        delivered: Callable[[int], None] | None = None,
    ) -> None:
        """``delivered``: told the account each time a message reaches a phone."""
        self.store = store
        self.sender = sender
        self.lines = lines
        self.readers = readers
        self.active = active
        self.delivered = delivered
        self._turns = Turns()
        self._next: dict[tuple[int, str, str], datetime] = {}
        """When each league read lately may be read again (:data:`LOOK_AGAIN`). Forgotten
        by a restart, which only costs a read."""
        self._asked = 0
        """Sleeper leagues read in this check."""
        self._waiting: dict[int, float] = {}
        """When each account with a read put off began to wait."""

    async def tick(self, now: datetime) -> None:
        slate: Slate | None = None
        looked = False
        self._next = {key: at for key, at in self._next.items() if at > now}
        self._asked = 0
        # The limit is on starting an account and on the reads, never on a send: a message
        # cut off after its mark was saved would be lost.
        clock = asyncio.get_running_loop()
        end = clock.time() + RUN_SECONDS
        for account in self._turns.order(await asyncio.to_thread(self.store.listening)):
            if self._asked >= READS_A_CHECK:
                return
            if clock.time() >= end:
                log.warning("phone alerts: the week recaps ran out of time")
                return
            self._turns.begun(account)
            try:
                if not self.active(account):
                    continue
                wanted = [
                    x
                    for x in await asyncio.to_thread(self.store.leagues, account)
                    if x.wants_recap
                    and x.platform in self.readers
                    and is_time(now, x.zone)
                    and (account, x.platform, x.league_id) not in self._next
                ]
                if not wanted:
                    continue
                if not looked:
                    async with asyncio.timeout_at(end):
                        slate, looked = await self._week(), True
                if slate is not None and slate.week > 1:
                    with alert_turn(account):
                        await self._account(account, wanted, slate, now, end)
            except Exception:
                log.exception("phone alerts: an account's week recap failed")

    async def _week(self) -> Slate | None:
        """The week to come, or just after the season the empty week after its last."""
        return await self.lines.upcoming() or await self.lines.ended()

    async def _account(
        self, account: int, leagues: list[League], slate: Slate, now: datetime, end: float
    ) -> None:
        """The recap of the week before ``slate``'s, the one just played. A league whose
        facts are of another week (not finished yet, or old: an ESPN history not read since)
        says nothing. ``end``: when reads stop, on the event loop's clock."""
        season, week = slate.season, slate.week - 1
        clock = asyncio.get_running_loop()
        due: list[tuple[League, Weekly]] = []
        put_off = False
        for league in leagues:
            if league.recap_week >= stamp(season, week):
                continue
            if clock.time() >= end:
                break
            self._asked += league.platform == "sleeper"
            key = (account, league.platform, league.league_id)
            try:
                async with asyncio.timeout_at(min(clock.time() + READ_SECONDS, end)):
                    told = await self.readers[league.platform](account, league)
            except NotYetError:
                put_off = True
                continue
            except Exception as exc:  # a later check tries again
                self._next[key] = now + LOOK_AGAIN[league.platform]
                log.warning("phone alerts: a week recap wasn't read (%s)", type(exc).__name__)
                continue
            if told is not None and (told.season, told.week) == (season, week):
                due.append((league, told))
            else:
                self._next[key] = now + LOOK_AGAIN[league.platform]
        if not put_off:
            self._waiting.pop(account, None)
        elif now.timestamp() - self._waiting.setdefault(account, now.timestamp()) < WAIT_SECONDS:
            return
        if not due:
            return
        mark = stamp(season, week)
        # Saved first; only a league whose switch is still on is said.
        kept = [
            (league, told)
            for league, told in due
            if await asyncio.to_thread(self.store.mark_recap, account, league, mark)
        ]
        if kept:
            await self._deliver(account, kept, week)

    async def _deliver(self, account: int, due: list[tuple[League, Weekly]], week: int) -> None:
        league, first = due[0]
        names = [
            x.title or told.name or f"{PLATFORMS.get(x.platform, x.platform)} league"
            for x, told in due
        ]
        body = f"Week {week} recap is ready."
        if len(due) > 1:
            body = f"Week {week} recaps are ready: {', '.join(names)}."
        title = first.headline
        if not title:
            title = f"Your week {week} recap is ready"
            body = f"{', '.join(names)}: see how it went."
        tag = f"recap-{stamp(first.season, week)}"
        if league.platform == "yahoo":
            # Read at a later check than the others: under one tag it would replace theirs.
            tag += f"-{self.store.tag_of(league.platform, league.league_id)}"
        message = {
            "title": title,
            "body": body,
            "url": link_to(league, "week-recap"),
            "tag": tag,
        }
        payload = json.dumps(message, ensure_ascii=False).encode()
        outcomes = []
        for device in await asyncio.to_thread(self.store.devices, account):
            outcome = await self.sender.send(device, payload, ttl=TTL_SECONDS)
            outcomes.append(outcome)
            if outcome is Delivery.GONE:
                await asyncio.to_thread(self.store.drop_gone, account, device.endpoint)
        await kept_messages.keep(
            self.store,
            account,
            message,
            sent=Delivery.SENT in outcomes,
            about=[
                f"recap:{self.store.tag_of(x.platform, x.league_id)}:{stamp(t.season, t.week)}"
                for x, t in due
            ],
            yahoo=any(x.platform == "yahoo" for x, _ in due),
        )
        if Delivery.SENT in outcomes and self.delivered is not None:
            await asyncio.to_thread(self.delivered, account)
        if outcomes and Delivery.SENT not in outcomes and Delivery.FAILED in outcomes:
            # Nothing got through: leave it due, so the next check tries again.
            for item, _ in due:
                await asyncio.to_thread(self.store.mark_recap, account, item, item.recap_week)
                self._next.pop((account, item.platform, item.league_id), None)
