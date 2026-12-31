"""Scoring pick models on held-out drafts.

For every model, on every held-out draft, replayed pick by pick with the true history:

* **Pick log-loss** of the player actually taken, plus top-1 and top-5 hit rates.
  Archetype models update each manager's style probabilities after every real pick,
  exactly as they would live.
* **Availability Brier score and calibration**: one random team per draft plays "the
  user". After each of its picks, the model simulates the picks until its next one, and
  ``P(available)`` for the top ``availability_top`` players by ADP is compared with what
  really happened. This scores the number the product shows.
  A model that carries an availability correction (see
  :mod:`ontheclock.prediction.calibration`) is scored twice on the same simulations:
  as simulated, and corrected. Both are also broken down by how many picks ahead the
  window looks and by how overdue the player already was, to show where odds go wrong.
* **By round**: the pick scores and the availability error of rounds 1 to 8 and 9 on,
  and of rounds 1 to :data:`EARLY_ROUNDS` pooled, since early rounds matter most and
  a whole-draft average can hide a loss there. An availability window counts for the
  round of the user's pick that opened it.
* **Run tests**: after a team took 2, 3, 4 or 5+ players of one position in a row, the
  predicted chance it takes that position again, against how often it really did.

All models see the same picks, so the numbers are directly comparable. :func:`compare`
says one model beats another only if its log-loss is lower by more than resampling the
held-out drafts can explain (a paired bootstrap), and its availability Brier score is no
worse. It also says whether the challenger is reliably worse in the early rounds.
"""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.calibration import LATE_FROM, AvailabilityCalibration
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.models import MAX_SURPRISE, LogitMixture, PickModel
from ontheclock.prediction.room import corpus_features, shared_belief, shared_beliefs
from ontheclock.prediction.simulate import simulate_availability
from ontheclock.prediction.state import BatchState, DraftSpec
from ontheclock.prediction.training import replay
from ontheclock.prediction.universe import Universe
from ontheclock.workers import run_jobs

Array = NDArray[np.float64]

CALIBRATION_BINS = 10
FINE_BINS = 50
"""Narrow bins of simulated odds, kept so a correction can be fitted from a score."""
AHEAD_EDGES = (4, 9, 16)
AHEAD_LABELS = ("1-3", "4-8", "9-15", "16+")
"""Breakdown by how many picks the window simulates."""
OVERDUE_EDGES = (-6.0, 6.0, *LATE_FROM)
OVERDUE_LABELS = ("not due yet", "about due", "6-18 past", "18-36 past", "36+ past")
"""Breakdown by (first simulated pick) - (the player's expected pick): how far past
his usual slot the player already was when the window opened."""
AWAY_LABELS = ("no account", "account")
"""Picks by whether the platform recorded an account for them."""
RUN_LENGTHS = (2, 3, 4, 5)
BOOTSTRAP_SAMPLES = 2000
EARLY_ROUNDS = 4
"""Rounds 1 to this are also pooled and compared on their own."""
ROUND_LABELS = ("1", "2", "3", "4", "5", "6", "7", "8", "9+")


