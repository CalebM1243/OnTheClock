"""The names managers gave their Sleeper teams, for every League tab.

Only the name given to the **team** is used (``metadata.team_name`` of the manager's
user record). A team without a name has none here and the pages say "Team N" for it.
The manager's own display name is shown in one place only, the "Which team is yours?"
list (:mod:`ontheclock.league_teams`).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper import SleeperClient

MAX_NAME = 60


def owner_team_names(users: Any) -> dict[str, str]:
    """Sleeper user id -> the team name that user gave (users without one are left out)."""
    owners: dict[str, str] = {}
    for user in users if isinstance(users, list) else []:
        if not isinstance(user, dict) or not isinstance(user.get("user_id"), str):
            continue
        meta = user.get("metadata")
        team = meta.get("team_name") if isinstance(meta, dict) else None
        if isinstance(team, str) and team.strip():
            owners[user["user_id"]] = team.strip()[:MAX_NAME]
    return owners


def team_names_of(users: Any, rosters: Any) -> dict[int, str]:
    """Roster id -> the name its manager gave the team (rosters without one are left out)."""
    owners = owner_team_names(users)
    names: dict[int, str] = {}
    for roster in rosters if isinstance(rosters, list) else []:
        if not isinstance(roster, dict):
            continue
        number = roster.get("roster_id")
        if type(number) is not int:
            continue
        co_owners = roster.get("co_owners")
        for owner in (roster.get("owner_id"), *(co_owners if isinstance(co_owners, list) else ())):
            name = owners.get(str(owner)) if owner else None
            if name:
                names[number] = name
                break
    return names


async def read_team_names(client: SleeperClient, league_id: str, rosters: Any) -> Mapping[int, str]:
    """The league's team names: one extra call (``/users``). A page is worth showing
    without names, so a failed read gives none (the pages say "Team N")."""
    try:
        users = await client.get_raw(f"/league/{league_id}/users")
    except (NotFoundError, PlatformUnavailableError, UnexpectedPayloadError):
        return {}
    return team_names_of(users, rosters)


def rosters_by_owner(rosters: object) -> dict[str, int]:
    """Each owner's and co-owner's Sleeper user id -> their roster id."""
    out: dict[str, int] = {}
    for roster in rosters if isinstance(rosters, list) else []:
        if not isinstance(roster, dict) or not isinstance(roster.get("roster_id"), int):
            continue
        co_owners: Any = roster.get("co_owners")
        for owner in [roster.get("owner_id"), *(co_owners if isinstance(co_owners, list) else [])]:
            if isinstance(owner, str):
                out[owner] = int(roster["roster_id"])
    return out
