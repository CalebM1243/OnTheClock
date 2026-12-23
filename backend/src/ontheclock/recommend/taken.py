"""Who is gone from the board, as the projections name players."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Set

from ontheclock.domain.models import PlayerRef
from ontheclock.domain.nfl import name_key
from ontheclock.engine import DraftEngine, TeamState
from ontheclock.valuation.value import Adjusted


def gone_keys(engine: DraftEngine, everyone: Mapping[str, Adjusted]) -> set[str]:
    """The players of ``everyone`` (by player key) who can't be had: picked or kept.

    An ESPN pick with no Sleeper match has an ``espn:`` key that no projection carries.
    So that he is never suggested, every projected player with his name and position is
    gone too, narrowed to his NFL team when that tells several apart.
    """
    taken = engine.taken_player_keys()
    unmatched = [p.player for p in engine.picks if p.player.player_key.startswith("espn:")]
    if not unmatched:
        return taken
    named = _by_name(everyone, taken)
    for player in unmatched:
        taken.update(_namesakes(player, named, everyone))
    return taken


def found_by_name(
    engine: DraftEngine, teams: Iterable[TeamState], everyone: Mapping[str, Adjusted]
) -> dict[str, Adjusted]:
    """The projections of drafted ESPN players with no Sleeper match, by their ``espn:``
    keys, found by name and position, so that a team that has one counts him for what he
    is. A player is left out when nobody or more than one projection fits him, or
    another unmatched player fits the same one."""
    unmatched = {
        entry.player.player_key: entry.player
        for team in teams
        for entry in team.entries
        if entry.player.player_key.startswith("espn:")
    }
    if not unmatched:
        return {}
    named = _by_name(everyone, engine.taken_player_keys())
    fits = {key: _namesakes(player, named, everyone) for key, player in unmatched.items()}
    claims = Counter(found[0] for found in fits.values() if len(found) == 1)
    return {
        key: everyone[found[0]]
        for key, found in fits.items()
        if len(found) == 1 and claims[found[0]] == 1
    }


_Named = Mapping[tuple[str, object], list[str]]


def _by_name(everyone: Mapping[str, Adjusted], taken: Set[str]) -> _Named:
    named: dict[tuple[str, object], list[str]] = {}
    for key, one in everyone.items():
        if key not in taken and one.baseline.name:
            who = (name_key(one.baseline.name), one.baseline.position)
            named.setdefault(who, []).append(key)
    return named


def _namesakes(player: PlayerRef, named: _Named, everyone: Mapping[str, Adjusted]) -> list[str]:
    """The keys of those with ``player``'s name and position; of his NFL team alone
    when there are several and any of them is on it."""
    found = named.get((name_key(player.name), player.position), [])
    if len(found) > 1:
        found = [k for k in found if everyone[k].baseline.nfl_team == player.nfl_team] or found
    return found
