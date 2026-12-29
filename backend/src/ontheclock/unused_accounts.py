"""Giving back the places of accounts nobody has used for a long time (issue #1350).

**Off by default** (``ONTHECLOCK_FORGET_AFTER_DAYS=0``): then nothing here writes or
deletes anything. On, a check runs once a day in a quiet hour and removes an account,
by the same path as "Delete your account", only when all of this holds:

* the accounts file shows the open sign-up made it, and it is not the operator's, not
  invited, not chosen for a feature, not turned off and not made by hand
  (:meth:`AccountStore.removable_accounts`; anything unsure keeps the account);
* nothing used it for that many days: a visit, a signed-in page or extension, or a
  phone alert that was delivered;
* :data:`CHECKS_NEEDED` separate daily checks have found it close to removal. Any check
  that doesn't follow the one before it by about a day starts that count again. During
  those days a phone with alerts on gets one notice.

After a clock that went back, an older copy of the file put back, or more than
:data:`NOTICE_DAYS` without a check (a clock far ahead, the switch off), everyone's unused time
starts again from that moment.

It removes at most :data:`PER_DAY` accounts a day, and none at all when more than
:data:`SHARE` of all accounts are due together, which is what a wrong clock looks like.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from ontheclock.account_data import AccountDataHolders
from ontheclock.accounts import Account, AccountStore, CannotJudgeError

log = logging.getLogger(__name__)

MIN_DAYS = 300
"""More than the time from a league's last look in early January to early September (about
245 days): less would remove people who play every year."""
SUGGESTED_DAYS = 400
NOTICE_DAYS = 30
CHECKS_NEEDED = 30
PER_DAY = 20
SHARE = 0.10
MIN_GAP = timedelta(hours=20)
MAX_GAP = timedelta(hours=72)
"""A day, with room for a deploy that made one quiet hour be missed."""
NEVER = datetime(1970, 1, 1, tzinfo=UTC)
"""``since`` while the watch has never lost sight of who uses the server. After a clock
that went back, or a gap of more than :data:`NOTICE_DAYS` (a clock far ahead, an old copy
of the file put back), the times kept can't be trusted: ``since`` becomes that moment and
everyone's unused time starts again from it."""
QUIET_HOUR_UTC = 9
"""3 or 4 AM in US Central time: no games, no drafts."""
LOOK_EVERY_SECONDS = 900.0

NOTICE = {
    "title": "Open Handcuff to keep your account",
    "body": "It hasn't been used for a long time. Without a visit it will be removed "
    "in about 30 days.",
    "url": "/app/",
    "tag": "unused-account",
}

Notify = Callable[[int], Awaitable[bool]]
"""Send :data:`NOTICE` to the account's phones; whether one was reached."""

Status = Literal["off", "started", "waiting", "clock", "gap", "cannot", "stopped", "done"]
TROUBLE: tuple[Status, ...] = ("clock", "cannot", "stopped")
"""Outcomes the operator should look at."""


@dataclass(frozen=True)
class Outcome:
    status: Status
    removed: int = 0


def due_at_once(total: int) -> int:
    """The most accounts that may be due together before the check refuses to act."""
    return max(1, int(total * SHARE))


def would_be_removed(store: AccountStore, days: int) -> int:
    """How many accounts would be removed in the next :data:`NOTICE_DAYS` days if
    nobody came back (a read; for the admin page). Raises :class:`CannotJudgeError`."""
    now = store.now()
    state = store.unused_state()
    since = (now if store.watched_before() else NEVER) if state is None else state[0]
    idle = timedelta(days=days - NOTICE_DAYS)
    return sum(now - used >= idle for _, used in store.removable_accounts(since))


async def check(
    store: AccountStore,
    holders: AccountDataHolders | None,
    days: int,
    *,
    notify: Notify | None = None,
    healthy: bool = True,
) -> Outcome:
    """One daily check. ``healthy``: no file of the server's is damaged or off."""
    if days <= 0:
        return Outcome("off")
    if days < MIN_DAYS or holders is None or not healthy:
        log.error("unused accounts: nothing removed, the server's data is not all readable")
        return Outcome("cannot")
    try:
        return await _check(store, holders, timedelta(days=days), notify)
    except CannotJudgeError as exc:
        log.error("unused accounts: nothing removed (%s)", exc)
    except Exception as exc:  # anything unexpected removes nobody (more)
        log.error("unused accounts: the check failed (%s)", type(exc).__name__)
    return Outcome("cannot")


