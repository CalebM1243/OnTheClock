"""Reading a career from Sleeper a few leagues at a time (issue #2224).

Each call reads at most :data:`AT_A_TIME` leagues and hands back what there is, so a page
can say "12 of 19 leagues read" and ask again. A finished league is never read twice; one
being played is read again at most every :data:`PLAYING_AGAIN`."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from ontheclock.adapters.errors import AdapterError, NotFoundError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.career.summary import Record, record_of

FIRST_SEASON = 2017
"""Sleeper's first."""
MOST_LEAGUES = 60
AT_A_TIME = 6
PLAYING_AGAIN = timedelta(hours=6)
SETTINGS = ("type", "best_ball", "start_week", "last_scored_leg")
"""What a league's kind is told from. The rest of its settings isn't kept."""
MOST_NAME = 80

Held = dict[str, Any]
"""``username``, ``userId``, ``lists`` (season -> its leagues as listed), ``leagues``
(league id -> record), ``readAt`` (league id -> when, for those being played)."""


def _rows(value: object) -> list[dict[str, Any]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


async def _get(client: SleeperClient, path: str) -> Any:
    try:
        return await client.get_raw(path)
    except NotFoundError:  # Sleeper answers null for what it has nothing of
        return []


def _kept(league: Mapping[str, Any]) -> dict[str, Any]:
    settings = obj(league.get("settings"))
    return {
        "league_id": league["league_id"],
        "season": league.get("season"),
        "name": str(league.get("name") or "")[:MOST_NAME],
        "status": league.get("status"),
        "settings": {key: settings[key] for key in SETTINGS if key in settings},
    }


async def listed(
    client: SleeperClient, held: Held, current: str, now: datetime
) -> list[dict[str, Any]]:
    """The person's leagues, newest season first. Past seasons' lists are kept."""
    lists: dict[str, Any] = held.setdefault("lists", {})
    for year in range(int(current), FIRST_SEASON - 1, -1):
        season = str(year)
        fresh = held.get("listedAt")
        stale = not fresh or now - datetime.fromisoformat(fresh) >= PLAYING_AGAIN
        if season in lists and (season != current or not stale):
            continue
        found = await _get(client, f"/user/{held['userId']}/leagues/nfl/{season}")
        lists[season] = [
            _kept(league) for league in _rows(found) if str(league.get("league_id", "")).isdecimal()
        ][:MOST_LEAGUES]
        if season == current:
            held["listedAt"] = now.isoformat()
    return [league for season in sorted(lists, reverse=True) for league in lists[season]][
        :MOST_LEAGUES
    ]


async def _one(
    client: SleeperClient, league: Mapping[str, Any], user_id: str, current: str
) -> Record:
    league_id = str(league["league_id"])
    rosters = await _get(client, f"/league/{league_id}/rosters")
    bracket = await _get(client, f"/league/{league_id}/winners_bracket")
    picks: list[Any] = []
    for draft in _rows(await _get(client, f"/league/{league_id}/drafts")):
        if str(draft.get("draft_id", "")).isdecimal():
            picks += _rows(await _get(client, f"/draft/{draft['draft_id']}/picks"))
    return record_of(league, rosters, bracket, picks, user_id, current)


def _wanted(league: Mapping[str, Any], held: Held, current: str, now: datetime) -> bool:
    league_id = str(league["league_id"])
    if league_id not in held["leagues"]:
        return True
    if held["leagues"][league_id]["kind"] != "playing":
        return False
    at = obj(held.get("readAt")).get(league_id)
    return not at or now - datetime.fromisoformat(at) >= PLAYING_AGAIN


async def read_more(
    client: SleeperClient, held: Held, current: str, now: datetime
) -> tuple[list[dict[str, Any]], bool]:
    """Read the next few leagues into ``held``. Returns the listed leagues and whether
    Sleeper stopped answering (what was read before that is kept)."""
    held.setdefault("leagues", {})
    leagues: list[dict[str, Any]] = []
    try:
        leagues = await listed(client, held, current, now)
        wanted = [lg for lg in leagues if _wanted(lg, held, current, now)]
        for league in wanted[:AT_A_TIME]:
            record = await _one(client, league, held["userId"], current)
            held["leagues"][record["leagueId"]] = record
            held.setdefault("readAt", {})[record["leagueId"]] = now.isoformat()
    except AdapterError:
        return leagues, True
    return leagues, False
