"""Read a Sleeper league's regular-season games, back through its past seasons.

A season's teams are tied to the current season's by the manager's account, so a
rivalry follows the person and not a roster slot. A past team whose manager is not in
the league now is left out (counted in ``left_out``). Only the games are kept: no
account ids or league ids reach the result; the only text is the name each manager gave
the current season's team (never the manager's own name).
"""

from __future__ import annotations

import asyncio
import math
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ontheclock.adapters.errors import NotFoundError, UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.seasons import finished_week, obj
from ontheclock.adapters.sleeper.team_names import read_team_names
from ontheclock.adapters.sleeper.weeks import read_week, with_set_scores, without_matchups
from ontheclock.rivalry.compute import Game

MAX_SEASONS = 6
MAX_WEEK = 18
WEEK_READS_AT_ONCE = 6
_NUMBER = (int, float)
_SEASON = re.compile(r"[0-9]{4}")


@dataclass(frozen=True)
class SeasonGames:
    games: tuple[Game, ...]
    left_out: int
    seasons_read: int
    teams: tuple[int, ...]
    """The current season's team numbers."""
    team_names: Mapping[int, str] = field(default_factory=dict)
    """Team number -> the name its manager gave it (teams without one are left out)."""
    unpaired: bool = False
    """Teams have scored, and none of them played another."""


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, _NUMBER) or not math.isfinite(value):
        return None
    return float(value)


def _whole(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None and number == int(number) else None


def _text(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    return value.strip() if isinstance(value, str) and value.strip() else None


def owners(rosters: Any) -> dict[int, str]:
    """Team number -> the manager's account id (teams with no manager left out)."""
    out: dict[int, str] = {}
    for raw in rosters if isinstance(rosters, list) else []:
        rid = _whole(obj(raw).get("roster_id"))
        owner = _text(obj(raw).get("owner_id"))
        if rid is not None and rid >= 1 and owner is not None:
            out[rid] = owner
    return out


def regular_weeks(league: Mapping[str, Any], state: Mapping[str, Any]) -> int:
    """How many weeks of the regular season to read: those before the playoffs start,
    and no more than are over (``state`` is Sleeper's NFL state; the running week and
    weeks before a season starts are not read)."""
    settings = obj(league.get("settings"))
    weeks = finished_week(league, state, max_week=MAX_WEEK)
    start = _whole(settings.get("playoff_week_start"))
    # A start past the last week cuts nothing: ``weeks`` is already at most MAX_WEEK.
    if start is not None and start >= 2:
        weeks = min(weeks, start - 1)
    return weeks


def games_of_week(
    season: int, week: int, matchups: Any, team_of: Mapping[int, int]
) -> tuple[list[Game], int]:
    """The games of one week: two teams sharing a ``matchup_id``, both scored.
    Returns them and how many were left out because a team has no current number."""
    groups: dict[int, list[tuple[int, float]]] = {}
    for raw in with_set_scores(matchups) if isinstance(matchups, list) else []:
        entry = obj(raw)
        rid, group, points = (
            _whole(entry.get("roster_id")),
            _whole(entry.get("matchup_id")),
            _number(entry.get("points")),
        )
        if rid is None or group is None or points is None:
            continue
        groups.setdefault(group, []).append((rid, points))
    games: list[Game] = []
    left_out = 0
    for sides in groups.values():
        if len(sides) != 2 or all(p == 0 for _, p in sides):
            continue
        (ra, pa), (rb, pb) = sides
        if ra not in team_of or rb not in team_of:
            left_out += 1
            continue
        games.append(Game(season, week, team_of[ra], team_of[rb], pa, pb))
    return games, left_out


async def read_games(
    client: SleeperClient, league_id: str, *, monotonic: Callable[[], float] = time.monotonic
) -> SeasonGames:
    """The league's games, this season and up to ``MAX_SEASONS - 1`` before it.
    Weeks not yet played score 0-0 and are skipped."""
    games: list[Game] = []
    left_out = 0
    current: dict[int, str] = {}
    names: Mapping[int, str] = {}
    by_owner: dict[str, int] = {}
    seasons_read = 0
    unpaired = True
    next_id: str | None = league_id
    limit = asyncio.Semaphore(WEEK_READS_AT_ONCE)
    state: Mapping[str, Any] | None = None

    async def week_of(lid: str, league: Mapping[str, Any], number: int) -> Any:
        async with limit:
            try:
                # No ``/state/nfl`` here, so only finished seasons are kept by this
                # read; weeks another tab kept are used.
                return await read_week(
                    client, lid, "matchups", number, league=league, state=None, monotonic=monotonic
                )
            except NotFoundError:  # Sleeper answers null for a week it has nothing for
                return []

    while next_id is not None and seasons_read < MAX_SEASONS:
        try:
            raw_league = await client.get_raw(f"/league/{next_id}")
            rosters = await client.get_raw(f"/league/{next_id}/rosters")
        except NotFoundError:
            raw_league = None
        if not isinstance(raw_league, dict):  # Sleeper answers null for a league it lacks
            if seasons_read == 0:
                raise NotFoundError("league not found")
            break
        league = raw_league
        season_text = _text(league.get("season")) or ""
        if not _SEASON.fullmatch(season_text):
            raise UnexpectedPayloadError("not a season")
        team_owner = owners(rosters)
        if seasons_read == 0:
            current = team_owner
            names = await read_team_names(client, next_id, rosters)
            by_owner = {owner: team for team, owner in team_owner.items()}
        team_of = {rid: by_owner[o] for rid, o in team_owner.items() if o in by_owner}
        if state is None:
            state = obj(await client.get_raw_nfl_state())
        weeks = regular_weeks(league, state)
        got = await asyncio.gather(*(week_of(next_id, league, n) for n in range(1, weeks + 1)))
        unpaired = unpaired and without_matchups(got)
        for number, matchups in enumerate(got, start=1):
            if not isinstance(matchups, list):
                raise UnexpectedPayloadError("a week is not a list")
            found, dropped = games_of_week(int(season_text), number, matchups, team_of)
            games.extend(found)
            left_out += dropped
        seasons_read += 1
        previous = _text(league.get("previous_league_id"))
        next_id = None if previous in (None, "0") else previous
    return SeasonGames(
        tuple(games), left_out, seasons_read, tuple(sorted(current)), names, unpaired=unpaired
    )
