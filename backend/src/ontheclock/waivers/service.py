"""Reads a live Sleeper league and answers this week's waiver advice for one team.

Projections are megabytes and the same for every league, so they are read once per
season and week and kept for :data:`PROJECTIONS_TTL_SECONDS`; each answer says when
they were read. A league itself (settings, rosters) is read on every ask: claims and
drops change it by the minute.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ontheclock.adapters.errors import AdapterError, NotFoundError, UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.backtest.scoring import league_scoring
from ontheclock.inseason.seasons import finite_numbers
from ontheclock.waivers.live import (
    MAX_SEATS,
    LiveAdvice,
    Trending,
    advise,
    live_players,
    trending_adds,
)
from ontheclock.waivers.replay import ReplayError, lineup_seats

PROJECTIONS_TTL_SECONDS = 30 * 60.0
"""Half an hour: fresh enough for injury news on a waiver day, and at most a few big
reads an hour for every league together."""
TRENDING_TTL_SECONDS = 15 * 60.0
"""Trending adds move with the news, so they are read again sooner."""
TRENDING_LIMIT = 200
TRENDING_READ_SECONDS = 5.0
"""The longest the advice waits for the trending list: it is extra, never worth
holding an answer up for (the client alone can retry for half a minute)."""
TRENDING_RETRY_SECONDS = 5 * 60.0
"""After a failed read, how long requests go without asking Sleeper again."""
MAX_WEEK = 18
_SEASON = re.compile(r"\d{4}")


class LeagueNotReadyError(ValueError):
    """The league can't be advised now (not in season, the team not found, ...)."""


@dataclass(frozen=True)
class _Kept:
    rows: list[SleeperStatRow]
    read_at: datetime
    at: float


class WaiverService:
    def __init__(
        self,
        client: SleeperClient,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._client = client
        self._monotonic = monotonic
        self._clock = clock
        self._kept: dict[tuple[str, int], _Kept] = {}
        self._locks: dict[tuple[str, int], asyncio.Lock] = {}
        self._trending: tuple[Trending, float] | None = None
        self._trending_lock = asyncio.Lock()
        self._trending_failed: float | None = None

    async def advice(self, league_id: str, username: str) -> LiveAdvice:
        league = obj(await self._client.get_raw(f"/league/{league_id}"))
        rosters = await self._client.get_raw(f"/league/{league_id}/rosters")
        state = obj(await self._client.get_raw_nfl_state())
        season, week = str(league.get("season") or ""), state.get("week")
        if state.get("season_type") != "regular" or not isinstance(week, int):
            raise LeagueNotReadyError("waiver advice is for the regular season")
        if str(state.get("season")) != season or not 1 <= week <= MAX_WEEK:
            raise LeagueNotReadyError("this league is not playing this season")
        if not _SEASON.fullmatch(season):
            raise UnexpectedPayloadError(f"not a season: {season!r}")
        if not isinstance(rosters, list):
            raise UnexpectedPayloadError("rosters are not a list")
        user = await self._client.get_user(username)
        team = _team_of(rosters, user.user_id)
        lineup = _lineup(league)
        this_week = await self._rows(season, week)
        next_week = await self._rows(season, week + 1) if week < MAX_WEEK else None
        season_rows = await self._rows(season, 0)
        settings = finite_numbers(league.get("settings"))
        scoring = finite_numbers(league.get("scoring_settings"))
        table = league_scoring(
            scoring.get("rec", 0.0), scoring.get("bonus_rec_te", 0.0), table=scoring
        )
        players = live_players(
            this_week.rows, None if next_week is None else next_week.rows, season_rows.rows, table
        )
        rostered = frozenset(p for r in rosters if isinstance(r, dict) for p in _players(r))
        # Off the event loop: the lineup search takes a fair part of a second in big leagues.
        return await asyncio.to_thread(
            advise,
            week=week,
            roster_positions=lineup,
            roster=_active(team),
            rostered=rostered,
            players=players,
            budget_left=_budget_left(settings, obj(team.get("settings"))),
            projections_at=this_week.read_at,
            trending=await self._trending_adds(),
        )

    async def _rows(self, season: str, week: int) -> _Kept:
        """Week ``week``'s projections (0: the season's), kept for a while."""
        key = (season, week)
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            kept = self._kept.get(key)
            if kept is not None and self._monotonic() - kept.at < PROJECTIONS_TTL_SECONDS:
                return kept
            rows = await (
                self._client.get_season_projections(season)
                if week == 0
                else self._client.get_week_projections(season, week)
            )
            kept = _Kept(rows, self._clock(), self._monotonic())
            self._kept[key] = kept
            return kept

    async def _trending_adds(self) -> Trending | None:
        """The players most added across Sleeper in the last day, kept for a while.
        A failed or slow read shows the last list (or none) rather than failing or
        holding up the advice, and Sleeper isn't asked again for a few minutes."""
        async with self._trending_lock:
            if self._trending is not None:
                kept, at = self._trending
                if self._monotonic() - at < TRENDING_TTL_SECONDS:
                    return kept
            last = None if self._trending is None else self._trending[0]
            failed = self._trending_failed
            if failed is not None and self._monotonic() - failed < TRENDING_RETRY_SECONDS:
                return last
            try:
                raw = await asyncio.wait_for(
                    self._client.get_raw_trending("add", limit=TRENDING_LIMIT),
                    TRENDING_READ_SECONDS,
                )
            except (AdapterError, TimeoutError):
                self._trending_failed = self._monotonic()
                return last
            self._trending_failed = None
            kept = Trending(trending_adds(raw), self._clock())
            self._trending = (kept, self._monotonic())
            return kept


def _players(roster: Mapping[str, Any], key: str = "players") -> list[str]:
    players = roster.get(key)
    return (
        [str(p) for p in players if isinstance(p, str | int)] if isinstance(players, list) else []
    )


def _active(roster: Mapping[str, Any]) -> list[str]:
    """The team's players outside IR and taxi slots: those still count as rostered
    (never free) but are neither in the lineup nor offered as a drop."""
    away = set(_players(roster, "reserve")) | set(_players(roster, "taxi"))
    return [p for p in _players(roster) if p not in away]


def _lineup(league: Mapping[str, Any]) -> list[str]:
    """The league's ``roster_positions``; a lineup the helper can't seat (no starting
    slot, or a slot it doesn't know) is :class:`UnexpectedPayloadError`."""
    lineup = [p for p in _list(league.get("roster_positions")) if isinstance(p, str)]
    try:
        seats = lineup_seats(lineup)
    except ReplayError as exc:
        raise UnexpectedPayloadError(f"league lineup: {exc}") from None
    if len(seats) > MAX_SEATS:
        raise UnexpectedPayloadError(f"league lineup: more than {MAX_SEATS} starting seats")
    return lineup


def _list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _team_of(rosters: Sequence[Any], user_id: str) -> Mapping[str, Any]:
    for roster in rosters:
        if not isinstance(roster, dict):
            continue
        owners = [roster.get("owner_id"), *_list(roster.get("co_owners"))]
        if user_id in [str(o) for o in owners if o is not None]:
            return roster
    raise NotFoundError("that user has no team in this league")


def _budget_left(settings: Mapping[str, float], team: Mapping[str, Any]) -> int | None:
    if settings.get("waiver_type") != 2:
        return None
    used = team.get("waiver_budget_used")
    budget = int(settings.get("waiver_budget", 0))
    return max(0, budget - (used if isinstance(used, int) else 0))
