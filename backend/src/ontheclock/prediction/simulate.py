"""Monte Carlo: the chance each player is still available at a team's next pick.

Starting from the current state, simulate every pick until the user's next turn, many
times, and count how often each player survives. Runs are simulated together as arrays
(see :class:`~ontheclock.prediction.state.BatchState`), in chunks to bound memory.

For the archetype model, each opponent's draft style is sampled once per run from their
current archetype probabilities and kept for the whole run, so a manager who looks
RB-heavy acts RB-heavy on both of their picks before the user's turn.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.features import position_features, static_features
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, PickModel
from ontheclock.prediction.state import BatchState
from ontheclock.prediction.universe import Universe

Array = NDArray[np.float64]

MAX_RUNS = 100_000
DEFAULT_CHUNK = 2_000


@dataclass(frozen=True)
class Availability:
    p_available: Array
    """(players,) share of runs in which the player was still available at the end."""
    runs: int
    picks_simulated: int

    def standard_error(self) -> Array:
        p = self.p_available
        return np.asarray(np.sqrt(p * (1 - p) / max(self.runs, 1)))


def simulate_availability(
    model: PickModel,
    universe: Universe,
    state: BatchState,
    upcoming: Sequence[tuple[int, int]],
    *,
    runs: int = 5_000,
    rng: np.random.Generator | None = None,
    log_posteriors: Mapping[int, Array] | None = None,
    chunk: int = DEFAULT_CHUNK,
) -> Availability:
    """Simulate ``upcoming`` picks (``(team, pick_no)`` pairs, in order) ``runs`` times.

    ``state`` is the current single-run state; it is not modified.
    """
    if state.runs != 1:
        raise ValueError("start from a single-run state")
    if not 1 <= runs <= MAX_RUNS:
        raise ValueError(f"runs must be in 1..{MAX_RUNS}")
    if chunk < 1:
        raise ValueError("chunk must be >= 1")
    rng = rng or np.random.default_rng()
    survived = np.zeros(universe.size)
    done = 0
    while done < runs:
        n = min(chunk, runs - done)
        batch = state.copy(runs=n)
        if isinstance(model, AdpNoiseModel):
            _run_adp_noise(model, universe, batch, upcoming, rng)
        else:
            _run_mixture(model, universe, batch, upcoming, rng, log_posteriors or {})
        survived += batch.available.sum(axis=0)
        done += n
    return Availability(p_available=survived / runs, runs=runs, picks_simulated=len(upcoming))


def _run_adp_noise(
    model: AdpNoiseModel,
    universe: Universe,
    batch: BatchState,
    upcoming: Sequence[tuple[int, int]],
    rng: np.random.Generator,
) -> None:
    draws = model.draw(universe, batch.spec, batch.runs, rng)
    for team, _pick_no in upcoming:
        masked = np.where(batch.available, draws, np.inf)
        choice = np.argmin(masked, axis=1)
        exhausted = ~batch.available.any(axis=1)
        choice = np.where(exhausted, -1, choice)
        batch.apply(team, choice, np.where(choice >= 0, universe.group[np.maximum(choice, 0)], 0))


def _run_mixture(
    model: LogitMixture,
    universe: Universe,
    batch: BatchState,
    upcoming: Sequence[tuple[int, int]],
    rng: np.random.Generator,
    log_posteriors: Mapping[int, Array],
) -> None:
    comps = model.all_components
    k = len(comps)
    ws = np.stack([c.static for c in comps])  # (K, FS)
    wp = np.stack([c.position for c in comps])  # (K, FP)
    wr = np.stack([c.rank for c in comps])  # (K, FR)
    archetype: dict[int, NDArray[np.int64]] = {}
    for team in {t for t, _ in upcoming}:
        log_post = log_posteriors.get(team, model.log_prior)
        p = np.exp(log_post - np.max(log_post))
        archetype[team] = rng.choice(k, size=batch.runs, p=p / p.sum())

    log10 = np.log(10.0)
    for team, pick_no in upcoming:
        arch = archetype[team]
        static_u = static_features(universe, batch.spec, pick_no) @ ws.T  # (P, K)
        pos_f = position_features(batch, team)  # (R, G, FP)
        pos_u = np.einsum("rgf,rf->rg", pos_f, wp[arch])  # (R, G)
        r = np.maximum(batch.ranks(), 1).astype(np.float64)
        log_r = np.log(r)
        w = wr[arch]  # (R, FR)
        u = static_u[:, arch].T + pos_u[:, universe.group]
        u += w[:, 0:1] * log_r + w[:, 4:5] * np.maximum(log_r - log10, 0.0)
        u += w[:, 1:2] * (r == 1) + w[:, 2:3] * (r <= 3) + w[:, 3:4] * (r <= 10)
        u = np.where(batch.available, u, -np.inf)
        u += rng.gumbel(size=u.shape)  # Gumbel-max: one softmax sample per run
        choice = np.argmax(u, axis=1)
        exhausted = ~batch.available.any(axis=1)
        choice = np.where(exhausted, -1, choice)
        batch.apply(team, choice, np.where(choice >= 0, universe.group[np.maximum(choice, 0)], 0))
