"""When an account's browser last read a real draft room, and how many picks it read
(issue #1358). The "Get ready" list shows it, so a connection that doesn't work is found
before draft night. One row per account and platform in the accounts file: a time and a
count, no league, draft or name. Kept 400 days, gone with the account: old ones are
deleted when the server starts and once a day."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Literal

from ontheclock.accounts import AccountStore

log = logging.getLogger(__name__)

Platform = Literal["espn", "sleeper"]
KEPT = timedelta(days=400)
EVERY_SECONDS = 60.0
"""A draft under way is written at most this often."""
_PRUNE_AT = 1000
PRUNE_SECONDS = 24 * 60 * 60.0


class DraftReadings:
    """The rows, as the routes and account deletion use them."""

    def __init__(
        self,
        accounts: AccountStore,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._accounts = accounts
        self._now = now

    def save(self, account_id: int, platform: Platform, picks: int) -> None:
        """Write a reading. Never raises: a draft must go on whatever this does."""
        try:
            now = self._now()
            self._accounts.save_draft_reading(account_id, platform, now, picks, oldest=now - KEPT)
        except Exception as exc:
            log.warning("a draft reading was not kept (%s)", type(exc).__name__)

    def get(self, account_id: int) -> dict[str, tuple[datetime, int]]:
        oldest = self._now() - KEPT
        found: dict[str, tuple[datetime, int]] = {}
        for platform, at, picks in self._accounts.draft_readings(account_id):
            when = datetime.fromisoformat(at)
            if when >= oldest:
                found[platform] = (when, picks)
        return found

    def prune(self) -> None:
        """Never raises: the next day tries again."""
        try:
            self._accounts.prune_draft_readings(self._now() - KEPT)
        except Exception as exc:
            log.warning("old draft readings were not deleted (%s)", type(exc).__name__)

    def count(self, account_id: int) -> int:
        return len(self._accounts.draft_readings(account_id))

    def forget(self, account_id: int) -> int:
        return self._accounts.forget_draft_readings(account_id)


@asynccontextmanager
async def pruning(accounts: AccountStore | None) -> AsyncIterator[None]:
    """Delete readings past :data:`KEPT` now and then once a day, so that the privacy
    notice holds through the months nobody drafts."""
    if accounts is None:
        yield
        return
    readings = DraftReadings(accounts)

    async def daily() -> None:
        while True:
            await asyncio.to_thread(readings.prune)
            await asyncio.sleep(PRUNE_SECONDS)

    task = asyncio.create_task(daily(), name="draft-readings-prune")
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


class Pace:
    """Which readings are due for writing: the first of a draft, then one a minute, and
    the one that finds the draft complete. Held in memory only, on the event loop."""

    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._written: dict[tuple[int, str, str], tuple[float, bool]] = {}

    def due(
        self, account_id: int, platform: Platform, draft_id: str, *, complete: bool = False
    ) -> bool:
        now = self._monotonic()
        key = (account_id, platform, draft_id)
        last = self._written.get(key)
        if last is not None and now - last[0] < EVERY_SECONDS and (last[1] or not complete):
            return False
        if len(self._written) >= _PRUNE_AT:
            self._written = {k: v for k, v in self._written.items() if now - v[0] < EVERY_SECONDS}
        self._written[key] = (now, complete)
        return True
