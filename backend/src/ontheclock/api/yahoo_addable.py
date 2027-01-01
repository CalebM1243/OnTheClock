"""Who of the suggested players can be added now in a Yahoo league, and who needs a claim
(docs/YAHOO_SEASON.md, "Free now or on waivers").

Yahoo's settings don't say enough to work it out as for a Sleeper league, but Yahoo says it
of each player. So once the advice is made, one call asks about the players in it, and only
the tags are filled in: no player, order or number of the advice changes. When the call
fails or is slow the answer goes out as it was.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import TypeVar

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.yahoo.season_client import YahooLeagueClient
from ontheclock.api.waivers import AddState, WaiverAdvice, WaiverMove, WaiverStream

log = logging.getLogger(__name__)

WAIT_SECONDS = 3.0
"""How long the Waivers page waits for the tags."""
SAID: Mapping[str, AddState] = {"freeagents": "now", "waivers": "claim"}
"""Yahoo moves a player to waivers itself when his game starts (in a league with weekly
waivers), so its word holds during games too."""

Claimed = TypeVar("Claimed", WaiverMove, WaiverStream)


def suggested(advice: WaiverAdvice) -> list[str]:
    """The free players the answer names, the moves first."""
    named = [m.add for m in advice.moves]
    named += [s.add for s in advice.streams]
    named += [a.replacement.add for a in advice.alerts if a.replacement is not None]
    named += [t.player for t in advice.trending]
    return list(dict.fromkeys(p.player_id for p in named))


async def with_tags(
    advice: WaiverAdvice, client: YahooLeagueClient, league_id: str
) -> WaiverAdvice:
    players = suggested(advice)
    if not players:
        return advice
    try:
        async with asyncio.timeout(WAIT_SECONDS):
            said = await client.ownership(league_id, players)
    except (AdapterError, TimeoutError) as exc:
        log.info("Yahoo waivers without add-now tags (%s)", type(exc).__name__)
        return advice
    return tagged(advice, {p: SAID[word] for p, word in said.items() if word in SAID})


def tagged(advice: WaiverAdvice, states: Mapping[str, AddState]) -> WaiverAdvice:
    """``advice`` with these players' tags. The others keep what they had."""

    def told(entry: Claimed) -> Claimed:
        state = states.get(entry.add.player_id)
        if state is None:
            return entry
        # Someone who can be added at once needs no bid.
        bid = None if state == "now" else entry.bid
        return entry.model_copy(update={"addable": state, "bid": bid})

    return advice.model_copy(
        update={
            "moves": [told(m) for m in advice.moves],
            "streams": [told(s) for s in advice.streams],
            "alerts": [
                a
                if a.replacement is None
                else a.model_copy(update={"replacement": told(a.replacement)})
                for a in advice.alerts
            ],
            "trending": [
                t.model_copy(update={"addable": states.get(t.player.player_id, t.addable)})
                for t in advice.trending
            ],
        }
    )
