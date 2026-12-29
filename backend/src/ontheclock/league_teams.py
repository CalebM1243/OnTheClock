"""The teams of a Sleeper league, for someone who has its link but not their username
(issue #1707): which one is yours?

The manager's name is Sleeper's display name, shown here and nowhere else (see
:mod:`ontheclock.adapters.sleeper.team_names`): it is how a person knows their own team
when the team has no name. Names are other people's text: the pages show them as text only.
"""

from __future__ import annotations

import re

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.adapters.sleeper.team_names import MAX_NAME, owner_team_names

USERNAME = re.compile(r"[A-Za-z0-9_]{1,40}")
"""What may be sent back as ``user`` (a Sleeper username, or a user id)."""
USER_ID = re.compile(r"[0-9]{1,25}")
MAX_LISTED_TEAMS = 64


def _owner(roster: dict[str, object]) -> str | None:
    """The user id of whoever runs the team: its manager, else its first co-manager."""
    co_owners = roster.get("co_owners")
    for owner in (roster.get("owner_id"), *(co_owners if isinstance(co_owners, list) else ())):
        if isinstance(owner, str) and USER_ID.fullmatch(owner):
            return owner
    return None


def _members(users: object) -> dict[str, dict[str, object]]:
    members: dict[str, dict[str, object]] = {}
    for entry in users if isinstance(users, list) else []:
        user = obj(entry)
        user_id = user.get("user_id")
        if isinstance(user_id, str):
            members[user_id] = user
    return members


def _text(value: object) -> str | None:
    return value.strip()[:MAX_NAME] or None if isinstance(value, str) else None


def list_teams(
    rosters: object, users: object
) -> list[tuple[int, str | None, str | None, str | None]]:
    """``(roster number, team name, manager's name, manager's user id)`` for each team, in
    roster order. A team nobody runs has no user id."""
    names, members = owner_team_names(users), _members(users)
    teams: dict[int, tuple[int, str | None, str | None, str | None]] = {}
    for entry in rosters if isinstance(rosters, list) else []:
        roster = obj(entry)
        number = roster.get("roster_id")
        if type(number) is not int or not 0 < number <= MAX_LISTED_TEAMS:
            continue
        owner = _owner(roster)
        member = members.get(owner, {}) if owner else {}
        # A co-manager may have named the team.
        co_owners = roster.get("co_owners")
        everyone = (owner, *(co_owners if isinstance(co_owners, list) else ()))
        name = next((names[who] for who in everyone if isinstance(who, str) and who in names), None)
        teams[number] = (number, name, _text(member.get("display_name")), owner)
    return [teams[number] for number in sorted(teams)]


async def username_of(client: SleeperClient, users: object, user_id: str) -> str:
    """The name to open the league with for this manager: their username; else their
    display name, when Sleeper knows that name as this same person; else the user id,
    which Sleeper takes wherever it takes a username."""
    member = _members(users).get(user_id, {})
    username = member.get("username")
    if isinstance(username, str) and USERNAME.fullmatch(username):
        return username
    shown = member.get("display_name")
    if isinstance(shown, str) and USERNAME.fullmatch(shown):
        try:
            found = await client.get_user(shown)
        except AdapterError:
            return user_id
        if found.user_id == user_id:
            return shown
    return user_id
