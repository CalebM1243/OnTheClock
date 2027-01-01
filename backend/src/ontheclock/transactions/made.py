"""Whether a Sleeper league has made any trade, and any pickup, this season.

A commissioner can switch trades or pickups off in the middle of a season, and then the
pages that list them still hold real history. So the League page's More list drops such a
page only when the switch is off *and* the season has none (issue #1743). Asked only for a
league with a switch off: 18 Sleeper calls, the answer kept :data:`KEEP_SECONDS`.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any, NamedTuple
from weakref import WeakKeyDictionary

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper.client import SleeperClient

WEEKS = range(1, 19)
"""Sleeper files every move of a season under one of these, preseason ones under week 1."""
KEEP_SECONDS = 600.0
"""As long as the report card that lists the same moves is kept."""
MAX_KEPT = 200
PICKUPS = frozenset({"waiver", "free_agent", "commissioner"})
"""A commissioner's own add counts too: better a row too many than a hidden page."""


class Made(NamedTuple):
    """``None``: Sleeper couldn't say (a week wasn't read, and none read had one)."""

    trades: bool | None
    pickups: bool | None


_KEPT: WeakKeyDictionary[SleeperClient, OrderedDict[str, tuple[Made, float]]] = WeakKeyDictionary()


def made_in(weeks: list[Any]) -> Made:
    """From each week's ``transactions`` payload (anything but a list: not read). Only
    completed moves count: a failed claim or a refused trade put nobody on a team."""
    trades = pickups = False
    whole = True
    for payload in weeks:
        if not isinstance(payload, list):
            whole = False
            continue
        for item in payload:
            if not isinstance(item, dict) or item.get("status") != "complete":
                continue
            kind = item.get("type")
            if kind == "trade":
                trades = True
            elif kind in PICKUPS and isinstance(item.get("adds"), dict) and item["adds"]:
                pickups = True
    # One found is certain whatever else went unread; none found is only certain when
    # every week was read.
    return Made(trades or (False if whole else None), pickups or (False if whole else None))


async def moves_made(
    client: SleeperClient,
    league_id: str,
    *,
    monotonic: Callable[[], float] = time.monotonic,
) -> Made:
    """Never raises: a week that can't be read counts as not read. An answer with a
    ``None`` in it isn't kept, so the next page load asks again."""
    kept = _KEPT.setdefault(client, OrderedDict())
    found = kept.get(league_id)
    if found is not None and monotonic() < found[1]:
        return found[0]

    async def week(number: int) -> Any:
        try:
            return await client.get_raw(f"/league/{league_id}/transactions/{number}")
        except AdapterError:
            return None

    made = made_in(list(await asyncio.gather(*(week(n) for n in WEEKS))))
    if made.trades is not None and made.pickups is not None:
        kept.pop(league_id, None)
        while len(kept) >= MAX_KEPT:
            kept.popitem(last=False)
        kept[league_id] = (made, monotonic() + KEEP_SECONDS)
    return made
