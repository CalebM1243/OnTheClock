"""Who has each player in a league, by Sleeper's player id (issue #2262): yours, another
team's, on waivers, free, or not known. One answer for every page that marks players.

"Free" is only said when it is sure. A Sleeper league's rosters say it outright. An ESPN
league is the extension's kept read, its players matched to Sleeper's by ESPN's number,
else by name and position with one hit on both sides; a read older than a day, or a
player who can't be matched, is not known. A platform without either (Yahoo) is
:data:`UNKNOWN`."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from ontheclock.adapters.espn.mapping import POSITIONS, defense_team, nfl_team
from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.adapters.sleeper.team_names import team_names_of
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import name_key
from ontheclock.waivers.elimination import elimination_state
from ontheclock.waivers.espn import EspnSnapshotPlayer, EspnWaiverSnapshot
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.swap_espn import team_names

Status = Literal["yours", "taken", "waivers", "free"]

MAX_AGE = timedelta(days=1)
"""An ESPN read older than this says nothing: players have moved since."""


@dataclass(frozen=True)
class Mark:
    status: Status
    team: str | None = None
    """The team that has him; only with ``taken``."""


_CLUBS = frozenset(club for number in range(1, 35) if (club := nfl_team(number)))
"""A team defense's Sleeper id is its club."""

YOURS = Mark("yours")
FREE = Mark("free")
ON_WAIVERS = Mark("waivers")


def _nobody(_: str) -> Mark | None:
    return None


@dataclass(frozen=True)
class Owners:
    held: Mapping[str, Mark] = field(default_factory=dict)
    """Everyone known to be on a team, or (on waivers) known not to be free yet."""
    unheld: Callable[[str], Mark | None] = _nobody
    """What a player who is not in ``held`` is."""
    known: bool = False
    """``False``: nothing can be said of anyone."""
    read_at: datetime | None = None
    """When an ESPN league was read; ``None`` for Sleeper, read now."""

    def of(self, player_id: str) -> Mark | None:
        """``None``: not known. Say nothing, and never "free"."""
        return self.held.get(player_id) or self.unheld(player_id)


UNKNOWN = Owners()


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def sleeper_owners(rosters: object, users: object, user_id: str | None) -> Owners:
    """A Sleeper league's rosters (``/league/{id}/rosters``). Without any, not known."""
    found = [r for r in _list(rosters) if isinstance(r, dict)]
    if not found:
        return UNKNOWN
    names = team_names_of(users, found)
    held: dict[str, Mark] = {}
    for roster in found:
        managers = [roster.get("owner_id"), *_list(roster.get("co_owners"))]
        number = roster.get("roster_id")
        if user_id is not None and user_id in (str(m) for m in managers if m is not None):
            mark = YOURS
        else:
            label = names.get(number) if type(number) is int else None
            mark = Mark("taken", label or f"Team {number}")
        for key in ("players", "reserve", "taxi"):
            held.update((p, mark) for p in _list(roster.get(key)) if isinstance(p, str))
    return Owners(held=held, unheld=lambda _: FREE, known=True)


_Named = tuple[str, Position]


def _named(player: EspnSnapshotPlayer) -> _Named | None:
    position = POSITIONS.get(player.default_position_id)
    if position is None or not player.full_name:
        return None
    return name_key(player.full_name), position


class EspnMatcher:
    """ESPN's players of one read as Sleeper ids."""

    def __init__(self, snapshot: EspnWaiverSnapshot, index: SleeperIndex) -> None:
        self.index = index
        self.players = {p.id: p for p in snapshot.players}
        self.names = Counter(named for p in snapshot.players if (named := _named(p)))

    def sleeper_id(self, espn_id: int) -> str | None:
        if espn_id < 0:
            return defense_team(espn_id)
        if (found := self.index.by_espn_id(espn_id)) is not None:
            return found.player_id
        player = self.players.get(espn_id)
        named = None if player is None else _named(player)
        if player is None or named is None or self.names[named] > 1:
            return None
        other = self.index.by_name(player.full_name, named[1], None)
        # One Sleeper gives another ESPN number is somebody else of that name.
        if other is None or other.espn_id not in (None, espn_id):
            return None
        return other.player_id


def _surely_unheld(player: SleeperPlayer, index: SleeperIndex, nameless: set[str]) -> bool:
    """Whether a player no roster was matched to would have been matched, had he been on
    one: a defense, or a man with an ESPN number of his own."""
    if name_key(player.name) in nameless:
        return False
    if player.position is Position.DEF:
        return True
    return player.espn_id is not None and index.by_espn_id(player.espn_id) is player


def espn_owners(kept: Kept | None, index: SleeperIndex | None, now: datetime) -> Owners:
    """The extension's kept read of an ESPN league. ``index``: Sleeper's players
    (``None``: not to be had, so nothing is known)."""
    if kept is None or kept.snapshot is None or index is None or now - kept.read_at > MAX_AGE:
        return UNKNOWN
    snapshot = kept.snapshot
    matcher = EspnMatcher(snapshot, index)
    state = elimination_state(snapshot)
    out = {} if state is None else state.out
    names = team_names(kept)
    held: dict[str, Mark] = {}
    rostered: set[int] = set()
    nameless: set[str] = set()
    """The names of rostered players with no match: one of them could be anyone so named."""
    for team in snapshot.teams:
        if team.id in out:  # a knocked out team's players are free
            continue
        label = names.get(team.id) or f"Team {team.id}"
        mark = YOURS if team.id == snapshot.team_id else Mark("taken", label)
        rostered.update(team.players)
        for espn_id in team.players:
            found = matcher.sleeper_id(espn_id)
            if found is not None:
                held[found] = mark
            elif (player := matcher.players.get(espn_id)) is not None:
                nameless.add(name_key(player.full_name))
    listed: set[str] = set()
    for player in snapshot.players:
        found = None if player.id in rostered else matcher.sleeper_id(player.id)
        if found is None or found in held:
            continue
        if player.status == "WAIVERS":
            held[found] = ON_WAIVERS
        else:
            listed.add(found)

    def unheld(player_id: str) -> Mark | None:
        if player_id in listed:
            return FREE
        player = index.players.get(player_id)
        if player is not None:
            return FREE if _surely_unheld(player, index, nameless) else None
        # A defense Sleeper's list doesn't have is still its club's.
        return FREE if player_id in _CLUBS else None

    return Owners(held=held, unheld=unheld, known=True, read_at=kept.read_at)
