"""Scoring pick models on held-out drafts.

For every model, on every held-out draft, replayed pick by pick with the true history:

* **Pick log-loss** of the player actually taken, plus top-1 and top-5 hit rates.
  Archetype models update each manager's style probabilities after every real pick,
  exactly as they would live.
* **Availability Brier score and calibration**: one random team per draft plays "the
  user". After each of its picks, the model simulates the picks until its next one, and
  ``P(available)`` for the top ``availability_top`` players by ADP is compared with what
  really happened. This scores the number the product shows.
* **Run tests**: after a team took 2, 3, 4 or 5+ players of one position in a row, the
  predicted chance it takes that position again, against how often it really did.

All models see the same picks, so the numbers are directly comparable. :func:`compare`
says one model beats another only if its log-loss is lower by more than resampling the
held-out drafts can explain (a paired bootstrap), and its availability Brier score is no
worse.
"""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.models import MAX_SURPRISE, LogitMixture, PickModel
from ontheclock.prediction.simulate import simulate_availability
from ontheclock.prediction.state import BatchState, DraftSpec
from ontheclock.prediction.training import replay
from ontheclock.prediction.universe import Universe

Array = NDArray[np.float64]

CALIBRATION_BINS = 10
RUN_LENGTHS = (2, 3, 4, 5)
BOOTSTRAP_SAMPLES = 2000


@dataclass(frozen=True)
class DraftTotals:
    """One model's sums over one held-out draft (what the bootstrap resamples)."""

    nll: float
    picks: int
    brier_sum: float
    brier_n: int


@dataclass(frozen=True)
class _Rng:
    """Independent, reproducible random streams for one draft."""

    seed: int
    draft_hash: str

    def for_(self, purpose: str) -> np.random.Generator:
        digest = hashlib.sha256(f"{self.draft_hash}:{purpose}".encode()).digest()
        return np.random.default_rng([abs(self.seed), int.from_bytes(digest[:8], "big")])


@dataclass
class _Acc:
    picks: int = 0
    nll: float = 0.0
    top1: int = 0
    top5: int = 0
    brier_sum: float = 0.0
    brier_n: int = 0
    calib_p: Array = field(default_factory=lambda: np.zeros(CALIBRATION_BINS))
    calib_hit: Array = field(default_factory=lambda: np.zeros(CALIBRATION_BINS))
    calib_n: Array = field(default_factory=lambda: np.zeros(CALIBRATION_BINS))
    run_p: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    run_hit: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    run_n: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    per_draft: list[DraftTotals] = field(default_factory=list)


