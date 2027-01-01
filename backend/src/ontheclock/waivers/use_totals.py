"""What each player was given to do over some weeks, for All players (issue #2080): sums
of the weekly stats rows the player view reads, taken game by game through
:func:`~ontheclock.waivers.usage_line.usage_weeks` so the two pages agree. Pure.

As there, what no row says stays ``None``: it is never counted as 0."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, fields
from typing import Protocol

from ontheclock.domain.enums import Position
from ontheclock.waivers.usage_line import usage_weeks


class StatRow(Protocol):
    """One player's row of one week, as the weekly store keeps it."""

    @property
    def player_id(self) -> str: ...
    @property
    def keys(self) -> Sequence[str]: ...
    @property
    def values(self) -> Sequence[float]: ...


@dataclass(frozen=True)
class Use:
    """Sums over the games he got into. A quarterback has no ``snaps``, ``targets``,
    ``near_goal`` or ``catches``; only he has ``passes`` and what follows it."""

    snaps: int | None = None
    """His snaps over his team's in those games (the club of each week), 0 to 100."""
    touches: int | None = None
    """Carries and catches."""
    targets: int | None = None
    carries: int | None = None
    near_goal: int | None = None
    """Targets and carries inside the 20."""
    catches: int | None = None
    yards: int | None = None
    """Rushing and receiving."""
    touchdowns: int | None = None
    """Rushing and receiving."""
    passes: int | None = None
    pass_yards: int | None = None
    pass_touchdowns: int | None = None
    interceptions: int | None = None


USE_NAMES: tuple[str, ...] = tuple(one.name for one in fields(Use))

_SUMMED: Mapping[str, tuple[str, ...]] = {
    "catches": ("rec",),
    "yards": ("rush_yd", "rec_yd"),
    "touchdowns": ("rush_td", "rec_td"),
}
_PASSING: Mapping[str, tuple[str, ...]] = {
    "pass_yards": ("pass_yd",),
    "pass_touchdowns": ("pass_td",),
    "interceptions": ("pass_int",),
}


def _added(stats: Iterable[Mapping[str, float]], names: tuple[str, ...]) -> int | None:
    """Yards can be below nothing, so only what isn't a number is left out."""
    found = [
        value
        for line in stats
        for name in names
        if (value := line.get(name)) is not None and math.isfinite(value)
    ]
    return round(sum(found)) if found else None


def _total(found: Iterable[int | None]) -> int | None:
    known = [value for value in found if value is not None]
    return sum(known) if known else None


def _share(games: Iterable[Mapping[str, float]], counted: set[int], weeks: list[int]) -> int | None:
    his = all_of = 0.0
    for week, line in zip(weeks, games, strict=True):
        if week in counted:
            his += line["off_snp"]
            all_of += line["tm_off_snp"]
    return round(100 * his / all_of) if all_of > 0.0 else None


def use_of(lines: Mapping[int, Mapping[str, float]], position: Position | None) -> Use | None:
    """``lines``: his own stats by week. ``None``: nothing to say (a kicker, a defense, a
    position that isn't rated, or no game on offense)."""
    games = usage_weeks(lines, position)
    if not games:
        return None
    weeks = [one.week for one in games]
    played = [lines[week] for week in weeks]
    passer = position is Position.QB
    found: dict[str, int | None] = {
        "targets": _total(one.targets for one in games),
        "carries": _total(one.carries for one in games),
        "near_goal": _total(one.near_goal for one in games),
        "passes": _total(one.passes for one in games),
        "snaps": _share(played, {one.week for one in games if one.snaps is not None}, weeks),
    }
    for name, stats in _SUMMED.items():
        found[name] = _added(played, stats)
    if passer:
        found["catches"] = None
        for name, stats in _PASSING.items():
            found[name] = _added(played, stats)
    found["touches"] = _total((found["carries"], found["catches"]))
    return Use(**found)


def use_totals(
    weeks: Sequence[Sequence[StatRow]], first: int, positions: Mapping[str, Position | None]
) -> dict[str, Use]:
    """``weeks``: week 1's rows first. ``positions``: who is asked for, and as what. A
    player's first row of a week is the one read, as the player view reads it."""
    lines: dict[str, dict[int, dict[str, float]]] = {}
    for week in range(max(first, 1), len(weeks) + 1):
        for row in weeks[week - 1]:
            if row.player_id in positions:
                lines.setdefault(row.player_id, {}).setdefault(
                    week, dict(zip(row.keys, row.values, strict=True))
                )
    found = {}
    for player_id, his in lines.items():
        use = use_of(his, positions[player_id])
        if use is not None:
            found[player_id] = use
    return found
