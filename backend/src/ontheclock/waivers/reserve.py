"""When a player on injured reserve comes back (issue #679): the chance he plays a later
week, from how many games he has missed and what he hurt.

A logistic fit on reserve weeks of quarterbacks, backs, receivers and tight ends with
40% or more of their team's offensive snaps, 2022-2024 nflverse rosters, injury reports
and snap counts (``ontheclock backtest reserve-fit`` prints the constants; docs/WAIVERS.md,
"Coming back from injury"). It gave better odds on 2025 and 2026 than one table for
everyone, and no points in the waiver backtest.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping

GAMES_BUCKETS: tuple[tuple[str, int, int], ...] = (
    ("1", 1, 1),
    ("2", 2, 2),
    ("4", 4, 4),
    ("5_6", 5, 6),
    ("7_8", 7, 8),
    ("9_up", 9, 99),
)
"""Games missed in a row, the current one included; 3 is the base."""
SOON = 2
"""Weeks ahead for which each games-missed bucket has a term of its own as well."""
AHEAD_CAP = 8
SOFT_TISSUE = frozenset({"hamstring", "calf", "groin", "quadricep", "quadriceps", "quad"})
KNEE = frozenset({"knee", "achilles", "pectoral", "shoulder"})
"""Everything in neither group, ``Undisclosed`` included, is the base."""
SEASON_ENDING = ("knee - acl", "achilles")
"""Sleeper's words for injuries taken to end the season (lower case, start of the text).
A judgement, not measured: the NFL's injury reports only say "Knee"."""

WEIGHTS: Mapping[str, float] = {
    "ahead_1": -3.322,
    "ahead_2": -2.409,
    "ahead_3": -1.550,
    "ahead_4": -1.106,
    "ahead_5": -0.779,
    "ahead_6": -0.605,
    "ahead_7": -0.472,
    "ahead_8": -0.223,
    "missed_1": -0.486,
    "missed_1_soon": -1.072,
    "missed_2": -0.270,
    "missed_2_soon": -1.549,
    "missed_4": 0.245,
    "missed_4_soon": 0.872,
    "missed_5_6": -0.033,
    "missed_5_6_soon": 0.692,
    "missed_7_8": -0.443,
    "missed_7_8_soon": 0.856,
    "missed_9_up": -0.877,
    "missed_9_up_soon": 0.896,
    "soft": 1.668,
    "knee": 0.311,
}


def group(body_part: str | None) -> str:
    """``soft``, ``knee`` or ``other``, by the first word of the injury."""
    words = re.split(r"[ ,/]", (body_part or "").strip().lower())
    if words[0] in SOFT_TISSUE:
        return "soft"
    return "knee" if words[0] in KNEE else "other"


def season_over(body_part: str | None) -> bool:
    return (body_part or "").strip().lower().startswith(SEASON_ENDING)


def features(ahead: int, games: int, body: str) -> dict[str, float]:
    """``ahead``: weeks after this one (1 or more). ``games``: games missed in a row,
    this week's included (1 or more). ``body``: a :func:`group`."""
    found = {f"ahead_{min(ahead, AHEAD_CAP)}": 1.0}
    for name, low, high in GAMES_BUCKETS:
        if low <= games <= high:
            found[f"missed_{name}"] = 1.0
            if ahead <= SOON:
                found[f"missed_{name}_soon"] = 1.0
    if body != "other":
        found[body] = 1.0
    return found


def return_chance(body_part: str | None, ahead: int, missed: int) -> float:
    """Chance a player on reserve who doesn't play this week plays ``ahead`` weeks
    later. ``missed``: team games in a row he had missed before this week (0 or more)."""
    if season_over(body_part):
        return 0.0
    found = features(max(1, ahead), max(0, missed) + 1, group(body_part))
    x = sum(WEIGHTS[name] * value for name, value in found.items())
    return 1.0 / (1.0 + math.exp(-x))
