"""End to end: corpus -> ADP -> fitted models -> held-out comparison.

The build order from the design doc is enforced here: the ADP-plus-noise baseline, then
the single choice model, then archetypes, and each later model is reported as beating the
one before only if it does so on held-out drafts.

Held-out means: a different set of drafts than the ADP was computed from, and

* a later season than the training drafts when the corpus has more than one season (like
  predicting a new year), or
* a fixed share of the drafts, chosen by id hash, when it has only one.

K (the number of archetypes) is chosen on a validation slice of the *training* units, not
on the held-out drafts, so the held-out numbers stay honest.

The correction for simulated availability odds (:mod:`ontheclock.prediction.calibration`)
is fitted on a third set: training-side drafts that are set aside before any model is
fitted. The held-out report then shows the odds both as simulated and corrected.

The corpus is streamed twice and never held in memory whole: the first pass builds ADP
and counts drafts, the second keeps a fixed-size sample (by id hash, so it is the same
on every run) for training and for evaluation.
"""

from __future__ import annotations

import json
import logging
import math
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ontheclock.prediction.archetypes import fit_archetypes, mixture_log_likelihood
from ontheclock.prediction.calibration import (
    MIN_BIN,
    MIN_LATE_POINTS,
    MIN_POINTS,
    fit_calibration,
    late_bands,
)
from ontheclock.prediction.corpus import CorpusDraft, read_drafts
from ontheclock.prediction.dataset import (
    MAX_ROUNDS,
    MAX_TEAMS,
    MIN_TEAMS,
    AdpBook,
    DatasetConfig,
    hash_uniform,
    is_adp_draft,
    is_usable,
    spec_for,
    universe_for,
)
from ontheclock.prediction.evaluate import (
    EvalConfig,
    ModelScore,
    bootstrap_interval,
    compare,
    correction_effect,
    evaluate,
    format_report,
)
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, PickModel, save_model
from ontheclock.prediction.room import SHARE_GRID, fit_room
from ontheclock.prediction.seats import (
    fit_empty_seat_share,
    unit_log_likelihood,
    unit_priors,
)
from ontheclock.prediction.stacks import fit_stacks
from ontheclock.prediction.switching import (
    FIXED,
    Sequences,
    Switching,
    SwitchingFit,
    fit_switching,
    flags_of,
    forward,
)
from ontheclock.prediction.tablecheck import short_tables
from ontheclock.prediction.training import (
    Examples,
    Prepared,
    build_examples,
    chosen_log_probs,
    fit_adp_noise,
    fit_logit,
    replay,
)
from ontheclock.sealed import is_sealed

log = logging.getLogger(__name__)

Array = NDArray[np.float64]

Source = Callable[[], Iterable[CorpusDraft]]


MAX_WORKERS = 64