@dataclass(frozen=True)
class DraftTotals:
    """One model's sums over one held-out draft (what the bootstrap resamples)."""

    nll: float
    picks: int
    brier_sum: float
    brier_n: int
    corrected_brier_sum: float = 0.0
    """The same points scored after the model's availability correction (equal to
    ``brier_sum`` for a model without one)."""
    teams: int = 0
    """The draft's league size (0: not recorded)."""
    early_nll: float = 0.0
    early_picks: int = 0
    """Log-loss sum and count of the picks in rounds 1 to :data:`EARLY_ROUNDS`."""
    early_brier_sum: float = 0.0
    early_brier_n: int = 0
    """Error sum, of the odds as shown (corrected, if the model has a correction), and
    count of the availability points of windows opened in those rounds."""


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
    fine: Array = field(default_factory=lambda: np.zeros((FINE_BINS, 3)))
    """Per narrow bin of simulated odds: sum of odds, sum of outcomes, count."""
    fine_late: Array = field(default_factory=lambda: np.zeros((len(LATE_FROM), FINE_BINS, 3)))
    """The same for the points of each band of late players alone."""
    corrected_brier_sum: float = 0.0
    corrected_calib: Array = field(default_factory=lambda: np.zeros((CALIBRATION_BINS, 3)))
    ahead: Array = field(default_factory=lambda: np.zeros((len(AHEAD_LABELS), 4)))
    overdue: Array = field(default_factory=lambda: np.zeros((len(OVERDUE_LABELS), 4)))
    """Per bucket: sum of simulated odds, sum of corrected odds, sum of outcomes, count."""
    away: Array = field(default_factory=lambda: np.zeros((2, 2)))
    """For a model with switching, per pick without (row 0) and with (row 1) a recorded
    account: sum of the chance the manager was away, judged before the pick; count."""
    round_picks: Array = field(default_factory=lambda: np.zeros((len(ROUND_LABELS), 4)))
    """Per :data:`ROUND_LABELS` row: log-loss sum, first-guess hits, first-five hits,
    picks."""
    round_odds: Array = field(default_factory=lambda: np.zeros((len(ROUND_LABELS), 5)))
    """Per row: squared error as simulated, squared error corrected, sum of odds as
    shown, sum of outcomes, count."""
    run_p: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    run_hit: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    run_n: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    per_draft: list[DraftTotals] = field(default_factory=list)

    def add(self, other: _Acc) -> None:
        """Take in another draft's (or run of drafts') totals, after this one's."""
        for name in ("picks", "nll", "top1", "top5", "brier_sum", "brier_n", "corrected_brier_sum"):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        for name in _ARRAYS:
            getattr(self, name)[...] += getattr(other, name)
        for name in ("run_p", "run_hit", "run_n"):
            mine = getattr(self, name)
            for length, value in getattr(other, name).items():
                mine[length] += value
        self.per_draft.extend(other.per_draft)


_ARRAYS = (
    "calib_p",
    "calib_hit",
    "calib_n",
    "fine",
    "fine_late",
    "corrected_calib",
    "ahead",
    "overdue",
    "away",
    "round_picks",
    "round_odds",
)


