"""How a player was used in each game, for the player view (:mod:`ontheclock.api.player`):
his share of the snaps, what was thrown and handed to him, and how often near the goal line.
Read from the weekly stats rows the server already keeps (Sleeper's). Facts only: nothing
here is a forecast or advice, and what a row doesn't say is left out, never counted as 0."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from ontheclock.domain.enums import Position


@dataclass(frozen=True)
class WeekUsage:
    week: int
    snaps: int | None = None
    """His share of the offensive snaps of the team he played for that week, 0 to 100."""
    targets: int | None = None
    carries: int | None = None
    near_goal: int | None = None
    """Targets and carries inside the 20."""
    passes: int | None = None
    """Passes he threw (quarterbacks only)."""


_POSITIONS = (Position.RB, Position.WR, Position.TE)


def _value(stats: Mapping[str, float], name: str) -> float | None:
    value = stats.get(name)
    return value if value is not None and math.isfinite(value) and value >= 0.0 else None


def _count(stats: Mapping[str, float], *names: str) -> int | None:
    """The sum of the fields the row has; ``None`` when it has none of them."""
    found = [value for name in names if (value := _value(stats, name)) is not None]
    return round(sum(found)) if found else None


def _share(stats: Mapping[str, float]) -> int | None:
    his, all_of = _value(stats, "off_snp"), _value(stats, "tm_off_snp")
    if his is None or all_of is None or all_of <= 0.0 or his > all_of:
        return None
    return round(100 * his / all_of)


def _played(stats: Mapping[str, float]) -> bool:
    """Whether he got into the game on offense (an active player who never did has a row)."""
    names = ("off_snp", "rec_tgt", "rush_att", "pass_att")
    return any(stats.get(name, 0.0) > 0.0 for name in names)


def _week(week: int, stats: Mapping[str, float], passer: bool) -> WeekUsage:
    carries = _count(stats, "rush_att")
    if passer:
        return WeekUsage(week, carries=carries, passes=_count(stats, "pass_att"))
    return WeekUsage(
        week,
        snaps=_share(stats),
        targets=_count(stats, "rec_tgt"),
        carries=carries,
        near_goal=_count(stats, "rec_rz_tgt", "rush_rz_att"),
    )


def usage_weeks(
    lines: Mapping[int, Mapping[str, float]], position: Position | None
) -> tuple[WeekUsage, ...]:
    """``lines``: his own stats by week. One entry for each game he got into, week 1 first
    (none for a bye). Nothing for kickers, defenses and positions that aren't rated."""
    passer = position is Position.QB
    if not passer and position not in _POSITIONS:
        return ()
    found = (_week(week, stats, passer) for week, stats in sorted(lines.items()) if _played(stats))
    return tuple(one for one in found if one != WeekUsage(one.week))
