"""Which player an ESPN number is, both ways. Sleeper's list notes an ESPN number for about
one player in four (no Ja'Marr Chase, no Bijan Robinson), so nflverse's rosters, as kept for
the injury history, fill in for it: by id only. Whoever is newer than those is found by name
in the league's own read, where one is at hand."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.league_owners import EspnMatcher
from ontheclock.time_out import history
from ontheclock.waivers.espn import EspnWaiverSnapshot


def sleeper_id_of(number: str) -> str | None:
    """Sleeper's id for an ESPN number, by nflverse's rosters."""
    held = history.held(history.FILE)
    return None if held is None else held.espn.get(number)


@lru_cache(maxsize=1)
def _numbers(path: Path) -> dict[str, int]:
    held = history.held(path)
    return {} if held is None else {who: int(number) for number, who in held.espn.items()}


def held_number(sleeper_id: str) -> int | None:
    """ESPN's number for a Sleeper id, by nflverse's rosters."""
    return _numbers(history.FILE).get(sleeper_id)


def espn_number(player: SleeperPlayer) -> int | None:
    """ESPN's number for a player of Sleeper's list: Sleeper's own note first."""
    return player.espn_id or held_number(player.player_id)


def player_of(index: SleeperIndex, number: str) -> SleeperPlayer | None:
    """The player of an ESPN number: Sleeper's own note first."""
    if not number.isdecimal():
        return None
    if (found := index.by_espn_id(int(number))) is not None:
        return found
    key = sleeper_id_of(number)
    other = None if key is None else index.players.get(key)
    # One Sleeper gives another ESPN number is somebody else.
    return other if other is not None and other.espn_id is None else None


def number_of(
    snapshot: EspnWaiverSnapshot | None, index: SleeperIndex | None, sleeper_id: str
) -> int | None:
    """The league's own number for the player Sleeper knows as ``sleeper_id``; ``None``
    where nobody in it is surely him."""
    held = held_number(sleeper_id)
    if snapshot is None or any(p.id == held for p in snapshot.players):
        return held
    if index is not None:
        matcher = EspnMatcher(snapshot, index)
        for player in snapshot.players:
            if matcher.sleeper_id(player.id) == sleeper_id:
                return player.id
    return held
