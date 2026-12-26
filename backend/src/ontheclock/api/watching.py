"""Tells the owner's phones when nobody has checked the server for a day (#1665): if the
health check stops, silence would look like health. The one alarm that can't come by
mail, since what sends the mails is what stopped. See :mod:`ontheclock.watched`.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI

from ontheclock import watched
from ontheclock.alerts_push.webpush import Delivery
from ontheclock.api.usage import owners
from ontheclock.usage import telling

log = logging.getLogger(__name__)

LOOK = timedelta(minutes=60)


async def tick(app: FastAPI, now: datetime) -> bool:
    """Tell, if it is time and not night. Whether a message arrived."""
    keeper: watched.Watched = app.state.watched
    alerts = getattr(app.state, "alerts", None)
    if alerts is None or alerts.sender is None or keeper.due() > now:
        return False
    if telling.due_at(None, now) > now:  # quiet hours
        return False
    accounts = await asyncio.to_thread(owners, app)
    phones = await asyncio.to_thread(telling.owner_phones, alerts.store, accounts)
    outcomes = await telling.send(alerts.store, alerts.sender, phones, watched.TOLD)
    if Delivery.SENT not in outcomes:
        return False  # asked again at the next look
    await asyncio.to_thread(keeper.told)
    return True


@contextlib.asynccontextmanager
async def watching_the_watcher(app: FastAPI) -> AsyncIterator[None]:
    """While the server runs, look every hour. Entered after phone alerts have started."""

    async def loop() -> None:
        while True:
            await asyncio.sleep(LOOK.total_seconds())
            try:
                await tick(app, datetime.now(UTC))
            except Exception as exc:  # an extra: try again in an hour
                log.warning("the watcher was not looked at (%s)", type(exc).__name__)

    task = asyncio.create_task(loop(), name="watching")
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