@dataclass(frozen=True)
class ModelScore:
    name: str
    picks: int
    log_loss: float
    top1: float
    top5: float
    availability_points: int
    brier: float
    calibration: tuple[tuple[float, float, int], ...]
    """Per bin: (mean predicted P(available), observed rate, count)."""
    run_tests: dict[int, tuple[float, float, int]]
    """Run length -> (mean predicted P(same position again), observed rate, count)."""
    per_draft: tuple[DraftTotals, ...] = ()
    """Sums per held-out draft, in evaluation order."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "picks": self.picks,
            "log_loss": self.log_loss,
            "top1": self.top1,
            "top5": self.top5,
            "availability_points": self.availability_points,
            "brier": self.brier,
            "calibration": [list(b) for b in self.calibration],
            "run_tests": {str(k): list(v) for k, v in self.run_tests.items()},
        }


@dataclass(frozen=True)
class EvalConfig:
    sim_runs: int = 300
    availability_top: int = 40
    seed: int = 0
    max_windows_per_draft: int | None = None
    score_picks: bool = True
    """False skips the per-pick scores (log-loss, top-k, run tests) and only scores
    availability. Models that adapt per manager still follow every pick."""


def _finalize(name: str, a: _Acc) -> ModelScore:
    calib = tuple(
        (
            float(a.calib_p[i] / a.calib_n[i]) if a.calib_n[i] else 0.0,
            float(a.calib_hit[i] / a.calib_n[i]) if a.calib_n[i] else 0.0,
            int(a.calib_n[i]),
        )
        for i in range(CALIBRATION_BINS)
    )
    runs = {
        length: (
            a.run_p[length] / a.run_n[length],
            a.run_hit[length] / a.run_n[length],
            a.run_n[length],
        )
        for length in RUN_LENGTHS
        if a.run_n[length]
    }
    return ModelScore(
        name=name,
        picks=a.picks,
        log_loss=a.nll / a.picks if a.picks else float("nan"),
        top1=a.top1 / a.picks if a.picks else float("nan"),
        top5=a.top5 / a.picks if a.picks else float("nan"),
        availability_points=a.brier_n,
        brier=a.brier_sum / a.brier_n if a.brier_n else float("nan"),
        calibration=calib,
        run_tests=runs,
        per_draft=tuple(a.per_draft),
    )


def evaluate(
    models: Mapping[str, PickModel],
    drafts: Sequence[tuple[CorpusDraft, Universe, DraftSpec]],
    config: EvalConfig | None = None,
) -> dict[str, ModelScore]:
    """Score every model on the same held-out drafts."""
    config = config or EvalConfig()
    accs = {name: _Acc() for name in models}
    for draft, universe, spec in drafts:
        # Randomness depends only on the seed, the draft and the model's name, so adding
        # or removing a model never changes which team plays the user or another
        # model's simulations.
        rng = _Rng(config.seed, draft.draft_hash)
        before = {
            name: (acc.nll, acc.picks, acc.brier_sum, acc.brier_n) for name, acc in accs.items()
        }
        _evaluate_draft(models, accs, draft, universe, spec, config, rng)
        for name, acc in accs.items():
            b = before[name]
            acc.per_draft.append(
                DraftTotals(
                    acc.nll - b[0], acc.picks - b[1], acc.brier_sum - b[2], acc.brier_n - b[3]
                )
            )
    return {name: _finalize(name, acc) for name, acc in accs.items()}


def _evaluate_draft(
    models: Mapping[str, PickModel],
    accs: dict[str, _Acc],
    draft: CorpusDraft,
    universe: Universe,
    spec: DraftSpec,
    config: EvalConfig,
    rng: _Rng,
) -> None:
    user = int(rng.for_("user").integers(spec.teams))
    sim_rngs = {name: rng.for_(f"model:{name}") for name in models}
    # Keeper slots are not decisions: the user's windows run between their real picks,
    # and nobody picks at another team's keeper slot (the player is already off the
    # board, see ``replay``).
    keeper_picks = {p.pick_no for p in draft.picks if p.is_keeper}
    user_picks = [
        n
        for n in range(1, spec.total_picks + 1)
        if spec.order[n - 1] == user and n not in keeper_picks
    ]
    taken_at = {
        universe.index[p.player_id]: p.pick_no for p in draft.picks if p.player_id in universe.index
    }
    posteriors: dict[str, dict[int, Array]] = {
        name: {t: m.log_prior.copy() for t in range(spec.teams)}
        for name, m in models.items()
        if isinstance(m, LogitMixture)
    }
    windows = 0
    for step in replay(draft, universe, spec):
        pick_no = step.pick.pick_no
        if not step.pick.is_keeper and step.chosen >= 0:
            chosen_group = int(universe.group[step.chosen])
            run_len = _current_run(step.state, step.team)
            for name, model in models.items():
                acc = accs[name]
                if isinstance(model, LogitMixture):
                    comp = model.component_log_probs(universe, step.state, step.team, pick_no)[
                        :, 0, :
                    ]
                    prior = posteriors[name][step.team]
                    lp = np.logaddexp.reduce(comp + prior[:, None], axis=0)
                    posteriors[name][step.team] = model.update(prior, comp[:, step.chosen])
                elif config.score_picks:
                    lp = model.log_probs(universe, step.state, step.team, pick_no)
                if not config.score_picks:
                    continue
                acc.picks += 1
                acc.nll -= float(max(lp[step.chosen], -MAX_SURPRISE))
                order = np.argsort(-lp)
                acc.top1 += int(order[0] == step.chosen)
                acc.top5 += int(step.chosen in order[:5])
                if run_len is not None:
                    group, length = run_len
                    key = min(length, RUN_LENGTHS[-1])
                    if key in RUN_LENGTHS:
                        p_same = float(np.exp(lp[universe.group == group]).sum())
                        acc.run_p[key] += p_same
                        acc.run_hit[key] += float(chosen_group == group)
                        acc.run_n[key] += 1
        # Availability window after the user's pick.
        if step.team != user or pick_no not in user_picks:
            continue
        if config.max_windows_per_draft is not None and windows >= config.max_windows_per_draft:
            continue
        nxt = next((n for n in user_picks if n > pick_no), None)
        if nxt is None:
            continue
        upcoming = [
            (int(spec.order[n - 1]), n) for n in range(pick_no + 1, nxt) if n not in keeper_picks
        ]
        if not upcoming:
            continue
        after = step.state_after()
        avail = np.flatnonzero(after.available[0])[: config.availability_top]
        if avail.size == 0:
            continue
        outcome = np.array([taken_at.get(int(j), 10**9) >= nxt for j in avail], dtype=float)
        windows += 1
        for name, model in models.items():
            result = simulate_availability(
                model,
                universe,
                after,
                upcoming,
                runs=config.sim_runs,
                rng=sim_rngs[name],
                log_posteriors=posteriors.get(name),
            )
            p = result.p_available[avail]
            acc = accs[name]
            acc.brier_sum += float(np.sum((p - outcome) ** 2))
            acc.brier_n += int(avail.size)
            bins = np.minimum((p * CALIBRATION_BINS).astype(int), CALIBRATION_BINS - 1)
            np.add.at(acc.calib_p, bins, p)
            np.add.at(acc.calib_hit, bins, outcome)
            np.add.at(acc.calib_n, bins, 1)


def _current_run(state: BatchState, team: int) -> tuple[int, int] | None:
    """(group, length) of the team's current same-position streak, if any."""
    last = int(state.last_group[0, team])
    if last < 0:
        return None
    return last, int(state.run_length[0, team])


