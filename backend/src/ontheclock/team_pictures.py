"""Fantasy teams' own pictures (issue #1454): what may be passed on to a page.

A manager can set a team's picture, so what Sleeper and ESPN hold is other people's text.
A page must never load an address a person typed (it would tell a stranger's server who is
reading), so only these pass: a Sleeper picture's id or uploaded file name (the page builds
the address on ``sleepercdn.com``), and an ESPN address of one exact host and path.
Anything else is dropped, and the team keeps its letters. The pages check the same again
(``clients/src/site/team-pictures.tsx``).
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from ontheclock.adapters.sleeper.seasons import obj

_FILE = r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.(?:jpe?g|png|gif|webp|svg)"
_FOLDERS = r"(?:[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*/)*"

SLEEPER_ID = re.compile(r"[A-Za-z0-9_]{1,64}")
"""A picture's id (``nfl_sf`` and the like are Sleeper's own)."""
SLEEPER_UPLOAD = re.compile(r"uploads/[A-Za-z0-9_-]{1,64}\.(?:jpe?g|png|gif|webp)")
"""A picture a manager uploaded for one team, under ``sleepercdn.com``."""
_SLEEPER_SITE = "https://sleepercdn.com/"
ESPN_PICTURE = re.compile(
    rf"https://(?:g\.espncdn\.com/lm-static/logo-packs|a\.espncdn\.com/i)/{_FOLDERS}{_FILE}"
)
MAX_ADDRESS = 200


def espn_picture(value: object) -> str | None:
    """An ESPN team's ``logo`` when it is on ESPN's own picture servers, else ``None``."""
    if not isinstance(value, str) or len(value) > MAX_ADDRESS:
        return None
    return value if ESPN_PICTURE.fullmatch(value) else None


def _upload(value: object) -> str | None:
    """A team picture's address (Sleeper keeps the whole of it) as ``uploads/<file>``."""
    if not isinstance(value, str) or len(value) > MAX_ADDRESS:
        return None
    if not value.startswith(_SLEEPER_SITE):
        return None
    path = value.removeprefix(_SLEEPER_SITE)
    return path if SLEEPER_UPLOAD.fullmatch(path) else None


def _picture_id(value: object) -> str | None:
    return value if isinstance(value, str) and SLEEPER_ID.fullmatch(value) else None


def sleeper_pictures(rosters: object, users: object) -> Mapping[str, str]:
    """Each roster's picture, by roster number: the one set for the team, else its
    manager's own. Rosters without a usable one are left out."""
    by_user: dict[str, str] = {}
    for user in users if isinstance(users, list) else []:
        entry = obj(user)
        picture = _upload(obj(entry.get("metadata")).get("avatar")) or _picture_id(
            entry.get("avatar")
        )
        user_id = entry.get("user_id")
        if picture is not None and isinstance(user_id, str):
            by_user[user_id] = picture
    pictures: dict[str, str] = {}
    for roster in rosters if isinstance(rosters, list) else []:
        entry = obj(roster)
        number, owner = entry.get("roster_id"), entry.get("owner_id")
        if isinstance(number, int) and isinstance(owner, str) and owner in by_user:
            pictures[str(number)] = by_user[owner]
    return pictures
