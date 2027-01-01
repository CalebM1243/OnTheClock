"""Both clubs of one NFL game, from Sleeper's rows of the week (issue #2198): what each
player did and his points, or before kickoff who is expected to start and what for.

Shown only: no advice reads it. Points are counted as the player view counts a week behind
us (:func:`~ontheclock.adapters.sleeper.projections.result_points`), so the two agree."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import ValidationError

from ontheclock.adapters.sleeper.projections import (
    SleeperStatRow,
    league_points,
    position_of,
    result_points,
)
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import team_code
from ontheclock.waivers.player_games import stat_line

GroupKey = Literal["passing", "rushing", "receiving", "kicking", "defense", "others", "starters"]

ORDER: tuple[GroupKey, ...] = ("passing", "rushing", "receiving", "kicking", "defense", "others")

STARTERS: Mapping[Position, int] = {
    Position.QB: 1,
    Position.RB: 2,
    Position.WR: 3,
    Position.TE: 1,
    Position.K: 1,
    Position.DEF: 1,
}
"""How many of each position are shown before kickoff: a fantasy team's view of a club."""


@dataclass(frozen=True)
class BoxPlayer:
    player_id: str
    name: str
    position: str | None
    line: str | None
    points: float | None


@dataclass(frozen=True)
class BoxGroup:
    key: GroupKey
    players: tuple[BoxPlayer, ...]


def stat_rows(rows: Iterable[Mapping[str, Any]]) -> list[SleeperStatRow]:
    """The rows that can be read; one that can't costs only its own player."""
    found = []
    for row in rows:
        try:
            found.append(SleeperStatRow.model_validate(row))
        except ValidationError:
            continue
    return found


def _name(row: SleeperStatRow) -> str | None:
    player = row.player
    if player is None:
        return None
    name = " ".join(part for part in (player.first_name, player.last_name) if part)
    return name or None


def _club(row: SleeperStatRow) -> str | None:
    """The club he had that week, which a later trade leaves as it was."""
    return team_code(row.team or (row.player.team if row.player else None))


def _player(row: SleeperStatRow, name: str, points: float | None, line: str | None) -> BoxPlayer:
    position = position_of(row)
    return BoxPlayer(
        player_id=row.player_id,
        name=name,
        position=None if position is None else position.value,
        line=line,
        points=None if points is None else round(points, 2),
    )


def _group_of(row: SleeperStatRow) -> GroupKey | None:
    """Where he is listed, once: by what he did most. ``None``: he did nothing to say."""
    stats = row.stats
    if position_of(row) is Position.DEF:
        return "defense" if "pts_allow" in stats else None
    if stats.get("pass_att", 0) > 0:
        return "passing"
    ran = stats.get("rush_att", 0) > 0
    caught = stats.get("rec", 0) > 0 or stats.get("rec_tgt", 0) > 0
    if ran and (not caught or stats.get("rush_yd", 0) >= stats.get("rec_yd", 0)):
        return "rushing"
    if caught:
        return "receiving"
    if stats.get("fga", 0) > 0 or stats.get("xpa", 0) > 0:
        return "kicking"
    return "others" if stats.get("pts_std", 0) != 0 else None


def _ranked(players: Iterable[BoxPlayer]) -> tuple[BoxPlayer, ...]:
    return tuple(sorted(players, key=lambda p: (-(p.points or 0.0), p.name)))


def played(
    rows: Sequence[SleeperStatRow], team: str, table: Mapping[str, float]
) -> tuple[BoxGroup, ...]:
    """One club's players who did something in the game, in groups."""
    groups: dict[GroupKey, list[BoxPlayer]] = {}
    for row in rows:
        name = _name(row)
        if name is None or _club(row) != team or (key := _group_of(row)) is None:
            continue
        line = stat_line(row.stats)
        groups.setdefault(key, []).append(_player(row, name, result_points(row, table), line))
    return tuple(BoxGroup(key, _ranked(groups[key])) for key in ORDER if key in groups)


def expected(
    rows: Sequence[SleeperStatRow], team: str, table: Mapping[str, float]
) -> tuple[BoxGroup, ...]:
    """One club's likely starters by Sleeper's projection of the week."""
    by_position: dict[Position, list[BoxPlayer]] = {}
    for row in rows:
        name, position = _name(row), position_of(row)
        if name is None or position is None or position not in STARTERS or _club(row) != team:
            continue
        points = league_points(row, table)
        if points is None or (points <= 0 and position is not Position.DEF):
            continue
        by_position.setdefault(position, []).append(_player(row, name, points, None))
    starters = tuple(
        player
        for position, most in STARTERS.items()
        for player in _ranked(by_position.get(position, []))[:most]
    )
    return (BoxGroup("starters", starters),) if starters else ()