@dataclass(frozen=True)
class PipelineConfig:
    test_season: str | None = None
    """Season held out for evaluation; ``None`` means the latest one in the corpus."""
    test_share: float = 0.2
    """Share of the test season's drafts held out when that season is also fitted on:
    it is the only season, or ``fit_latest`` is set."""
    fit_latest: bool = False
    """Fit on the test season as well: every earlier season is fitted whole, and the
    test season is split by draft id hash (``test_share`` held out). For the model
    that will be used next season, which should have seen the latest drafts: on 2026
    drafts a model fitted on 2025 alone beat one fitted on 2024 alone by 0.026 nats a
    pick (see docs/ARCHITECTURE.md). The held-out drafts are then from a season the
    model was fitted on, so its scores are not comparable with a model that held the
    season out whole, and the advice backtest refuses to replay that season with it."""
    dataset: DatasetConfig = field(default_factory=DatasetConfig)
    choice_set: int = 150
    max_train_drafts: int = 1500
    max_train_examples: int = 200_000
    max_eval_drafts: int = 300
    archetype_ks: tuple[int, ...] = (3, 5, 7)
    validation_share: float = 0.2
    em_max_iter: int = 25
    em_select_iter: int = 10
    """EM rounds when comparing values of K (the chosen K is then refitted in full)."""
    autopick: bool = True
    switching: bool = True
    """Fit the rates of leaving for autopick and coming back pick by pick, and use
    them if they predict the validation picks better than one style per draft (needs
    ``autopick``)."""
    empty_seats: bool = True
    """Fit where seats no account holds start (their share on autopick for the whole
    draft), and use it if it predicts the validation picks better (needs
    ``autopick``)."""
    stacks: bool = True
    """Fit same-team stack offsets for the styles on the set-aside drafts, and use them
    if a cross-fit on those drafts shows a gain (see
    :mod:`ontheclock.prediction.stacks`; needs ``calibration_drafts``)."""
    room_share: bool = True
    """Fit how far a team's start moves to the other teams' beliefs, and a start by
    league format, on the set-aside drafts; each is used if a cross-fit on those drafts
    shows a gain (see :mod:`ontheclock.prediction.room`; needs
    ``calibration_drafts``)."""
    baseline_picks: int = 600
    baseline_sim_drafts: int = 20
    """Training drafts used to fit the baseline's simulation spread."""
    calibration_drafts: int = 150
    """Training-side drafts set aside (never fitted on) to fit the availability
    correction; 0 fits none. Never more than a fifth of the training drafts."""
    calibration_min_points: int = MIN_POINTS
    calibration_min_bin: int = MIN_BIN
    """With fewer scored points than the first, no correction is fitted; the second is
    how many points stand behind each knot of one."""
    calibration_min_late_points: int = MIN_LATE_POINTS
    """Points a band of late players needs for a map of its own."""
    eval: EvalConfig = field(default_factory=EvalConfig)
    seed: int = 0
    workers: int = 0
    """Processes that score drafts (0: this one). The models and their scores are the
    same for any number; each worker is a process of its own with its own copy of the
    models."""

    def __post_init__(self) -> None:
        if not 0 <= self.workers <= MAX_WORKERS:
            raise ValueError(f"workers must be in 0..{MAX_WORKERS}")
        if self.calibration_drafts < 0:
            raise ValueError("calibration_drafts must be >= 0")
        if min(self.calibration_min_points, self.calibration_min_bin) < 1:
            raise ValueError("calibration_min_points and calibration_min_bin must be >= 1")
        if self.calibration_min_late_points < 1:
            raise ValueError("calibration_min_late_points must be >= 1")
        if not 0 < self.test_share < 1 or not 0 < self.validation_share < 1:
            raise ValueError("test_share and validation_share must be in (0, 1)")
        if not self.archetype_ks or min(self.archetype_ks) < 1:
            raise ValueError("archetype_ks must list at least one K >= 1")
        if min(self.max_train_drafts, self.max_train_examples, self.max_eval_drafts) < 1:
            raise ValueError("size limits must be >= 1")


@dataclass
class PipelineResult:
    models: dict[str, PickModel]
    scores: dict[str, ModelScore]
    comparisons: list[dict[str, Any]]
    adp: AdpBook
    info: dict[str, Any]
    """Includes ``split_plan``: which drafts were held out (see :meth:`Split.from_info`)."""
    corrections: list[dict[str, Any]] = field(default_factory=list)
    """Per model with an availability correction: what it did to the held-out Brier
    score (:func:`ontheclock.prediction.evaluate.correction_effect`)."""

    def report(self) -> str:
        table = format_report(
            self.scores,
            self.comparisons,
            self.corrections,
            late_bands=self.info.get("availability_late_bands") or {},
        )
        stacks = self.info.get("stacks")
        if isinstance(stacks, Mapping):
            low, high = stacks.get("cross_fit_interval", (0.0, 0.0))
            table += (
                f"\nsame-team stacks: {'ADOPTED' if stacks.get('adopted') else 'not adopted'}, "
                f"cross-fit log-loss change per pick {stacks.get('cross_fit_change_per_pick'):+.4f}"
                f" [{low:+.4f}, {high:+.4f}] on {stacks.get('drafts')} set-aside drafts, "
                f"offsets {stacks.get('fitted')}"
            )
        room = self.info.get("room_share")
        if isinstance(room, Mapping):
            table += _room_lines(room)
        for line in self.info.get("short_adp_tables") or ():
            table += f"\nWARNING, average-pick table too short: {line}"
        sealed = self.info.get("sealed_drafts_left_out")
        if not isinstance(sealed, Mapping):
            return table
        return (
            f"{table}\nsealed final-test drafts left out, neither fitted nor scored: "
            f"{sealed.get('train', 0)} on the training side, {sealed.get('test', 0)} held-out"
        )

    def save(self, out_dir: Path) -> None:
        """Write the models, the ADP tables and the evaluation report to ``out_dir``."""
        out_dir.mkdir(parents=True, exist_ok=True)
        for name, model in self.models.items():
            save_model(model, out_dir / f"{name}.json")
        (out_dir / "adp.json").write_text(json.dumps(self.adp.to_dict(history=False)))
        summary = {
            "info": self.info,
            "scores": {name: score.to_dict() for name, score in self.scores.items()},
            "comparisons": self.comparisons,
            "corrections": self.corrections,
        }
        (out_dir / "report.json").write_text(json.dumps(summary, indent=1))
        (out_dir / "report.txt").write_text(self.report() + "\n")


