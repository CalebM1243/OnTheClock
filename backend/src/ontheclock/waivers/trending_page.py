"""The trending page's rows (issue #2199): whom everybody adds and drops on Sleeper, and
one fact on why, where we know one. Facts only: no forecast, no advice, and no "because".
A player we can't name is left out."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Final

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.domain.enums import Position
from ontheclock.waivers.live import LivePlayer, trending_adds

LIMIT: Final = 40
HOURS: Final = 24
KEPT_SECONDS: Final = 600.0
READ_SECONDS: Final = 5.0

SNAPS_WORTH_SAYING: Final = 5
"""Fewer more or fewer snaps than the week before is the usual run of a game."""

_AWAY: Final = {
    "Out": "is out",
    "IR": "is on injured reserve",
    "PUP": "is on the physically unable to perform list",
    "Sus": "is suspended",
    "Doubtful": "is doubtful",
}


@dataclass(frozen=True)
class Lists:
    """Sleeper's two lists, most first: (player id, how many)."""

    added: tuple[tuple[str, int], ...]
    dropped: tuple[tuple[str, int], ...]


def _ordered(raw: object) -> tuple[tuple[str, int], ...]:
    # A stable sort: players with the same count stay in Sleeper's order.
    return tuple(sorted(trending_adds(raw).items(), key=lambda one: -one[1])[:LIMIT])


class TrendingLists:
    """Both lists, kept a while. A failed read gives the last ones; ``None`` when there
    have never been any."""

    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._lock = asyncio.Lock()
        self._kept: tuple[Lists, float] | None = None

    async def read(self, client: SleeperClient) -> Lists | None:
        async with self._lock:
            now = self._monotonic()
            if self._kept is not None and now - self._kept[1] < KEPT_SECONDS:
                return self._kept[0]
            try:
                added, dropped = await asyncio.wait_for(
                    asyncio.gather(
                        client.get_raw_trending("add", limit=LIMIT),
                        client.get_raw_trending("drop", limit=LIMIT),
                    ),
                    READ_SECONDS,
                )
            except (AdapterError, TimeoutError):
                return None if self._kept is None else self._kept[0]
            self._kept = (Lists(_ordered(added), _ordered(dropped)), now)
            return self._kept[0]


def teammate_away(player: LivePlayer, directory: Mapping[str, LivePlayer]) -> str | None:
    """ "Name is out" for the best player of his club and position who can't play and was
    projected above him: the man whose work he may get."""
    if player.team is None or player.position in (None, Position.K, Position.DEF):
        return None
    ahead = [
        other
        for other in directory.values()
        if other.player_id != player.player_id
        and other.team == player.team
        and other.position is player.position
        and other.injury in _AWAY
        and other.per_game > player.per_game
    ]
    if not ahead:
        return None
    best = max(ahead, key=lambda other: (other.per_game, other.player_id))
    return f"{best.name} {_AWAY[best.injury or '']}"


def snap_change(weeks: Mapping[int, Mapping[str, float]], week: int) -> str | None:
    """His offensive snaps in week ``week - 1`` against the week before it, when he has
    both and they differ enough to say."""
    last, before = (weeks.get(n, {}).get("off_snp") for n in (week - 1, week - 2))
    if last is None or before is None:
        return None
    more = round(last - before)
    if abs(more) < SNAPS_WORTH_SAYING:
        return None
    return f"{abs(more)} {'more' if more > 0 else 'fewer'} snaps than the week before"
