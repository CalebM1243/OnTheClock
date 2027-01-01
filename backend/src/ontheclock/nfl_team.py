"""One NFL team's depth chart, from Sleeper's player list as held: who is where, who is
hurt, and who is behind a starter who is out. No advice and no opinion about who is
better: only what the list says, in its order."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.domain.enums import Position
from ontheclock.sessions.depth_chart import Condition, Depth

MOST = 6
"""Players shown at a position."""

GROUPS: tuple[str, ...] = ("QB", "RB", "WR", "TE", "K")
_SPOTS = {
    "QB": "QB",
    "RB": "RB",
    "LWR": "WR",
    "RWR": "WR",
    "SWR": "WR",
    "WR": "WR",
    "TE": "TE",
    "K": "K",
}
"""Sleeper's spot -> the position shown; the three receiver spots are one. Every other
spot (returners, the line, defense) is left out."""

LOWEST_STARTER = 3
"""The lowest place Sleeper gives a man who is still his spot's starter."""

NOT_PLAYING = frozenset({"out", "ir", "pup", "nfi", "sus", "cov", "dnr", "na", "doubtful"})
"""Injury words of a man who isn't expected to play, in lower case."""


@dataclass(frozen=True, slots=True)
class Spot:
    player_id: str
    name: str
    place: int
    """1 for the first, counted with no gaps."""
    injury: str | None
    body_part: str | None
    next_up: bool
    espn_id: int | None
    yahoo_id: int | None


@dataclass(frozen=True, slots=True)
class Group:
    position: str
    players: tuple[Spot, ...]


def _out(injury: str | None) -> bool:
    return injury is not None and injury.strip().lower() in NOT_PLAYING


_Entry = tuple[int, str, str, SleeperPlayer]
"""His place at his spot, name, spot and record."""


def _starter_out(ordered: list[_Entry], first: Mapping[str, int], hurt: set[str]) -> bool:
    """Whether a spot has lost its starter: everyone listed first at it is out. Sleeper's
    spots are uneven: two men can share first place, and a deep reserve can be the only one
    listed at a receiver spot, so a spot whose first is below ``LOWEST_STARTER`` has none."""
    return any(
        place <= LOWEST_STARTER
        and all(e[3].player_id in hurt for e in ordered if e[2] == spot and e[0] == place)
        for spot, place in first.items()
    )


def _group(position: str, entries: list[_Entry], conditions: Mapping[str, Condition]) -> Group:
    ordered = sorted(entries, key=lambda e: (e[0], e[1], e[3].player_id))
    first: dict[str, int] = {}
    for place, _, spot, _player in ordered:
        first.setdefault(spot, place)
    starters = {e[3].player_id for e in ordered if e[0] == first[e[2]]}
    hurt = {
        e[3].player_id for e in ordered if _out(conditions.get(e[3].player_id, Condition()).injury)
    }
    next_up: str | None = None
    if _starter_out(ordered, first, hurt):
        next_up = next(
            (e[3].player_id for e in ordered if e[3].player_id not in starters | hurt), None
        )
    spots = []
    for place, (_, name, _, player) in enumerate(ordered[:MOST], start=1):
        condition = conditions.get(player.player_id, Condition())
        spots.append(
            Spot(
                player.player_id,
                name,
                place,
                condition.injury,
                condition.body_part,
                player.player_id == next_up,
                player.espn_id,
                player.yahoo_id,
            )
        )
    return Group(position, tuple(spots))


def depth_of(
    team: str,
    players: Mapping[str, SleeperPlayer],
    depth: Mapping[str, Depth],
    conditions: Mapping[str, Condition],
) -> tuple[Group, ...]:
    """``team``'s depth chart by position, in :data:`GROUPS`' order (a position with
    nobody is there, empty); empty when the list has no chart for the team at all."""
    found: dict[str, list[_Entry]] = {group: [] for group in GROUPS}
    for player_id, (spot, place) in depth.items():
        group = _SPOTS.get(spot)
        player = players.get(player_id)
        if group is None or player is None or player.team != team:
            continue
        if conditions.get(player_id, Condition()).practice_squad:
            continue
        found[group].append((place, player.name, spot, player))
    if not any(found.values()):
        return ()
    return tuple(_group(group, found[group], conditions) for group in GROUPS)


def defense_of(team: str, players: Mapping[str, SleeperPlayer]) -> str | None:
    """The id of ``team``'s defense in Sleeper's list, which stands for the whole unit."""
    return next(
        (p.player_id for p in players.values() if p.position is Position.DEF and p.team == team),
        None,
    )