@dataclass(frozen=True)
class RoundScore:
    """One model's scores over the picks, and the availability windows, of one round
    or a run of rounds. ``None`` where there was nothing to score."""

    picks: int
    log_loss: float | None
    top1: float | None
    top5: float | None
    availability_points: int
    brier: float | None
    """Of the odds as simulated."""
    corrected_brier: float | None
    """``None`` also for a model without a correction."""
    said: float | None
    """Mean odds as shown: corrected, if the model has a correction."""
    real: float | None
    """How often those players were in fact still there."""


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
    calibration_fine: tuple[tuple[float, float, int], ...] = ()
    """Like ``calibration`` in :data:`FINE_BINS` narrow bins, empty bins left out.
    Always of the odds as simulated: this is what a correction is fitted from."""
    calibration_fine_late: dict[float, tuple[tuple[float, float, int], ...]] = field(
        default_factory=dict
    )
    """``calibration_fine`` of the players in each band of :data:`LATE_FROM` alone,
    by where the band starts: what the maps for late players are fitted from."""
    corrected_brier: float | None = None
    """Brier score after the model's availability correction; ``None`` for a model
    without one."""
    corrected_calibration: tuple[tuple[float, float, int], ...] = ()
    """``calibration`` of the corrected odds (binned by the corrected odds)."""
    by_picks_ahead: dict[str, tuple[float, float | None, float, int]] = field(default_factory=dict)
    by_overdue: dict[str, tuple[float, float | None, float, int]] = field(default_factory=dict)
    """Bucket -> (mean simulated odds, mean corrected odds or ``None``, observed rate,
    count). See :data:`AHEAD_LABELS` and :data:`OVERDUE_LABELS`."""
    away_by_account: dict[str, tuple[float, int]] = field(default_factory=dict)
    """For a model with switching: ``"no account"`` and ``"account"`` -> (mean chance
    the manager was away, judged before the pick; picks). If picks without an account
    are autopicks, the first is high and the second low."""
    by_round: dict[str, RoundScore] = field(default_factory=dict)
    """:data:`ROUND_LABELS` -> scores, rounds with nothing scored left out."""
    early: RoundScore | None = None
    """Rounds 1 to :data:`EARLY_ROUNDS` pooled."""

    @property
    def by_league_size(self) -> dict[int, tuple[float, int, int]]:
        """League size -> (log-loss, picks, drafts) over the held-out drafts of that
        size, smallest first. A change that helps overall can leave the rarer sizes
        behind; this is where that shows."""
        sums: dict[int, list[float]] = {}
        for row in self.per_draft:
            if row.teams and row.picks:
                total = sums.setdefault(row.teams, [0.0, 0, 0])
                total[0] += row.nll
                total[1] += row.picks
                total[2] += 1
        return {
            teams: (nll / picks, int(picks), int(drafts))
            for teams, (nll, picks, drafts) in sorted(sums.items())
        }

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "picks": self.picks,
            "log_loss": self.log_loss,
            "top1": self.top1,
            "top5": self.top5,
            "availability_points": self.availability_points,
            "brier": self.brier,
            "calibration": [list(b) for b in self.calibration],
            "calibration_fine": [list(b) for b in self.calibration_fine],
            "calibration_fine_late": {
                f"{start:g}": [list(b) for b in bins]
                for start, bins in self.calibration_fine_late.items()
            },
            "by_picks_ahead": {k: list(v) for k, v in self.by_picks_ahead.items()},
            "by_overdue": {k: list(v) for k, v in self.by_overdue.items()},
            "run_tests": {str(k): list(v) for k, v in self.run_tests.items()},
            "by_league_size": {str(k): list(v) for k, v in self.by_league_size.items()},
            "by_round": {k: asdict(v) for k, v in self.by_round.items()},
            "early": None if self.early is None else asdict(self.early),
        }
        if self.away_by_account:
            out["away_by_account"] = {k: list(v) for k, v in self.away_by_account.items()}
        if self.corrected_brier is not None:
            out["corrected_brier"] = self.corrected_brier
            out["corrected_calibration"] = [list(b) for b in self.corrected_calibration]
        return out


@dataclass(frozen=True)
class EvalConfig:
    sim_runs: int = 300
    availability_top: int = 40
    seed: int = 0
    max_windows_per_draft: int | None = None
    score_picks: bool = True
    """False skips the per-pick scores (log-loss, top-k, run tests) and only scores
    availability. Models that adapt per manager still follow every pick."""


def _bins(sums: Array, *, keep_empty: bool) -> tuple[tuple[float, float, int], ...]:
    """(mean odds, observed rate, count) per row of (sum of odds, sum of outcomes,
    count)."""
    return tuple(
        (float(p / n) if n else 0.0, float(hit / n) if n else 0.0, int(n))
        for p, hit, n in sums
        if n or keep_empty
    )


def _buckets(
    sums: Array, labels: Sequence[str], corrected: bool
) -> dict[str, tuple[float, float | None, float, int]]:
    return {
        label: (float(p / n), float(pc / n) if corrected else None, float(hit / n), int(n))
        for label, (p, pc, hit, n) in zip(labels, sums, strict=True)
        if n
    }


def _round_score(picks: Array, odds: Array, corrected: bool) -> RoundScore | None:
    """From one row (or a sum of rows) of ``round_picks`` and ``round_odds``."""
    nll, top1, top5, n = (float(x) for x in picks)
    brier, brier_c, said, real, points = (float(x) for x in odds)
    if not n and not points:
        return None
    return RoundScore(
        picks=int(n),
        log_loss=nll / n if n else None,
        top1=top1 / n if n else None,
        top5=top5 / n if n else None,
        availability_points=int(points),
        brier=brier / points if points else None,
        corrected_brier=brier_c / points if points and corrected else None,
        said=said / points if points else None,
        real=real / points if points else None,
    )


