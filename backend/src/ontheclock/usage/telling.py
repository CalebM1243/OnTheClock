"""Tells the owner's phones that someone signed up (#1159).

The first sign-up in an hour is told at once; after that at most one message an hour, which
tells everything since the last one; nothing from 10 PM to 8 AM Central. So a flood is at
most 14 messages a day. A message holds numbers only: it shows on a locked screen.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from ontheclock.alerts_push.store import PushStore
from ontheclock.alerts_push.webpush import Delivery, Sender, Subscription
from ontheclock.usage.store import CENTRAL, UsageStore, Waiting

log = logging.getLogger(__name__)

APART = timedelta(minutes=60)
QUIET_FROM, QUIET_UNTIL = 22, 8
"""Hours of the day, Central."""
KEPT_SECONDS = 12 * 3600
"""How long the push service may hold a message for a phone that is off."""
URL = "/admin/usage"
TAG = "signups"


def due_at(last_try: datetime | None, now: datetime) -> datetime:
    """When the next message may go."""
    at = now if last_try is None else max(now, last_try + APART)
    local = at.astimezone(CENTRAL)
    if QUIET_UNTIL <= local.hour < QUIET_FROM:
        return at
    day = local.date() + timedelta(days=local.hour >= QUIET_FROM)
    return datetime(day.year, day.month, day.day, QUIET_UNTIL, tzinfo=CENTRAL).astimezone(UTC)


def _since(since: datetime, now: datetime) -> str:
    then, today = since.astimezone(CENTRAL), now.astimezone(CENTRAL).date()
    time = f"{then:%I:%M %p}".lstrip("0")
    return time if then.date() == today else f"{then:%a} {time}"


def message(waiting: Waiting, accounts: int, places: int, now: datetime) -> dict[str, str]:
    people = waiting.people
    taken = f"{accounts} of {places} places taken."
    source, most = max(waiting.sources.items(), key=lambda item: item[1])
    if people == 1:
        title, body = "1 new person signed up", f"{taken} Came from: {source}."
    else:
        title = f"{people} new people signed up"
        body = (
            f"Since {_since(waiting.since or now, now)}. {taken} Most came from: {source} ({most})."
        )
    return {"title": title, "body": body, "url": URL, "tag": TAG}


def owner_phones(push: PushStore, owners: Iterable[int]) -> list[tuple[int, Subscription]]:
    return [(owner, phone) for owner in owners for phone in push.devices(owner)]


async def send(
    push: PushStore,
    sender: Sender,
    phones: list[tuple[int, Subscription]],
    told: dict[str, str],
) -> list[Delivery]:
    """To each phone; one the push service says is gone is removed."""
    payload = json.dumps(told).encode()
    outcomes = []
    for owner, phone in phones:
        outcome = await sender.send(phone, payload, ttl=KEPT_SECONDS)
        outcomes.append(outcome)
        if outcome is Delivery.GONE:
            await asyncio.to_thread(push.remove, owner, phone.endpoint)
    return outcomes


async def tick(
    store: UsageStore,
    push: PushStore | None,
    sender: Sender | None,
    owners: list[int],
    places: tuple[int, int],
    now: datetime,
) -> datetime | None:
    """Send what is due. When to look again (``None``: when someone signs up).
    ``places``: accounts and the most there may be."""
    waiting = await asyncio.to_thread(store.waiting)
    if not waiting.on or not waiting.people:
        return None
    due = due_at(waiting.last_try, now)
    if due > now:
        return due
    phones = [] if push is None else await asyncio.to_thread(owner_phones, push, owners)
    if push is None or sender is None or not phones:
        await asyncio.to_thread(store.drop_waiting)
        return None
    outcomes = await send(push, sender, phones, message(waiting, *places, now))
    arrived = Delivery.SENT in outcomes
    await asyncio.to_thread(store.tried, waiting if arrived else None)
    if arrived:
        return None if (await asyncio.to_thread(store.waiting)).people == 0 else due_at(now, now)
    if Delivery.FAILED in outcomes:  # the count stays; try again in an hour
        return due_at(now, now)
    await asyncio.to_thread(store.drop_waiting)  # every phone is gone
    return None
