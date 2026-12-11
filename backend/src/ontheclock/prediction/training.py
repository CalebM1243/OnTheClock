"""Turning real drafts into training examples, and fitting the models.

:func:`replay` walks a finished draft pick by pick with a single-run
:class:`~ontheclock.prediction.state.BatchState`, which is the same state the simulator
uses, so training sees exactly the features a live prediction will.

A training example is one real pick: the features of the top ``choice_set`` available
players by ADP and which one was taken. Picks of players outside that set (rare, deep
reaches) and keeper picks are not examples, but still update the rosters. Fitting on a
truncated choice set is the conditional likelihood given that the pick fell inside it,
which estimates the same weights as the full softmax does.

The multinomial logit is fitted by L-BFGS on the exact log-likelihood and gradient, with
a small L2 penalty. Several components (archetypes) are fitted in one pass over the data
so the features are only read once per step. Every fit has an iteration cap.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize
from threadpoolctl import threadpool_limits

from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.prediction.features import (
    FA,
    FG,
    N_FEATURES,
    Weights,
    alt_features,
    alt_raw,
    group_features,
    rank_features,
)
from ontheclock.prediction.models import MAX_SURPRISE, AdpNoiseModel
from ontheclock.prediction.state import BatchState, DraftSpec
from ontheclock.prediction.universe import G, Universe, group_of

log = logging.getLogger(__name__)

Array = NDArray[np.float64]
F32 = NDArray[np.float32]
Prepared = tuple[CorpusDraft, Universe, DraftSpec]


@dataclass(frozen=True)
class ReplayStep:
    pick: CorpusPick
    team: int
    chosen: int
    """Universe index of the player taken, or -1 if outside the universe."""
    state: BatchState
    """State *before* the pick (do not modify; it is advanced after the step)."""

    def advance(self, state: BatchState) -> None:
        """Apply this pick to ``state``. A keeper is on the roster from the start (see
        :func:`replay`), so its slot changes nothing."""
        if not self.pick.is_keeper:
            state.apply(self.team, self.chosen, group_of(self.pick.position))

    def state_after(self) -> BatchState:
        """A copy of the state with this pick applied."""
        after = self.state.copy()
        self.advance(after)
        return after


def replay(draft: CorpusDraft, universe: Universe, spec: DraftSpec) -> Iterator[ReplayStep]:
    """Yield every pick of ``draft`` with the state before it, then apply it.

    Kept players are known before the first pick: nobody can draft them and their team
    plans around them. So every keeper is off the board and on its team's roster from
    the start, and the keeper's own slot is yielded (``chosen`` is -1) but changes
    nothing."""
    state = BatchState(spec, universe.size)
    picks = [pick for pick in draft.picks if pick.pick_no <= spec.total_picks]
    for pick in picks:
        if pick.is_keeper:
            state.seed_roster(
                pick.team - 1, universe.index.get(pick.player_id, -1), group_of(pick.position)
            )
    for pick in picks:
        team = pick.team - 1
        chosen = universe.index.get(pick.player_id, -1)
        if chosen >= 0 and not state.available[0, chosen]:
            chosen = -1  # kept, or drafted twice in the source data; treat as unknown
        step = ReplayStep(pick=pick, team=team, chosen=chosen, state=state)
        yield step
        step.advance(state)


@dataclass
class Examples:
    """Training picks. ``C`` is the choice-set size; alternatives are in ADP order, so
    alternative ``c`` has rank ``c + 1`` among the players the team may take."""

    value: F32
    """(N, C) see :class:`~ontheclock.prediction.features.AltRaw`."""
    rounds: F32
    rel_spread: F32
    group: NDArray[np.int8]
    """(N, C) position group of each alternative."""
    n_alts: NDArray[np.int64]
    """(N,) how many alternatives are real (the rest is padding)."""
    xg: F32
    """(N, G, FG) group features of the picking team."""
    y: NDArray[np.int64]
    """(N,) index of the chosen alternative within the choice set."""
    unit: NDArray[np.int64]
    """(N,) which (draft, team) the pick belongs to, for archetype fitting."""
    n_units: int

    def __post_init__(self) -> None:
        n, c = self.value.shape
        shapes_ok = (
            self.rounds.shape == (n, c)
            and self.rel_spread.shape == (n, c)
            and self.group.shape == (n, c)
            and self.n_alts.shape == (n,)
            and self.xg.shape == (n, G, FG)
            and self.y.shape == (n,)
            and self.unit.shape == (n,)
        )
        if not shapes_ok:
            raise ValueError("example arrays have inconsistent shapes")
        if n and (np.any(self.y < 0) or np.any(self.y >= self.n_alts)):
            raise ValueError("chosen alternative outside the choice set")

    @property
    def n(self) -> int:
        return int(self.y.shape[0])

    @property
    def choice_set(self) -> int:
        return int(self.value.shape[1])

    def valid(self, rows: slice | None = None) -> NDArray[np.bool_]:
        """(n, C) False for padding."""
        n_alts = self.n_alts if rows is None else self.n_alts[rows]
        return np.asarray(np.arange(self.choice_set)[None, :] < n_alts[:, None])

    def chosen_group(self) -> NDArray[np.int64]:
        """(N,) position group of the player taken."""
        return self.group[np.arange(self.n), self.y].astype(np.int64)

    def subset(self, rows: NDArray[np.bool_]) -> Examples:
        units, inverse = np.unique(self.unit[rows], return_inverse=True)
        return Examples(
            value=self.value[rows],
            rounds=self.rounds[rows],
            rel_spread=self.rel_spread[rows],
            group=self.group[rows],
            n_alts=self.n_alts[rows],
            xg=self.xg[rows],
            y=self.y[rows],
            unit=inverse.astype(np.int64),
            n_units=len(units),
        )


def build_examples(
    drafts: Iterable[Prepared],
    *,
    choice_set: int = 150,
    max_examples: int = 200_000,
) -> Examples:
    """Training examples from replayed drafts.

    Stops taking new drafts once ``max_examples`` picks are collected; a draft that has
    been started is always finished, so every (draft, team) unit is complete.
    """
    if choice_set < 2:
        raise ValueError("choice_set must be >= 2")
    if max_examples < 1:
        raise ValueError("max_examples must be >= 1")
    c = choice_set
    value_l: list[F32] = []
    rounds_l: list[F32] = []
    rel_l: list[F32] = []
    grp_l: list[NDArray[np.int8]] = []
    xg_l: list[F32] = []
    n_alts_l: list[int] = []
    y_l: list[int] = []
    unit_l: list[int] = []
    unit_base = 0
    skipped = 0
    for draft, universe, spec in drafts:
        if len(y_l) >= max_examples:
            break
        for step in replay(draft, universe, spec):
            if step.pick.is_keeper:
                continue
            alts = np.flatnonzero(step.state.open_to(step.team, universe.group)[0])[:c]
            if step.chosen < 0 or alts.size < 2:
                skipped += 1
                continue
            where = int(np.searchsorted(alts, step.chosen))
            if where >= alts.size or alts[where] != step.chosen:
                skipped += 1
                continue
            raw = alt_raw(universe, spec, step.pick.pick_no)
            k = alts.size
            value = np.zeros(c, dtype=np.float32)
            rounds = np.zeros(c, dtype=np.float32)
            rel = np.zeros(c, dtype=np.float32)
            grp = np.zeros(c, dtype=np.int8)
            value[:k] = raw.value[alts]
            rounds[:k] = raw.rounds[alts]
            rel[:k] = raw.rel_spread[alts]
            grp[:k] = universe.group[alts]
            value_l.append(value)
            rounds_l.append(rounds)
            rel_l.append(rel)
            grp_l.append(grp)
            xg_l.append(
                group_features(step.state, step.team, step.pick.pick_no)[0].astype(np.float32)
            )
            n_alts_l.append(k)
            y_l.append(where)
            unit_l.append(unit_base + step.team)
        unit_base += spec.teams
    if not y_l:
        raise ValueError("no usable training picks")
    log.info("built %d examples (%d picks skipped)", len(y_l), skipped)
    used, inverse = np.unique(np.asarray(unit_l, dtype=np.int64), return_inverse=True)
    return Examples(
        value=np.stack(value_l),
        rounds=np.stack(rounds_l),
        rel_spread=np.stack(rel_l),
        group=np.stack(grp_l),
        n_alts=np.asarray(n_alts_l, dtype=np.int64),
        xg=np.stack(xg_l),
        y=np.asarray(y_l, dtype=np.int64),
        unit=inverse.astype(np.int64),
        n_units=len(used),
    )


# ------------------------------------------------------------------ logit fitting

BLAS_THREADS = 1
"""Fitting runs its matrix products on one thread. The products are many and small, so
extra BLAS threads add nothing, and on machines with fewer real cores than they report
(containers, CI) the threads fight each other and fitting gets several times slower."""

_TARGET_CHUNK_CELLS = 3_000_000
"""Rows per pass are sized so rows x alternatives x components stays near this."""


def _chunk_rows(ex: Examples, k: int) -> int:
    return max(64, _TARGET_CHUNK_CELLS // (ex.choice_set * max(k, 1)))


_MIN_LOG_RATIO = np.float32(-80.0)
"""Probabilities below e^-80 of the best alternative's are treated as e^-80: anything
smaller would be a float32 denormal, which is extremely slow to compute with."""
_NEGLIGIBLE = np.float32(1e-20)
"""Relative probabilities below this are set to exactly 0, so that their products with
small weights and features in the gradient can't turn into denormals either."""