def _finalize(name: str, a: _Acc, corrected: bool) -> ModelScore:
    calib = _bins(np.stack([a.calib_p, a.calib_hit, a.calib_n], axis=1), keep_empty=True)
    runs = {
        length: (
            a.run_p[length] / a.run_n[length],
            a.run_hit[length] / a.run_n[length],
            a.run_n[length],
        )
        for length in RUN_LENGTHS
        if a.run_n[length]
    }
    rounds = {
        label: _round_score(a.round_picks[i], a.round_odds[i], corrected)
        for i, label in enumerate(ROUND_LABELS)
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
        calibration_fine=_bins(a.fine, keep_empty=False),
        calibration_fine_late={
            start: _bins(a.fine_late[i], keep_empty=False) for i, start in enumerate(LATE_FROM)
        },
        corrected_brier=(
            (a.corrected_brier_sum / a.brier_n if a.brier_n else float("nan"))
            if corrected
            else None
        ),
        corrected_calibration=_bins(a.corrected_calib, keep_empty=True) if corrected else (),
        by_picks_ahead=_buckets(a.ahead, AHEAD_LABELS, corrected),
        by_overdue=_buckets(a.overdue, OVERDUE_LABELS, corrected),
        away_by_account={
            label: (float(total / n), int(n))
            for label, (total, n) in zip(AWAY_LABELS, a.away, strict=True)
            if n
        },
        by_round={label: row for label, row in rounds.items() if row is not None},
        early=_round_score(
            a.round_picks[:EARLY_ROUNDS].sum(axis=0),
            a.round_odds[:EARLY_ROUNDS].sum(axis=0),
            corrected,
        ),
    )


def _correction(model: PickModel) -> AvailabilityCalibration | None:
    return model.availability_calibration if isinstance(model, LogitMixture) else None


DRAFT_WAIT_S = 1800.0
"""A worker that has not scored one draft in this long is stuck, not slow (a draft
takes seconds; a slow machine under load, a minute or two)."""


class EvaluationStuckError(RuntimeError):
    """A worker process did not come back with a draft's scores."""


Prepared = tuple[CorpusDraft, Universe, DraftSpec]
_shared: tuple[Mapping[str, PickModel], EvalConfig] | None = None


def _share(models: Mapping[str, PickModel], config: EvalConfig) -> None:
    """Set a worker process up once with what every draft is scored with."""
    global _shared  # one value per worker process, set before any job
    _shared = (models, config)


def _score_shared(job: Prepared) -> dict[str, _Acc]:
    if _shared is None:  # pragma: no cover - the pool sets every worker up first
        raise RuntimeError("the worker was not set up")
    return _score_draft(_shared[0], job, _shared[1])


def _score_draft(
    models: Mapping[str, PickModel], job: Prepared, config: EvalConfig
) -> dict[str, _Acc]:
    """Every model's totals for one draft."""
    draft, universe, spec = job
    accs = {name: _Acc() for name in models}
    # Randomness depends only on the seed, the draft and the model's name, so adding
    # or removing a model, or scoring the drafts in several processes, never changes
    # which team plays the user or a model's simulations.
    rng = _Rng(config.seed, draft.draft_hash)
    _evaluate_draft(models, accs, draft, universe, spec, config, rng)
    for acc in accs.values():
        early_picks = acc.round_picks[:EARLY_ROUNDS].sum(axis=0)
        early_odds = acc.round_odds[:EARLY_ROUNDS].sum(axis=0)
        acc.per_draft.append(
            DraftTotals(
                acc.nll,
                acc.picks,
                acc.brier_sum,
                acc.brier_n,
                acc.corrected_brier_sum,
                teams=spec.teams,
                early_nll=float(early_picks[0]),
                early_picks=int(early_picks[3]),
                early_brier_sum=float(early_odds[1]),
                early_brier_n=int(early_odds[4]),
            )
        )
    return accs


