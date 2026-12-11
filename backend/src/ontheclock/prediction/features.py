"""Features for the pick-choice models.

A player's utility for the team on the clock is linear in three blocks of features:

* **static** (players x Fs): depend only on the player and the pick number: value against
  ADP, ADP spread, and position x draft stage. Shared by every simulated run.
* **position** (runs x groups x Fp): depend on the picking team's roster and the recent
  picks, and are the same for every player of a position group: lineup need, saturation,
  the team's streak at the position, picks since it last took one, league-wide runs.
* **rank** (runs x players x Fr): depend only on the player's rank among the players still
  available, by ADP.

``utility = static @ ws + (position @ wp)[group] + rank @ wr``. Keeping the blocks apart
is what makes simulating 10,000 drafts fast: nothing has players x runs x features.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.state import BatchState, DraftSpec, lineup_need
from ontheclock.prediction.universe import G, Universe

Array = NDArray[np.float64]

VALUE_KNOTS = (-1.0, -0.5, 0.0, 0.5, 1.0)
BASE_GROUP = 1
"""RB: the position whose one-hot is dropped (softmax only identifies differences)."""
_NON_BASE = [g for g in range(G) if g != BASE_GROUP]

STATIC_NAMES: tuple[str, ...] = (
    "value",
    *(f"value_hinge_{k:+.1f}" for k in VALUE_KNOTS),
    "log_rel_spread",
    *(f"pos{g}" for g in _NON_BASE),
    *(f"pos{g}_x_progress" for g in range(G)),
    *(f"pos{g}_x_progress2" for g in range(G)),
)
POSITION_NAMES: tuple[str, ...] = (
    "open_dedicated",
    "open_flex",
    *(f"has_starters_g{g}" for g in range(G)),
    *(f"saturation_g{g}" for g in range(G)),
    "streak1",
    "streak2",
    "streak3",
    "streak4",
    "streak5plus",
    "log_picks_since",
    "never_taken",
    *(f"run6_g{g}" for g in range(G)),
    "run12_share",
    "superflex_qb",
    "no_slot",
)
RANK_NAMES: tuple[str, ...] = ("log_rank", "rank1", "rank_le3", "rank_le10", "log_rank_past10")

FS = len(STATIC_NAMES)
FP = len(POSITION_NAMES)
FR = len(RANK_NAMES)
N_FEATURES = FS + FP + FR


@dataclass(frozen=True)
class Weights:
    """Weights of one choice model (or one archetype)."""

    static: Array
    position: Array
    rank: Array

    @classmethod
    def from_vector(cls, theta: Array) -> Weights:
        theta = np.asarray(theta, dtype=np.float64)
        if theta.shape != (N_FEATURES,):
            raise ValueError(f"expected {N_FEATURES} weights, got {theta.shape}")
        return cls(theta[:FS], theta[FS : FS + FP], theta[FS + FP :])

    @classmethod
    def zeros(cls) -> Weights:
        return cls.from_vector(np.zeros(N_FEATURES))

    def vector(self) -> Array:
        return np.concatenate([self.static, self.position, self.rank])


def static_features(universe: Universe, spec: DraftSpec, pick_no: int) -> Array:
    """(players, FS)."""
    expected = universe.expected_pick(spec.teams)
    value = np.clip(np.log(expected / pick_no), -3.0, 3.0)
    spread = universe.spread(spec.teams)
    rel_spread = np.clip(np.log(spread / expected + 1e-3), -5.0, 2.0)
    progress = (pick_no - 1) / max(spec.total_picks - 1, 1)
    onehot = np.eye(G)[universe.group]
    cols: list[Array] = [value[:, None]]
    cols += [np.maximum(value - k, 0.0)[:, None] for k in VALUE_KNOTS]
    cols.append(rel_spread[:, None])
    cols.append(onehot[:, _NON_BASE])
    cols.append(onehot * progress)
    cols.append(onehot * progress * progress)
    return np.concatenate(cols, axis=1)


def position_features(state: BatchState, team: int) -> Array:
    """(runs, G, FP) for ``team``."""
    spec = state.spec
    runs = state.runs
    counts = state.counts[:, team, :]
    need = lineup_need(spec, counts)
    groups = np.arange(G)
    out = np.zeros((runs, G, FP))
    col = 0

    out[:, :, col] = np.minimum(need.open_dedicated, 2) / 2.0
    col += 1
    out[:, :, col] = np.minimum(need.open_flex, 2) / 2.0
    col += 1

    ded = spec.dedicated[None, :]
    has_starters = ((counts >= ded) & (ded > 0)).astype(np.float64)
    out[:, groups, col + groups] = has_starters
    col += G
    saturation = np.minimum(counts / (ded + 1.0), 3.0)
    out[:, groups, col + groups] = saturation
    col += G

    run = np.where(
        state.last_group[:, team, None] == groups[None, :],
        state.run_length[:, team, None],
        0,
    )
    for length in range(1, 5):
        out[:, :, col] = run == length
        col += 1
    out[:, :, col] = run >= 5
    col += 1

    own = state.own_picks[:, team, None]
    last = state.last_pick_of_group[:, team, :]
    never = last < 0
    gap = np.where(never, own + 1, own - last)
    out[:, :, col] = np.log1p(gap)
    col += 1
    out[:, :, col] = never
    col += 1

    made = state.picks_made
    idx6 = [(made - 1 - i) % state.recent.shape[1] for i in range(min(6, made))]
    recent6 = state.recent[:, idx6] if idx6 else np.full((runs, 0), -1)
    run6 = (recent6[:, :, None] == groups[None, None, :]).sum(axis=1)
    out[:, groups, col + groups] = run6
    col += G
    recent12 = state.recent
    out[:, :, col] = (recent12[:, :, None] == groups[None, None, :]).sum(axis=1) / recent12.shape[1]
    col += 1

    out[:, 0, col] = float(spec.superflex)
    col += 1
    no_slot = (need.open_dedicated + need.open_flex == 0) & (need.open_bench[:, None] == 0)
    out[:, :, col] = no_slot
    col += 1
    assert col == FP
    return out


def rank_features(ranks: NDArray[np.int64]) -> Array:
    """(..., players, FR) from ranks among available players."""
    r = np.maximum(ranks, 1).astype(np.float64)
    log_r = np.log(r)
    return np.stack(
        [log_r, r == 1, r <= 3, r <= 10, np.maximum(log_r - np.log(10.0), 0.0)], axis=-1
    ).astype(np.float64)


def logsumexp(a: Array, axis: int = -1, keepdims: bool = False) -> Array:
    """Fast log-sum-exp that tolerates rows of ``-inf`` (returns ``-inf`` for them)."""
    m = np.max(a, axis=axis, keepdims=True)
    m_safe = np.where(np.isfinite(m), m, 0.0)
    with np.errstate(divide="ignore"):
        out = np.log(np.sum(np.exp(a - m_safe), axis=axis, keepdims=True)) + m_safe
    return out if keepdims else np.squeeze(out, axis=axis)


def rank_utility(ranks: NDArray[np.int64], w: Array) -> Array:
    """``rank_features(ranks) @ w`` without materializing the features (the simulator
    calls this on runs x players arrays)."""
    r = np.maximum(ranks, 1).astype(np.float64)
    log_r = np.log(r)
    u = w[0] * log_r + w[4] * np.maximum(log_r - np.log(10.0), 0.0)
    u += w[1] * (r == 1) + w[2] * (r <= 3) + w[3] * (r <= 10)
    return np.asarray(u)


def utilities(
    weights: Weights,
    static: Array,
    position: Array,
    ranks: NDArray[np.int64],
    groups: NDArray[np.int64],
    available: NDArray[np.bool_],
) -> Array:
    """(runs, players) utilities, ``-inf`` for unavailable players."""
    u_static = static @ weights.static  # (P,)
    u_pos = position @ weights.position  # (R, G)
    u_rank = rank_utility(ranks, weights.rank)  # (R, P)
    u = u_static[None, :] + u_pos[:, groups] + u_rank
    return np.where(available, u, -np.inf)
