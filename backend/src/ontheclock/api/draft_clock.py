"""A slow Sleeper draft's clock, as far as the board itself doesn't say it: the hours it
stops overnight, and whether it has a limit at all.

These sit beside the board and not in :class:`ontheclock.domain.models.DraftSettings`, so
that the draft's model and its mapping stay as January's test (#247) ran them. Alerts
that need the time left (#1355) can read the same here.

Sleeper documents none of these fields. Their unit (minutes after midnight, UTC) and time
zone were worked out from the spread of real drafts' settings, and so was 32767 as "no
limit" (most such drafts carry it, and no timer a person can pick is that long).
"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Callable
from typing import Any

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.domain.enums import DraftStatus, DraftType, Platform
from ontheclock.engine.state import DraftEngine, DraftSnapshot

NO_LIMIT = 32767
READ_EVERY_SECONDS = 300.0
"""A commissioner may change the hours in the middle of a draft."""
RETRY_SECONDS = 60.0
WAIT_SECONDS = 2.0
"""The board waits no longer than this for the first read; it goes out without the hours."""
MAX_KEPT = 1024
DAY_MINUTES = 24 * 60

Pause = tuple[int, int]
"""Start and end, in minutes after midnight UTC. A pause may cross midnight."""


def _whole(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | str):
        return None
    try:
        return int(value)
    except ValueError:
        return None


def pause_of(settings: dict[str, Any]) -> Pause | None:
    """The nightly pause in a draft's raw ``settings``; ``None`` when it is off or unclear.
    A start and end time may be there while the pause is off."""
    if _whole(settings.get("autopause_enabled")) != 1:
        return None
    start = _whole(settings.get("autopause_start_time"))
    end = _whole(settings.get("autopause_end_time"))
    if start is None or end is None or start == end:
        return None
    if not (0 <= start < DAY_MINUTES and 0 <= end < DAY_MINUTES):
        return None
    return start, end


def without_no_limit(snapshot: DraftSnapshot) -> DraftSnapshot:
    """``snapshot``, saying "no timer" where Sleeper says its own number for that."""
    context = snapshot.context
    if context.platform is not Platform.SLEEPER or context.settings.pick_timer_seconds != NO_LIMIT:
        return snapshot
    settings = context.settings.model_copy(update={"pick_timer_seconds": None})
    return snapshot.model_copy(
        update={"context": context.model_copy(update={"settings": settings})}
    )


def _has_clock(engine: DraftEngine) -> bool:
    context = engine.context
    timer = context.settings.pick_timer_seconds
    return (
        context.platform is Platform.SLEEPER
        and engine.status is not DraftStatus.COMPLETE
        and context.settings.draft_type is not DraftType.AUCTION
        and timer is not None
        and 0 < timer != NO_LIMIT
    )


class DraftClocks:
    """The nightly pause of each followed Sleeper draft, read now and then."""

    def __init__(
        self, client: SleeperClient, *, monotonic: Callable[[], float] = time.monotonic
    ) -> None:
        self._client = client
        self._monotonic = monotonic
        self._kept: dict[str, tuple[float, Pause | None]] = {}
        """Draft id -> when to read again, and what was read last."""
        self._reading: dict[str, asyncio.Task[Pause | None]] = {}

    async def pause(self, engine: DraftEngine) -> Pause | None:
        """The hours read last. Only a draft's first read is waited for: later ones run
        beside the board, which keeps the old hours until the new ones are there."""
        if not _has_clock(engine):
            return None
        draft_id = engine.context.draft_id
        kept = self._kept.get(draft_id)
        if kept is not None and self._monotonic() < kept[0]:
            return kept[1]
        task = self._reading.get(draft_id)
        if task is None:
            task = self._reading[draft_id] = asyncio.create_task(self._read(draft_id))
            task.add_done_callback(lambda _: self._reading.pop(draft_id, None))
        if kept is not None:
            return kept[1]
        done, _ = await asyncio.wait({task}, timeout=WAIT_SECONDS)
        if done:
            return task.result()
        self._kept.setdefault(draft_id, (-math.inf, None))  # nobody waits for it again
        return None

    async def _read(self, draft_id: str) -> Pause | None:
        kept = self._kept.get(draft_id)
        try:
            pause = pause_of(await self._client.get_draft_settings(draft_id))
            wait = READ_EVERY_SECONDS
        except AdapterError:
            pause = None if kept is None else kept[1]
            wait = RETRY_SECONDS
        self._kept.pop(draft_id, None)  # the draft read last goes to the end
        if len(self._kept) >= MAX_KEPT:
            del self._kept[next(iter(self._kept))]
        self._kept[draft_id] = (self._monotonic() + wait, pause)
        return pause
