"""Which team of a Sleeper league is the person's (issue #1316), worked out for each ask:
the reports the pages share are cached for everyone, so it is never stored in them."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import Query

from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.team_names import rosters_by_owner

log = logging.getLogger(__name__)

MyUser = Annotated[
    str | None,
    Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username, to find your team"),
]


async def sleeper_my_team(client: SleeperClient, league_id: str, user: str | None) -> int | None:
    """``user``'s team in the league; ``None`` when not named, not in it or not readable:
    a page without "(you)" beats no page."""
    if not user:
        return None
    try:
        user_id = (await client.get_user(user)).user_id
        rosters = await client.get_raw(f"/league/{league_id}/rosters")
    except Exception as exc:
        log.info("a person's team wasn't found (%s)", type(exc).__name__)
        return None
    return rosters_by_owner(rosters).get(user_id)
