"""Who an ESPN keeper league has kept before its draft, from the upload already kept.

Sleeper's rule (:func:`ontheclock.api.waivers._kept`), as far as ESPN's read can follow it: a
team that holds no more than the league lets it keep has kept those players; a team that
holds more still lists last season's, so the keepers aren't set. What ESPN really sends for
a keeper league before its draft has not been seen (issue #1635), so anything that doesn't
fit says nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

from ontheclock.adapters.espn.mapping import POSITIONS, defense_team, nfl_team
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.domain.models import DomainModel
from ontheclock.waivers.espn import EspnSnapshotPlayer, EspnWaiverSnapshot
from ontheclock.waivers.espn_news import sleeper_id

MAX_KEPT_EACH = 40
"""More than any league's keeper count: above it the setting is not believed."""


class MyPlayer(DomainModel):
    """One of the person's own players, to fill in the Keepers page with."""

    player_id: str
    name: str
    position: str | None = None
    team: str | None = None


@dataclass(frozen=True)
class Held:
    """What each team holds, and the person's own team among them."""

    most: int
    teams: tuple[tuple[EspnSnapshotPlayer, ...], ...]
    mine: tuple[EspnSnapshotPlayer, ...]


@dataclass(frozen=True)
class Kept:
    kept: list[str] | None
    unset: bool
    mine: list[MyPlayer]


def held_of(snapshot: EspnWaiverSnapshot, keepers: int | None) -> Held | None:
    """``None``: not a league that keeps players, or one the numbers don't fit. The caller
    asks only about a league that has not drafted."""
    if keepers is None or not 0 < keepers <= MAX_KEPT_EACH:
        return None
    players = {player.id: player for player in snapshot.players}
    teams = {
        team.id: tuple(players[i] for i in team.players if i in players) for team in snapshot.teams
    }
    if any(len(teams[t.id]) != len(t.players) for t in snapshot.teams) or not any(teams.values()):
        return None
    return Held(keepers, tuple(teams.values()), teams.get(snapshot.team_id, ()))


def _matched(player: EspnSnapshotPlayer, index: SleeperIndex) -> MyPlayer | None:
    defense = defense_team(player.id)
    player_id = defense if defense is not None else sleeper_id(player, index)
    if player_id is None:
        return None
    position = POSITIONS.get(player.default_position_id)
    return MyPlayer(
        player_id=player_id,
        name=player.full_name,
        position=None if position is None else position.value,
        team=defense or nfl_team(player.pro_team_id),
    )


def kept_of(held: Held, index: SleeperIndex) -> Kept:
    mine = [found for p in held.mine if (found := _matched(p, index)) is not None]
    if any(len(team) > held.most for team in held.teams):
        return Kept(None, True, mine)
    found_ids = (_matched(p, index) for team in held.teams for p in team)
    return Kept(sorted({p.player_id for p in found_ids if p is not None}), False, mine)
