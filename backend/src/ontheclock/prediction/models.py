"""Pick models: who will a team take next?

* :class:`AdpNoiseModel` (the baseline): every player's draft slot is drawn around their
  ADP with their spread (times a fitted scale); a team takes the available player with
  the earliest drawn slot. It ignores rosters entirely.
* :class:`LogitMixture`: a softmax over the available players with learned weights on
  the features in :mod:`ontheclock.prediction.features`. With one component it is the
  single choice model; with several it is the archetype model, where each component is a
  draft style and each manager carries a probability over styles that updates by Bayes'
  rule after every pick. An optional fixed *autopick* component takes the top available
  player that fits the roster, almost deterministically.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.special import log_ndtr

from ontheclock.prediction.features import (
    FP,
    FR,
    FS,
    N_FEATURES,
    POSITION_NAMES,
    RANK_NAMES,
    Weights,
    logsumexp,
    position_features,
    static_features,
    utilities,
)
from ontheclock.prediction.state import BatchState, DraftSpec
from ontheclock.prediction.universe import G, Universe

Array = NDArray[np.float64]

MODEL_FORMAT = 1
_LOG_SQRT_2PI = 0.5 * math.log(2 * math.pi)


def _autopick_weights() -> Weights:
    """Take the best-ranked player, unless the roster has no room for the position or
    already has its K/DEF (and, more softly, its QB/TE) starters."""
    position = np.zeros(FP)
    rank = np.zeros(FR)
    rank[RANK_NAMES.index("rank1")] = 4.0
    rank[RANK_NAMES.index("log_rank")] = -2.0
    position[POSITION_NAMES.index("no_slot")] = -12.0
    for group, penalty in ((0, -2.0), (3, -2.0), (4, -6.0), (5, -6.0)):
        position[POSITION_NAMES.index(f"has_starters_g{group}")] = penalty
    return Weights(static=np.zeros(FS), position=position, rank=rank)


AUTOPICK = _autopick_weights()


@dataclass
class LogitMixture:
    """K learned components (archetypes), optionally plus the fixed autopick one."""

    components: list[Weights]
    log_prior: Array
    """log P(archetype), length K (+1 with autopick)."""
    autopick: bool = False
    name: str = "choice"
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.components:
            raise ValueError("need at least one component")
        expected = len(self.components) + int(self.autopick)
        self.log_prior = np.asarray(self.log_prior, dtype=np.float64)
        if self.log_prior.shape != (expected,):
            raise ValueError(f"log_prior must have {expected} entries")
        self.log_prior = self.log_prior - logsumexp(self.log_prior)

    @classmethod
    def single(cls, weights: Weights, name: str = "choice") -> LogitMixture:
        return cls(components=[weights], log_prior=np.zeros(1), name=name)

    @property
    def all_components(self) -> list[Weights]:
        return [*self.components, *([AUTOPICK] if self.autopick else [])]

    @property
    def n_components(self) -> int:
        return len(self.all_components)

    # ------------------------------------------------------------ prediction

    def component_utilities(
        self, universe: Universe, state: BatchState, team: int, pick_no: int
    ) -> Array:
        """(K, runs, players) utilities per component."""
        static = static_features(universe, state.spec, pick_no)
        position = position_features(state, team)
        ranks = state.ranks()
        return np.stack(
            [
                utilities(w, static, position, ranks, universe.group, state.available)
                for w in self.all_components
            ]
        )

    def component_log_probs(
        self, universe: Universe, state: BatchState, team: int, pick_no: int
    ) -> Array:
        """(K, runs, players) log P(player | component)."""
        u = self.component_utilities(universe, state, team, pick_no)
        return np.asarray(u - logsumexp(u, axis=-1, keepdims=True))

    def log_probs(
        self,
        universe: Universe,
        state: BatchState,
        team: int,
        pick_no: int,
        log_posterior: Array | None = None,
    ) -> Array:
        """(players,) log P(player) for a single-run state, mixed over components with
        the team's current archetype probabilities (the prior if not given)."""
        if state.runs != 1:
            raise ValueError("log_probs needs a single-run state")
        lp = self.component_log_probs(universe, state, team, pick_no)[:, 0, :]
        weights = self.log_prior if log_posterior is None else log_posterior
        return np.asarray(logsumexp(lp + weights[:, None], axis=0))

    def update(self, log_posterior: Array, component_log_prob_of_pick: Array) -> Array:
        """Exact Bayes update of one manager's archetype probabilities after a pick."""
        post = log_posterior + component_log_prob_of_pick
        return np.asarray(post - logsumexp(post))

    # ---------------------------------------------------------------- storage

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": MODEL_FORMAT,
            "kind": "logit_mixture",
            "name": self.name,
            "autopick": self.autopick,
            "log_prior": self.log_prior.tolist(),
            "components": [w.vector().tolist() for w in self.components],
            "n_features": N_FEATURES,
            "meta": self.meta,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LogitMixture:
        if data.get("kind") != "logit_mixture" or data.get("format") != MODEL_FORMAT:
            raise ValueError("not a logit mixture model file")
        if data.get("n_features") != N_FEATURES:
            raise ValueError("model was trained with a different feature set")
        return cls(
            components=[Weights.from_vector(np.asarray(c)) for c in data["components"]],
            log_prior=np.asarray(data["log_prior"]),
            autopick=bool(data["autopick"]),
            name=str(data.get("name", "model")),
            meta=dict(data.get("meta", {})),
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=1))

    @classmethod
    def load(cls, path: Path) -> LogitMixture:
        return cls.from_dict(json.loads(path.read_text()))