def evaluate(
    models: Mapping[str, PickModel],
    drafts: Sequence[Prepared],
    config: EvalConfig | None = None,
    *,
    workers: int = 0,
) -> dict[str, ModelScore]:
    """Score every model on the same held-out drafts.

    ``workers``: how many processes score them (0: this one). A draft is scored on its
    own and the totals are added up in the drafts' order, so the scores are the same
    for any number of workers."""
    config = config or EvalConfig()
    accs = {name: _Acc() for name in models}

    def take(scored: dict[str, _Acc]) -> None:
        for name, acc in scored.items():
            accs[name].add(acc)

    run_jobs(
        drafts,
        take,
        here=lambda job: _score_draft(models, job, config),
        workers=workers if len(drafts) > 1 else 0,
        there=_score_shared,
        initializer=_share,
        initargs=(models, config),
        wait_s=DRAFT_WAIT_S,
        stuck=lambda: EvaluationStuckError(
            f"no scores for a draft after {DRAFT_WAIT_S:.0f} s: a worker is stuck"
        ),
    )
    return {
        name: _finalize(name, acc, _correction(models[name]) is not None)
        for name, acc in accs.items()
    }


def _start_beliefs(
    models: Mapping[str, PickModel], draft: CorpusDraft, spec: DraftSpec
) -> tuple[dict[str, dict[int, Array]], dict[str, dict[int, Array]]]:
    """Per mixture model: where each team's belief starts, and the beliefs to update
    (kept unshared; sharing is applied on read)."""
    features = corpus_features(draft)
    starts = {
        name: {
            t: m.start(empty_seat=draft.team_managers.get(t + 1) is None, format_features=features)
            for t in range(spec.teams)
        }
        for name, m in models.items()
        if isinstance(m, LogitMixture)
    }
    return starts, {name: dict(by_team) for name, by_team in starts.items()}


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
    starts, posteriors = _start_beliefs(models, draft, spec)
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
                    mix = model.weights(
                        shared_belief(model, posteriors[name], starts[name], step.team)
                    )
                    lp = np.logaddexp.reduce(comp + mix[:, None], axis=0)
                    if config.score_picks and model.switching is not None:
                        # The chance he was away, judged before the pick, against
                        # whether the platform then recorded an account for it.
                        acc.away[int(step.pick.picked_by_known)] += (float(np.exp(mix[-1])), 1)
                    posteriors[name][step.team] = model.update(
                        prior, comp[:, step.chosen], account_known=step.pick.picked_by_known
                    )
                elif config.score_picks:
                    lp = model.log_probs(universe, step.state, step.team, pick_no)
                if not config.score_picks:
                    continue
                _count_pick(acc, lp, step.chosen, step.pick.round)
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
        ahead_bucket = int(np.searchsorted(AHEAD_EDGES, len(upcoming), side="right"))
        # How far past his usual slot each player already is at the first pick the
        # window simulates. That is not always the pick after the user's: kept
        # players' slots are skipped, and live odds measure from the same pick.
        late = upcoming[0][1] - universe.expected_pick(spec.teams)[avail]
        overdue_bucket = np.searchsorted(OVERDUE_EDGES, late, side="right")
        late_band = np.searchsorted(LATE_FROM, late, side="right") - 1  # -1: not late
        for name, model in models.items():
            result = simulate_availability(
                model,
                universe,
                after,
                upcoming,
                runs=config.sim_runs,
                rng=sim_rngs[name],
                log_posteriors=(
                    shared_beliefs(model, posteriors[name], starts[name])
                    if isinstance(model, LogitMixture)
                    else None
                ),
            )
            p = result.p_available[avail]
            acc = accs[name]
            acc.brier_sum += float(np.sum((p - outcome) ** 2))
            acc.brier_n += int(avail.size)
            bins = np.minimum((p * CALIBRATION_BINS).astype(int), CALIBRATION_BINS - 1)
            np.add.at(acc.calib_p, bins, p)
            np.add.at(acc.calib_hit, bins, outcome)
            np.add.at(acc.calib_n, bins, 1)
            fine = np.minimum((p * FINE_BINS).astype(int), FINE_BINS - 1)
            scored = np.stack([p, outcome, np.ones_like(p)], axis=1)
            np.add.at(acc.fine, fine, scored)
            is_late = late_band >= 0
            np.add.at(acc.fine_late, (late_band[is_late], fine[is_late]), scored[is_late])
            correction = _correction(model)
            pc = p if correction is None else correction.apply(p, late)
            _count_window(acc, p, pc, outcome, step.pick.round)
            rows = np.stack([p, pc, outcome, np.ones_like(p)], axis=1)
            acc.ahead[ahead_bucket] += rows.sum(axis=0)
            np.add.at(acc.overdue, overdue_bucket, rows)
            bins_c = np.minimum((pc * CALIBRATION_BINS).astype(int), CALIBRATION_BINS - 1)
            np.add.at(acc.corrected_calib, bins_c, rows[:, 1:])


