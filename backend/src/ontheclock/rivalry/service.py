"""Rivalries of a live Sleeper league, read by the server and kept for a few minutes
(a read is about one call per week per season)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.weeks import NO_MATCHUPS
from ontheclock.rivalry.compute import Game, Rivalries, rivalries
from ontheclock.rivalry.sleeper import read_games

KEEP_SECONDS = 600.0
MAX_KEPT = 50


class RivalriesNotReadyError(ValueError):
    """No game of the league has been played yet."""


@dataclass(frozen=True)
class LeagueRivalries:
    rivalries: Rivalries
    teams: tuple[int, ...]
    seasons_read: int
    left_out: int
    my_team: int | None = None
    """The person's own team, when the platform told us (ESPN's page does)."""
    team_names: Mapping[int, str] = field(default_factory=dict)
    """Team number -> the name its manager gave it; teams without one show as "Team N"."""
    latest_season: int = 0
    """The newest season with a game played (ESPN only; 0: not known)."""
    games: tuple[Game, ...] = ()
    """The regular-season games added up (scores by team number only), for the week recap's
    head-to-head lines."""


@dataclass(frozen=True)
class _Kept:
    value: LeagueRivalries
    at: float


class RivalryService:
    def __init__(
        self, client: SleeperClient, *, monotonic: Callable[[], float] = time.monotonic
    ) -> None:
        self._client = client
        self._monotonic = monotonic
        self._kept: dict[str, _Kept] = {}
        self._reading: dict[str, asyncio.Future[LeagueRivalries]] = {}

    async def report(self, league_id: str) -> LeagueRivalries:
        kept = self._kept.get(league_id)
        if kept is not None and self._monotonic() - kept.at < KEEP_SECONDS:
            return kept.value
        running = self._reading.get(league_id)
        if running is not None:  # someone is reading this league: share the answer
            return await asyncio.shield(running)
        future: asyncio.Future[LeagueRivalries] = asyncio.get_running_loop().create_future()
        self._reading[league_id] = future
        try:
            value = await self._read(league_id)
        except Exception as exc:
            future.set_exception(exc)
            future.exception()  # seen: nobody else may be waiting
            raise
        except BaseException:
            # The reader was cancelled (its browser went away): the callers sharing its
            # read get an error of their own rather than a cancellation, and none hangs.
            future.set_exception(PlatformUnavailableError("the read was interrupted; try again"))
            future.exception()  # seen: nobody else may be waiting
            raise
        finally:
            del self._reading[league_id]
        future.set_result(value)
        if len(self._kept) >= MAX_KEPT:
            self._kept.pop(next(iter(self._kept)))
        self._kept[league_id] = _Kept(value, self._monotonic())
        return value

    async def _read(self, league_id: str) -> LeagueRivalries:
        found = await read_games(self._client, league_id, monotonic=self._monotonic)
        if found.unpaired:
            raise RivalriesNotReadyError(f"{NO_MATCHUPS}, so there are no rivalries.")
        if not found.games:
            raise RivalriesNotReadyError("no game of this league has been played yet")
        return LeagueRivalries(
            rivalries(found.games),
            found.teams,
            found.seasons_read,
            found.left_out,
            team_names=found.team_names,
            games=found.games,
        )
