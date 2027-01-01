"""Puts the share of leagues that own and start a player on free players and the player view
(:mod:`ontheclock.waivers.ownership`). The feed is by Sleeper's player numbers, so an ESPN
league's players are matched to them first, and one with no sure match has no number."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from fastapi import FastAPI

from ontheclock.adapters.errors import AdapterError
from ontheclock.waivers.ownership import Ownership, Share
from ontheclock.waivers.service import WaiverService

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Owned:
    """One player's numbers as the pages say them: whole percents."""

    owned: int
    started: int | None
    change: int | None
    """Percent points since the week before; ``None`` when that week has no number."""


def ownership_of(app: FastAPI) -> Ownership:
    held: Ownership | None = getattr(app.state, "ownership", None)
    if held is None:
        # The client is looked up at each read, as for the game clock.
        async def feed(season: str, week: int) -> object:
            return await app.state.sleeper_client.get_raw_ownership(season, week)

        held = app.state.ownership = Ownership(feed)
    return held


def _owned(now: Share, before: Share | None) -> Owned:
    return Owned(
        owned=round(now.owned),
        started=None if now.started is None else round(now.started),
        change=None if before is None else round(now.owned - before.owned),
    )


async def owned_now(
    app: FastAPI, service: WaiverService, keys: Iterable[str], *, change: bool = False
) -> Mapping[str, Owned]:
    """By Sleeper's player number, the numbers of this week for those of ``keys`` on the
    list; ``change`` reads the week before too. Empty outside the regular season and when
    nothing can be read."""
    wanted = set(keys)
    if not wanted:
        return {}
    try:
        state = await service.nfl_week()
    except (AdapterError, ValueError) as exc:
        _log.warning("ownership: the week couldn't be read (%s)", type(exc).__name__)
        return {}
    if state is None or not state[0].isdecimal() or not 1 <= state[1] <= 18:
        return {}
    season, week = state
    held = ownership_of(app)
    shares = await held.week(season, week)
    before = await held.week(season, week - 1) if change and week > 1 and shares else {}
    return {key: _owned(shares[key], before.get(key)) for key in wanted if key in shares}
