"""Fitting draft archetypes: a latent-class multinomial logit, by EM.

Each (draft, team) "unit" is assumed to follow one of K draft styles for the whole
draft. EM alternates:

* **M-step**: refit every style's weights on all picks, weighted by how likely each
  unit is to follow that style (one Newton step from the previous weights: it lowers
  the loss, which is all EM needs, and a second step in the same round buys less than
  the next round's does);
* **E-step**: for every unit, the posterior over styles given all its picks
  (prior x product of the pick likelihoods under each style), and the prior becomes the
  average posterior.

The autopick style (if enabled) is one more component whose weights are mostly pinned:
it only learns how strictly it follows the ranking and its roster-fit rules (see
:func:`~ontheclock.prediction.models.autopick_free_mask`).

Initialization clusters units by the positions of their first picks (k-means on position
shares), so the styles start out distinct. EM runs at most ``max_iter`` rounds and stops
early once the log-likelihood gain per pick drops below ``tol``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.features import N_FEATURES, Weights, logsumexp
from ontheclock.prediction.models import LogitMixture, autopick_free_mask, autopick_init
from ontheclock.prediction.training import Examples, chosen_log_probs, fit_components
from ontheclock.prediction.universe import G

log = logging.getLogger(__name__)

Array = NDArray[np.float64]

INIT_PICKS = 8
"""How many of a unit's first picks the k-means initialization looks at."""
AUTOPICK_INIT_SHARE = 0.15


@dataclass(frozen=True)
class EmTrace:
    log_likelihood: tuple[float, ...]
    """Mean per-pick log-likelihood after each round."""
    iterations: int
    converged: bool


def unit_log_likelihoods(ex: Examples, components: list[Weights]) -> Array:
    """(units, K) sum of log P(actual pick | component) over each unit's picks."""
    lp = chosen_log_probs(ex, components)
    return np.stack(
        [np.bincount(ex.unit, weights=lp[:, j], minlength=ex.n_units) for j in range(lp.shape[1])],
        axis=1,
    )


def unit_posteriors(ex: Examples, model: LogitMixture) -> Array:
    """(units, K) P(archetype | all of the unit's picks)."""
    joint = unit_log_likelihoods(ex, model.all_components) + model.log_prior[None, :]
    return np.asarray(np.exp(joint - logsumexp(joint, axis=1, keepdims=True)))