def _chunk_softmax(u: F32, valid: NDArray[np.bool_]) -> tuple[F32, F32]:
    """Softmax over alternatives (axis 1) of utilities (n, C, K): the probabilities
    (exactly 0 for padding) and the log normalizer (n, K)."""
    m = u.max(axis=1, keepdims=True)
    d = u - m
    np.maximum(d, _MIN_LOG_RATIO, out=d)
    p = np.exp(d)
    p[~valid] = 0.0
    p[p < _NEGLIGIBLE] = 0.0
    z = p.sum(axis=1, keepdims=True)
    p /= z
    return p, m[:, 0, :] + np.log(z[:, 0, :])


def _chunk_utilities(ex: Examples, sl: slice, theta: F32) -> tuple[F32, F32, NDArray[np.bool_]]:
    """Utilities (n, C, K) of rows ``sl`` under K weight vectors ``theta`` (K, F), with
    ``-inf`` for padding; the alt features (n, C, FA) they were built from; and the
    padding mask (n, C)."""
    k = theta.shape[0]
    c = ex.choice_set
    alt = alt_features(ex.value[sl], ex.rounds[sl], ex.rel_spread[sl])
    n = alt.shape[0]
    u = (alt.reshape(n * c, FA) @ theta[:, :FA].T).reshape(n, c, k)
    ug = (ex.xg[sl].reshape(n * G, FG) @ theta[:, FA : FA + FG].T).reshape(n, G, k)
    u += np.take_along_axis(ug, ex.group[sl].astype(np.intp)[:, :, None], axis=1)
    rank_table = rank_features(np.arange(1, c + 1)).astype(np.float32)
    u += (rank_table @ theta[:, FA + FG :].T)[None, :, :]
    valid = ex.valid(sl)
    u[~valid] = -np.inf
    return u, alt, valid


