"""The compiled loop of the pick simulation (see :mod:`ontheclock.prediction.pickkernel`).

This module imports numba, so import it only where the kernel is wanted: the server
loads it with the whole-draft planner, and a server without the planner (or without
numba) never does. Compiled code is cached in ``NUMBA_CACHE_DIR`` (built into the
image), like the planner's.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from numba import njit


@njit(cache=True, nogil=True)
def pick(
    au: Any,
    cross: Any,
    gu: Any,
    groups: Any,
    allowed: Any,
    auto: Any,
    order: Any,
    table: Any,
    arch: Any,
    stack: Any,
    learned: Any,
    ln: Any,
    choice: Any,
) -> None:
    """For each run, the player with the highest utility among the allowed ones.

    The utility is added up in float32 in the order the numpy version adds it: the
    value part (plus the cross part), the position part, the rank part, the stack part,
    minus the noise. No ``fastmath``, so every sum is the same as numpy's.
    ``cross`` and ``stack`` are (0, 0) when they add nothing."""
    runs, size = allowed.shape
    rk = np.empty(size, np.int64)
    v = np.empty(size, np.float32)
    has_stack = stack.shape[0] > 0
    has_cross = cross.shape[0] > 0
    for r in range(runs):
        a = arch[r]
        c = 0
        if auto[r]:
            for j in range(size):
                p = order[j]
                c += allowed[r, p]
                rk[p] = c
        else:
            for p in range(size):
                c += allowed[r, p]
                rk[p] = c
        base = au[a]
        ranked = table[a]
        g = gu[r]
        if has_cross:
            for p in range(size):
                v[p] = (base[p] + cross[r, p]) + g[groups[p]]
        else:
            for p in range(size):
                v[p] = base[p] + g[groups[p]]
        for p in range(size):
            v[p] = v[p] + ranked[rk[p]]
        if has_stack and learned[r]:
            for p in range(size):
                v[p] = v[p] + stack[r, p]
        best = np.float32(-np.inf)
        at = 0
        for p in range(size):
            if allowed[r, p]:
                x = v[p] - ln[r, p]
                if x > best:
                    best = x
                    at = p
        choice[r] = at
