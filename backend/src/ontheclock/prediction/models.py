"""Pick models: who will a team take next?

* :class:`AdpNoiseModel` (the baseline): every player's draft slot is drawn around their
  ADP with their spread (times a fitted scale), and a team takes the available player
  with the earliest drawn slot. It ignores rosters entirely.
* :class:`LogitMixture`: a softmax over the available players with learned weights on
  the features in :mod:`ontheclock.prediction.features`. With one component it is the
  single choice model; with several it is the archetype model, where each component is a
  draft style and each manager carries a probability over styles that updates by Bayes'
  rule after every pick. An optional *autopick* component drafts straight off the
  ranking: it may only learn how strictly it follows the list and its roster-fit rules
  (see :func:`autopick_free_mask`). With fitted *switching* rates a manager is on
  autopick pick by pick instead of for a whole draft (see
  :mod:`ontheclock.prediction.switching`).

What the model believes about one manager is a *belief*: made by
:meth:`LogitMixture.start`, moved on after each of his picks by
:meth:`LogitMixture.update`, and read with :meth:`LogitMixture.weights`. Callers treat
it as opaque: it is the style log-probabilities for a model without switching, and for
one with, the log-probabilities of present with each style, away with each style, and
never there.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.special import log_ndtr

from ontheclock.domain.enums import Presence
from ontheclock.prediction.calibration import AvailabilityCalibration
from ontheclock.prediction.features import (
    ADDED_FEATURES,
    FA,
    FEATURE_NAMES,
    FG,
    FR,
    N_FEATURES,
    RANK_BLOCK,
    RANK_NAMES,
    Weights,
    alt_raw,
    draft_progress,
    group_feature_index,
    group_features,
    logsumexp,
    utilities,
)
from ontheclock.prediction.leans import LeanWeights
from ontheclock.prediction.room import FormatStart
from ontheclock.prediction.stacks import Stacks, stack_utility
from ontheclock.prediction.state import BatchState, DraftSpec
from ontheclock.prediction.switching import ACCOUNT, NO_ACCOUNT, Switching
from ontheclock.prediction.switching import held as switching_held
from ontheclock.prediction.switching import start as switching_start
from ontheclock.prediction.switching import step as switching_step
from ontheclock.prediction.switching import weights as switching_weights
from ontheclock.prediction.universe import G, Universe

Array = NDArray[np.float64]

MODEL_FORMAT = 2
MAX_SURPRISE = 50.0
"""Cap (in nats) on how much one pick can count against a model or an archetype (the
switching step caps the same way)."""
_LOG_SQRT_2PI = 0.5 * math.log(2 * math.pi)

_QB, _TE, _K, _DEF = 0, 3, 4, 5


def autopick_init() -> Weights:
    """Starting weights of the autopick style: take the best-ranked player, unless the
    roster has no room for the position or already has its starters there, and leave
    kickers and defenses to the last two rounds."""
    group = np.zeros(FG)
    rank = np.zeros(FR)
    rank[RANK_NAMES.index("rank1")] = 2.0
    rank[RANK_NAMES.index("log_rank")] = -2.0
    group[group_feature_index("no_slot")] = -8.0
    for g, penalty in ((_QB, -2.0), (_TE, -2.0), (_K, -5.0), (_DEF, -5.0)):
        group[group_feature_index("has_starters", g)] = penalty
    for g in (_K, _DEF):
        group[group_feature_index("intercept", g)] = -6.0
        group[group_feature_index("final_two_rounds", g)] = 6.0
    return Weights(alt=np.zeros(FA), group=group, rank=rank)


def autopick_free_mask() -> NDArray[np.bool_]:
    """Which weights the autopick style may learn: how strictly it follows the ranking
    and its roster-fit rules. Everything else (value against the current pick, draft
    stage curves, streaks, league runs) stays at zero, which is what keeps this
    component meaning "drafts straight off the list"."""
    free = np.zeros(N_FEATURES, dtype=bool)
    free[RANK_BLOCK] = True
    for name in ("intercept", "final_two_rounds", "has_starters", "two_spare"):
        for g in range(G):
            free[FA + group_feature_index(name, g)] = True
    free[FA + group_feature_index("no_slot")] = True
    return free


def _weights(stored: Sequence[float], names: tuple[str, ...]) -> Weights:
    """One style's weights as a model file stores them under ``names``. A file written
    before the features in :data:`ADDED_FEATURES` existed lacks them: it loads with
    their weights at zero, which is the model it was (a zero weight adds nothing to
    any player). Any other difference is a model this code can't read."""
    vector = np.asarray(stored, dtype=np.float64)
    if names == FEATURE_NAMES:
        return Weights.from_vector(vector)
    missing = set(FEATURE_NAMES) - set(names)
    if (
        vector.shape != (len(names),)
        or not missing <= ADDED_FEATURES
        or names != tuple(name for name in FEATURE_NAMES if name not in missing)
    ):
        raise ValueError("model was trained with a different feature set; retrain it")
    placed = dict(zip(names, vector.tolist(), strict=True))
    return Weights.from_vector(np.array([placed.get(name, 0.0) for name in FEATURE_NAMES]))