def _kmeans_labels(ex: Examples, k: int, rng: np.random.Generator) -> NDArray[np.int64]:
    """Cluster units by their position shares over their first picks."""
    first = np.zeros((ex.n_units, G))
    order = np.argsort(ex.unit, kind="stable")
    units = ex.unit[order]
    starts = np.searchsorted(units, units, side="left")
    early = np.arange(ex.n) - starts < INIT_PICKS
    np.add.at(first, (units[early], ex.chosen_group()[order][early]), 1.0)
    shares = first / np.maximum(first.sum(axis=1, keepdims=True), 1.0)
    centers = shares[rng.choice(ex.n_units, size=k, replace=ex.n_units < k)]
    centers = centers + rng.normal(scale=1e-3, size=centers.shape)
    labels = np.zeros(ex.n_units, dtype=np.int64)
    for _ in range(25):
        dist = ((shares[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
        new_labels = np.argmin(dist, axis=1)
        if np.array_equal(new_labels, labels):
            break
        labels = new_labels
        for j in range(k):
            members = shares[labels == j]
            if len(members):
                centers[j] = members.mean(axis=0)
    return labels


AUTOPICK_WARMUP_ROUNDS = 4


def _warm_start_autopick(ex: Examples, base: Weights, l2: float) -> tuple[Weights, Array]:
    """Fit the autopick style against a fixed ``base`` model with a short two-style EM.

    Returns the autopick weights and each unit's probability of being on autopick. The
    hand-set starting weights are only roughly right for a given ADP table; without
    this, the first E-step finds no unit they explain better than the fitted model, and
    a free archetype ends up absorbing the autopick drafters.
    """
    auto = autopick_init()
    free = np.stack([np.zeros(N_FEATURES, dtype=bool), autopick_free_mask()])
    base_ll = unit_log_likelihoods(ex, [base])[:, 0]
    prior_odds = np.log(AUTOPICK_INIT_SHARE / (1 - AUTOPICK_INIT_SHARE))
    share = np.full(ex.n_units, AUTOPICK_INIT_SHARE)
    for round_no in range(AUTOPICK_WARMUP_ROUNDS + 1):
        auto_ll = unit_log_likelihoods(ex, [auto])[:, 0]
        logit = np.clip(prior_odds + auto_ll - base_ll, -30.0, 30.0)
        share = np.clip(1.0 / (1.0 + np.exp(-logit)), 0.02, 0.98)
        if round_no == 0:
            # Rank units instead of trusting the rough starting weights' likelihoods:
            # the best-explained AUTOPICK_INIT_SHARE of units seed the first fit.
            cut = np.quantile(auto_ll - base_ll, 1 - AUTOPICK_INIT_SHARE)
            share = np.where(auto_ll - base_ll >= cut, 0.9, 0.02)
        if round_no == AUTOPICK_WARMUP_ROUNDS:
            break
        weight = np.stack([1 - share, share], axis=1)[ex.unit]
        auto = fit_components(ex, [base, auto], sample_weight=weight, free=free, l2=l2, max_iter=3)[
            1
        ]
        prior_odds = float(np.log(np.clip(share.mean(), 0.01, 0.99) / (1 - share.mean())))
    return auto, share


def _init_responsibilities(
    ex: Examples, k: int, rng: np.random.Generator, auto_share: Array | None
) -> Array:
    labels = _kmeans_labels(ex, k, rng)
    resp = np.full((ex.n_units, k), 0.1 / max(k - 1, 1))
    resp[np.arange(ex.n_units), labels] = 0.9
    resp /= resp.sum(axis=1, keepdims=True)
    if auto_share is None:
        return resp
    return np.concatenate([resp * (1 - auto_share[:, None]), auto_share[:, None]], axis=1)


def fit_archetypes(
    ex: Examples,
    k: int,
    *,
    autopick: bool = True,
    max_iter: int = 25,
    tol: float = 2e-4,
    seed: int = 0,
    init: Weights | None = None,
    l2: float = 1e-3,
    m_step_iter: int = 1,
) -> tuple[LogitMixture, EmTrace]:
    """Fit ``k`` learned archetypes (plus the autopick style if enabled)."""
    if k < 1:
        raise ValueError("k must be >= 1")
    if max_iter < 1:
        raise ValueError("max_iter must be >= 1")
    rng = np.random.default_rng(seed)
    n_comp = k + int(autopick)
    base = (
        init if init is not None else fit_components(ex, [Weights.zeros()], l2=l2, max_iter=50)[0]
    )
    components: list[Weights] = [base for _ in range(k)]
    auto_share: Array | None = None
    if autopick:
        auto, auto_share = _warm_start_autopick(ex, base, l2)
        components.append(auto)
    resp = _init_responsibilities(ex, k, rng, auto_share)
    free = np.ones((n_comp, N_FEATURES), dtype=bool)
    if autopick:
        free[-1] = autopick_free_mask()
    log_prior = np.zeros(n_comp)
    history: list[float] = []
    converged = False
    iteration = 0
    for iteration in range(1, max_iter + 1):
        components = fit_components(
            ex, components, sample_weight=resp[ex.unit], free=free, l2=l2, max_iter=m_step_iter
        )
        # One pseudo-unit per style keeps every prior strictly positive.
        log_prior = np.log((resp.sum(axis=0) + 1.0) / (ex.n_units + n_comp))
        joint = unit_log_likelihoods(ex, components) + log_prior[None, :]
        norm = logsumexp(joint, axis=1, keepdims=True)
        resp = np.exp(joint - norm)
        history.append(float(norm.sum() / ex.n))
        log.info("EM k=%d round %d: mean log-lik %.5f", k, iteration, history[-1])
        if len(history) > 1 and abs(history[-1] - history[-2]) < tol:
            converged = True
            break
    model = LogitMixture(
        components=components[:k],
        log_prior=log_prior,
        autopick=components[-1] if autopick else None,
        name=f"archetypes_k{k}",
        meta={"k": k, "em_iterations": iteration, "em_converged": converged},
    )
    return model, EmTrace(tuple(history), iteration, converged)


def mixture_log_likelihood(ex: Examples, model: LogitMixture) -> float:
    """Mean per-pick log-likelihood with units' archetypes marginalized (held-out score
    for choosing K: every pick of a unit shares one archetype draw)."""
    joint = unit_log_likelihoods(ex, model.all_components) + model.log_prior[None, :]
    return float(logsumexp(joint, axis=1).sum() / ex.n)