def _round_row(round_no: int) -> int:
    """The :data:`ROUND_LABELS` row of a draft round."""
    return min(round_no, len(ROUND_LABELS)) - 1


def _count_pick(acc: _Acc, lp: Array, chosen: int, round_no: int) -> None:
    """Score the pick really made against the log-probabilities before it."""
    loss = -float(max(lp[chosen], -MAX_SURPRISE))
    order = np.argsort(-lp)
    first = int(order[0] == chosen)
    in_five = int(chosen in order[:5])
    acc.picks += 1
    acc.nll += loss
    acc.top1 += first
    acc.top5 += in_five
    acc.round_picks[_round_row(round_no)] += (loss, first, in_five, 1)


def _count_window(acc: _Acc, p: Array, pc: Array, outcome: Array, round_no: int) -> None:
    """Add one window's corrected error, and both errors to the round it opened in."""
    error_c = float(np.sum((pc - outcome) ** 2))
    acc.corrected_brier_sum += error_c
    acc.round_odds[_round_row(round_no)] += (
        float(np.sum((p - outcome) ** 2)),
        error_c,
        float(pc.sum()),
        float(outcome.sum()),
        p.size,
    )


def _current_run(state: BatchState, team: int) -> tuple[int, int] | None:
    """(group, length) of the team's current same-position streak, if any."""
    last = int(state.last_group[0, team])
    if last < 0:
        return None
    return last, int(state.run_length[0, team])


