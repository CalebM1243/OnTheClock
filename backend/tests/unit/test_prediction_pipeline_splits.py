"""The pipeline's splits: one season by draft hash, an explicit test season, sample
caps, and fitting the latest season (the slowest pipeline tests, in a file of their
own so the test run spreads over the workers)."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from ontheclock import cli
from ontheclock.prediction import pipeline as pipeline_module
from ontheclock.prediction.corpus import write_drafts
from ontheclock.prediction.dataset import is_adp_draft
from ontheclock.prediction.pipeline import (
    PipelineConfig,
    Split,
    run_pipeline,
)
from tests.prediction_helpers import (
    BARELY_SCORED,
    EVERY_DRAFT,
    nothing_sealed,
    quick_command_fits,
    small_drafts,
)

FAST_FLAGS = ["--archetypes", "2", "--em-rounds", "2", "--sim-runs", "10", "--max-eval-drafts", "2"]


@pytest.fixture(scope="module", autouse=True)
def quick_fits() -> Iterator[None]:
    with quick_command_fits():
        yield


def _config(**changes: object) -> PipelineConfig:
    """These tests ask which drafts a run fitted and held out, never how good its scores are."""
    return replace(BARELY_SCORED, **changes)  # type: ignore[arg-type]


@pytest.fixture(scope="module", autouse=True)
def no_seal() -> Iterator[None]:
    """These tests count their made-up drafts one by one, so here the seal takes none of
    them; what it does take is tested on its own (the tests that ask for ``seal``)."""
    with nothing_sealed():
        yield


def test_one_season_is_split_by_draft_hash() -> None:
    drafts = [d for d in small_drafts(60) if d.season == "2026"]
    result = run_pipeline(lambda: drafts, _config(test_share=0.4, max_eval_drafts=EVERY_DRAFT))
    assert result.info["split"] == "same season, by draft id hash"
    assert result.info["train_drafts"] > 0
    assert result.info["test_drafts"] > 0
    model_half = sum(not is_adp_draft(d, 0.5) for d in drafts)
    used = sum(result.info[key] for key in ("train_drafts", "calibration_drafts", "test_drafts"))
    assert used == model_half


def test_sample_sizes_are_capped() -> None:
    result = run_pipeline(lambda: small_drafts(60), _config(max_train_drafts=3, max_eval_drafts=2))
    assert result.info["train_drafts"] == 3
    assert result.info["test_drafts"] == 2
    assert result.info["train_drafts_available"] > 3
    assert len(result.scores["choice"].per_draft) == 2
    # Which drafts are taken goes by their ids, not by where they stand in the corpus.
    turned = run_pipeline(
        lambda: small_drafts(60)[::-1], _config(max_train_drafts=3, max_eval_drafts=2)
    )
    for name in ("baseline", "choice"):
        assert turned.scores[name].log_loss == pytest.approx(result.scores[name].log_loss, rel=1e-6)


@pytest.mark.timeout(120)  # whole pipeline fits (~20 s alone); slower on shared CI machines
def test_fit_latest_fits_every_earlier_season_and_most_of_the_latest() -> None:
    """The model for next season's drafts: the latest season is split by draft id and
    every earlier one is fitted whole, where the usual run never fits the latest."""
    drafts = small_drafts(48)
    # Every held-out draft goes through, for its place in the count; its picks are not scored.
    counted = _config(
        max_eval_drafts=EVERY_DRAFT, eval=replace(BARELY_SCORED.eval, score_picks=False)
    )
    usual = run_pipeline(lambda: drafts, counted)
    result = run_pipeline(lambda: drafts, replace(counted, fit_latest=True, test_share=0.4))
    info = result.info
    assert info["test_season"] == "2026"
    assert info["split"] == "every season; part of the latest held out by draft id hash"
    split = Split.from_info(info)
    assert split == Split("2026", by_hash=True, test_share=0.4, sealed_out=True, earlier_train=True)
    model_half = [d for d in drafts if not is_adp_draft(d, 0.5)]
    roles = Counter((d.season, split.role(d)) for d in model_half)
    assert set(roles) == {("2025", "train"), ("2026", "train"), ("2026", "test")}
    # Every draft of the model half has a role, and the fitted side is the 2025 drafts
    # plus the 2026 ones the hash did not hold out.
    assert info["test_drafts"] == roles["2026", "test"]
    fitted = info["train_drafts"] + info["calibration_drafts"]
    assert fitted == roles["2025", "train"] + roles["2026", "train"]
    assert fitted > usual.info["train_drafts"] + usual.info["calibration_drafts"]
    assert info["test_drafts"] < usual.info["test_drafts"]


def test_the_fit_latest_split_gives_each_season_its_role() -> None:
    split = Split("2026", by_hash=True, test_share=0.2, sealed_out=True, earlier_train=True)
    assert split.role_of("2024", 0.01) == "train"  # an earlier season: fitted whole
    assert split.role_of("2025", 0.99) == "train"
    assert split.role_of("2026", 0.19) == "test"
    assert split.role_of("2026", 0.2) == "train"
    assert split.role_of("2027", 0.5) is None  # a later season has no role
    assert split.role_of("2025", 0.5, sealed=True) is None
    assert split.role_of("2026", 0.5, sealed=True) is None
    # A plain by-hash split uses the test season alone, as it always did.
    alone = Split("2026", by_hash=True, test_share=0.2)
    assert alone.role_of("2025", 0.5) is None
    assert alone.description == "same season, by draft id hash"
    assert split.description != alone.description
    with pytest.raises(ValueError, match="by-hash"):
        Split("2026", by_hash=False, test_share=0.2, earlier_train=True)


def test_the_fit_latest_split_is_planned_only_when_asked_and_read_back() -> None:
    seasons = Counter({"2025": 3, "2026": 3})
    plan = pipeline_module.plan_split
    assert plan(seasons, PipelineConfig()) == Split(
        "2026", by_hash=False, test_share=0.2, sealed_out=True
    )
    asked = plan(seasons, PipelineConfig(fit_latest=True))
    assert asked == Split("2026", by_hash=True, test_share=0.2, sealed_out=True, earlier_train=True)
    # With one season there is nothing earlier: the plain by-hash split.
    one = plan(Counter({"2026": 3}), PipelineConfig(fit_latest=True))
    assert one == Split("2026", by_hash=True, test_share=0.2, sealed_out=True)
    # An earlier test season named by hand: later seasons stay out.
    named = plan(
        Counter({"2024": 3, **seasons}), PipelineConfig(fit_latest=True, test_season="2025")
    )
    assert (named.test_season, named.earlier_train) == ("2025", True)
    assert named.role_of("2026", 0.5) is None
    # The report carries it, and a report from before says it was not done.
    assert Split.from_info({"split_plan": asked.to_dict()}) == asked
    assert json.loads(json.dumps(asked.to_dict()))["earlier_train"] is True
    before = {"split_plan": {"test_season": "2026", "by_hash": True, "test_share": 0.2}}
    assert Split.from_info(before).earlier_train is False
    for bad in ({"earlier_train": "yes"}, {"earlier_train": True, "by_hash": False}):
        with pytest.raises(ValueError, match="does not say which drafts were held out"):
            Split.from_info({"split_plan": {**asked.to_dict(), **bad}})


@pytest.mark.timeout(120)
def test_the_train_command_fits_the_latest_season_when_asked(tmp_path: Path) -> None:
    corpus = tmp_path / "corpus"
    write_drafts(corpus, small_drafts())
    for flags, earlier in (([], False), (["--fit-latest-season"], True)):
        out = tmp_path / f"models-{earlier}"
        train = ["predict", "train", "--corpus", str(corpus), "--out", str(out),
                 "--min-adp-drafts", "3", *FAST_FLAGS, *flags]  # fmt: skip
        assert cli.main(train) == 0
        split = Split.from_info(json.loads((out / "report.json").read_text())["info"])
        assert (split.by_hash, split.earlier_train) == (earlier, earlier)


def test_an_explicit_test_season_ignores_later_seasons() -> None:
    result = run_pipeline(lambda: small_drafts(60), _config(test_season="2025"))
    assert result.info["test_season"] == "2025"
    assert result.info["split"] == "same season, by draft id hash"  # nothing before 2025
