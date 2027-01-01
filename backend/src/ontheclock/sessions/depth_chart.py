"""Each player's place on his club's depth chart, from Sleeper's player list, for the
player view. Kept apart from the list's index (:mod:`ontheclock.adapters.espn.players`),
which the matching reads and which stays as it is. Not saved: a restart reads the list
again at once."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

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


MAX_WORD = 24
"""The longest injury word or body part kept."""

_LISTS = {
    "injured reserve": "IR",
    "physically unable to perform": "PUP",
    "non football injury": "NFI",
}
"""Sleeper's ``status`` of a man on a list, when it gives no injury word of its own."""


@dataclass(frozen=True, slots=True)
class Condition:
    """Why he may not play, by Sleeper's list, or that he is only on the practice squad."""

    injury: str | None = None
    body_part: str | None = None
    practice_squad: bool = False


def _word(value: object) -> str | None:
    return value.strip()[:MAX_WORD] or None if isinstance(value, str) else None


def condition_chart(payload: object) -> dict[str, Condition]:
    """From Sleeper's ``/players/nfl`` body: player id -> his injury word and body part,
    and whether he is on a practice squad; only the players it says either about."""
    found: dict[str, Condition] = {}
    if not isinstance(payload, Mapping):
        return found
    for key, entry in payload.items():
        if not isinstance(key, str) or not isinstance(entry, Mapping):
            continue
        status = str(entry.get("status") or "").strip().lower()
        injury = _word(entry.get("injury_status")) or _LISTS.get(status)
        practice = status == "practice squad"
        if injury is None and not practice:
            continue
        part = None if injury is None else _word(entry.get("injury_body_part"))
        found[key[:32]] = Condition(injury, part, practice)
    return found
