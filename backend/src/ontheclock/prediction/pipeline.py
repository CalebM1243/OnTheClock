"""End to end: corpus -> ADP -> fitted models -> held-out comparison.

The build order from the design doc is enforced here: the ADP-plus-noise baseline, then
the single choice model, then archetypes, and each later model is reported as beating the
one before only if it does so on held-out drafts from the test season.

K (the number of archetypes) is chosen on a validation slice of the *training* units, not
on the test season, so the test numbers stay honest.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ontheclock.prediction.archetypes import fit_archetypes, mixture_log_likelihood
from ontheclock.prediction.corpus import CorpusDraft, read_drafts
from ontheclock.prediction.dataset import (
    AdpBook,
    DatasetConfig,
    is_adp_draft,
    is_usable,
    spec_for,
    universe_for,
)
from ontheclock.prediction.evaluate import EvalConfig, ModelScore, compare, evaluate
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, PickModel
from ontheclock.prediction.state import DraftSpec
from ontheclock.prediction.training import build_examples, fit_adp_noise, fit_logit, replay
from ontheclock.prediction.universe import Universe

log = logging.getLogger(__name__)

Prepared = tuple[CorpusDraft, Universe, DraftSpec]


@dataclass(frozen=True)
class PipelineConfig:
    test_season: str
    dataset: DatasetConfig = field(default_factory=DatasetConfig)
    choice_set: int = 50
    max_train_examples: int = 60_000
    max_eval_drafts: int = 300
    archetype_ks: tuple[int, ...] = (3, 5, 7)
    validation_share: float = 0.2
    em_max_iter: int = 20
    autopick: bool = True
    baseline_picks: int = 600
    eval: EvalConfig = field(default_factory=EvalConfig)
    seed: int = 0


@dataclass
class PipelineResult:
    models: dict[str, PickModel]
    scores: dict[str, ModelScore]
    comparisons: list[dict[str, Any]]
    adp: AdpBook
    info: dict[str, Any]


def _prepare(drafts: Iterable[CorpusDraft], book: AdpBook) -> Iterator[Prepared]:
    for draft in drafts:
        table = book.table_for(draft)
        if table is None or not table.entries:
            continue
        yield draft, universe_for(draft, table), spec_for(draft)


def run_pipeline(
    source: Callable[[], Iterable[CorpusDraft]], config: PipelineConfig
) -> PipelineResult:
    """``source`` is called once per pass over the corpus (it is streamed twice)."""
    ds = config.dataset

    def usable() -> Iterator[CorpusDraft]:
        return (d for d in source() if is_usable(d, ds))

    book = AdpBook.build((d for d in usable() if is_adp_draft(d, ds.adp_share)), ds)
    model_half = (d for d in usable() if not is_adp_draft(d, ds.adp_share))
    train: list[CorpusDraft] = []
    test: list[CorpusDraft] = []
    for draft in model_half:
        if draft.season == config.test_season:
            if len(test) < config.max_eval_drafts:
                test.append(draft)
        elif draft.season < config.test_season:
            train.append(draft)
    if not train:
        raise ValueError("no training drafts before the test season")
    if not test:
        raise ValueError(f"no held-out drafts in season {config.test_season}")
    train_prep = list(_prepare(train, book))
    test_prep = list(_prepare(test, book))
    log.info("train drafts %d, test drafts %d", len(train_prep), len(test_prep))

    # 1. Baseline.
    baseline = fit_adp_noise(
        ((u, step) for d, u, s in train_prep for step in replay(d, u, s)),
        max_picks=config.baseline_picks,
    )
    # 2. Single choice model.
    examples = build_examples(
        train_prep, choice_set=config.choice_set, max_examples=config.max_train_examples
    )
    choice = LogitMixture.single(fit_logit(examples), name="choice")
    # 3. Archetypes, K chosen on held-out training units.
    rng = np.random.default_rng(config.seed)
    val_units = rng.random(examples.n_units) < config.validation_share
    is_val = val_units[examples.unit]
    fit_ex, val_ex = examples.subset(~is_val), examples.subset(is_val)
    best: tuple[int, float] | None = None
    k_scores: dict[int, float] = {}
    for k in config.archetype_ks:
        model, _ = fit_archetypes(
            fit_ex,
            k,
            autopick=config.autopick,
            max_iter=config.em_max_iter,
            seed=config.seed,
            init=choice.components[0],
        )
        k_scores[k] = mixture_log_likelihood(val_ex, model)
        if best is None or k_scores[k] > best[1]:
            best = (k, k_scores[k])
    assert best is not None
    archetypes, trace = fit_archetypes(
        examples,
        best[0],
        autopick=config.autopick,
        max_iter=config.em_max_iter,
        seed=config.seed,
        init=choice.components[0],
    )
    archetypes.name = "archetypes"

    models: dict[str, PickModel] = {
        "baseline": baseline,
        "choice": choice,
        "archetypes": archetypes,
    }
    scores = evaluate(models, test_prep, config.eval)
    comparisons = [compare(scores, "choice", "baseline"), compare(scores, "archetypes", "choice")]
    info = {
        "train_drafts": len(train_prep),
        "test_drafts": len(test_prep),
        "train_examples": examples.n,
        "baseline_scale": baseline.scale,
        "archetype_k_validation": k_scores,
        "archetype_k": best[0],
        "em_iterations": trace.iterations,
        "archetype_shares": np.exp(archetypes.log_prior).round(4).tolist(),
    }
    return PipelineResult(models, scores, comparisons, book, info)


def corpus_source(path: Path) -> Callable[[], Iterable[CorpusDraft]]:
    def source() -> Iterable[CorpusDraft]:
        return read_drafts(path)

    return source


__all__ = ["AdpNoiseModel", "PipelineConfig", "PipelineResult", "corpus_source", "run_pipeline"]