@dataclass
class AdpNoiseModel:
    """Baseline: slots drawn around ADP; the earliest available draw is taken."""

    scale: float = 1.0
    """Multiplier on each player's ADP spread (fitted)."""
    grid_points: int = 800
    name: str = "adp_noise"

    def __post_init__(self) -> None:
        if not self.scale > 0:
            raise ValueError("scale must be > 0")

    def _params(self, universe: Universe, spec: DraftSpec) -> tuple[Array, Array]:
        mean = universe.expected_pick(spec.teams)
        sd = np.maximum(universe.spread(spec.teams) * self.scale, 0.25)
        return mean, sd

    def log_probs(self, universe: Universe, state: BatchState, team: int, pick_no: int) -> Array:
        """(players,) log P(player is the earliest draw among the available)."""
        del team, pick_no  # the baseline ignores who picks and when
        if state.runs != 1:
            raise ValueError("log_probs needs a single-run state")
        avail = state.available[0]
        mean, sd = self._params(universe, state.spec)
        m, s = mean[avail], sd[avail]
        out = np.full(universe.size, -np.inf)
        if m.size == 0:
            return out
        lo = float(np.min(m - 5 * s))
        hi = float(np.min(m + 5 * s))  # past this, someone has surely been drawn
        x = np.linspace(lo, hi, self.grid_points)
        dx = x[1] - x[0] if x.size > 1 else 1.0
        z = (x[None, :] - m[:, None]) / s[:, None]
        log_surv = log_ndtr(-z)  # (n, grid)
        log_pdf = -0.5 * z * z - _LOG_SQRT_2PI - np.log(s)[:, None]
        total = log_surv.sum(axis=0)
        # P_j = integral pdf_j(x) * prod_{i != j} S_i(x) dx
        log_terms = log_pdf + (total[None, :] - log_surv)
        log_p = logsumexp(log_terms, axis=1) + math.log(dx)
        log_p = log_p - logsumexp(log_p)  # absorb grid error
        out[avail] = log_p
        return out

    def draw(
        self, universe: Universe, spec: DraftSpec, runs: int, rng: np.random.Generator
    ) -> Array:
        """(runs, players) drawn slots for a simulation."""
        mean, sd = self._params(universe, spec)
        return np.asarray(mean[None, :] + sd[None, :] * rng.standard_normal((runs, universe.size)))

    def to_dict(self) -> dict[str, Any]:
        return {"format": MODEL_FORMAT, "kind": "adp_noise", "scale": self.scale}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AdpNoiseModel:
        if data.get("kind") != "adp_noise":
            raise ValueError("not an ADP-noise model file")
        return cls(scale=float(data["scale"]))


PickModel = AdpNoiseModel | LogitMixture


def load_model(path: Path) -> PickModel:
    data = json.loads(path.read_text())
    if data.get("kind") == "adp_noise":
        return AdpNoiseModel.from_dict(data)
    return LogitMixture.from_dict(data)


def save_model(model: PickModel, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(model.to_dict(), indent=1))


__all__ = [
    "AUTOPICK",
    "AdpNoiseModel",
    "G",
    "LogitMixture",
    "PickModel",
    "load_model",
    "save_model",
]
