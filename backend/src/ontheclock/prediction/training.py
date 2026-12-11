"""Turning real drafts into training examples, and fitting the models.

:func:`replay` walks a finished draft pick by pick with a single-run
:class:`~ontheclock.prediction.state.BatchState`, which is the same state the simulator
uses, so training sees exactly the features a live prediction will.

A training example is one real pick: the features of the top ``choice_set`` available
players by ADP and which one was taken. Picks of players outside that set (rare, late
reaches) and keeper picks are not examples, but still update the rosters.

The multinomial logit is fitted by L-BFGS on the exact log-likelihood and gradient, with
a small L2 penalty. Every fit has an iteration cap.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize

from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.prediction.features import (
    FP,
    FR,
    FS,
    N_FEATURES,
    Weights,
    logsumexp,
    position_features,
    rank_features,
    static_features,
)
from ontheclock.prediction.models import AdpNoiseModel
from ontheclock.prediction.state import BatchState, DraftSpec
from ontheclock.prediction.universe import G, Universe, group_of

log = logging.getLogger(__name__)

Array = NDArray[np.float64]


@dataclass(frozen=True)
class ReplayStep:
    pick: CorpusPick
    team: int
    chosen: int
    """Universe index of the player taken, or -1 if outside the universe."""
    state: BatchState
    """State *before* the pick (do not modify; it is advanced after the step)."""


def replay(draft: CorpusDraft, universe: Universe, spec: DraftSpec) -> Iterator[ReplayStep]:
    """Yield every pick of ``draft`` with the state before it, then apply it."""
    state = BatchState(spec, universe.size)
    for pick in draft.picks:
        if pick.pick_no > spec.total_picks:
            break
        team = pick.team - 1
        chosen = universe.index.get(pick.player_id, -1)
        if chosen >= 0 and not state.available[0, chosen]:
            chosen = -1  # drafted twice in the source data; treat as unknown
        yield ReplayStep(pick=pick, team=team, chosen=chosen, state=state)
        state.apply(team, chosen, group_of(pick.position))


@dataclass
class Examples:
    xs: NDArray[np.float32]
    """(N, C, FS) static features of the choice set."""
    xp: NDArray[np.float32]
    """(N, G, FP) position features of the picking team."""
    xr: NDArray[np.float32]
    """(N, C, FR) rank features of the choice set."""
    group: NDArray[np.int64]
    """(N, C) position group of each alternative."""
    valid: NDArray[np.bool_]
    """(N, C) False for padding when fewer than C players were available."""
    y: NDArray[np.int64]
    """(N,) index of the chosen alternative within the choice set."""
    unit: NDArray[np.int64]
    """(N,) which (draft, team) the pick belongs to, for archetype fitting."""
    n_units: int
    group_onehot: NDArray[np.float32] = field(init=False, repr=False)
    """(N, C, G) one-hot of ``group`` (masked by ``valid``), for the gradient."""

    def __post_init__(self) -> None:
        onehot = np.eye(G, dtype=np.float32)[self.group]
        self.group_onehot = onehot * self.valid[..., None]

    @property
    def n(self) -> int:
        return int(self.y.shape[0])

    def subset(self, rows: NDArray[np.bool_]) -> Examples:
        units, inverse = np.unique(self.unit[rows], return_inverse=True)
        return Examples(
            xs=self.xs[rows],
            xp=self.xp[rows],
            xr=self.xr[rows],
            group=self.group[rows],
            valid=self.valid[rows],
            y=self.y[rows],
            unit=inverse.astype(np.int64),
            n_units=len(units),
        )


def build_examples(
    drafts: Iterable[tuple[CorpusDraft, Universe, DraftSpec]],
    *,
    choice_set: int = 50,
    max_examples: int = 60_000,
) -> Examples:
    """Training examples from replayed drafts, at most ``max_examples`` picks."""
    if choice_set < 2:
        raise ValueError("choice_set must be >= 2")
    xs_l: list[NDArray[np.float32]] = []
    xp_l: list[NDArray[np.float32]] = []
    xr_l: list[NDArray[np.float32]] = []
    grp_l: list[NDArray[np.int64]] = []
    val_l: list[NDArray[np.bool_]] = []
    y_l: list[int] = []
    unit_l: list[int] = []
    n_units = 0
    skipped = 0
    for draft, universe, spec in drafts:
        if len(y_l) >= max_examples:
            break
        unit_base = n_units
        n_units += spec.teams
        for step in replay(draft, universe, spec):
            if len(y_l) >= max_examples:
                break
            if step.pick.is_keeper:
                continue
            avail = np.flatnonzero(step.state.available[0])
            if step.chosen < 0 or avail.size < 2:
                skipped += 1
                continue
            alts = avail[:choice_set]
            where = np.flatnonzero(alts == step.chosen)
            if where.size == 0:
                skipped += 1
                continue
            c = alts.size
            xs = np.zeros((choice_set, FS), dtype=np.float32)
            xr = np.zeros((choice_set, FR), dtype=np.float32)
            grp = np.zeros(choice_set, dtype=np.int64)
            valid = np.zeros(choice_set, dtype=bool)
            xs[:c] = static_features(universe, spec, step.pick.pick_no)[alts]
            xr[:c] = rank_features(np.arange(1, c + 1))
            grp[:c] = universe.group[alts]
            valid[:c] = True
            xs_l.append(xs)
            xr_l.append(xr)
            grp_l.append(grp)
            val_l.append(valid)
            xp_l.append(position_features(step.state, step.team)[0].astype(np.float32))
            y_l.append(int(where[0]))
            unit_l.append(unit_base + step.team)
    if not y_l:
        raise ValueError("no usable training picks")
    log.info("built %d examples (%d picks skipped)", len(y_l), skipped)
    unit = np.asarray(unit_l, dtype=np.int64)
    used, inverse = np.unique(unit, return_inverse=True)
    return Examples(
        xs=np.stack(xs_l),
        xp=np.stack(xp_l),
        xr=np.stack(xr_l),
        group=np.stack(grp_l),
        valid=np.stack(val_l),
        y=np.asarray(y_l, dtype=np.int64),
        unit=inverse.astype(np.int64),
        n_units=len(used),
    )


# ------------------------------------------------------------------ logit fitting


def example_log_probs(ex: Examples, weights: Weights, chunk: int = 4096) -> Array:
    """(N, C) log-probabilities of each alternative (``-inf`` for padding)."""
    out = np.empty(ex.valid.shape)
    for start in range(0, ex.n, chunk):
        sl = slice(start, start + chunk)
        u = _utilities(ex, sl, weights)
        out[sl] = u - logsumexp(u, axis=1, keepdims=True)
    return out


def _utilities(ex: Examples, sl: slice, w: Weights) -> Array:
    us = ex.xs[sl] @ w.static.astype(np.float32)
    up = ex.xp[sl] @ w.position.astype(np.float32)  # (n, G)
    ur = ex.xr[sl] @ w.rank.astype(np.float32)
    u = us + np.take_along_axis(up, ex.group[sl], axis=1) + ur
    return np.where(ex.valid[sl], u, np.float32(-np.inf)).astype(np.float64)


def _nll_grad(
    theta: Array, ex: Examples, sample_weight: Array, l2: float, chunk: int
) -> tuple[float, Array]:
    w = Weights.from_vector(theta)
    total_w = float(sample_weight.sum())
    nll = 0.0
    grad = np.zeros(N_FEATURES)
    for start in range(0, ex.n, chunk):
        sl = slice(start, start + chunk)
        u = _utilities(ex, sl, w)
        lse = logsumexp(u, axis=1, keepdims=True)
        logp = u - lse
        rows = np.arange(logp.shape[0])
        y = ex.y[sl]
        sw = sample_weight[sl]
        nll -= float(np.sum(sw * logp[rows, y]))
        p = np.exp(logp)  # padding -> 0
        resid = -p
        resid[rows, y] += 1.0
        resid = (resid * sw[:, None]).astype(np.float32)
        n, c = resid.shape
        flat = resid.reshape(n * c)
        grad[:FS] -= flat @ ex.xs[sl].reshape(n * c, FS)
        grad[FS + FP :] -= flat @ ex.xr[sl].reshape(n * c, FR)
        by_group = np.matmul(resid[:, None, :], ex.group_onehot[sl])[:, 0, :]  # (n, G)
        grad[FS : FS + FP] -= by_group.reshape(n * G) @ ex.xp[sl].reshape(n * G, FP)
    nll /= total_w
    grad /= total_w
    nll += 0.5 * l2 * float(theta @ theta)
    grad += l2 * theta
    return nll, grad


def fit_logit(
    ex: Examples,
    *,
    sample_weight: Array | None = None,
    init: Weights | None = None,
    l2: float = 1e-3,
    max_iter: int = 300,
    chunk: int = 4096,
) -> Weights:
    """Maximum-likelihood weights (L2-penalized) for the multinomial logit."""
    sw = np.ones(ex.n) if sample_weight is None else np.asarray(sample_weight, dtype=np.float64)
    if sw.shape != (ex.n,) or np.any(sw < 0) or sw.sum() <= 0:
        raise ValueError("sample_weight must be non-negative with a positive sum")
    theta0 = (init or Weights.zeros()).vector()
    result = minimize(
        _nll_grad,
        theta0,
        args=(ex, sw, l2, chunk),
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": max_iter},
    )
    if not result.success:
        log.info("logit fit stopped: %s", result.message)
    return Weights.from_vector(np.asarray(result.x))


def mean_log_likelihood(ex: Examples, weights: Weights) -> float:
    lp = example_log_probs(ex, weights)
    return float(np.mean(lp[np.arange(ex.n), ex.y]))


# --------------------------------------------------------------- baseline fitting


def fit_adp_noise(
    steps: Iterable[tuple[Universe, ReplayStep]],
    *,
    scales: tuple[float, ...] = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0),
    max_picks: int = 600,
) -> AdpNoiseModel:
    """Pick the spread multiplier with the best log-likelihood on (a sample of) picks."""
    sample: list[tuple[Universe, BatchState, int]] = []
    for universe, step in steps:
        if len(sample) >= max_picks:
            break
        if step.chosen >= 0 and not step.pick.is_keeper:
            sample.append((universe, step.state.copy(), step.chosen))
    if not sample:
        raise ValueError("no picks to fit the baseline on")
    best: tuple[float, float] | None = None
    for scale in scales:
        model = AdpNoiseModel(scale=scale)
        ll = 0.0
        for universe, state, chosen in sample:
            ll += float(np.maximum(model.log_probs(universe, state, 0, 1)[chosen], -50.0))
        if best is None or ll > best[1]:
            best = (scale, ll)
    assert best is not None
    return AdpNoiseModel(scale=best[0])
