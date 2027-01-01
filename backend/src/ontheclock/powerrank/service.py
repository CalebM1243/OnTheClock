"""Power rankings for a Sleeper league (read from the public API) or an ESPN league (from
the history the extension read, kept in memory)."""

from __future__ import annotations

import re
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.seasons import finished_week, obj
from ontheclock.adapters.sleeper.team_names import team_names_of
from ontheclock.adapters.sleeper.weeks import in_week_order, read_week, with_set_scores
from ontheclock.powerrank.rank import WeeklyPoints
from ontheclock.shared_read import SharedReads

MAX_WEEK = 18
KEEP_SECONDS = 600.0
MAX_KEPT = 50
_SEASON = re.compile(r"\d{4}")


class PowerNotReadyError(ValueError):
    """The league has no played week yet."""


@dataclass(frozen=True)
class LeagueWeeks:
    weekly: WeeklyPoints
    names: Mapping[int, str]
    """Team number -> the name its manager gave it (missing: "Team N"; a manager's own
    name or username is never used)."""
    regular_weeks: int | None = None
    """Where the regular season ends, when the platform says (``None``: not known)."""


def weeks_from_sleeper(
    matchups: Mapping[int, Any], users: Any, rosters: Any, regular_weeks: int | None = None
) -> LeagueWeeks:
    """Sleeper's ``matchups/{week}`` lists (one entry per team) to weekly points."""
    weekly: dict[int, dict[int, float]] = {}
    for week, rows in matchups.items():
        scores: dict[int, float] = {}
        for row in with_set_scores(rows) if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            roster, points = row.get("roster_id"), row.get("points")
            # A team with nobody on it (emptied by hand) did not play: its zero is no score.
            if not points and "players" in row and not row["players"]:
                continue
            if isinstance(roster, int) and isinstance(points, int | float):
                scores[roster] = float(points)
        weekly[week] = scores
    names = team_names_of(users, rosters)
    return LeagueWeeks(weekly, names, regular_weeks)


def _regular_weeks(league: Mapping[str, Any]) -> int | None:
    """The last regular-season week from the league's settings, when it names the first
    playoff week."""
    settings = league.get("settings")
    start = settings.get("playoff_week_start") if isinstance(settings, dict) else None
    if isinstance(start, int) and not isinstance(start, bool) and 2 <= start <= 19:
        return start - 1
    return None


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
        self._reading = SharedReads[LeagueWeeks]()

    async def league(self, league_id: str) -> LeagueWeeks:
        kept = self._kept.get(league_id)
        if kept is not None and self._monotonic() - kept.at < KEEP_SECONDS:
            return kept.league
        return await self._reading.get(league_id, lambda: self._read_and_keep(league_id))

    async def _read_and_keep(self, league_id: str) -> LeagueWeeks:
        league = await self._read(league_id)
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
        upto = finished_week(league, state, max_week=MAX_WEEK)
        users = await self._client.get_raw(f"/league/{league_id}/users")
        rosters = await self._client.get_raw(f"/league/{league_id}/rosters")
        matchups: dict[int, Any] = {}
        got = await in_week_order(
            self._client,
            (
                read_week(
                    self._client, league_id, "matchups", number,
                    league=league, state=state, monotonic=self._monotonic,
                )
                for number in range(1, upto + 1)
            ),
        )  # fmt: skip
        # Sleeper scores some leagues' weeks before start_week and counts none of them.
        start = obj(league.get("settings")).get("start_week")
        first = start if isinstance(start, int) else 1
        for number, rows in enumerate(got, start=1):
            if not isinstance(rows, list):
                raise UnexpectedPayloadError("a week is not a list")
            if number >= first:
                matchups[number] = rows
        return weeks_from_sleeper(matchups, users, rosters, _regular_weeks(league))
