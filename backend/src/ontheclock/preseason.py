"""Who played in the preseason and who got the ball (issue #2710), from Sleeper's weekly
stats. Facts only: no number here reaches a ranking, a projection or advice.

Sleeper leaves out what is zero. A man with touches but no snap count played an unknown
number of snaps, not none."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from ontheclock.adapters.sleeper.seasons import obj

WEEKS = (0, 1, 2, 3, 4)
"""0 is the Hall of Fame game; no preseason has run past 4."""
SKILL = ("QB", "RB", "WR", "TE")


@dataclass(frozen=True, slots=True)
class Line:
    """One player's evening."""

    week: int
    day: date
    game_id: str
    player_id: str
    name: str
    position: str
    team: str
    """His club that night, not today's."""
    started: bool
    snaps: int | None
    team_snaps: int | None
    targets: int
    carries: int
    catches: int
    rush_yards: int
    receiving_yards: int
    passes: int
    completions: int
    pass_yards: int
    touchdowns: int


@dataclass(frozen=True, slots=True)
class Week:
    week: int
    lines: tuple[Line, ...]
    clubs: frozenset[str]
    """The clubs whose snaps were counted: only of these can a man be said to have sat."""


def _count(stats: Mapping[str, Any], key: str) -> int:
    value = stats.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return 0
    return round(value) if -1000 < value < 10000 else 0


def _day(value: object) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _line(week: int, row: Mapping[str, Any]) -> Line | None:
    """``None``: a row without the facts a line needs, or a man who did nothing."""
    player, stats = obj(row.get("player")), obj(row.get("stats"))
    day, team, position = _day(row.get("date")), row.get("team"), player.get("position")
    name = f"{player.get('first_name') or ''} {player.get('last_name') or ''}".strip()
    if day is None or not isinstance(team, str) or position not in SKILL or not name:
        return None
    snaps = _count(stats, "off_snp")
    targets, carries = _count(stats, "rec_tgt"), _count(stats, "rush_att")
    passes = _count(stats, "pass_att")
    if not (snaps or targets or carries or passes):
        return None
    return Line(
        week=week,
        day=day,
        game_id=str(row.get("game_id") or "")[:32],
        player_id=str(row.get("player_id") or "")[:32],
        name=name[:80],
        position=position,
        team=team[:4],
        started=_count(stats, "gs") > 0,
        snaps=snaps or None,
        team_snaps=_count(stats, "tm_off_snp") or None,
        targets=targets,
        carries=carries,
        catches=_count(stats, "rec"),
        rush_yards=_count(stats, "rush_yd"),
        receiving_yards=_count(stats, "rec_yd"),
        passes=passes,
        completions=_count(stats, "pass_cmp"),
        pass_yards=_count(stats, "pass_yd"),
        touchdowns=_count(stats, "rush_td") + _count(stats, "rec_td"),
    )


def parse(week: int, raw: object) -> Week:
    rows = [obj(row) for row in raw] if isinstance(raw, list) else []
    lines = tuple(line for row in rows if (line := _line(week, row)) is not None)
    return Week(week, lines, frozenset(line.team for line in lines if line.snaps is not None))
