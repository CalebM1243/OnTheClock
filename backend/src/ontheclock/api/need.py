"""Beside the lineup's scores: how often the one player left has scored what his side
still needs (issue #2873). An extra: without the season's games the answer goes out as it
is, and nothing waits long for them."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import TYPE_CHECKING, Final

from ontheclock.adapters.errors import AdapterError
from ontheclock.lineups.need import at_least, reached, step
from ontheclock.waivers.player_games import played_weeks

if TYPE_CHECKING:
    from fastapi import Request

    from ontheclock.api.lineup import LineupLiveOut, LineupNameOut, LineupOut
    from ontheclock.waivers.service import WaiverService

WAIT_SECONDS: Final = 2.0
"""The season's games are waited for no longer; the read goes on for the next answer."""

Games = Callable[[str], Awaitable[Sequence[float]]]
"""A player's points in each game of this season behind him, by his id in the league."""

_log = logging.getLogger(__name__)
_reading: set[asyncio.Task[Sequence[float]]] = set()


def _last(live: LineupLiveOut) -> tuple[LineupNameOut, bool] | None:
    """The one player left in the matchup, and whether he is mine."""
    if live.opponent_left is None or live.left + live.opponent_left != 1:
        return None
    side = live.left_names if live.left else live.opponent_left_names
    return (side[0], bool(live.left)) if side and len(side) == 1 else None


def _target(out: LineupOut) -> tuple[str, float] | None:
    """Who to count for, and the score to count."""
    live = out.live
    if live is None or not live.known or out.survive or live.opponent_points is None:
        return None
    last = _last(live)
    if last is None or last[0].player_id is None:
        return None
    name, ours = last
    seen = [live.points, live.opponent_points, name.scored or 0.0]
    target = at_least(live.points, live.opponent_points, name.scored or 0.0, step(seen), ours)
    return None if target is None else (name.player_id, target)  # type: ignore[return-value]


async def needed(out: LineupOut, games: Games) -> LineupOut:
    """``out`` with ``reached`` and ``games`` on the one player left."""
    wanted = _target(out)
    if wanted is None or out.live is None:
        return out
    player_id, target = wanted
    task = asyncio.ensure_future(games(player_id))
    _reading.add(task)
    task.add_done_callback(_reading.discard)
    try:
        points = await asyncio.wait_for(asyncio.shield(task), WAIT_SECONDS)
    except (AdapterError, ValueError, TimeoutError) as exc:
        _log.warning("a player's games could not be counted (%s)", type(exc).__name__)
        return out
    if not points:
        return out
    update = {"reached": reached(points, target), "games": len(points)}
    live = out.live
    field = "left_names" if live.left else "opponent_left_names"
    names = [name.model_copy(update=update) for name in getattr(live, field) or []]
    return out.model_copy(update={"live": live.model_copy(update={field: names})})


# The player view reads the season's games; it imports the lineup's module, so these are
# brought in where they are used.
def sleeper_games(service: WaiverService, league_id: str) -> Games:
    """A Sleeper league player's points in each game behind him, in the league's scoring."""

    async def games(player_id: str) -> list[float]:
        from ontheclock.api.player import _sleeper_stats

        _, stats, _ = await _sleeper_stats(service, league_id)
        if stats is None:
            return []
        return [p.points for p in played_weeks(stats, player_id) if p.points is not None]

    return games


def espn_games(request: Request, service: WaiverService, league_id: str) -> Games:
    """The same for an ESPN league, from the caller's own read of it."""

    async def games(player_id: str) -> list[float]:
        from ontheclock.api.player import _espn_past
        from ontheclock.api.waivers import _caller_key, get_espn_store_of

        kept = get_espn_store_of(request.app).get(_caller_key(request), league_id)
        if kept is None:
            return []
        past, _ = await _espn_past(request, service, kept, player_id, None)
        return [p.points for p in past.games if p.points is not None]

    return games
