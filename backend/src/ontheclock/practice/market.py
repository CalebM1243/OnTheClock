"""The practice room's own market: how far this draft's room strays from the ADP table.

Real leagues don't draft exactly to the public ADP: a room overrates some players and
sleeps on others, the same way at every seat. If the computer seats drew from the
model's own picture of the room, the person's odds (made by the same model) would fit
far better than they ever do on draft night. So each practice draft shifts every
player's ADP once, by a draw scaled to how widely that player goes in real drafts,
and the computer seats draft from that shifted board. The person's panel still sees
the public table.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.universe import Universe

DEFAULT_SHIFT = 0.25
"""How far a player's ADP moves, in units of the spread of his real picks (his ADP
table ``sd``). Chosen so that the pick model is about as surprised by the practice
seats as by real drafters it has not seen (see docs/PRACTICE.md)."""


def shifted_universe(
    universe: Universe,
    shift: float,
    rng: np.random.Generator,
    draws: NDArray[np.float64] | None = None,
) -> Universe:
    """``universe`` with every player's ADP moved by ``shift`` times his spread times a
    standard normal draw, re-sorted. ``shift`` 0 gives ``universe`` back. The draft
    room's list (``list_order``), if any, is kept: the platform's autopick
    drafts from the platform's list, not the room's taste. ``draws``: the normal draws,
    one per player, instead of ``rng``'s."""
    if shift < 0:
        raise ValueError("shift must be >= 0")
    if shift == 0 or universe.size == 0:
        return universe
    if draws is None:
        draws = rng.standard_normal(universe.size)
    moved = universe.adp + shift * universe.sd * draws
    moved = np.maximum(moved, float(universe.adp.min()))
    order = np.argsort(moved, kind="stable")
    ids = tuple(universe.player_ids[j] for j in order)
    list_order = None
    if universe.list_order is not None:
        new_index = np.empty(universe.size, dtype=np.int64)
        new_index[order] = np.arange(universe.size)
        list_order = new_index[universe.list_order]
    return replace(
        universe,
        player_ids=ids,
        names=tuple(universe.names[j] for j in order),
        group=universe.group[order],
        adp=moved[order],
        sd=universe.sd[order],
        index={pid: i for i, pid in enumerate(ids)},
        nfl_teams=tuple(universe.nfl_team(int(j)) for j in order) if universe.nfl_teams else (),
        list_order=list_order,
    )
