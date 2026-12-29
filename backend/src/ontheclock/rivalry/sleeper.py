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
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ontheclock.adapters.errors import NotFoundError, UnexpectedPayloadError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.seasons import finished_week, obj
from ontheclock.adapters.sleeper.team_names import read_team_names
from ontheclock.adapters.sleeper.weeks import (
    WEEK_READS_AT_ONCE,
    read_week,
    with_set_scores,
    without_matchups,
)
from ontheclock.rivalry.compute import Game
from ontheclock.rivalry.history import Champion

MAX_SEASONS = 6
MAX_WEEK = 18
_NUMBER = (int, float)
_SEASON = re.compile(r"[0-9]{4}")


@dataclass(frozen=True)
class PastTeams:
    """A past season's teams, for reading what each was called then."""

    season: int
    league_id: str
    team_of: Mapping[int, int]
    """That season's roster number -> this season's team number."""
    rosters: Any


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
    champions: tuple[Champion, ...] = ()
    """One for each finished season read, newest first."""
    past: tuple[PastTeams, ...] = ()
    """The seasons before this one."""
    other_rules: tuple[int, ...] = ()
    """Past seasons scored or set up differently from this one, oldest first."""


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


def final_winner(bracket: Any) -> int | None:
    """The roster that won the winners bracket's game for first place (``p`` 1)."""
    for raw in bracket if isinstance(bracket, list) else []:
        if _whole(obj(raw).get("p")) == 1:
            return _whole(obj(raw).get("w"))
    return None


def champion(
    season: int,
    league: Mapping[str, Any],
    rosters: Any,
    by_owner: Mapping[str, int],
    bracket: Any = None,
) -> Champion:
    """Who won a finished season: its league names the winner's roster, and the winner is
    that roster's manager (a roster number means another person in another season)."""
    said = obj(league.get("metadata")).get("latest_league_winner_roster_id")
    winner = int(said) if isinstance(said, str) and said.isdecimal() else _whole(said)
    if winner is None or winner < 1:  # older leagues don't say: their final does
        winner = final_winner(bracket)
    known = {_whole(obj(raw).get("roster_id")) for raw in rosters} if rosters else set()
    if winner is None or winner < 1 or winner not in known:
        return Champion(season, None)
    owner = owners(rosters).get(winner)
    team = None if owner is None else by_owner.get(owner)
    return Champion(season, team, former=team is None)


async def _champion_of(
    client: SleeperClient,
    league_id: str,
    season: int,
    league: Mapping[str, Any],
    rosters: Any,
    by_owner: Mapping[str, int],
) -> Champion:
    """``champion``, reading the season's bracket only where the league doesn't say."""
    found = champion(season, league, rosters, by_owner)
    if found.team is not None or found.former:
        return found
    try:
        bracket = await client.get_raw(f"/league/{league_id}/winners_bracket")
    except NotFoundError:
        return found
    return champion(season, league, rosters, by_owner, bracket)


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


def games_of_season(
    season: int, weeks: list[Any], team_of: Mapping[int, int], *, first_week: int = 1
) -> tuple[list[Game], int]:
    """``games_of_week`` over one season's weeks, week 1 first. None before
    ``first_week`` (the league's ``start_week``): Sleeper scores some and counts none."""
    games: list[Game] = []
    left_out = 0
    for number, matchups in enumerate(weeks, start=1):
        if number < first_week:
            continue
        if not isinstance(matchups, list):
            raise UnexpectedPayloadError("a week is not a list")
        found, dropped = games_of_week(season, number, matchups, team_of)
        games.extend(found)
        left_out += dropped
    return games, left_out


def _rules(league: Mapping[str, Any]) -> tuple[Any, ...]:
    """What makes one season's scores comparable with another's: the points and the spots."""
    spots = league.get("roster_positions")
    spots = spots if isinstance(spots, list) else []
    starting = [p for p in spots if p not in ("BN", "IR", "TAXI")]
    scoring = {k: v for k, v in obj(league.get("scoring_settings")).items() if v}
    return sorted(scoring.items()), sorted(map(str, starting))


def _previous(league: Mapping[str, Any]) -> str | None:
    said = _text(league.get("previous_league_id"))
    return None if said == "0" else said


async def read_season_names(
    client: SleeperClient, past: Sequence[PastTeams]
) -> dict[int, Mapping[int, str]]:
    """Season -> this season's team number -> the name the team had then. One ``/users``
    read a season, so only the record book asks."""
    found: dict[int, Mapping[int, str]] = {}
    for then in past:
        names = await read_team_names(client, then.league_id, then.rosters)
        found[then.season] = {then.team_of[r]: n for r, n in names.items() if r in then.team_of}
    return found


async def _league_of(client: SleeperClient, league_id: str) -> tuple[Any, Any] | None:
    """The league and its rosters; ``None`` for a league Sleeper lacks (it answers null)."""
    try:
        league = await client.get_raw(f"/league/{league_id}")
        rosters = await client.get_raw(f"/league/{league_id}/rosters")
    except NotFoundError:
        return None
    return (league, rosters) if isinstance(league, dict) else None


def _week_reader(
    client: SleeperClient, monotonic: Callable[[], float]
) -> Callable[[str, Mapping[str, Any], int], Awaitable[Any]]:
    """Reads one week's matchups, a few at a time."""
    limit = asyncio.Semaphore(WEEK_READS_AT_ONCE)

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

    return week_of


def _start_week(league: Mapping[str, Any]) -> int:
    return _whole(obj(league.get("settings")).get("start_week")) or 1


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
    champions: list[Champion] = []
    past: list[PastTeams] = []
    rules: tuple[Any, ...] | None = None
    other_rules: list[int] = []
    seen: set[str] = set()
    next_id: str | None = league_id
    read_week_of = _week_reader(client, monotonic)
    state: Mapping[str, Any] | None = None

    while next_id is not None and next_id not in seen and seasons_read < MAX_SEASONS:
        seen.add(next_id)
        read = await _league_of(client, next_id)
        if read is None:
            if seasons_read == 0:
                raise NotFoundError("league not found")
            break
        league, rosters = read
        season_text = _text(league.get("season")) or ""
        if not _SEASON.fullmatch(season_text):
            raise UnexpectedPayloadError("not a season")
        team_owner = owners(rosters)
        if seasons_read == 0:
            current = team_owner
            names = await read_team_names(client, next_id, rosters)
            by_owner = {owner: team for team, owner in team_owner.items()}
            rules = _rules(league)
        elif _rules(league) != rules:
            other_rules.append(int(season_text))
        if league.get("status") == "complete":
            champions.append(
                await _champion_of(client, next_id, int(season_text), league, rosters, by_owner)
            )
        team_of = {rid: by_owner[o] for rid, o in team_owner.items() if o in by_owner}
        if state is None:
            state = obj(await client.get_raw_nfl_state())
        if seasons_read:
            past.append(PastTeams(int(season_text), next_id, team_of, rosters))
        weeks, start = regular_weeks(league, state), _start_week(league)
        got = await asyncio.gather(*(read_week_of(next_id, league, n) for n in range(1, weeks + 1)))
        unpaired = unpaired and without_matchups(got)
        found, dropped = games_of_season(int(season_text), got, team_of, first_week=start)
        games.extend(found)
        left_out += dropped
        seasons_read += 1
        next_id = _previous(league)
    return SeasonGames(
        tuple(games),
        left_out,
        seasons_read,
        tuple(sorted(current)),
        names,
        unpaired=unpaired,
        champions=tuple(champions),
        past=tuple(past),
        other_rules=tuple(sorted(other_rules)),
    )
