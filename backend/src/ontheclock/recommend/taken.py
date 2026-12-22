"""Who is gone from the board, as the projections name players."""

from __future__ import annotations

from collections.abc import Mapping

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
    named: dict[tuple[str, object], list[str]] = {}
    for key, one in everyone.items():
        if key not in taken and one.baseline.name:
            who = (name_key(one.baseline.name), one.baseline.position)
            named.setdefault(who, []).append(key)
    for player in unmatched:
        found = named.get((name_key(player.name), player.position), [])
        if len(found) > 1:
            found = [k for k in found if everyone[k].baseline.nfl_team == player.nfl_team] or found
        taken.update(found)
    return taken