def _has_adp(draft: CorpusDraft, book: AdpBook) -> bool:
    table = book.table_for(draft)
    return table is not None and bool(table.entries)


def _adp_hint(left_out: int, ds: DatasetConfig) -> str:
    if not left_out:
        return ""
    return (
        f"; {left_out} left out because fewer than {ds.min_adp_drafts} ADP drafts "
        "existed before their week (see --min-adp-drafts)"
    )


def _prepare(drafts: Iterable[CorpusDraft], book: AdpBook) -> Iterator[Prepared]:
    for draft in drafts:
        table = book.table_for(draft)
        if table is None or not table.entries:
            continue
        yield draft, universe_for(draft, table), spec_for(draft)


SPLIT_BY_HASH = "same season, by draft id hash"
SPLIT_BY_SEASON = "earlier seasons"
SPLIT_FIT_LATEST = "every season; part of the latest held out by draft id hash"


@dataclass(frozen=True)
class Split:
    test_season: str
    by_hash: bool
    """True when train and test share the season and are split by id hash."""
    test_share: float
    sealed_out: bool = False
    """True when the sealed final-test drafts (:mod:`ontheclock.sealed`) have no role:
    the run neither fitted nor scored them. Every run does this now; False is a model
    from before, which may have been fitted on sealed drafts."""
    earlier_train: bool = False
    """With ``by_hash``: the seasons before the test season were fitted too, whole
    (:attr:`PipelineConfig.fit_latest`). Without it a by-hash split uses the test
    season alone."""

    def __post_init__(self) -> None:
        if self.earlier_train and not self.by_hash:
            raise ValueError("earlier_train goes with a by-hash split of the test season")

    def role(self, draft: CorpusDraft) -> str | None:
        """``"train"``, ``"test"`` or ``None`` (a season after the test season, or a
        sealed draft)."""
        return self.role_of(draft.season, hash_uniform(draft, "test"), sealed=is_sealed(draft))

    def role_of(self, season: str, test_draw: float, *, sealed: bool = False) -> str | None:
        """:meth:`role` from a draft's season, its ``hash_uniform(draft, "test")`` and
        whether it is sealed."""
        if sealed and self.sealed_out:
            return None
        if self.by_hash:
            if season != self.test_season:
                return "train" if self.earlier_train and season < self.test_season else None
            return "test" if test_draw < self.test_share else "train"
        if season == self.test_season:
            return "test"
        return "train" if season < self.test_season else None

    @property
    def description(self) -> str:
        if self.earlier_train:
            return SPLIT_FIT_LATEST
        return SPLIT_BY_HASH if self.by_hash else SPLIT_BY_SEASON

    def to_dict(self) -> dict[str, Any]:
        return {
            "test_season": self.test_season,
            "by_hash": self.by_hash,
            "test_share": self.test_share,
            "sealed_out": self.sealed_out,
            "earlier_train": self.earlier_train,
        }

    @classmethod
    def from_info(cls, info: Mapping[str, Any]) -> Split:
        """The split a training run used, from the ``info`` block of its
        ``report.json``. Anything that checks a saved model on "held-out" drafts must
        use this and not plan a new split: a corpus that has grown since training (the
        crawl adds an earlier season, say) plans a different one, and drafts the model
        was trained on would count as held out.

        Reports written before ``split_plan`` existed carry the same facts as text
        (``test_season`` and ``split``); their share was always the default.
        """
        plan = info.get("split_plan")
        sealed_out = False  # (reports from before the seal reached training)
        earlier_train = False  # (reports from before a run could fit the latest season)
        if isinstance(plan, Mapping):
            season, by_hash, share = (
                plan.get("test_season"),
                plan.get("by_hash"),
                plan.get("test_share"),
            )
            sealed_out = plan.get("sealed_out", False)
            earlier_train = plan.get("earlier_train", False)
        else:
            season = info.get("test_season")
            by_hash = {SPLIT_BY_HASH: True, SPLIT_BY_SEASON: False}.get(str(info.get("split")))
            share = PipelineConfig.test_share
        if (
            not isinstance(season, str)
            or not season
            or not isinstance(by_hash, bool)
            or isinstance(share, bool)
            or not isinstance(share, int | float)
            or not 0 < share < 1
            or not isinstance(sealed_out, bool)
            or not isinstance(earlier_train, bool)
            or (earlier_train and not by_hash)
        ):
            raise ValueError("the training report does not say which drafts were held out")
        return cls(
            season,
            by_hash=by_hash,
            test_share=float(share),
            sealed_out=sealed_out,
            earlier_train=earlier_train,
        )


