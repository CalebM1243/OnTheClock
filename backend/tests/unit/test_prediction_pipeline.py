from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

import numpy as np
import pytest

from ontheclock import cli
from ontheclock.prediction.cli import SYNTHETIC_NOTICE
from ontheclock.prediction.corpus import CorpusDraft, write_drafts
from ontheclock.prediction.dataset import AdpBook, is_adp_draft
from ontheclock.prediction.evaluate import EvalConfig
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, load_model
from ontheclock.prediction.pipeline import (
    BASELINE_SIM_SCALES,
    PipelineConfig,
    PipelineResult,
    run_pipeline,
)
from tests.prediction_helpers import SMALL_DATASET, small_drafts

FAST = PipelineConfig(
    dataset=SMALL_DATASET,
    choice_set=40,
    archetype_ks=(2,),
    em_max_iter=3,
    baseline_picks=80,
    eval=EvalConfig(sim_runs=60),
)


def _config(**changes: object) -> PipelineConfig:
    return PipelineConfig(**({f: getattr(FAST, f) for f in FAST.__dataclass_fields__} | changes))


@pytest.fixture(scope="module")
def result() -> PipelineResult:
    return run_pipeline(lambda: small_drafts(), FAST)


def test_pipeline_builds_the_three_models_in_order(result: PipelineResult) -> None:
    assert list(result.models) == ["baseline", "choice", "archetypes"]
    assert isinstance(result.models["baseline"], AdpNoiseModel)
    choice, archetypes = result.models["choice"], result.models["archetypes"]
    assert isinstance(choice, LogitMixture)
    assert isinstance(archetypes, LogitMixture)
    assert choice.n_components == 1
    assert archetypes.n_components == 3  # K=2 plus autopick
    assert [c["challenger"] for c in result.comparisons] == ["choice", "archetypes"]
    assert [c["incumbent"] for c in result.comparisons] == ["baseline", "choice"]
    assert set(result.scores) == set(result.models)


def test_pipeline_holds_out_the_latest_season_and_the_adp_drafts(result: PipelineResult) -> None:
    info = result.info
    drafts = small_drafts()
    model_half = [d for d in drafts if not is_adp_draft(d, 0.5)]
    assert info["test_season"] == "2026"
    assert info["split"] == "earlier seasons"
    assert info["train_drafts"] == sum(d.season == "2025" for d in model_half)
    assert info["test_drafts"] == sum(d.season == "2026" for d in model_half)
    assert info["train_drafts"] + info["test_drafts"] == len(model_half) < len(drafts)
    assert sum(info["adp_tables"][s] for s in ("2025", "2026")) == len(drafts) - len(model_half)
    assert info["archetype_k"] == 2
    baseline = result.models["baseline"]
    assert isinstance(baseline, AdpNoiseModel)
    assert info["baseline_sim_scale"] == baseline.sim_scale
    assert baseline.sim_scale in BASELINE_SIM_SCALES
    assert info["choice_set"] == 40
    assert 0 <= info["autopick_share"] <= 1
    assert sum(info["archetype_shares"]) == pytest.approx(1.0, abs=1e-3)
    assert result.scores["choice"].picks > 0


def test_choice_model_beats_the_baseline_on_synthetic_drafts(result: PipelineResult) -> None:
    """The synthetic managers have roster needs the baseline can't see. This checks the
    machinery end to end; it says nothing about real drafts."""
    assert result.comparisons[0]["beats"]
    assert result.scores["choice"].log_loss < result.scores["baseline"].log_loss
    assert "choice BEATS baseline" in result.report()


def test_results_are_saved_and_load_back(result: PipelineResult, tmp_path: Path) -> None:
    out = tmp_path / "models"
    result.save(out)
    assert sorted(p.name for p in out.iterdir()) == [
        "adp.json",
        "archetypes.json",
        "baseline.json",
        "choice.json",
        "report.json",
        "report.txt",
    ]
    loaded = load_model(out / "archetypes.json")
    assert isinstance(loaded, LogitMixture)
    assert loaded.n_components == 3
    assert isinstance(load_model(out / "baseline.json"), AdpNoiseModel)
    book = AdpBook.from_dict(json.loads((out / "adp.json").read_text()))
    assert book.tables == result.adp.tables
    report = json.loads((out / "report.json").read_text())
    assert report["info"]["test_season"] == "2026"
    assert report["comparisons"][0]["challenger"] == "choice"
    assert report["scores"]["choice"]["picks"] == result.scores["choice"].picks
    assert (out / "report.txt").read_text().startswith("model")


def test_corpus_is_streamed_twice_and_order_does_not_matter(result: PipelineResult) -> None:
    calls = 0
    drafts = small_drafts()
    shuffled = [drafts[i] for i in np.random.default_rng(0).permutation(len(drafts))]

    def source() -> Iterable[CorpusDraft]:
        nonlocal calls
        calls += 1
        return iter(shuffled)

    again = run_pipeline(source, FAST)
    assert calls == 2
    assert again.info["train_drafts"] == result.info["train_drafts"]
    assert again.scores["choice"].picks == result.scores["choice"].picks
    assert again.scores["baseline"].log_loss == pytest.approx(
        result.scores["baseline"].log_loss, abs=0.05
    )