def chosen_log_probs(ex: Examples, components: list[Weights]) -> Array:
    """(N, K) log P(actual pick | component)."""
    theta = np.stack([w.vector() for w in components]).astype(np.float32)
    out = np.empty((ex.n, theta.shape[0]))
    step = _chunk_rows(ex, theta.shape[0])
    with threadpool_limits(limits=BLAS_THREADS, user_api="blas"):
        for start in range(0, ex.n, step):
            sl = slice(start, start + step)
            u, _, valid = _chunk_utilities(ex, sl, theta)
            _, log_z = _chunk_softmax(u, valid)
            y = ex.y[sl]
            out[sl] = u[np.arange(y.shape[0]), y, :] - log_z
    return out


def _loss_grad(theta: Array, ex: Examples, sample_weight: Array) -> tuple[Array, Array]:
    """Weighted negative log-likelihood (K,) and its gradient (K, F), as sums over
    examples, for K weight vectors at once."""
    k = theta.shape[0]
    c = ex.choice_set
    theta32 = theta.astype(np.float32)
    rank_table = rank_features(np.arange(1, c + 1)).astype(np.float32)
    eye = np.eye(G, dtype=np.float32)
    nll = np.zeros(k)
    grad = np.zeros((k, N_FEATURES))
    step = _chunk_rows(ex, k)
    for start in range(0, ex.n, step):
        sl = slice(start, start + step)
        u, alt, valid = _chunk_utilities(ex, sl, theta32)
        n = u.shape[0]
        rows = np.arange(n)
        y = ex.y[sl]
        sw = sample_weight[sl]
        p, log_z = _chunk_softmax(u, valid)
        logp_y = u[rows, y, :] - log_z
        nll -= (sw * logp_y).sum(axis=0)
        sw32 = sw.astype(np.float32)
        resid = -p * sw32[:, None, :]
        resid[rows, y, :] += sw32
        flat = resid.reshape(n * c, k)
        grad[:, :FA] -= flat.T @ alt.reshape(n * c, FA)
        grad[:, FA + FG :] -= resid.sum(axis=0).T @ rank_table
        onehot = eye[ex.group[sl].astype(np.intp)]  # (n, C, G)
        by_group = onehot.transpose(0, 2, 1) @ resid  # (n, G, K)
        grad[:, FA : FA + FG] -= by_group.reshape(n * G, k).T @ ex.xg[sl].reshape(n * G, FG)
    return nll, grad