@dataclass
class LogitMixture:
    """K learned components (archetypes), optionally plus the autopick style."""

    components: list[Weights]
    log_prior: Array
    """log P(archetype), length K (+1 with autopick, which comes last)."""
    autopick: Weights | None = None
    name: str = "choice"
    meta: dict[str, Any] = field(default_factory=dict)
    availability_calibration: AvailabilityCalibration | None = None
    """The correction for this model's simulated availability odds, if one was fitted
    (see :mod:`ontheclock.prediction.calibration`). It belongs to these weights: a
    refitted model needs a refitted correction."""
    switching: Switching | None = None
    """Fitted rates of leaving for autopick and coming back, pick by pick. ``None``: a
    manager keeps one style (autopick included) for the whole draft."""
    stacks: Stacks | None = None
    """Fitted same-team stack offsets for the learned styles (see
    :mod:`ontheclock.prediction.stacks`). ``None``: none (files from before them)."""
    leans: LeanWeights | None = None
    """Fitted weights of the per-player "own guys" offsets for a manager with earlier
    drafts this season (see :mod:`ontheclock.prediction.leans`). ``None``: off, and the
    model behaves as it did before them."""
    empty_seat_autopick: float | None = None
    """Fitted share of seats no account holds that are on autopick for the whole draft
    (the platform fills an empty team, a mock's CPU seats). Such a seat starts from
    this instead of the autopick share of all seats. ``None``: seats start alike."""
    room_share: float | None = None
    """How far a team's starting point moves to the mean of the other teams' beliefs
    (see :mod:`ontheclock.prediction.room`). ``None`` or 0: off."""
    format_start: FormatStart | None = None
    """Where a team without a history starts, by the league's format."""

    def __post_init__(self) -> None:
        if self.room_share is not None and not 0.0 <= self.room_share < 1.0:
            raise ValueError("the room share must be at least 0 and below 1")
        if not self.components:
            raise ValueError("need at least one component")
        if self.switching is not None and self.autopick is None:
            raise ValueError("switching needs the autopick style")
        if self.empty_seat_autopick is not None:
            if self.autopick is None:
                raise ValueError("the empty-seat share needs the autopick style")
            if not 0.0 < self.empty_seat_autopick < 1.0:
                raise ValueError("the empty-seat share must be strictly between 0 and 1")
        expected = len(self.components) + int(self.autopick is not None)
        self.log_prior = np.asarray(self.log_prior, dtype=np.float64)
        if self.log_prior.shape != (expected,):
            raise ValueError(f"log_prior must have {expected} entries")
        if self.format_start is not None and self.format_start.weights.shape[1] != expected:
            raise ValueError(f"the format start needs {expected} columns")
        if not np.all(np.isfinite(self.log_prior)):
            raise ValueError("log_prior must be finite")
        self.log_prior = self.log_prior - logsumexp(self.log_prior)

    @classmethod
    def single(cls, weights: Weights, name: str = "choice") -> LogitMixture:
        return cls(components=[weights], log_prior=np.zeros(1), name=name)

    @property
    def all_components(self) -> list[Weights]:
        return [*self.components, *([self.autopick] if self.autopick is not None else [])]

    @property
    def n_components(self) -> int:
        return len(self.all_components)

    @property
    def shares(self) -> Array:
        """Population share of each component."""
        return np.asarray(np.exp(self.log_prior))

    # ------------------------------------------------------------ prediction

    def component_log_probs(
        self,
        universe: Universe,
        state: BatchState,
        team: int,
        pick_no: int,
        lean: NDArray[np.float32] | None = None,
    ) -> Array:
        """(K, runs, players) log P(player | component); ``-inf`` for players the team
        can't take (already drafted, or of a position the team is full at). ``lean``:
        the team's per-player offset (:func:`ontheclock.prediction.leans.lean_offset`),
        added to the learned styles' utilities like the stack offsets; ``None`` adds
        nothing, exactly as before."""
        raw = alt_raw(universe, state.spec, pick_no)
        progress = draft_progress(state.spec, pick_no)
        group_f = group_features(state, team, pick_no, universe.group)
        allowed = state.open_to(team, universe.group)
        ranks = state.ranks(allowed)
        by_style = [
            utilities(w, raw, group_f, ranks, universe.group, allowed, progress)
            for w in self.components
        ]
        stack_u = stack_utility(self.stacks, universe, state, team)
        if lean is not None:
            stack_u = lean[None, :] if stack_u is None else stack_u + lean[None, :]
        if stack_u is not None:
            # Unavailable players stay at -inf; the autopick style gets no offset.
            by_style = [u + stack_u for u in by_style]
        if self.autopick is not None:
            if universe.list_order is not None:
                # Autopick drafts from the room's own list, where that is known.
                ranks = state.ranks(allowed, universe.list_order)
            by_style.append(
                utilities(self.autopick, raw, group_f, ranks, universe.group, allowed, progress)
            )
        u = np.stack(by_style)
        return np.asarray(u - logsumexp(u, axis=-1, keepdims=True))

    def log_probs(
        self,
        universe: Universe,
        state: BatchState,
        team: int,
        pick_no: int,
        log_posterior: Array | None = None,
        lean: NDArray[np.float32] | None = None,
    ) -> Array:
        """(players,) log P(player) for a single-run state, mixed over components with
        the team's current belief (``log_posterior``; the starting one if not given)."""
        if state.runs != 1:
            raise ValueError("log_probs needs a single-run state")
        lp = self.component_log_probs(universe, state, team, pick_no, lean)[:, 0, :]
        weights = self.weights(self.start() if log_posterior is None else log_posterior)
        return logsumexp(lp + weights[:, None], axis=0)

    # ---------------------------------------------------------------- beliefs

    def start(
        self,
        log_prior: Array | None = None,
        *,
        empty_seat: bool = False,
        format_features: Array | None = None,
    ) -> Array:
        """The belief about a manager before his first pick. ``log_prior``: his own
        starting log-probabilities over the components (from past drafts); the
        population shares if not given, or for a seat no account holds
        (``empty_seat``) the shares of such seats (:meth:`shares_for`).
        ``format_features``: the league's format, for a model with a format start."""
        prior = (
            self.shares_for(empty_seat=empty_seat, format_features=format_features)
            if log_prior is None
            else np.asarray(log_prior, dtype=np.float64)
        )
        if prior.shape != self.log_prior.shape:
            raise ValueError(f"a prior needs {self.log_prior.shape[0]} entries")
        prior = prior - logsumexp(prior)
        return prior if self.switching is None else switching_start(prior, self.switching)

    def shares_for(self, *, empty_seat: bool, format_features: Array | None = None) -> Array:
        """Log-shares of the components for a seat: everybody's, or for a seat no
        account holds (when that share was fitted) autopick at the fitted share and
        the styles in their usual proportions in what is left."""
        base = self.log_prior
        if self.format_start is not None and format_features is not None:
            base = self.format_start.log_shares(base, format_features)
        share = self.empty_seat_autopick
        if not empty_seat or share is None:
            return base
        styles = base[:-1] - logsumexp(base[:-1])
        return np.concatenate([styles + np.log1p(-share), [np.log(share)]])

    def weights(self, belief: Array) -> Array:
        """(K (+1),) log-probability that each component (autopick last) makes the
        manager's next pick."""
        return belief if self.switching is None else switching_weights(belief)

    def hold(self, belief: Array, presence: Presence) -> Array:
        """``belief`` as the user's word about the manager leaves it: on autopick for
        sure, at the keyboard for sure, or (``AUTO``) as it was. A model without the
        autopick style has nothing to hold. The belief the picks built is not lost:
        this is applied on top of it each time, so taking the word back restores it."""
        if presence is Presence.AUTO or self.autopick is None:
            return belief
        if self.switching is not None:
            out = switching_held(belief, present=presence is Presence.PRESENT)
        else:
            out = np.full_like(belief, -np.inf)
            if presence is Presence.PRESENT:
                total = logsumexp(belief[:-1])
                out[:-1] = belief[:-1] - total if np.isfinite(total) else -np.inf
            else:
                out[-1] = 0.0
        if np.isfinite(out).any():
            return out
        # His picks left his own styles no weight at all: start them from the shares.
        styles = self.log_prior[:-1] - logsumexp(self.log_prior[:-1])
        out[: styles.shape[0]] = styles
        return out

    def update(
        self,
        belief: Array,
        component_log_prob_of_pick: Array,
        account_known: bool | None = None,
    ) -> Array:
        """Exact Bayes update of the belief about one manager after his pick.

        ``account_known``: whether the platform recorded an account for the pick
        (``None``: it doesn't say). Only a model with switching rates that use the flag
        reads it. A pick every component calls impossible carries no information about
        the style (rather than turning the belief into NaN); with switching rates the
        present/away move still applies.
        """
        if self.switching is not None:
            flag = (
                None
                if account_known is None
                else np.asarray(ACCOUNT if account_known else NO_ACCOUNT, dtype=np.int64)
            )
            following, _ = switching_step(
                belief, np.asarray(component_log_prob_of_pick), self.switching, flag
            )
            return following
        evidence = np.maximum(component_log_prob_of_pick, -MAX_SURPRISE)
        post = belief + evidence
        return np.asarray(post - logsumexp(post))

    # ---------------------------------------------------------------- storage

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": MODEL_FORMAT,
            "kind": "logit_mixture",
            "name": self.name,
            "feature_names": list(FEATURE_NAMES),
            "log_prior": self.log_prior.tolist(),
            "components": [w.vector().tolist() for w in self.components],
            "autopick": None if self.autopick is None else self.autopick.vector().tolist(),
            "meta": self.meta,
            "switching": None if self.switching is None else self.switching.to_dict(),
            "empty_seat_autopick": self.empty_seat_autopick,
            "stacks": None if self.stacks is None else self.stacks.to_dict(),
            "leans": None if self.leans is None else self.leans.to_dict(),
            "room_share": self.room_share,
            "format_start": None if self.format_start is None else self.format_start.to_dict(),
            "availability_calibration": (
                None
                if self.availability_calibration is None
                else self.availability_calibration.to_dict()
            ),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LogitMixture:
        if data.get("kind") != "logit_mixture" or data.get("format") != MODEL_FORMAT:
            raise ValueError("not a logit mixture model file of this version")
        names = tuple(data.get("feature_names", ()))
        auto = data.get("autopick")
        correction = data.get("availability_calibration")
        switching = data.get("switching")  # absent in files written before it existed
        return cls(
            components=[_weights(c, names) for c in data["components"]],
            log_prior=np.asarray(data["log_prior"]),
            autopick=None if auto is None else _weights(auto, names),
            name=str(data.get("name", "model")),
            meta=dict(data.get("meta", {})),
            availability_calibration=(
                None if correction is None else AvailabilityCalibration.from_dict(correction)
            ),
            switching=None if switching is None else Switching.from_dict(switching),
            empty_seat_autopick=(
                None if (share := data.get("empty_seat_autopick")) is None else float(share)
            ),
            stacks=None if (stacks := data.get("stacks")) is None else Stacks.from_dict(stacks),
            leans=None if (leans := data.get("leans")) is None else LeanWeights.from_dict(leans),
            room_share=None if (room := data.get("room_share")) is None else float(room),
            format_start=(
                None if (fmt := data.get("format_start")) is None else FormatStart.from_dict(fmt)
            ),
        )


