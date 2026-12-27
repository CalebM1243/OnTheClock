"""Each player's place on his club's depth chart, from Sleeper's player list, for the
player view. Kept apart from the list's index (:mod:`ontheclock.adapters.espn.players`),
which the matching reads and which stays as it is. Not saved: a restart reads the list
again at once."""

from __future__ import annotations

from collections.abc import Mapping

MAX_DEPTH = 9
"""Places worth telling; a higher number is not a place anyone means."""

Depth = tuple[str, int]
"""His spot in Sleeper's letters (``RB``, ``LWR``, ``SWR``) and his place at it, 1 for the
starter."""


def depth_chart(payload: object) -> dict[str, Depth]:
    """From Sleeper's ``/players/nfl`` body: player id -> spot and place, for the players
    it gives both for. Anything odd is skipped."""
    found: dict[str, Depth] = {}
    if not isinstance(payload, Mapping):
        return found
    for key, entry in payload.items():
        if not isinstance(key, str) or not isinstance(entry, Mapping):
            continue
        spot, order = entry.get("depth_chart_position"), entry.get("depth_chart_order")
        if isinstance(order, str) and order.isdecimal():
            order = int(order)
        if not isinstance(spot, str) or not spot.strip().isalpha() or len(spot.strip()) > 4:
            continue
        if isinstance(order, bool) or not isinstance(order, int) or not 1 <= order <= MAX_DEPTH:
            continue
        found[key[:32]] = (spot.strip().upper(), order)
    return found
