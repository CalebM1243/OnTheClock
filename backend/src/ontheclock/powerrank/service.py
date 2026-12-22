"""Power rankings for a Sleeper league (read from the public API) or an ESPN league (from
the history the extension read, kept in memory)."""

from __future__ import annotations

import asyncio
import re
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.seasons import last_week, obj
from ontheclock.adapters.sleeper.weeks import read_week
from ontheclock.powerrank.rank import WeeklyPoints

MAX_WEEK = 18
KEEP_SECONDS = 600.0
MAX_KEPT = 50
MAX_NAME = 60
_SEASON = re.compile(r"\d{4}")


class PowerNotReadyError(ValueError):
    """The league has no played week yet."""


@dataclass(frozen=True)
class LeagueWeeks:
    weekly: WeeklyPoints
    names: Mapping[int, str]
    """Team number -> the name its manager gave it (missing: "Team N"; a manager's own
    name or username is never used)."""


def weeks_from_sleeper(matchups: Mapping[int, Any], users: Any, rosters: Any) -> LeagueWeeks:
    """Sleeper's ``matchups/{week}`` lists (one entry per team) to weekly points."""
    weekly: dict[int, dict[int, float]] = {}
    for week, rows in matchups.items():
        scores: dict[int, float] = {}
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            roster, points = row.get("roster_id"), row.get("points")
            if isinstance(roster, int) and isinstance(points, int | float):
                scores[roster] = float(points)
        weekly[week] = scores
    # Only the name a manager gave the team, never the manager's own display name
    # (that is their Sleeper username: the privacy notice promises no manager names).
    owners: dict[str, str] = {}
    for user in users if isinstance(users, list) else []:
        if not isinstance(user, dict) or not isinstance(user.get("user_id"), str):
            continue
        meta = user.get("metadata")
        team = meta.get("team_name") if isinstance(meta, dict) else None
        if isinstance(team, str) and team.strip():
            owners[user["user_id"]] = team.strip()[:MAX_NAME]
    names: dict[int, str] = {}
    for roster in rosters if isinstance(rosters, list) else []:
        if isinstance(roster, dict) and isinstance(roster.get("roster_id"), int):
            owner = owners.get(str(roster.get("owner_id")))
            if owner:
                names[roster["roster_id"]] = owner
    return LeagueWeeks(weekly, names)


@dataclass(frozen=True)
class _Kept:
    league: LeagueWeeks
    at: float


class PowerService:
    def __init__(
        self, client: SleeperClient, *, monotonic: Callable[[], float] = time.monotonic
    ) -> None:
        self._client = client
        self._monotonic = monotonic
        self._kept: OrderedDict[str, _Kept] = OrderedDict()
        self._reading: dict[str, asyncio.Future[LeagueWeeks]] = {}

    async def league(self, league_id: str) -> LeagueWeeks:
        kept = self._kept.get(league_id)
        if kept is not None and self._monotonic() - kept.at < KEEP_SECONDS:
            return kept.league
        running = self._reading.get(league_id)
        if running is not None:
            return await asyncio.shield(running)
        future: asyncio.Future[LeagueWeeks] = asyncio.get_running_loop().create_future()
        self._reading[league_id] = future
        try:
            league = await self._read(league_id)
        except Exception as exc:
            future.set_exception(exc)
            future.exception()
            raise
        except BaseException:
            future.cancel()
            raise
        finally:
            del self._reading[league_id]
        future.set_result(league)
        if len(self._kept) >= MAX_KEPT:
            self._kept.popitem(last=False)
        self._kept[league_id] = _Kept(league, self._monotonic())
        return league

    async def _read(self, league_id: str) -> LeagueWeeks:
        league = obj(await self._client.get_raw(f"/league/{league_id}"))
        season = str(league.get("season") or "")
        if not _SEASON.fullmatch(season):
            raise UnexpectedPayloadError(f"not a season: {season!r}")
        state = obj(await self._client.get_raw_nfl_state())
        week = state.get("week")
        upto = last_week(league, max_week=MAX_WEEK)
        if str(state.get("season")) == season and isinstance(week, int):
            upto = min(upto, week) if state.get("season_type") == "regular" else upto
        users = await self._client.get_raw(f"/league/{league_id}/users")
        rosters = await self._client.get_raw(f"/league/{league_id}/rosters")
        matchups: dict[int, Any] = {}
        for number in range(1, upto + 1):
            rows = await read_week(
                self._client, league_id, "matchups", number,
                league=league, state=state, monotonic=self._monotonic,
            )  # fmt: skip
            if not isinstance(rows, list):
                raise UnexpectedPayloadError("a week is not a list")
            matchups[number] = rows
        return weeks_from_sleeper(matchups, users, rosters)