def plan_split(seasons: Counter[str], config: PipelineConfig) -> Split:
    if not seasons:
        raise ValueError("the corpus has no usable drafts outside the ADP half")
    test_season = config.test_season or max(seasons)
    if seasons[test_season] == 0:
        raise ValueError(f"no held-out drafts in season {test_season}")
    has_earlier = any(s < test_season for s in seasons)
    return Split(
        test_season,
        by_hash=config.fit_latest or not has_earlier,
        test_share=config.test_share,
        sealed_out=True,
        earlier_train=config.fit_latest and has_earlier,
    )


def run_pipeline(source: Source, config: PipelineConfig | None = None) -> PipelineResult:
    """``source`` is called once per pass over the corpus (it is streamed twice)."""
    config = config or PipelineConfig()
    ds = config.dataset
    started = time.monotonic()

    # Pass 1: ADP from the ADP half; count the model half per season.
    seasons: Counter[str] = Counter()

    def adp_half() -> Iterator[CorpusDraft]:
        for draft in source():
            if not is_usable(draft, ds):
                continue
            if is_adp_draft(draft, ds.adp_share):
                yield draft
            else:
                seasons[draft.season] += 1

    book = AdpBook.build(adp_half(), ds)
    split = plan_split(seasons, config)

    # Pass 2: a hash-chosen sample of the model half for training and for evaluation.
    roles: Counter[str] = Counter()
    sealed: Counter[str] = Counter()
    without_adp: Counter[str] = Counter()
    candidates: dict[str, list[tuple[float, CorpusDraft]]] = {"train": [], "test": []}
    limits = {"train": config.max_train_drafts, "test": config.max_eval_drafts}
    for draft in source():
        if not is_usable(draft, ds) or is_adp_draft(draft, ds.adp_share):
            continue
        role = split.role(draft)
        if role is None:
            # A later season, or a sealed draft: say how many of those there were.
            open_role = split.role_of(draft.season, hash_uniform(draft, "test"))
            if open_role is not None:
                sealed[open_role] += 1
            continue
        roles[role] += 1
        if not _has_adp(draft, book):
            # Too few ADP drafts before this draft's week (or for its season).
            without_adp[role] += 1
            continue
        bucket = candidates[role]
        bucket.append((hash_uniform(draft, "sample"), draft))
        if len(bucket) > 2 * limits[role]:  # keep memory bounded while streaming
            bucket.sort(key=lambda item: item[0])
            del bucket[limits[role] :]
    chosen = {
        role: [d for _, d in sorted(bucket, key=lambda item: item[0])[: limits[role]]]
        for role, bucket in candidates.items()
    }
    train_prep = list(_prepare(chosen["train"], book))
    test_prep = list(_prepare(chosen["test"], book))
    if not train_prep:
        raise ValueError(
            "no training drafts (need drafts before or beside the test season)"
            + _adp_hint(without_adp["train"], ds)
        )
    if not test_prep:
        raise ValueError(
            f"no held-out drafts in season {split.test_season}" + _adp_hint(without_adp["test"], ds)
        )
    # Set aside before anything is fitted: the last drafts of the hash-ordered sample.
    set_aside = min(config.calibration_drafts, len(train_prep) // 5)
    calibration_prep = train_prep[len(train_prep) - set_aside :]
    train_prep = train_prep[: len(train_prep) - set_aside]
    log.info(
        "train drafts %d, calibration drafts %d, held-out drafts %d",
        len(train_prep),
        len(calibration_prep),
        len(test_prep),
    )

    # 1. Baseline.
    total_train_picks = sum(len(d.picks) for d, _, _ in train_prep)
    baseline = fit_adp_noise(
        ((u, step) for d, u, s in train_prep for step in replay(d, u, s)),
        max_picks=config.baseline_picks,
        every=max(total_train_picks // config.baseline_picks, 1),
    )
    baseline = _fit_baseline_sim_scale(baseline, train_prep, config)
    # 2. Single choice model.
    examples = build_examples(
        train_prep, choice_set=config.choice_set, max_examples=config.max_train_examples
    )
    choice_weights = fit_logit(examples)
    choice = LogitMixture.single(choice_weights, name="choice")
    # 3. Archetypes, K chosen on held-out training units.
    rng = np.random.default_rng(config.seed)
    val_units = rng.random(examples.n_units) < config.validation_share
    if val_units.all() or not val_units.any():  # tiny corpora: force both sides non-empty
        val_units[:] = False
        val_units[:: max(int(1 / config.validation_share), 2)] = True
    is_val = val_units[examples.unit]
    fit_ex, val_ex = examples.subset(~is_val), examples.subset(is_val)
    # The starting point for the K comparison must not have seen the validation units.
    select_init = fit_logit(fit_ex)
    k_scores: dict[int, float] = {}
    fitted_on_fit: dict[int, LogitMixture] = {}
    for k in config.archetype_ks:
        candidate, _ = fit_archetypes(
            fit_ex,
            k,
            autopick=config.autopick,
            max_iter=min(config.em_select_iter, config.em_max_iter),
            seed=config.seed,
            init=select_init,
        )
        k_scores[k] = mixture_log_likelihood(val_ex, candidate)
        fitted_on_fit[k] = candidate
        log.info("archetypes K=%d: validation log-lik %.5f", k, k_scores[k])
    best_k = max(k_scores, key=lambda k: k_scores[k])
    archetypes, trace = fit_archetypes(
        examples,
        best_k,
        autopick=config.autopick,
        max_iter=config.em_max_iter,
        seed=config.seed,
        init=choice_weights,
    )
    archetypes.name = "archetypes"
    # 3b. What is known about autopick beyond a style: seats nobody holds, and managers
    # who leave and come back. Each is kept only if it predicts the validation units'
    # picks better.
    seats_info, switching_info, fixed = _autopick_extras(
        archetypes, fitted_on_fit[best_k], examples, (fit_ex, val_ex), config
    )

    # 3c. Same-team stacks, on the drafts set aside (the styles held as they are).
    # Before the availability correction, which must see the odds as they will run.
    stacks_info = _fit_stacks_step(config, archetypes, fixed, calibration_prep)

    # 3d. Beliefs shared across the room, also before the correction.
    room_info = _fit_room_step(config, archetypes, calibration_prep)

    # 4. The availability correction, on the drafts set aside for it.
    mixtures = {"choice": choice, "archetypes": archetypes}
    if fixed is not None:
        mixtures["archetypes_fixed"] = fixed
    bands: dict[str, list[dict[str, float | int | bool]]] = {}
    if calibration_prep:
        settings = EvalConfig(
            sim_runs=config.eval.sim_runs,
            availability_top=config.eval.availability_top,
            seed=config.seed + 1,
            score_picks=False,
        )
        for name, score in evaluate(
            mixtures, calibration_prep, settings, workers=config.workers
        ).items():
            mixtures[name].availability_calibration = fit_calibration(
                score.calibration_fine,
                drafts=len(calibration_prep),
                min_points=config.calibration_min_points,
                min_bin=config.calibration_min_bin,
                late_bins=score.calibration_fine_late,
                min_late_points=config.calibration_min_late_points,
            )
            if (general := mixtures[name].availability_calibration) is not None:
                bands[name] = late_bands(score.calibration_fine_late, general)

    models: dict[str, PickModel] = {
        "baseline": baseline,
        "choice": choice,
        "archetypes": archetypes,
    }
    if fixed is not None:
        models["archetypes_fixed"] = fixed
    scores = evaluate(models, test_prep, config.eval, workers=config.workers)
    # Models are compared as simulated, like for like (the baseline has no correction).
    comparisons = [
        compare(scores, "choice", "baseline", seed=config.seed),
        compare(scores, "archetypes", "choice", seed=config.seed),
    ]
    if fixed is not None:
        # The same styles with and without switching, on the held-out drafts.
        comparisons.append(compare(scores, "archetypes", "archetypes_fixed", seed=config.seed))
    corrections = [
        effect
        for name in mixtures
        if (effect := correction_effect(scores[name], seed=config.seed + 2)) is not None
    ]
    info: dict[str, Any] = {
        "test_season": split.test_season,
        "split": split.description,
        "split_plan": split.to_dict(),
        "max_rounds": ds.max_rounds,
        "adp_week_decay": ds.adp_week_decay,
        "adp_kept_drafts": ds.adp_kept_drafts,
        "min_teams": ds.min_teams,
        "max_teams": ds.max_teams,
        "model_half_drafts_by_season": dict(sorted(seasons.items())),
        "adp_tables": {
            key: table.drafts for key, table in sorted(book.tables.items()) if "@" not in key
        },
        "short_adp_tables": short_tables(book),
        "adp_weekly_tables": sum("@" in key for key in book.tables),
        "sealed_drafts_left_out": {"train": sealed["train"], "test": sealed["test"]},
        "train_drafts_available": roles["train"],
        "test_drafts_available": roles["test"],
        "train_drafts": len(train_prep),
        "calibration_drafts": len(calibration_prep),
        "availability_calibration": {
            name: None if (fitted := m.availability_calibration) is None else fitted.to_dict()
            for name, m in mixtures.items()
        },
        "availability_late_bands": bands,
        "calibration_min_late_points": config.calibration_min_late_points,
        "test_drafts": len(test_prep),
        "drafts_without_adp": {"train": without_adp["train"], "test": without_adp["test"]},
        "adp": (
            "per season and scoring format, from drafts without keepers held in "
            "weeks before each draft's own week"
        ),
        "undated_drafts_using_whole_season_adp": {
            "train": sum(d.start_week is None for d, _, _ in train_prep),
            "test": sum(d.start_week is None for d, _, _ in test_prep),
        },
        "adp_drafts_skipped_for_keepers": book.keeper_drafts_skipped,
        "train_examples": examples.n,
        "choice_set": examples.choice_set,
        "baseline_scale": baseline.scale,
        "baseline_sim_scale": baseline.sim_scale,
        "archetype_k_validation": {str(k): v for k, v in k_scores.items()},
        "archetype_k": best_k,
        "em_iterations": trace.iterations,
        "em_converged": trace.converged,
        "archetype_shares": archetypes.shares.round(4).tolist(),
        "autopick_share": float(archetypes.shares[-1]) if config.autopick else None,
        "empty_seats": seats_info,
        "switching": switching_info,
        "stacks": stacks_info,
        "room_share": room_info,
        "seconds": round(time.monotonic() - started, 1),
    }
    return PipelineResult(models, scores, comparisons, book, info, corrections)


def _fit_stacks_step(
    config: PipelineConfig,
    archetypes: LogitMixture,
    fixed: LogitMixture | None,
    calibration_prep: list[Prepared],
) -> dict[str, Any] | None:
    """Fit the same-team stack offsets on the set-aside drafts and give them to the
    archetype models (``None``: not asked for, or no drafts set aside)."""
    if not (config.stacks and calibration_prep):
        return None
    fit = fit_stacks(archetypes, calibration_prep, seed=config.seed)
    info = fit.to_dict()
    log.info("stacks: %s", info)
    archetypes.stacks = fit.stacks
    if fixed is not None:
        fixed.stacks = fit.stacks
    return info


def _fit_room_step(
    config: PipelineConfig, archetypes: LogitMixture, calibration_prep: list[Prepared]
) -> dict[str, Any] | None:
    """Fit room sharing (and the format start) on the set-aside drafts and give them to
    the archetype model (``None``: not asked for, or no drafts set aside)."""
    if not (config.room_share and calibration_prep):
        return None
    if archetypes.switching is not None:
        return {"adopted": False, "reason": "not used with switching rates"}
    fit = fit_room(archetypes, calibration_prep, seed=config.seed)
    info = fit.to_dict()
    log.info("room sharing: %s", info)
    archetypes.room_share = fit.room_share
    archetypes.format_start = fit.format_start
    return info


def _room_lines(room: Mapping[str, Any]) -> str:
    """The report's lines about room sharing."""
    if "reason" in room:
        return f"\nroom sharing: not adopted, {room['reason']}"

    def tested(row: Mapping[str, Any]) -> str:
        low, high = row["cross_fit_interval"]
        return (
            f"{'ADOPTED' if row['adopted'] else 'not adopted'}, cross-fit log-loss change "
            f"per pick {row['cross_fit_change_per_pick']:+.4f} [{low:+.4f}, {high:+.4f}]"
        )

    grid = ", ".join(f"{share}: {change:+.4f}" for share, change in room["grid"].items())
    lines = (
        f"\nroom sharing: {tested(room)}, share {room['share']:g}"
        f"{' (the top of the grid)' if room['share'] == SHARE_GRID[-1] else ''} "
        f"on {room['drafts']} set-aside drafts (grid {grid})"
    )
    if (start := room["format_start"]) is not None:
        lines += f"\nstart by league format, on top of sharing: {tested(start)}"
    return lines


def _autopick_extras(
    archetypes: LogitMixture,
    candidate: LogitMixture,
    examples: Examples,
    parts: tuple[Examples, Examples],
    config: PipelineConfig,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, LogitMixture | None]:
    """Try the starting share of seats nobody holds, then switching, each judged with
    ``candidate`` (the styles that never saw the validation units, ``parts`` being the
    fitting and validation units) and, if adopted, fitted for ``archetypes`` on all
    of ``examples``. Returns what was tried for the report, and ``archetypes`` as it
    was before switching if switching was adopted."""
    if not config.autopick:
        return None, None, None
    fit_ex, val_ex = parts
    seats_info: dict[str, Any] | None = None
    if config.empty_seats:
        seats_info = _try_empty_seats(candidate, fit_ex, val_ex, config.seed)
        if seats_info["adopted"]:
            candidate = replace(candidate, empty_seat_autopick=seats_info["selection_share"])
            final_share, _ = _empty_seat_share(archetypes, examples)
            archetypes.empty_seat_autopick = final_share
            seats_info["final_share"] = final_share
    switching_info: dict[str, Any] | None = None
    fixed: LogitMixture | None = None
    if config.switching:
        switching_info = _try_switching(candidate, fit_ex, val_ex, config.seed)
        if switching_info["adopted"]:
            final = _switching_fit(archetypes, examples)
            fixed = replace(archetypes, name="archetypes_fixed")
            archetypes.switching = final.switching
            switching_info["final"] = final.switching.to_dict()
            switching_info["final_converged"] = final.converged
    return seats_info, switching_info, fixed


def _starts(model: LogitMixture, ex: Examples) -> Array:
    """Where each unit of ``ex`` starts under ``model`` (one row for all, or one each
    when the model has a share for the seats nobody holds)."""
    return unit_priors(model.log_prior, model.empty_seat_autopick, ex.unit_empty)


def _by_draft(ex: Examples, per_pick: Array, seed: int) -> tuple[float, float, int]:
    """95% interval of the mean of ``per_pick``, resampling whole drafts, and how many
    drafts there were. Whole drafts, as when models are compared: the managers of one
    room share its list, its empty seats and what its flags mean, so they move
    together."""
    rooms = np.arange(ex.n_units) if ex.unit_draft is None else ex.unit_draft
    _, room = np.unique(rooms, return_inverse=True)
    of_pick = room[ex.unit]
    picks = np.bincount(of_pick).astype(np.float64)
    per_draft = np.bincount(of_pick, weights=per_pick)
    low, high = bootstrap_interval(per_draft, picks, picks, seed)
    return low, high, len(picks)


def _empty_seat_share(model: LogitMixture, ex: Examples) -> tuple[float | None, int]:
    """The share for ``model``'s styles on ``ex``, and the seats it was fitted on."""
    if ex.unit_empty is None:
        return None, 0
    per_unit = unit_log_likelihood(chosen_log_probs(ex, model.all_components), ex.unit, ex.n_units)
    return fit_empty_seat_share(per_unit, ex.unit_empty, model.log_prior)


def _try_empty_seats(
    candidate: LogitMixture, fit_ex: Examples, val_ex: Examples, seed: int
) -> dict[str, Any]:
    """Fit the share of autopick among seats nobody holds on the fitting units and
    score the validation units' picks with every seat starting alike, and with those
    seats starting from the share. Adopted on the same rule as switching: the gain per
    pick above zero with its whole 95% interval (resampling drafts)."""
    share, seats = _empty_seat_share(candidate, fit_ex)
    info: dict[str, Any] = {"seats_without_account": seats, "adopted": False}
    if share is None:
        return info
    log_probs = chosen_log_probs(val_ex, candidate.all_components)
    sequences = Sequences.of(val_ex.unit, val_ex.n_units)
    alike = forward(log_probs, sequences, candidate.log_prior, FIXED).pick_log_prob
    starts = unit_priors(candidate.log_prior, share, val_ex.unit_empty)
    apart = forward(log_probs, sequences, starts, FIXED).pick_log_prob
    gain = float(apart.mean() - alike.mean())
    low, high, drafts = _by_draft(val_ex, apart - alike, seed)
    info |= {
        "selection_share": share,
        "validation_seats": 0 if val_ex.unit_empty is None else int(val_ex.unit_empty.sum()),
        "validation_gain": gain,
        "validation_gain_ci95": [low, high],
        "validation_drafts": drafts,
        "adopted": bool(gain > 0 and (math.isnan(low) or low > 0)),
    }
    log.info(
        "empty seats: %d of them, %.3f on autopick; validation gain %+.5f per pick (%s)",
        seats,
        share,
        gain,
        "adopted" if info["adopted"] else "not adopted",
    )
    return info


def _switching_fit(model: LogitMixture, ex: Examples) -> SwitchingFit:
    """The switching rates for ``model``'s styles on ``ex``."""
    return fit_switching(
        chosen_log_probs(ex, model.all_components),
        Sequences.of(ex.unit, ex.n_units),
        _starts(model, ex),
        flags_of(ex.account_known),
    )


def _try_switching(
    candidate: LogitMixture, fit_ex: Examples, val_ex: Examples, seed: int
) -> dict[str, Any]:
    """Fit the rates on the fitting units with ``candidate``'s styles (which never saw
    the validation units) and score the validation units' picks three ways: one style
    per draft, switching as it runs live, and switching with the account flags hidden.

    Switching is adopted only if, as it runs live, it predicts those picks better by
    more than resampling the validation drafts can explain (the whole 95% interval of
    the gain per pick above zero; with a single draft, the plain gain)."""
    fit = _switching_fit(candidate, fit_ex)
    log_probs = chosen_log_probs(val_ex, candidate.all_components)
    sequences = Sequences.of(val_ex.unit, val_ex.n_units)
    flags = flags_of(val_ex.account_known)

    starts = _starts(candidate, val_ex)

    def score(switching: Switching, with_flags: bool) -> Array:
        result = forward(log_probs, sequences, starts, switching, flags if with_flags else None)
        return result.pick_log_prob

    fixed = score(FIXED, False)
    live = score(fit.switching, True)
    gain = float(live.mean() - fixed.mean())
    low, high, drafts = _by_draft(val_ex, live - fixed, seed)
    info: dict[str, Any] = {
        "selection_fit": fit.switching.to_dict(),
        "selection_converged": fit.converged,
        "picks_without_account": fit.flagged,
        "flags_used": fit.switching.uses_flags,
        "validation_log_lik": {
            "fixed": float(fixed.mean()),
            "switching": float(live.mean()),
            "switching_flags_hidden": float(score(fit.switching, False).mean()),
        },
        "validation_gain": gain,
        "validation_gain_ci95": [low, high],
        "validation_drafts": drafts,
        "adopted": bool(gain > 0 and (math.isnan(low) or low > 0)),
    }
    log.info(
        "switching: leave %.4f, back %.4f; validation gain %+.5f per pick (%s)",
        fit.switching.leave,
        fit.switching.back,
        gain,
        "adopted" if info["adopted"] else "not adopted",
    )
    return info


BASELINE_SIM_SCALES = (0.5, 0.75, 1.0, 1.5, 2.0, 3.0)


def _fit_baseline_sim_scale(
    baseline: AdpNoiseModel, train_prep: list[Prepared], config: PipelineConfig
) -> AdpNoiseModel:
    """Choose the baseline's simulation spread by availability Brier score on training
    drafts, so the model the others must beat is not handicapped by a spread that was
    tuned for a different score."""
    sample = train_prep[: config.baseline_sim_drafts]
    settings = EvalConfig(
        sim_runs=200, max_windows_per_draft=4, score_picks=False, seed=config.seed
    )
    candidates = {
        f"{s}": AdpNoiseModel(scale=baseline.scale, sim_scale=s) for s in BASELINE_SIM_SCALES
    }
    scores = evaluate(candidates, sample, settings, workers=config.workers)
    usable = {name: score.brier for name, score in scores.items() if score.availability_points}
    if not usable:
        return baseline
    return candidates[min(usable, key=lambda name: usable[name])]


def trained_max_rounds(models_dir: Path) -> int | None:
    """The deepest board the training run in ``models_dir`` used (``None``: it had no
    limit). A folder that doesn't say gets the default: it can only make the answer
    more careful."""
    try:
        info = json.loads((models_dir / "report.json").read_text())["info"]
        value = info["max_rounds"]
    except (OSError, ValueError, KeyError, TypeError):
        return MAX_ROUNDS
    if value is None:
        return None
    return (
        value
        if isinstance(value, int) and not isinstance(value, bool) and value >= 1
        else MAX_ROUNDS
    )


def trained_adp_decay(models_dir: Path) -> float:
    """The weekly ADP decay the training run in ``models_dir`` used (a folder that
    doesn't say was trained on cumulative tables: 1.0)."""
    try:
        value = json.loads((models_dir / "report.json").read_text())["info"]["adp_week_decay"]
    except (OSError, ValueError, KeyError, TypeError):
        return 1.0
    ok = isinstance(value, int | float) and not isinstance(value, bool) and 0 < value <= 1
    return float(value) if ok else 1.0


def trained_team_range(models_dir: Path) -> tuple[int, int]:
    """The smallest and largest league the training run in ``models_dir`` used. A folder
    that doesn't say (or says something that is not a range) gets the default."""
    try:
        info = json.loads((models_dir / "report.json").read_text())["info"]
        low, high = info["min_teams"], info["max_teams"]
    except (OSError, ValueError, KeyError, TypeError):
        return MIN_TEAMS, MAX_TEAMS
    whole = all(isinstance(value, int) and not isinstance(value, bool) for value in (low, high))
    return (low, high) if whole and 2 <= low <= high else (MIN_TEAMS, MAX_TEAMS)


def corpus_source(path: Path) -> Source:
    def source() -> Iterable[CorpusDraft]:
        return read_drafts(path)

    return source


__all__ = [
    "PipelineConfig",
    "PipelineResult",
    "corpus_source",
    "run_pipeline",
    "trained_adp_decay",
    "trained_max_rounds",
    "trained_team_range",
]