def test_one_season_is_split_by_draft_hash() -> None:
    drafts = [d for d in small_drafts(60) if d.season == "2026"]
    result = run_pipeline(lambda: drafts, _config(test_share=0.4))
    assert result.info["split"] == "same season, by draft id hash"
    assert result.info["train_drafts"] > 0
    assert result.info["test_drafts"] > 0
    model_half = sum(not is_adp_draft(d, 0.5) for d in drafts)
    assert result.info["train_drafts"] + result.info["test_drafts"] == model_half


def test_sample_sizes_are_capped() -> None:
    result = run_pipeline(lambda: small_drafts(60), _config(max_train_drafts=3, max_eval_drafts=2))
    assert result.info["train_drafts"] == 3
    assert result.info["test_drafts"] == 2
    assert result.info["train_drafts_available"] > 3
    assert len(result.scores["choice"].per_draft) == 2


def test_an_explicit_test_season_ignores_later_seasons() -> None:
    result = run_pipeline(lambda: small_drafts(60), _config(test_season="2025"))
    assert result.info["test_season"] == "2025"
    assert result.info["split"] == "same season, by draft id hash"  # nothing before 2025


def test_unusable_corpora_are_reported() -> None:
    with pytest.raises(ValueError, match="no usable drafts"):
        run_pipeline(lambda: [], FAST)
    with pytest.raises(ValueError, match="no held-out drafts in season 2031"):
        run_pipeline(lambda: small_drafts(), _config(test_season="2031"))


@pytest.mark.parametrize(
    "changes",
    [
        {"test_share": 0.0},
        {"validation_share": 1.0},
        {"archetype_ks": ()},
        {"archetype_ks": (0, 2)},
        {"max_train_drafts": 0},
        {"max_eval_drafts": 0},
    ],
)
def test_config_is_validated(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="must"):
        _config(**changes)


# ------------------------------------------------------------------------ commands

FAST_FLAGS = ["--archetypes", "2", "--em-rounds", "2", "--sim-runs", "40", "--max-eval-drafts", "4"]


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("corpus")
    write_drafts(path, small_drafts(60))
    return path


def test_stats_command_summarizes_a_corpus(
    corpus: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["predict", "stats", "--corpus", str(corpus)]) == 0
    out = capsys.readouterr().out
    assert "60 drafts in 1 shard(s)" in out
    assert "by season: 2025: 30, 2026: 30" in out
    assert "by draft type: snake: 60" in out
    assert "60 usable for training" in out
    assert "usable by season: 2025: 30, 2026: 30" in out


@pytest.mark.timeout(120)  # a whole (small) training run; slower on shared CI machines
def test_train_command_fits_scores_and_saves(
    corpus: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_dir = tmp_path / "models"
    args = ["predict", "train", "--corpus", str(corpus), "--out", str(out_dir), *FAST_FLAGS]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "baseline" in out
    assert '"test_season": "2026"' in out
    assert f"wrote models, adp.json and report to {out_dir}" in out
    assert SYNTHETIC_NOTICE not in out
    assert isinstance(load_model(out_dir / "choice.json"), LogitMixture)


def test_train_command_explains_what_is_missing(corpus: Path, tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="no corpus shards"):
        cli.main(["predict", "train", "--corpus", str(tmp_path / "nothing")])
    with pytest.raises(SystemExit, match="no corpus shards"):
        cli.main(["predict", "stats", "--corpus", str(tmp_path / "nothing")])
    with pytest.raises(SystemExit, match="cannot train: no held-out drafts in season 1999"):
        cli.main(["predict", "train", "--corpus", str(corpus), "--test-season", "1999"])


@pytest.mark.parametrize(
    "flags", [["--archetypes", "0"], ["--archetypes", "a,b"], ["--sim-runs", "0"]]
)
def test_bad_flags_are_rejected(corpus: Path, flags: list[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["predict", "train", "--corpus", str(corpus), *flags])
    assert exit_info.value.code == 2


@pytest.mark.timeout(120)
def test_demo_command_is_labelled_synthetic(capsys: pytest.CaptureFixture[str]) -> None:
    args = ["predict", "demo", "--drafts", "24", "--no-autopick", *FAST_FLAGS]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert out.startswith(SYNTHETIC_NOTICE)
    assert out.rstrip().endswith(SYNTHETIC_NOTICE)
    assert '"data": "synthetic"' in out
    assert '"autopick_share": null' in out


def test_demo_command_explains_when_it_has_too_few_drafts() -> None:
    with pytest.raises(SystemExit, match="cannot run the demo"):
        cli.main(["predict", "demo", "--drafts", "3", *FAST_FLAGS])
