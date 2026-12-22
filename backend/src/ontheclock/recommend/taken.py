"""Who is gone from the board, as the projections name players."""

from __future__ import annotations

from collections.abc import Mapping, Set

from ontheclock.domain.models import PlayerRef
from ontheclock.domain.nfl import name_key
from ontheclock.engine import DraftEngine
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


def projected(
    player: PlayerRef, everyone: Mapping[str, Adjusted], taken: Set[str]
) -> Adjusted | None:
    """The projection of a drafted ESPN player with no Sleeper match, found by name and
    position, so that a team that has him counts him for what he is. ``None`` when
    nobody or more than one player fits, and for any other source's key. ``taken`` are
    the keys drafted under their own ids."""
    if not player.player_key.startswith("espn:"):
        return None
    found = _namesakes(player, _by_name(everyone, taken), everyone)
    return everyone[found[0]] if len(found) == 1 else None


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