@dataclass
class AdpNoiseModel:
    """Baseline: slots drawn around ADP; the earliest available draw is taken.

    A simulation draws every player's slot once per run and keeps it, so a player who
    slides in a run keeps sliding. The pick probabilities (:meth:`log_probs`) can't
    condition on that history and treat each pick's draws as fresh, which is why the two
    uses get their own spread multipliers: each is fitted on the score it is judged by,
    so the baseline is as strong as this simple idea allows.
    """

    scale: float = 1.0
    """Multiplier on each player's ADP spread for pick probabilities (fitted on
    log-loss)."""
    sim_scale: float | None = None
    """Multiplier for simulations (fitted on the availability Brier score); ``None``
    means use ``scale``."""
    grid_points: int = 400
    name: str = "adp_noise"

    def __post_init__(self) -> None:
        if not self.scale > 0 or (self.sim_scale is not None and not self.sim_scale > 0):
            raise ValueError("scale must be > 0")

    def _params(self, universe: Universe, spec: DraftSpec, scale: float) -> tuple[Array, Array]:
        mean = universe.expected_pick(spec.teams)
        sd = np.maximum(universe.spread(spec.teams) * scale, 0.25)
        return mean, sd

    def log_probs(self, universe: Universe, state: BatchState, team: int, pick_no: int) -> Array:
        """(players,) log P(player is the earliest draw among those the team may take)."""
        del pick_no  # the baseline ignores when; who matters only for position limits
        if state.runs != 1:
            raise ValueError("log_probs needs a single-run state")
        avail = state.open_to(team, universe.group)[0]
        mean, sd = self._params(universe, state.spec, self.scale)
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
        mean, sd = self._params(universe, spec, self.sim_scale or self.scale)
        return np.asarray(mean[None, :] + sd[None, :] * rng.standard_normal((runs, universe.size)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": MODEL_FORMAT,
            "kind": "adp_noise",
            "scale": self.scale,
            "sim_scale": self.sim_scale,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AdpNoiseModel:
        if data.get("kind") != "adp_noise":
            raise ValueError("not an ADP-noise model file")
        sim_scale = data.get("sim_scale")
        return cls(
            scale=float(data["scale"]),
            sim_scale=None if sim_scale is None else float(sim_scale),
        )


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
    "MAX_SURPRISE",
    "AdpNoiseModel",
    "LogitMixture",
    "PickModel",
    "load_model",
    "save_model",
]