def _bootstrap_interval(
    delta_sums: Array, counts_a: Array, counts_b: Array, seed: int
) -> tuple[float, float]:
    """95% interval of a difference in means (a - b), resampling drafts in pairs.
    ``delta_sums`` is each draft's (sum for a) - (sum for b); the counts are how many
    points each sum covers and must match between the two models."""
    usable = len(delta_sums) >= 2 and counts_a.sum() > 0 and np.array_equal(counts_a, counts_b)
    if not usable:
        return (math.nan, math.nan)
    rng = np.random.default_rng(seed)
    idx = rng.integers(len(delta_sums), size=(BOOTSTRAP_SAMPLES, len(delta_sums)))
    deltas = delta_sums[idx].sum(axis=1) / np.maximum(counts_a[idx].sum(axis=1), 1.0)
    lo, hi = np.percentile(deltas, [2.5, 97.5])
    return (float(lo), float(hi))


def compare(
    scores: Mapping[str, ModelScore], challenger: str, incumbent: str, *, seed: int = 0
) -> dict[str, Any]:
    """Does ``challenger`` beat ``incumbent``?

    Its log-loss must be lower, with the whole 95% bootstrap interval of the difference
    below zero, and its availability Brier score must not be worse by more than
    resampling the held-out drafts can explain (interval not entirely above zero). With
    fewer than two drafts there are no intervals and the plain differences decide.
    """
    a, b = scores[challenger], scores[incumbent]
    pa, pb = a.per_draft, b.per_draft
    if len(pa) != len(pb):
        pa = pb = ()

    def column(rows: Sequence[DraftTotals], name: str) -> Array:
        return np.asarray([getattr(r, name) for r in rows], dtype=np.float64)

    ll_delta = a.log_loss - b.log_loss
    ll_lo, ll_hi = _bootstrap_interval(
        column(pa, "nll") - column(pb, "nll"), column(pa, "picks"), column(pb, "picks"), seed
    )
    brier_delta = a.brier - b.brier
    br_lo, br_hi = _bootstrap_interval(
        column(pa, "brier_sum") - column(pb, "brier_sum"),
        column(pa, "brier_n"),
        column(pb, "brier_n"),
        seed + 1,
    )
    ll_better = ll_delta < 0 and (math.isnan(ll_hi) or ll_hi < 0)
    if math.isnan(brier_delta):
        brier_ok = True  # no availability windows were scored
    elif math.isnan(br_lo):
        brier_ok = brier_delta <= 0
    else:
        brier_ok = br_lo <= 0
    return {
        "challenger": challenger,
        "incumbent": incumbent,
        "log_loss_delta": ll_delta,
        "log_loss_delta_ci95": [ll_lo, ll_hi],
        "brier_delta": brier_delta,
        "brier_delta_ci95": [br_lo, br_hi],
        "beats": bool(ll_better and brier_ok),
    }


def format_report(
    scores: Mapping[str, ModelScore], comparisons: Sequence[Mapping[str, Any]]
) -> str:
    lines = [
        f"{'model':<22} {'picks':>7} {'log-loss':>9} {'top-1':>7} {'top-5':>7} {'brier':>8}",
    ]
    for s in scores.values():
        lines.append(
            f"{s.name:<22} {s.picks:>7} {s.log_loss:>9.4f} {s.top1:>7.3f} {s.top5:>7.3f} "
            f"{s.brier:>8.4f}"
        )
    for c in comparisons:
        verdict = "BEATS" if c["beats"] else "does NOT beat"
        lines.append(
            f"{c['challenger']} {verdict} {c['incumbent']} "
            f"(log-loss {c['log_loss_delta']:+.4f}, 95% interval "
            f"{c['log_loss_delta_ci95'][0]:+.4f} to {c['log_loss_delta_ci95'][1]:+.4f}; "
            f"brier {c['brier_delta']:+.4f}, 95% interval "
            f"{c['brier_delta_ci95'][0]:+.4f} to {c['brier_delta_ci95'][1]:+.4f})"
        )
    for s in scores.values():
        if s.run_tests:
            parts = ", ".join(
                f"{k}{'+' if k == RUN_LENGTHS[-1] else ''}: pred {p:.2f} vs real {h:.2f} (n={n})"
                for k, (p, h, n) in sorted(s.run_tests.items())
            )
            lines.append(f"run test {s.name}: {parts}")
    return "\n".join(lines)


__all__ = ["DraftTotals", "EvalConfig", "ModelScore", "compare", "evaluate", "format_report"]
