"""What a club's off-season looks like (#2716): who left, who came, and the share of last
season's targets and carries that went with those who left. Facts only: nothing says who
gets the work. A player's club is the one the list has today, so someone who left and came
back never left, and two moves are one."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.domain.enums import Position

_FANTASY = frozenset({Position.QB, Position.RB, Position.WR, Position.TE, Position.K})

Used = Mapping[tuple[str, str], list[float]]
"""(player id, club) -> [targets, carries] last season."""


@dataclass(frozen=True, slots=True)
class Mover:
    player_id: str
    name: str
    position: str
    other: str | None
    """For a player who left, where to (``None``: not signed); for a new one, where from."""
    target_share: float
    """Of the club he had them at, 0 to 1."""
    carry_share: float


@dataclass(frozen=True, slots=True)
class OffSeason:
    gone: tuple[Mover, ...]
    """The biggest share of the work first."""
    new: tuple[Mover, ...]
    targets_free: float
    carries_free: float


def _part(used: float, total: float) -> float:
    return round(used / total, 3) if total > 0 else 0.0


def _mover(
    player: SleeperPlayer, other: str | None, used: list[float], total: list[float]
) -> Mover:
    position = player.position.value if player.position else ""
    return Mover(
        player.player_id,
        player.name,
        position,
        other,
        _part(used[0], total[0]),
        _part(used[1], total[1]),
    )


def _ordered(movers: list[Mover]) -> tuple[Mover, ...]:
    return tuple(sorted(movers, key=lambda m: (-(m.target_share + m.carry_share), m.name)))


def by_player(used: Used) -> dict[str, dict[str, list[float]]]:
    """Player id -> club -> what he had there."""
    found: dict[str, dict[str, list[float]]] = defaultdict(dict)
    for (player_id, club), had in used.items():
        if had[0] + had[1] > 0:
            found[player_id][club] = had
    return found


def off_season(
    team: str,
    had: Mapping[str, Mapping[str, list[float]]],
    totals: Mapping[str, list[float]],
    players: Mapping[str, SleeperPlayer],
) -> OffSeason:
    """``team``'s comings and goings, from :func:`by_player` and each club's totals. A
    player missing from the list is left out: nothing says where he is."""
    gone: list[Mover] = []
    new: list[Mover] = []
    free = [0.0, 0.0]
    for player_id, clubs in had.items():
        player = players.get(player_id)
        if player is None or player.position not in _FANTASY:
            continue
        here = clubs.get(team)
        if here is not None and player.team != team:
            gone.append(_mover(player, player.team, here, totals[team]))
            free = [free[0] + here[0], free[1] + here[1]]
        elif here is None and player.team == team:
            before, his = max(clubs.items(), key=lambda c: (c[1][0] + c[1][1], c[0]))
            new.append(_mover(player, before, his, totals[before]))
    total = totals.get(team, [0.0, 0.0])
    return OffSeason(
        _ordered(gone), _ordered(new), _part(free[0], total[0]), _part(free[1], total[1])
    )