def fit_components(
    ex: Examples,
    init: list[Weights],
    *,
    sample_weight: Array | None = None,
    free: NDArray[np.bool_] | None = None,
    l2: float = 1e-3,
    max_iter: int = 200,
) -> list[Weights]:
    """Maximum-likelihood weights (L2-penalized) for K multinomial logits at once.

    ``sample_weight`` is (N, K): how much each pick counts for each component (the EM
    responsibilities). ``free`` is (K, F): weights that may change; the rest stay at
    ``init``. A component whose total weight is zero keeps its ``init``.
    """
    k = len(init)
    if k < 1:
        raise ValueError("need at least one component")
    if max_iter < 1:
        raise ValueError("max_iter must be >= 1")
    sw = np.ones((ex.n, k)) if sample_weight is None else np.asarray(sample_weight, float)
    if sw.shape != (ex.n, k) or np.any(sw < 0) or not np.all(np.isfinite(sw)):
        raise ValueError("sample_weight must be finite, non-negative and (N, K)")
    totals = sw.sum(axis=0)
    active = totals > 1e-9
    if not active.any():
        raise ValueError("sample_weight is zero everywhere")
    theta0 = np.stack([w.vector() for w in init])
    mask = np.ones((k, N_FEATURES), dtype=bool) if free is None else np.array(free, dtype=bool)
    if mask.shape != (k, N_FEATURES):
        raise ValueError("free must be (K, F)")
    mask &= active[:, None]
    safe_totals = np.where(active, totals, 1.0)

    def objective(x: Array) -> tuple[float, Array]:
        theta = theta0.copy()
        theta[mask] = x
        nll, grad = _loss_grad(theta, ex, sw)
        loss = float((nll / safe_totals)[active].sum() + 0.5 * l2 * float(x @ x))
        return loss, (grad / safe_totals[:, None])[mask] + l2 * x

    with threadpool_limits(limits=BLAS_THREADS, user_api="blas"):
        result = minimize(
            objective,
            theta0[mask],
            jac=True,
            method="L-BFGS-B",
            options={"maxiter": max_iter, "maxfun": 2 * max_iter + 10},
        )
    if not result.success:
        log.info("logit fit stopped early: %s", result.message)
    theta = theta0.copy()
    theta[mask] = np.asarray(result.x)
    return [Weights.from_vector(row) for row in theta]


def fit_logit(
    ex: Examples,
    *,
    sample_weight: Array | None = None,
    init: Weights | None = None,
    l2: float = 1e-3,
    max_iter: int = 200,
) -> Weights:
    """Maximum-likelihood weights for a single multinomial logit."""
    sw = None if sample_weight is None else np.asarray(sample_weight, float)[:, None]
    return fit_components(
        ex, [init or Weights.zeros()], sample_weight=sw, l2=l2, max_iter=max_iter
    )[0]


def mean_log_likelihood(ex: Examples, weights: Weights) -> float:
    return float(chosen_log_probs(ex, [weights]).mean())


# --------------------------------------------------------------- baseline fitting


def fit_adp_noise(
    steps: Iterable[tuple[Universe, ReplayStep]],
    *,
    scales: tuple[float, ...] = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0),
    max_picks: int = 600,
    every: int = 1,
) -> AdpNoiseModel:
    """Pick the spread multiplier with the best log-likelihood on a sample of picks:
    every ``every``-th usable pick, up to ``max_picks`` of them."""
    if every < 1 or max_picks < 1:
        raise ValueError("every and max_picks must be >= 1")
    sample: list[tuple[Universe, BatchState, int]] = []
    seen = 0
    for universe, step in steps:
        if len(sample) >= max_picks:
            break
        if step.chosen >= 0 and not step.pick.is_keeper:
            if seen % every == 0:
                sample.append((universe, step.state.copy(), step.chosen))
            seen += 1
    if not sample:
        raise ValueError("no picks to fit the baseline on")
    if not scales:
        raise ValueError("no scales to try")
    scores: dict[float, float] = {}
    for scale in scales:
        model = AdpNoiseModel(scale=scale)
        scores[scale] = sum(
            float(np.maximum(model.log_probs(universe, state, 0, 1)[chosen], -MAX_SURPRISE))
            for universe, state, chosen in sample
        )
    return AdpNoiseModel(scale=max(scores, key=lambda s: scores[s]))
