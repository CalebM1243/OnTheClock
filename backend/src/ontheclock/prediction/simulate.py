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

from ontheclock.prediction.features import alt_features, alt_raw, group_features, rank_features
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, PickModel
from ontheclock.prediction.state import BatchState
from ontheclock.prediction.universe import OTHER, Universe

Array = NDArray[np.float64]

MAX_RUNS = 100_000
_TINY = np.float32(1e-30)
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
    if any(not 0 <= team < state.spec.teams for team, _ in upcoming):
        raise ValueError("upcoming picks name a team outside the draft")
    if universe.size != state.size:
        raise ValueError("state and universe have different sizes")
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
    for team, _pick_no in upcoming:
        # Fresh draws at every pick: exactly the process AdpNoiseModel.log_probs scores.
        draws = model.draw(universe, batch.spec, batch.runs, rng)
        masked = np.where(batch.available, draws, np.inf)
        _apply_choice(batch, universe, team, np.argmin(masked, axis=1))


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
    wa = np.stack([c.alt for c in comps])  # (K, FA)
    wg = np.stack([c.group for c in comps])  # (K, FG)
    wr = np.stack([c.rank for c in comps])  # (K, FR)
    archetype: dict[int, NDArray[np.int64]] = {}
    for team in sorted({t for t, _ in upcoming}):
        log_post = np.asarray(log_posteriors.get(team, model.log_prior), dtype=np.float64)
        if log_post.shape != (k,):
            raise ValueError(f"team {team}: expected {k} archetype probabilities")
        p = np.exp(log_post - np.max(log_post))
        archetype[team] = rng.choice(k, size=batch.runs, p=p / p.sum())

    # Rank utilities depend only on the rank, so look them up instead of recomputing
    # logs for runs x players values at every pick.
    rank_table = (rank_features(np.arange(universe.size + 1)) @ wr.T).T.astype(np.float32)
    for team, pick_no in upcoming:
        arch = archetype[team]
        raw = alt_raw(universe, batch.spec, pick_no)
        alt_u = (alt_features(raw.value, raw.rounds, raw.rel_spread) @ wa.T).T  # (K, P)
        group_f = group_features(batch, team, pick_no)  # (R, G, FG)
        group_u = np.einsum("rgf,rf->rg", group_f, wg[arch])  # (R, G)
        u = alt_u.astype(np.float32)[arch]  # (R, P)
        u += group_u.astype(np.float32)[:, universe.group]
        u += rank_table[arch[:, None], batch.ranks()]
        # Gumbel-max: adding Gumbel noise and taking the best is one softmax sample per run.
        noise = rng.standard_exponential(size=u.shape, dtype=np.float32)
        u -= np.log(np.maximum(noise, _TINY))
        u[~batch.available] = -np.inf
        _apply_choice(batch, universe, team, np.argmax(u, axis=1))


def _apply_choice(
    batch: BatchState, universe: Universe, team: int, choice: NDArray[np.int64]
) -> None:
    """Record ``choice`` per run; a run with nobody left takes "nobody" (-1)."""
    exhausted = ~batch.available.any(axis=1)
    choice = np.where(exhausted, -1, choice)
    group = np.where(choice >= 0, universe.group[np.maximum(choice, 0)], OTHER)
    batch.apply(team, choice, group)
