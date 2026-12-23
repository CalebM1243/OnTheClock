"""Who each simulated run picks, given every part of the utilities.

The pick simulation's hot step. :func:`choose` adds up a run's utility for every player
(value, position, rank, stack, minus noise) and takes the best allowed one. Two
versions, equal pick for pick:

* a compiled loop (numba, :mod:`ontheclock.prediction._pickloop`), used once
  :func:`enable` has loaded it. The server does that with the whole-draft planner's own
  warm-up, so numba is imported only where the planner runs;
* plain numpy, with the same sums in the same order.

Both add in float32 in the order the model always did, so the reports do not change.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.state import ranks_among

EMPTY = np.empty((0, 0), np.float32)
"""Stand-in for a part that adds nothing (no cross weights, no stacks)."""

_loop: Callable[..., None] | None = None


def enable() -> bool:
    """Load the compiled loop (compiling it, or reading the cache, on a tiny made-up
    call). True if the compiled code came from the cache. Raises if numba is missing."""
    global _loop
    from ontheclock.prediction import _pickloop

    runs, size = 2, 5
    choice = np.empty(runs, np.int64)
    _pickloop.pick(
        np.zeros((2, size), np.float32),
        EMPTY,
        np.zeros((runs, 3), np.float32),
        np.zeros(size, np.int64),
        np.ones((runs, size), np.bool_),
        np.zeros(runs, np.bool_),
        np.arange(size, dtype=np.int64),
        np.zeros((2, size + 1), np.float32),
        np.zeros(runs, np.int64),
        EMPTY,
        np.zeros(runs, np.bool_),
        np.zeros((runs, size), np.float32),
        choice,
    )
    _loop = _pickloop.pick
    return sum(_pickloop.pick.stats.cache_hits.values()) > 0


def disable() -> None:
    """Back to numpy (for tests)."""
    global _loop
    _loop = None


def enabled() -> bool:
    return _loop is not None


def choose(
    values: NDArray[np.float32],
    cross: NDArray[np.float32],
    position: NDArray[np.float32],
    groups: NDArray[np.int64],
    allowed: NDArray[np.bool_],
    auto: NDArray[np.bool_],
    order: NDArray[np.int64],
    table: NDArray[np.float32],
    arch: NDArray[np.int64],
    stack: NDArray[np.float32],
    learned: NDArray[np.bool_],
    noise: NDArray[np.float32],
    *,
    compiled: bool | None = None,
) -> NDArray[np.int64]:
    """(runs,) the index each run picks (0 for a run with nobody allowed).

    ``values`` (styles, players): the value part per style; ``cross`` (runs, players) or
    :data:`EMPTY`; ``position`` (runs, G); ``groups`` (players,); ``allowed``
    (runs, players); ``auto`` (runs,): runs that rank by ``order``, the room's list;
    ``table`` (styles, players + 1): the rank part by rank; ``arch`` (runs,): each run's
    style; ``stack`` (runs, players) or :data:`EMPTY`, added where ``learned``;
    ``noise`` (runs, players): the Gumbel noise, already subtracted below. ``compiled``:
    force one version (tests); by default the compiled one if loaded."""
    use = (_loop is not None) if compiled is None else compiled
    if use:
        loop = _loop
        if loop is None:
            raise RuntimeError("the compiled pick loop is not loaded")
        choice = np.empty(allowed.shape[0], np.int64)
        loop(
            np.ascontiguousarray(values),
            np.ascontiguousarray(cross),
            np.ascontiguousarray(position),
            np.ascontiguousarray(groups),
            np.ascontiguousarray(allowed),
            np.ascontiguousarray(auto),
            np.ascontiguousarray(order),
            np.ascontiguousarray(table),
            np.ascontiguousarray(arch),
            np.ascontiguousarray(stack),
            np.ascontiguousarray(learned),
            np.ascontiguousarray(noise),
            choice,
        )
        return choice
    u = np.take(values, arch, axis=0)
    if cross.size:
        u += cross
    u += np.take(position, groups, axis=1)
    ranks = np.cumsum(allowed, axis=1, dtype=np.int64)
    if auto.any():
        ranks[auto] = ranks_among(allowed[auto], order)
    u += table[arch[:, None], ranks]
    if stack.size:
        u += np.where(learned[:, None], stack, np.float32(0.0))
    u -= noise
    u[~allowed] = -np.inf
    return np.asarray(np.argmax(u, axis=1))
