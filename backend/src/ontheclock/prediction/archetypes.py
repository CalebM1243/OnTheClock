"""Fitting draft archetypes: a latent-class multinomial logit, by EM.

Each (draft, team) "unit" is assumed to follow one of K draft styles for the whole
draft. EM alternates:

* **E-step**: for every unit, the posterior over styles given all its picks
  (prior x product of the pick likelihoods under each style);
* **M-step**: refit each style's weights on all picks, weighted by those posteriors,
  and set the prior to the average posterior.

The fixed autopick component (if enabled) takes part in the E-step and gets a prior
share, but its weights aren't refitted. Initialization clusters units by the positions
of their first picks (k-means on position shares), so the styles start out distinct.
EM runs at most ``max_iter`` rounds and stops early once the log-likelihood gain drops
below ``tol``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.features import Weights, logsumexp
from ontheclock.prediction.models import AUTOPICK, LogitMixture
from ontheclock.prediction.training import Examples, example_log_probs, fit_logit
from ontheclock.prediction.universe import G

log = logging.getLogger(__name__)

Array = NDArray[np.float64]


@dataclass(frozen=True)
class EmTrace:
    log_likelihood: tuple[float, ...]
    iterations: int
    converged: bool


def _unit_loglik(ex: Examples, weights: Weights) -> Array:
    """(units,) sum of log P(actual pick) over each unit's picks."""
    lp = example_log_probs(ex, weights)[np.arange(ex.n), ex.y]
    return np.bincount(ex.unit, weights=lp, minlength=ex.n_units)


def _init_responsibilities(ex: Examples, k: int, rng: np.random.Generator) -> Array:
    """k-means on each unit's position shares over its first picks."""
    first = np.zeros((ex.n_units, G))
    seen = np.zeros(ex.n_units, dtype=np.int64)
    chosen_group = ex.group[np.arange(ex.n), ex.y]
    for i in range(ex.n):
        u = ex.unit[i]
        if seen[u] < 8:
            first[u, chosen_group[i]] += 1.0
            seen[u] += 1
    shares = first / np.maximum(first.sum(axis=1, keepdims=True), 1.0)
    centers = shares[rng.choice(ex.n_units, size=k, replace=ex.n_units < k)]
    centers = centers + rng.normal(scale=1e-3, size=centers.shape)
    labels = np.zeros(ex.n_units, dtype=np.int64)
    for _ in range(25):
        dist = ((shares[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
        labels = np.argmin(dist, axis=1)
        for j in range(k):
            members = shares[labels == j]
            if len(members):
                centers[j] = members.mean(axis=0)
    resp = np.full((ex.n_units, k), 0.1 / max(k - 1, 1))
    resp[np.arange(ex.n_units), labels] = 0.9
    if k == 1:
        resp[:] = 1.0
    return resp / resp.sum(axis=1, keepdims=True)


def fit_archetypes(
    ex: Examples,
    k: int,
    *,
    autopick: bool = True,
    max_iter: int = 30,
    tol: float = 1e-4,
    seed: int = 0,
    init: Weights | None = None,
    l2: float = 1e-3,
    logit_max_iter: int = 60,
) -> tuple[LogitMixture, EmTrace]:
    """Fit ``k`` learned archetypes (plus autopick if enabled)."""
    if k < 1:
        raise ValueError("k must be >= 1")
    if max_iter < 1:
        raise ValueError("max_iter must be >= 1")
    rng = np.random.default_rng(seed)
    n_comp = k + int(autopick)
    resp = _init_responsibilities(ex, k, rng)
    if autopick:
        resp = np.concatenate([resp * 0.95, np.full((ex.n_units, 1), 0.05)], axis=1)
    components: list[Weights] = [init or Weights.zeros() for _ in range(k)]
    auto_ll = _unit_loglik(ex, AUTOPICK) if autopick else None
    history: list[float] = []
    converged = False
    iteration = 0
    for iteration in range(1, max_iter + 1):
        # M-step
        for j in range(k):
            weight = resp[ex.unit, j]
            if weight.sum() <= 1e-9:
                continue  # an emptied archetype keeps its weights
            components[j] = fit_logit(
                ex, sample_weight=weight, init=components[j], l2=l2, max_iter=logit_max_iter
            )
        log_prior = np.log(np.maximum(resp.mean(axis=0), 1e-6))
        # E-step
        unit_ll = np.stack([_unit_loglik(ex, w) for w in components], axis=1)
        if auto_ll is not None:
            unit_ll = np.concatenate([unit_ll, auto_ll[:, None]], axis=1)
        joint = unit_ll + log_prior[None, :]
        norm = logsumexp(joint, axis=1, keepdims=True)
        resp = np.exp(joint - norm)
        total = float(norm.sum() / ex.n)
        history.append(total)
        log.info("EM k=%d iter %d: mean log-lik %.5f", k, iteration, total)
        if len(history) > 1 and abs(history[-1] - history[-2]) < tol:
            converged = True
            break
    log_prior = np.log(np.maximum(resp.mean(axis=0), 1e-6))
    assert log_prior.shape == (n_comp,)
    model = LogitMixture(
        components=components,
        log_prior=log_prior,
        autopick=autopick,
        name=f"archetypes_k{k}",
        meta={"k": k, "em_iterations": iteration},
    )
    return model, EmTrace(tuple(history), iteration, converged)


def mixture_log_likelihood(ex: Examples, model: LogitMixture) -> float:
    """Mean per-pick log-likelihood with units' archetypes marginalized (held-out score
    for choosing K: every pick of a unit shares one archetype draw)."""
    unit_ll = np.stack([_unit_loglik(ex, w) for w in model.all_components], axis=1)
    return float(logsumexp(unit_ll + model.log_prior[None, :], axis=1).sum() / ex.n)