async def _check(
    store: AccountStore, holders: AccountDataHolders, idle: timedelta, notify: Notify | None
) -> Outcome:
    now = store.now()
    state = await asyncio.to_thread(store.unused_state)
    if state is None:
        # State missing but a watch ran here before: an older file was put back.
        first = now if await asyncio.to_thread(store.watched_before) else NEVER
        await asyncio.to_thread(store.save_unused_watch, first, now, {})
        return Outcome("started")
    since, last_run = state
    noted = await asyncio.to_thread(store.watched_at)
    if noted is not None and noted > last_run:
        # An older copy of the accounts file was put back: visits since then are lost.
        old = await asyncio.to_thread(store.unused_watch)
        restarted = {id_: (0, warned) for id_, (_, warned) in old.items()}
        await asyncio.to_thread(store.save_unused_watch, now, now, restarted)
        log.warning("unused accounts: an older accounts file was put back; nothing removed")
        return Outcome("gap")
    newest = await asyncio.to_thread(store.newest_use)
    gap = now - last_run
    behind = newest is not None and newest - now > timedelta(days=1)
    if not behind and timedelta(0) <= gap < MIN_GAP:
        return Outcome("waiting")
    watch = await asyncio.to_thread(store.unused_watch)
    if behind or gap < timedelta(0) or gap > MAX_GAP:
        restarted = {id_: (0, warned) for id_, (_, warned) in watch.items()}
        if behind or gap < timedelta(0) or gap > timedelta(days=NOTICE_DAYS):
            since = now
        await asyncio.to_thread(store.save_unused_watch, since, now, restarted)
        if behind or gap < timedelta(0):
            log.error("unused accounts: the clock went back; nothing removed")
            return Outcome("clock")
        log.warning("unused accounts: checks were not daily; the count starts again")
        return Outcome("gap")

    near = [
        (account, used)
        for account, used in await asyncio.to_thread(store.removable_accounts, since)
        if now - used >= idle - timedelta(days=NOTICE_DAYS)
    ]
    counted = {
        account.id: (watch.get(account.id, (0, False))[0] + 1, watch.get(account.id, (0, False))[1])
        for account, _ in near
    }
    due = sorted(
        (
            (used, account)
            for account, used in near
            if now - used >= idle and counted[account.id][0] >= CHECKS_NEEDED
        ),
        key=lambda item: (item[0], item[1].id),
    )
    status: Status = "done"
    removed = 0
    if len(due) > due_at_once(await asyncio.to_thread(len, store)):
        log.error("unused accounts: %d are due at once; nothing removed", len(due))
        status = "stopped"
    else:
        for _, account in due[:PER_DAY]:
            if await _remove(store, holders, account, since, now - idle):
                removed += 1
                del counted[account.id]
    due_ids = {account.id for _, account in due}
    for account, _ in near:
        kept = counted.get(account.id)
        if notify is None or kept is None or kept[1] or account.id in due_ids:
            continue
        try:
            if await notify(account.id):
                counted[account.id] = (kept[0], True)
        except Exception as exc:
            log.warning("unused accounts: a notice was not sent (%s)", type(exc).__name__)
    await asyncio.to_thread(store.save_unused_watch, since, now, counted)
    if removed:
        log.info("unused accounts: %d removed", removed)
    return Outcome(status, removed)


async def _remove(
    store: AccountStore,
    holders: AccountDataHolders,
    account: Account,
    since: datetime,
    before: datetime,
) -> bool:
    """What the server keeps for the account first, then the account, as when its owner
    deletes it. A part that fails keeps the account for the next day."""
    # Looked at again just before anything is dropped: they may have come back.
    if not store.still_unused(account.id, since, before):
        return False
    if holders.forget(account.id).failed:
        return False
    if not await asyncio.to_thread(store.delete_unused, account.id, since, before):
        return False
    holders.forget(account.id)
    return True
