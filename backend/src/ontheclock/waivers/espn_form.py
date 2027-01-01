"""Corrected kicker and defense values for an ESPN league (issue #671).

The Sleeper pages value later weeks from this season's games, and pull kickers and
defenses toward their position's level (:mod:`ontheclock.waivers.knowledge`). ESPN's own
rest-of-season numbers don't, so an ESPN league takes that estimate for its kickers and
defenses, scored by its own rules; this week's number stays ESPN's. Kickers are matched
as for injury news, defenses by NFL team.

It is an extra: no sure match, no stats, or a slow or failed read, and ESPN's number
stays.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import Sequence
from weakref import WeakValueDictionary

from ontheclock.adapters.espn.mapping import defense_team, map_scoring
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.espn.schemas import EspnScoringItem
from ontheclock.domain.enums import Position
from ontheclock.domain.models import ScoringSettings
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.sessions.tasks import looked_at
from ontheclock.waivers.espn import EspnSnapshotScoringItem, EspnWaiverSnapshot
from ontheclock.waivers.espn_news import READ_SECONDS, sleeper_id
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.service import MAX_WEEK, WaiverService
from ontheclock.waivers.stats import SeasonStats

_log = logging.getLogger(__name__)

LOOK_SECONDS = 0.3
"""How long a look at a kept league waits for values it lacks. It may have waited for
injury news already, and the read carries on for the next look."""
MAX_READS = 6
"""Reads of one account running or waiting (one runs at a time). Past it the answer is
ESPN's numbers, and a later look asks again."""


def league_scoring_of(snapshot: EspnWaiverSnapshot) -> ScoringSettings | None:
    """The league's rules; ``None`` from an older extension, which didn't send them."""
    return scoring_of_items(snapshot.scoring_items)


def scoring_of_items(sent: Sequence[EspnSnapshotScoringItem] | None) -> ScoringSettings | None:
    if not sent:
        return None
    items = [
        EspnScoringItem.model_validate(
            {"statId": i.stat_id, "points": i.points, "pointsOverrides": i.points_overrides}
        )
        for i in sent
    ]
    scoring, _ = map_scoring(items)
    return scoring


def corrected_values(
    snapshot: EspnWaiverSnapshot, stats: SeasonStats, players: SleeperIndex | None
) -> dict[str, float]:
    """Points per game by ESPN id, for the kickers and defenses the season says
    something about (a projection or a game before this week)."""
    knowledge = Knowledge(stats)
    week = snapshot.period
    played = {p for w in range(1, week) for p in stats.week_points(w)}
    values: dict[str, float] = {}
    for player in snapshot.players:
        key, position = defense_team(player.id), Position.DEF
        if key is None and players is not None:
            key, position = sleeper_id(player, players), Position.K
        if key is None or stats.positions.get(key) is not position:
            continue
        if key in stats.preseason or key in played:
            values[str(player.id)] = knowledge.per_game(key, week)
    return values


class EspnForm:
    def __init__(
        self,
        waivers: WaiverService,
        players: SleeperPlayerList | None,
        *,
        read_seconds: float = READ_SECONDS,
    ) -> None:
        self._waivers = waivers
        self._players = players
        self._read_seconds = read_seconds
        self._tasks: set[asyncio.Task[dict[str, float] | None]] = set()
        self._held: Counter[str] = Counter()
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    async def read(
        self, caller: str, snapshot: EspnWaiverSnapshot, seconds: float | None = None
    ) -> dict[str, float] | None:
        """:func:`corrected_values` for ``snapshot``; ``None``: ESPN's numbers it is.
        Never raises; a slower read carries on and serves the next ask. ``caller``: whose
        league it is (:data:`MAX_READS`)."""
        if self._held[caller] >= MAX_READS:
            return None
        self._held[caller] += 1
        task = asyncio.create_task(self._in_turn(caller, snapshot), name="espn-form")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        task.add_done_callback(looked_at)
        try:
            wait = self._read_seconds if seconds is None else seconds
            return await asyncio.wait_for(asyncio.shield(task), wait)
        except TimeoutError:
            _log.warning("Sleeper's weekly stats are taking long; ESPN's numbers are kept")
            return None

    async def _in_turn(self, caller: str, snapshot: EspnWaiverSnapshot) -> dict[str, float] | None:
        try:
            lock = self._locks.get(caller)
            if lock is None:
                lock = self._locks[caller] = asyncio.Lock()
            async with lock:
                return await self._read(snapshot)
        finally:
            self._held[caller] -= 1
            if not self._held[caller]:
                del self._held[caller]

    async def _read(self, snapshot: EspnWaiverSnapshot) -> dict[str, float] | None:
        scoring = league_scoring_of(snapshot)
        if scoring is None or not 1 <= snapshot.period <= MAX_WEEK:
            return None
        try:
            # A league of another season, or a week ahead of the NFL's, would ask for
            # stats that aren't there and empty the store the Sleeper pages use.
            state = await self._waivers.nfl_week()
            if state is None or state[0] != str(snapshot.season) or snapshot.period > state[1]:
                return None
            stats = await self._waivers.season_stats(state[0], snapshot.period, scoring)
            if stats is None:
                return None
            players = None if self._players is None else await self._players.index()
            return await asyncio.to_thread(corrected_values, snapshot, stats, players)
        except Exception as exc:  # an extra: it must never fail the page
            _log.warning("corrected ESPN values could not be worked out (%s)", type(exc).__name__)
            return None