def bootstrap_interval(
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


def _difference(
    a: Sequence[DraftTotals], b: Sequence[DraftTotals], total: str, count: str, seed: int
) -> tuple[float, list[float]]:
    """(a - b) of the mean ``total`` / ``count`` over the drafts, with its 95%
    interval. NaN where either model has nothing to score."""
    sums_a, sums_b, counts_a, counts_b = (
        np.asarray([getattr(r, name) for r in rows], dtype=np.float64)
        for name, rows in ((total, a), (total, b), (count, a), (count, b))
    )
    if not counts_a.sum() or not counts_b.sum():
        return math.nan, [math.nan, math.nan]
    delta = float(sums_a.sum() / counts_a.sum() - sums_b.sum() / counts_b.sum())
    lo, hi = bootstrap_interval(sums_a - sums_b, counts_a, counts_b, seed)
    return delta, [lo, hi]


def compare(
    scores: Mapping[str, ModelScore], challenger: str, incumbent: str, *, seed: int = 0
) -> dict[str, Any]:
    """Does ``challenger`` beat ``incumbent``?

    Its log-loss must be lower, with the whole 95% bootstrap interval of the difference
    below zero, and its availability Brier score must not be worse by more than
    resampling the held-out drafts can explain (interval not entirely above zero). With
    fewer than two drafts there are no intervals and the plain differences decide.

    ``worse_early`` is true when, over rounds 1 to :data:`EARLY_ROUNDS`, the log-loss or
    the error of the odds as shown is worse by more than resampling can explain. It
    does not change ``beats``.
    """
    a, b = scores[challenger], scores[incumbent]
    pa, pb = a.per_draft, b.per_draft
    if len(pa) != len(pb):
        pa = pb = ()

    def column(rows: Sequence[DraftTotals], name: str) -> Array:
        return np.asarray([getattr(r, name) for r in rows], dtype=np.float64)

    ll_delta = a.log_loss - b.log_loss
    ll_lo, ll_hi = bootstrap_interval(
        column(pa, "nll") - column(pb, "nll"), column(pa, "picks"), column(pb, "picks"), seed
    )
    brier_delta = a.brier - b.brier
    br_lo, br_hi = bootstrap_interval(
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
    early_ll, early_ll_ci = _difference(pa, pb, "early_nll", "early_picks", seed)
    early_br, early_br_ci = _difference(pa, pb, "early_brier_sum", "early_brier_n", seed + 1)
    return {
        "challenger": challenger,
        "incumbent": incumbent,
        "log_loss_delta": ll_delta,
        "log_loss_delta_ci95": [ll_lo, ll_hi],
        "brier_delta": brier_delta,
        "brier_delta_ci95": [br_lo, br_hi],
        "beats": bool(ll_better and brier_ok),
        "early_log_loss_delta": early_ll,
        "early_log_loss_delta_ci95": early_ll_ci,
        "early_brier_delta": early_br,
        "early_brier_delta_ci95": early_br_ci,
        "worse_early": bool(early_ll_ci[0] > 0 or early_br_ci[0] > 0),
    }


def correction_effect(score: ModelScore, *, seed: int = 0) -> dict[str, Any] | None:
    """What a model's availability correction did to its Brier score on these drafts:
    corrected minus as simulated (negative is better), with a 95% interval from
    resampling the drafts. ``helps`` only if the whole interval is below zero (with
    fewer than two drafts: if the plain difference is). ``None`` for a model without a
    correction or with no availability points."""
    if score.corrected_brier is None or not score.availability_points:
        return None
    rows = score.per_draft
    delta = np.asarray([r.corrected_brier_sum - r.brier_sum for r in rows], dtype=np.float64)
    counts = np.asarray([r.brier_n for r in rows], dtype=np.float64)
    lo, hi = bootstrap_interval(delta, counts, counts, seed)
    change = score.corrected_brier - score.brier
    return {
        "model": score.name,
        "brier": score.brier,
        "corrected_brier": score.corrected_brier,
        "brier_delta": change,
        "brier_delta_ci95": [lo, hi],
        "helps": bool(change < 0 and (math.isnan(hi) or hi < 0)),
    }


def _said_real(rows: Sequence[tuple[float, float, int]]) -> str:
    return ", ".join(f"{p:.0%} -> {hit:.0%}" for p, hit, n in rows if n)


def _bucket_line(buckets: Mapping[str, tuple[float, float | None, float, int]]) -> str:
    parts = []
    for label, (p, pc, hit, n) in buckets.items():
        corrected = "" if pc is None else f", corrected {pc:.2f}"
        parts.append(f"{label}: simulated {p:.2f}{corrected}, real {hit:.2f} (n={n})")
    return "; ".join(parts)


def _round_parts(row: RoundScore) -> str:
    parts = []
    if row.picks:
        parts.append(
            f"log-loss {row.log_loss:.4f}, top-1 {row.top1:.3f}, top-5 {row.top5:.3f} "
            f"({row.picks} picks)"
        )
    if row.availability_points:
        brier = row.brier if row.corrected_brier is None else row.corrected_brier
        parts.append(
            f"brier {brier:.4f}, said {row.said:.0%} -> real {row.real:.0%} "
            f"(n={row.availability_points})"
        )
    return ", ".join(parts)


def _round_lines(scores: Mapping[str, ModelScore]) -> list[str]:
    """Each model's early rounds pooled, then round by round."""
    lines = []
    for s in scores.values():
        if s.early is not None:
            lines.append(f"rounds 1-{EARLY_ROUNDS} {s.name}: {_round_parts(s.early)}")
        if s.by_round:
            rows = "; ".join(f"{k}: {_round_parts(v)}" for k, v in s.by_round.items())
            lines.append(f"by round {s.name}: {rows}")
    return lines


def _early_lines(c: Mapping[str, Any]) -> list[str]:
    """A comparison's early-rounds differences as a line; no line if none were scored."""
    parts = []
    for label, key in (("log-loss", "early_log_loss_delta"), ("brier", "early_brier_delta")):
        delta = c.get(key, math.nan)
        if math.isnan(delta):
            continue
        lo, hi = c[f"{key}_ci95"]
        interval = "no range" if math.isnan(lo) else f"95% interval {lo:+.4f} to {hi:+.4f}"
        parts.append(f"{label} {delta:+.4f}, {interval}")
    if not parts:
        return []
    flag = f"WORSE IN ROUNDS 1-{EARLY_ROUNDS}: " if c["worse_early"] else ""
    pair = f"{c['challenger']} minus {c['incumbent']}"
    return [f"{flag}rounds 1-{EARLY_ROUNDS}, {pair}: " + "; ".join(parts)]


def format_report(
    scores: Mapping[str, ModelScore],
    comparisons: Sequence[Mapping[str, Any]],
    corrections: Sequence[Mapping[str, Any]] = (),
    *,
    late_bands: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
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
        lines.extend(_early_lines(c))
    lines.extend(_round_lines(scores))
    for s in scores.values():
        sizes = s.by_league_size
        if len(sizes) > 1:
            parts = ", ".join(
                f"{teams} teams {loss:.4f} ({drafts} drafts, {picks} picks)"
                for teams, (loss, picks, drafts) in sizes.items()
            )
            lines.append(f"log-loss {s.name} by league size: {parts}")
    for s in scores.values():
        if s.run_tests:
            parts = ", ".join(
                f"{k}{'+' if k == RUN_LENGTHS[-1] else ''}: pred {p:.2f} vs real {h:.2f} (n={n})"
                for k, (p, h, n) in sorted(s.run_tests.items())
            )
            lines.append(f"run test {s.name}: {parts}")
    for s in scores.values():
        if s.away_by_account:
            parts = ", ".join(
                f"before a pick with {label} {p:.0%} (n={n})"
                for label, (p, n) in s.away_by_account.items()
            )
            lines.append(f"autopick check {s.name}, chance the manager was away: {parts}")
    for s in scores.values():
        if not s.availability_points:
            continue
        lines.append(f"availability {s.name}, said -> real: {_said_real(s.calibration)}")
        if s.corrected_brier is not None:
            lines.append(
                f"availability {s.name} corrected, said -> real: "
                f"{_said_real(s.corrected_calibration)}"
            )
        lines.append(f"availability {s.name} by picks ahead: {_bucket_line(s.by_picks_ahead)}")
        lines.append(f"availability {s.name} by how overdue: {_bucket_line(s.by_overdue)}")
    for c in corrections:
        verdict = "HELPS" if c["helps"] else "does NOT reliably help"
        lines.append(
            f"availability correction {verdict} {c['model']} "
            f"(brier {c['brier']:.4f} -> {c['corrected_brier']:.4f}, change "
            f"{c['brier_delta']:+.4f}, 95% interval {c['brier_delta_ci95'][0]:+.4f} to "
            f"{c['brier_delta_ci95'][1]:+.4f})"
        )
    for name, bands in (late_bands or {}).items():
        said = "; ".join(
            f"{band['from']:g}+ picks late: "
            + ("own map" if band["fitted"] else "NO map of its own")
            + f" ({band['points']} points)"
            for band in bands
        )
        if said:
            lines.append(f"availability correction for late players, {name}: {said}")
    return "\n".join(lines)


__all__ = [
    "EARLY_ROUNDS",
    "ROUND_LABELS",
    "DraftTotals",
    "EvalConfig",
    "ModelScore",
    "RoundScore",
    "bootstrap_interval",
    "compare",
    "correction_effect",
    "evaluate",
    "format_report",
]
