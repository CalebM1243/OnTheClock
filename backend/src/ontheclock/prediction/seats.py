"""Seats nobody holds: where the belief about them starts.

A platform says before the first pick which seats have no account: an empty team in a
league, the CPU seats of a mock. The platform's autopick drafts most of those from the
first pick to the last. Starting them from the autopick share of *all* seats (a few
percent) wastes the rounds it takes their picks to show it, and those are the rounds
whose availability odds matter most.

So such a seat gets a starting share of its own: one number, the share of empty seats
that are on autopick for the whole draft, fitted from the drafts (some are drafted by
hand by a commissioner, so it is not simply 1). It is the maximum-likelihood share with
the styles held fixed; the styles keep their usual proportions in what is left.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.features import logsumexp

Array = NDArray[np.float64]

MAX_SURPRISE = 50.0
"""Cap (in nats) on how much one pick can count against a component (as for styles)."""
MIN_EMPTY_SEATS = 30
"""Fewer seats without an account than this in the fitting drafts, and no share is
fitted: it would rest on almost nothing."""
SHARE_BOUNDS = (0.01, 0.99)
"""The share is kept inside these, so no seat starts beyond what its picks can undo."""
FIT_ROUNDS = 200
FIT_TOLERANCE = 1e-10


def unit_log_likelihood(log_probs: Array, unit: NDArray[np.int64], n_units: int) -> Array:
    """(n_units, K + 1) log-probability each component gave all of a unit's picks."""
    capped = np.maximum(log_probs, -MAX_SURPRISE)
    out = np.zeros((n_units, log_probs.shape[1]))
    np.add.at(out, unit, capped)
    return out


def fit_empty_seat_share(
    unit_ll: Array, unit_empty: NDArray[np.bool_], log_prior: Array
) -> tuple[float | None, int]:
    """``(share, seats)``: the share of seats without an account that are on autopick
    for the whole draft, as the picks of those seats make most likely, and how many
    such seats there were. ``None`` with fewer than :data:`MIN_EMPTY_SEATS`.

    One number, found by the usual fixed point: each seat's chance of being on
    autopick given the share, then the share as the mean of those (at most
    :data:`FIT_ROUNDS` rounds; every round raises the likelihood)."""
    seats = unit_ll[unit_empty]
    count = int(seats.shape[0])
    if count < MIN_EMPTY_SEATS:
        return None, count
    styles = log_prior[:-1] - logsumexp(log_prior[:-1])
    by_hand = logsumexp(seats[:, :-1] + styles, axis=1)
    # How much likelier the seat's picks are by hand than off the list (capped so the
    # exponential stays finite; past the cap the seat is certain either way).
    odds = np.exp(np.clip(by_hand - seats[:, -1], -700.0, 700.0))
    low, high = SHARE_BOUNDS
    share = float(np.clip(np.exp(log_prior[-1]), low, high))
    for _ in range(FIT_ROUNDS):
        on_autopick = share / (share + (1.0 - share) * odds)
        following = float(np.clip(on_autopick.mean(), low, high))
        done = abs(following - share) < FIT_TOLERANCE
        share = following
        if done:
            break
    return share, count


def unit_priors(
    log_prior: Array, share: float | None, unit_empty: NDArray[np.bool_] | None
) -> Array:
    """Where each unit starts: ``log_prior`` itself when there is no share (or nothing
    is known about the seats), else ``(n_units, K + 1)`` with the seats nobody holds
    at ``share`` for autopick and the styles in their usual proportions."""
    if share is None or unit_empty is None or not unit_empty.any():
        return log_prior
    styles = log_prior[:-1] - logsumexp(log_prior[:-1])
    empty = np.concatenate([styles + np.log1p(-share), [np.log(share)]])
    return np.where(unit_empty[:, None], empty[None, :], log_prior[None, :])


__all__ = [
    "MIN_EMPTY_SEATS",
    "SHARE_BOUNDS",
    "fit_empty_seat_share",
    "unit_log_likelihood",
    "unit_priors",
]
