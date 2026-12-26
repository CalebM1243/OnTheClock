"""``Alert me for all my leagues`` (docs/ALERTS.md): find an account's leagues so no tick
has to be set by hand, and again every day so a new or renewed league is picked up.

* Sleeper: this season's NFL leagues of the username the account gave (Sleeper gives a
  renewed league a new number, so last season's are dropped when this season's appear).
* ESPN: the leagues the account's extension has sent this season.

Leagues before their draft, being drafted or finished are left out, so the alert loop
never says it couldn't check one. When a platform can't be looked up, what was found
there last time is kept. The store decides which leagues fit in
:data:`~ontheclock.alerts_push.store.MAX_LEAGUES`.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Protocol

from ontheclock.alerts_push.names import clean_title
from ontheclock.alerts_push.store import (
    LOOK_EVERY_SECONDS,
    RETRY_SECONDS,
    Found,
    League,
    PushStore,
)
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.service import WaiverService

log = logging.getLogger(__name__)

LOOK_SECONDS = 25.0
"""A look-up of one platform for one account is given this long."""
NOT_PLAYING = frozenset({"pre_draft", "drafting", "complete"})
"""Sleeper league states with no lineup to alert about."""
CARD_FRESH_SECONDS = 600.0
"""Opening the card looks again only when the last look is older than this."""


class Finder(Protocol):
    async def sleeper(self, username: str) -> list[Found] | None:
        """This season's leagues of ``username``, or ``None`` when Sleeper can't be read."""

    async def espn(self, account: int) -> list[Found] | None:
        """The ESPN leagues the account sent this season, or ``None`` when not readable."""


class AppFinder:
    def __init__(self, service: WaiverService, espn: Callable[[int], Awaitable[list[Kept]]]):
        self._service = service
        self._espn = espn

    async def sleeper(self, username: str) -> list[Found] | None:
        client = self._service.client
        try:
            async with asyncio.timeout(LOOK_SECONDS):
                state = await client.get_raw_nfl_state()
                season = state.get("league_season") or state.get("season")
                if not isinstance(season, str | int) or not str(season).isdecimal():
                    return None
                user = await client.get_user(username)
                found = await client.get_user_leagues(user.user_id, str(season))
        except Exception as exc:  # Sleeper down, a bad name: keep what was found before
            log.warning("phone alerts: Sleeper leagues weren't listed (%s)", type(exc).__name__)
            return None
        return [
            Found("sleeper", league.league_id, clean_title(league.name or ""))
            for league in found
            if league.sport in (None, "nfl") and (league.status or "") not in NOT_PLAYING
        ]

    async def espn(self, account: int) -> list[Found] | None:
        try:
            async with asyncio.timeout(LOOK_SECONDS):
                kept = await self._espn(account)
        except Exception as exc:
            log.warning("phone alerts: ESPN leagues weren't listed (%s)", type(exc).__name__)
            return None
        if not kept:
            return []
        season = max(k.season for k in kept)
        return [
            Found(
                "espn",
                k.league_id,
                clean_title((k.shape.name or "") if k.shape else ""),
                ready=bool(k.upload),
                season=k.season,
            )
            for k in kept
            if k.season == season
        ]


async def look_failed(store: PushStore, account: int, now: float | None = None) -> None:
    """A look that ran out of time counts as failed: the next one is due in an hour, not
    at the next opening of the card."""
    stamp = time.time() if now is None else now
    await asyncio.to_thread(
        store.update_setting,
        account,
        lambda s: replace(s, looked=stamp - LOOK_EVERY_SECONDS + RETRY_SECONDS, tried=stamp),
    )


async def refresh(
    store: PushStore, finder: Finder, account: int, now: float | None = None
) -> list[League]:
    """Look the account's leagues up and make the store match. Never raises for a
    platform that can't be read: its last list is kept and the next look comes sooner."""
    setting = await asyncio.to_thread(store.setting, account)
    if not setting.on:
        return []
    username = setting.username
    if not username:
        # The name given with any league ticked by hand will do.
        for league in await asyncio.to_thread(store.leagues, account):
            if league.platform == "sleeper" and league.username:
                username = league.username
                break
        if username:
            await asyncio.to_thread(
                store.update_setting, account, lambda s: replace(s, username=username)
            )
    sleeper: list[Found] | None = [] if not username else await finder.sleeper(username)
    espn = await finder.espn(account)
    return await asyncio.to_thread(
        store.sync_found,
        account,
        sleeper=sleeper,
        espn=espn,
        failed=sleeper is None or espn is None,
        now=now,
    )
