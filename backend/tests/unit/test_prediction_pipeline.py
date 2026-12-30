from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ontheclock import cli
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import ScoringSettings
from ontheclock.engine import DraftEngine
from ontheclock.prediction import history_check as history_check_module
from ontheclock.prediction import pipeline as pipeline_module
from ontheclock.prediction.calibration import (
    LATE_FROM,
    MIN_LATE_POINTS,
    AvailabilityCalibration,
)
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import AdpBook, DatasetConfig, is_adp_draft
from ontheclock.prediction.live import load_predictor
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, load_model
from ontheclock.prediction.pipeline import (
    BASELINE_SIM_SCALES,
    PipelineConfig,
    PipelineResult,
    Split,
    run_pipeline,
    trained_adp_decay,
    trained_max_rounds,
    trained_team_range,
)
from ontheclock.prediction.synthetic import LINEUP, generate_drafts
from ontheclock.sealed import is_sealed
from tests.factories import make_context, make_pick, make_player
from tests.prediction_helpers import (
    BARELY_SCORED,
    EVERY_DRAFT,
    FAST_PIPELINE,
    ROUNDS,
    TEAMS,
    fast_pipeline,
    nothing_sealed,
    quick_command_fits,
    small_drafts,
    small_world,
)

# Every test here runs whole (small) pipeline fits or history checks: 8 to 19 s each
# with coverage on 4 busy workers (12-16), and CI machines run up to 1.5 times slower,
# which put several past the default 30 s limit (issue 287). Still a hang guard.
pytestmark = pytest.mark.timeout(120)

FAST = FAST_PIPELINE


FAST_FLAGS = ["--archetypes", "2", "--em-rounds", "2", "--sim-runs", "10", "--max-eval-drafts", "2"]


@pytest.fixture(scope="module", autouse=True)
def quick_fits() -> Iterator[None]:
    with quick_command_fits():
        yield


def _config(**changes: object) -> PipelineConfig:
    return PipelineConfig(**({f: getattr(FAST, f) for f in FAST.__dataclass_fields__} | changes))


NO_PICKS = replace(BARELY_SCORED.eval, score_picks=False)
"""For the tests that count held-out drafts and read no score of their picks."""


def _rough(**changes: object) -> PipelineConfig:
    """:func:`_config`, hardly scored: for the tests that never look at how good a score is."""
    return replace(BARELY_SCORED, **changes)  # type: ignore[arg-type]


@pytest.fixture(scope="module", autouse=True)
def no_seal() -> Iterator[None]:
    """These tests count their made-up drafts one by one, so here the seal takes none of
    them; what it does take is tested on its own (the tests that ask for ``seal``)."""
    with nothing_sealed():
        yield


@pytest.fixture
def seal(monkeypatch: pytest.MonkeyPatch) -> None:
    """The seal as it is."""
    monkeypatch.setattr(pipeline_module, "is_sealed", is_sealed)
    monkeypatch.setattr(history_check_module, "is_sealed", is_sealed)


@pytest.fixture(scope="module")
def result() -> PipelineResult:
    return fast_pipeline()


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
    assert info["split_plan"] == {
        "test_season": "2026",
        "by_hash": False,
        "test_share": 0.2,
        "sealed_out": True,
        "earlier_train": False,
    }
    assert info["sealed_drafts_left_out"] == {"train": 0, "test": 0}  # (none sealed here)
    assert info["max_rounds"] == 22
    assert (info["min_teams"], info["max_teams"]) == (8, 16)
    assert Split.from_info(info) == Split("2026", by_hash=False, test_share=0.2, sealed_out=True)
    # One training-side draft in five (here: one draft) is set aside for the
    # availability correction and never fitted on.
    before_test = sum(d.season == "2025" for d in model_half)
    assert info["calibration_drafts"] == before_test // 5 == 1
    assert info["train_drafts"] == before_test - 1
    assert info["test_drafts"] == sum(d.season == "2026" for d in model_half)
    assert before_test + info["test_drafts"] == len(model_half) < len(drafts)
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
    assert book.tables == {k: t for k, t in result.adp.tables.items() if "@" not in k}
    assert book.tables
    report = json.loads((out / "report.json").read_text())
    assert report["info"]["test_season"] == "2026"
    assert trained_max_rounds(out) == 22
    assert trained_team_range(out) == (8, 16)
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

    # The baseline is fitted as in the shared run, whose log-loss it is held against.
    rough = _rough(baseline_picks=FAST.baseline_picks, max_eval_drafts=EVERY_DRAFT)
    # Scored in two worker processes too: the scores must not depend on that either.
    again = run_pipeline(source, replace(rough, workers=2))
    assert calls == 2
    assert again.info["train_drafts"] == result.info["train_drafts"]
    assert again.scores["choice"].picks == result.scores["choice"].picks
    assert again.scores["baseline"].log_loss == pytest.approx(
        result.scores["baseline"].log_loss, abs=0.05
    )
    alone = run_pipeline(lambda: iter(shuffled), rough)
    assert again.scores == alone.scores
    assert again.report() == alone.report()


def test_the_split_can_be_read_back_from_a_report() -> None:
    by_hash = Split("2026", by_hash=True, test_share=0.3)
    assert Split.from_info({"split_plan": by_hash.to_dict()}) == by_hash
    assert json.loads(json.dumps(by_hash.to_dict())) == by_hash.to_dict()
    # Reports from before ``split_plan`` say the same thing in words.
    old_hash = {"test_season": "2026", "split": "same season, by draft id hash"}
    assert Split.from_info(old_hash) == Split("2026", by_hash=True, test_share=0.2)
    old_season = {"test_season": "2025", "split": "earlier seasons"}
    assert Split.from_info(old_season) == Split("2025", by_hash=False, test_share=0.2)


@pytest.mark.parametrize(
    "info",
    [
        {},
        {"test_season": "2026"},
        {"test_season": "2026", "split": "something else"},
        {"test_season": 2026, "split": "earlier seasons"},
        {"split_plan": {"test_season": "2026", "by_hash": "yes", "test_share": 0.2}},
        {"split_plan": {"test_season": "", "by_hash": True, "test_share": 0.2}},
        {"split_plan": {"test_season": "2026", "by_hash": True, "test_share": 1.0}},
        {"split_plan": {"test_season": "2026", "by_hash": True, "test_share": True}},
        {"split_plan": {"test_season": "2026", "by_hash": True}},
    ],
)
def test_a_report_that_does_not_name_its_split_is_refused(info: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="does not say which drafts were held out"):
        Split.from_info(info)


# ------------------------------------------------- fitting the latest season too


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
        {"workers": -1},
        {"workers": 65},
    ],
)
def test_config_is_validated(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="must"):
        _config(**changes)


# ------------------------------------------------------------------------ commands


def test_drafts_are_scored_with_the_adp_known_before_their_week() -> None:
    """Drafts spread over weeks 31 to 33 with a minimum of 5 ADP drafts per table: the
    first week has nothing before it, so its drafts are left out and counted; the rest
    get the table through the week before theirs."""
    drafts = generate_drafts(
        small_world(),
        drafts=72,
        seasons=(2025, 2026),
        teams=TEAMS,
        rounds=ROUNDS,
        seed=5,
        weeks=(31, 32, 33),
    )
    dataset = DatasetConfig(min_adp_drafts=5)
    config = _rough(dataset=dataset, max_eval_drafts=EVERY_DRAFT, eval=NO_PICKS)
    result = run_pipeline(lambda: drafts, config)
    info = result.info
    model_half = [d for d in drafts if not is_adp_draft(d, 0.5)]
    without = [d for d in model_half if result.adp.table_for(d) is None]
    assert without
    assert all(d.start_week is not None and d.start_week.endswith("-W31") for d in without)
    left_out = info["drafts_without_adp"]
    assert left_out["train"] + left_out["test"] == len(without)
    used = info["train_drafts"] + info["calibration_drafts"] + info["test_drafts"]
    assert used == len(model_half) - len(without)
    assert info["train_drafts_available"] + info["test_drafts_available"] == len(model_half)
    assert info["undated_drafts_using_whole_season_adp"] == {"train": 0, "test": 0}
    assert set(info["adp_tables"]) == {"2025", "2025/ppr", "2026", "2026/ppr"}
    assert info["adp_weekly_tables"] == 12  # 2 seasons x (ppr, pooled) x 3 weeks
    for draft in model_half:
        table = result.adp.table_for(draft)
        if table is not None:
            assert draft.start_week is not None
            week_before = f"W{int(draft.start_week[-2:]) - 1}"
            assert table.key.endswith(f"@{draft.season}-{week_before}")
            adp_before = sum(
                is_adp_draft(d, 0.5)
                and d.season == draft.season
                and (d.start_week or "") < draft.start_week
                for d in drafts
            )
            assert table.drafts == adp_before


def test_undated_drafts_are_counted_in_the_report(result: PipelineResult) -> None:
    info = result.info
    assert info["undated_drafts_using_whole_season_adp"] == {
        "train": info["train_drafts"],
        "test": info["test_drafts"],
    }
    assert info["adp_weekly_tables"] == 0


def test_pipeline_says_when_adp_is_what_is_missing() -> None:
    drafts = small_drafts()
    config = _config(dataset=DatasetConfig(min_adp_drafts=1000))
    with pytest.raises(ValueError, match="left out because fewer than 1000 ADP drafts"):
        run_pipeline(lambda: drafts, config)


def test_keeper_drafts_are_modelled_but_stay_out_of_adp() -> None:
    """Every fourth draft has a kept player (its first pick). Those drafts give no ADP,
    and are still fitted and tested on."""

    def with_keeper(draft: CorpusDraft) -> CorpusDraft:
        first = draft.picks[0].model_copy(update={"is_keeper": True})
        return draft.model_copy(update={"picks": (first, *draft.picks[1:])})

    drafts = [with_keeper(d) if i % 4 == 0 else d for i, d in enumerate(small_drafts())]
    keeper_drafts = [d for d in drafts if d.picks[0].is_keeper]
    result = run_pipeline(lambda: drafts, _rough(max_eval_drafts=EVERY_DRAFT))
    info = result.info
    in_adp_half = sum(is_adp_draft(d, 0.5) for d in keeper_drafts)
    assert 0 < in_adp_half < len(keeper_drafts)
    assert info["adp_drafts_skipped_for_keepers"] == in_adp_half
    assert sum(info["adp_tables"][s] for s in ("2025", "2026")) == (
        sum(is_adp_draft(d, 0.5) for d in drafts) - in_adp_half
    )
    model_half = [d for d in drafts if not is_adp_draft(d, 0.5)]
    used = info["train_drafts"] + info["calibration_drafts"] + info["test_drafts"]
    assert used == len(model_half)
    assert info["drafts_without_adp"] == {"train": 0, "test": 0}
    # One pick fewer is scored in each held-out keeper draft.
    held_out = [d for d in model_half if d.season == "2026"]
    keepers_held_out = sum(d.picks[0].is_keeper for d in held_out)
    assert result.scores["choice"].picks <= sum(len(d.picks) for d in held_out) - keepers_held_out


def test_a_trained_model_predicts_a_live_draft(result: PipelineResult, tmp_path: Path) -> None:
    """End to end: what training saves is what the live predictor loads, and it gives
    sensible odds for a draft of the same season in progress."""
    result.save(tmp_path)
    table = result.adp.lookup("2026", "ppr")
    assert table is not None
    context = make_context(
        teams=TEAMS,
        rounds=ROUNDS,
        lineup=[slot for slot, count in LINEUP.items() for _ in range(count)],
        season="2026",
        scoring=ScoringSettings(points_per_reception=1.0),
    )
    engine = DraftEngine(context)
    for n, entry in enumerate(table.entries[:10], start=1):  # ten picks, in ADP order
        player = make_player(entry.player_id, entry.position)
        engine.apply(PickMade(pick=make_pick(context, n, player)))
    for model in ("archetypes", "choice", "baseline"):
        live = load_predictor(tmp_path, context, model=model, runs=300)
        assert live.adp == table
        report = live.predict(engine, "m3", rng=np.random.default_rng(0))
        assert (report.next_pick_no, report.following_pick_no) == (14, 19)
        assert report.runs == 300
        assert len(report.players) == live.rebuild(engine).state.available[0].sum()
        p_next = [p.p_next for p in report.players]
        # Three picks away: the best player left is probably gone, a late one is safe.
        assert p_next[0] < 0.7  # (300 runs: give or take 0.06)
        assert p_next[40] > 0.95
        assert sum(1 - p for p in p_next) == pytest.approx(3.0, abs=0.05)  # 3 players go
        following = [p.p_following for p in report.players]
        assert sum(1 - p for p in following if p is not None) == pytest.approx(7.0, abs=0.05)


# ------------------------------------------------------- the availability correction


def test_one_set_aside_draft_is_too_few_to_fit_a_correction(result: PipelineResult) -> None:
    assert result.info["availability_calibration"] == {"choice": None, "archetypes": None}
    assert result.corrections == []
    for name in ("choice", "archetypes"):
        model = result.models[name]
        assert isinstance(model, LogitMixture)
        assert model.availability_calibration is None
        assert result.scores[name].corrected_brier is None
    assert "availability correction" not in result.report()
    assert "availability archetypes, said -> real: " in result.report()


@pytest.fixture(scope="module")
def corrected() -> PipelineResult:
    """More drafts, and thresholds low enough for a correction to be fitted on the
    few set aside. Made-up drafts: this checks the machinery only."""
    config = _config(
        baseline_picks=BARELY_SCORED.baseline_picks,
        baseline_sim_drafts=BARELY_SCORED.baseline_sim_drafts,
        calibration_drafts=3,
        calibration_min_points=300,
        calibration_min_bin=40,
    )
    return run_pipeline(lambda: small_drafts(count=80), config)


def test_the_correction_is_fitted_on_drafts_set_aside_from_training(
    corrected: PipelineResult,
) -> None:
    info = corrected.info
    model_half = [d for d in small_drafts(count=80) if not is_adp_draft(d, 0.5)]
    before_test = sum(d.season == "2025" for d in model_half)
    assert info["calibration_drafts"] == 3
    assert info["train_drafts"] == before_test - 3 >= 15
    for name in ("choice", "archetypes"):
        model = corrected.models[name]
        assert isinstance(model, LogitMixture)
        fitted = model.availability_calibration
        assert fitted is not None
        assert fitted.drafts == 3
        assert fitted.points >= 300
        assert info["availability_calibration"][name] == fitted.to_dict()
        score = corrected.scores[name]
        assert score.corrected_brier is not None
        assert 0 < score.corrected_brier < 0.25
    assert not isinstance(corrected.models["baseline"], LogitMixture)
    assert corrected.scores["baseline"].corrected_brier is None


def test_the_report_says_what_the_correction_did_on_the_held_out_drafts(
    corrected: PipelineResult, tmp_path: Path
) -> None:
    assert [c["model"] for c in corrected.corrections] == ["choice", "archetypes"]
    for effect in corrected.corrections:
        score = corrected.scores[effect["model"]]
        assert effect["brier"] == score.brier
        assert effect["corrected_brier"] == score.corrected_brier
        assert effect["brier_delta"] == pytest.approx(effect["corrected_brier"] - effect["brier"])
        lo, hi = effect["brier_delta_ci95"]
        assert lo <= hi
        assert isinstance(effect["helps"], bool)
    # Models are still compared as simulated.
    assert corrected.comparisons[1]["brier_delta"] == pytest.approx(
        corrected.scores["archetypes"].brier - corrected.scores["choice"].brier
    )
    text = corrected.report()
    assert text.count("availability correction HELPS") + text.count("does NOT reliably") == 2
    # Each band of late players is named with its points and whether it got a map:
    # a band without one is where a miss can stay unseen.
    for name in ("choice", "archetypes"):
        model = corrected.models[name]
        assert isinstance(model, LogitMixture)
        fitted = model.availability_calibration
        assert fitted is not None
        bands = corrected.info["availability_late_bands"][name]
        assert [band["from"] for band in bands] == list(LATE_FROM)
        assert [band["from"] for band in bands if band["fitted"]] == [
            start for start, _ in fitted.late
        ]
        assert all(isinstance(band["points"], int) for band in bands)
        line = next(
            one
            for one in text.splitlines()
            if one.startswith(f"availability correction for late players, {name}: ")
        )
        for band in bands:
            how = "own map" if band["fitted"] else "NO map of its own"
            assert f"{band['from']:g}+ picks late: {how} ({band['points']} points)" in line
    assert corrected.info["calibration_min_late_points"] == MIN_LATE_POINTS
    with pytest.raises(ValueError, match="calibration_min_late_points"):
        _config(calibration_min_late_points=0)
    assert "availability archetypes corrected, said -> real: " in text
    out = tmp_path / "models"
    corrected.save(out)
    saved = json.loads((out / "report.json").read_text())
    assert saved["corrections"] == corrected.corrections
    assert "corrected_brier" in saved["scores"]["archetypes"]
    assert "corrected_brier" not in saved["scores"]["baseline"]
    loaded = load_model(out / "archetypes.json")
    archetypes = corrected.models["archetypes"]
    assert isinstance(loaded, LogitMixture)
    assert isinstance(archetypes, LogitMixture)
    assert loaded.availability_calibration == archetypes.availability_calibration
    assert isinstance(loaded.availability_calibration, AvailabilityCalibration)


@pytest.fixture(scope="module")
def without() -> PipelineResult:
    """A run that sets no drafts aside."""
    return run_pipeline(lambda: small_drafts(), _rough(calibration_drafts=0))


def test_setting_no_drafts_aside_fits_no_correction_and_trains_on_them_all(
    without: PipelineResult,
) -> None:
    model_half = [d for d in small_drafts() if not is_adp_draft(d, 0.5)]
    assert without.info["calibration_drafts"] == 0
    assert without.info["train_drafts"] == sum(d.season == "2025" for d in model_half)
    assert without.info["availability_calibration"] == {"choice": None, "archetypes": None}
    assert without.corrections == []


@pytest.fixture(scope="module")
def greedy() -> PipelineResult:
    """A run that asks for more set-aside drafts than there are, and for no stacks."""
    config = _rough(calibration_drafts=10_000, stacks=False)
    return run_pipeline(lambda: small_drafts(), config)


def test_never_more_than_a_fifth_of_the_training_drafts_is_set_aside(
    greedy: PipelineResult,
) -> None:
    assert greedy.info["calibration_drafts"] == 1
    assert greedy.info["train_drafts"] == 7


@pytest.mark.parametrize(
    "changes",
    [
        {"calibration_drafts": -1},
        {"calibration_min_points": 0},
        {"calibration_min_bin": 0},
    ],
)
def test_calibration_settings_are_checked(changes: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="calibration"):
        _config(**changes)


def test_the_train_command_refuses_a_negative_number_of_drafts_to_set_aside(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        cli.main(["predict", "demo", "--calibration-drafts", "-1", *FAST_FLAGS])
    assert "must be 0 or more" in capsys.readouterr().err


# ------------------------------------------------------------------------ the seal


def test_the_seal_keeps_its_drafts_out_of_fitting_and_scoring(seal: None) -> None:
    drafts = small_drafts(80)
    model_half = [d for d in drafts if not is_adp_draft(d, 0.5)]
    sealed = [d for d in model_half if is_sealed(d)]
    assert {d.season for d in sealed} == {"2025", "2026"}  # (or this checks nothing)
    seen: list[str] = []
    real = pipeline_module._prepare

    def watched(chosen: Iterable[CorpusDraft], book: AdpBook) -> Any:
        chosen = list(chosen)
        seen.extend(d.draft_hash for d in chosen)
        return real(chosen, book)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pipeline_module, "_prepare", watched)
        result = run_pipeline(
            lambda: drafts, _rough(calibration_drafts=2, max_eval_drafts=6, eval=NO_PICKS)
        )
    # Every draft that was fitted, set aside or scored went through there.
    assert seen
    assert not set(seen) & {d.draft_hash for d in sealed}
    info = result.info
    assert info["sealed_drafts_left_out"] == {
        "train": sum(d.season == "2025" for d in sealed),
        "test": sum(d.season == "2026" for d in sealed),
    }
    open_drafts = [d for d in model_half if not is_sealed(d)]
    assert info["train_drafts_available"] == sum(d.season == "2025" for d in open_drafts)
    assert info["test_drafts_available"] == sum(d.season == "2026" for d in open_drafts)
    assert info["split_plan"]["sealed_out"] is True
    assert result.report().splitlines()[-1] == (
        "sealed final-test drafts left out, neither fitted nor scored: "
        f"{info['sealed_drafts_left_out']['train']} on the training side, "
        f"{info['sealed_drafts_left_out']['test']} held-out"
    )


def test_a_sealed_draft_has_no_role_in_a_run_that_left_it_out(seal: None) -> None:
    drafts = small_drafts(80)
    sealed = next(d for d in drafts if is_sealed(d) and d.season == "2025")
    plain = next(d for d in drafts if not is_sealed(d) and d.season == "2025")
    new = Split("2026", by_hash=False, test_share=0.2, sealed_out=True)
    old = Split("2026", by_hash=False, test_share=0.2)
    assert new.role(sealed) is None
    assert new.role(plain) == "train"
    # A model from before the seal reached training may have been fitted on it.
    assert old.role(sealed) == "train"
    assert new.role_of("2025", 0.5, sealed=True) is None
    assert new.role_of("2025", 0.5) == "train"
    by_hash = Split("2026", by_hash=True, test_share=0.2, sealed_out=True)
    sealed_2026 = next(d for d in drafts if is_sealed(d) and d.season == "2026")
    assert by_hash.role(sealed_2026) is None


def test_reports_say_whether_the_seal_was_kept() -> None:
    new = Split("2026", by_hash=False, test_share=0.2, sealed_out=True)
    assert Split.from_info({"split_plan": new.to_dict()}) == new
    # A report from before says nothing: its run did not leave the sealed drafts out.
    before = {"split_plan": {"test_season": "2026", "by_hash": False, "test_share": 0.2}}
    assert Split.from_info(before).sealed_out is False
    with pytest.raises(ValueError, match="does not say which drafts were held out"):
        Split.from_info({"split_plan": {**new.to_dict(), "sealed_out": "yes"}})
    assert pipeline_module.plan_split(Counter({"2025": 3, "2026": 3}), PipelineConfig()).sealed_out


def test_stacks_are_fitted_on_the_set_aside_drafts_and_reported(
    corrected: PipelineResult,
) -> None:
    # Synthetic drafts carry no NFL teams: nothing is a stack, so nothing is adopted.
    stacks = corrected.info["stacks"]
    assert stacks["adopted"] is False
    assert stacks["drafts"] == 3
    assert stacks["stack_picks"] == 0
    archetypes = corrected.models["archetypes"]
    assert isinstance(archetypes, LogitMixture)
    assert archetypes.stacks is None
    assert "same-team stacks: not adopted" in corrected.report()


def test_no_stacks_without_set_aside_drafts_or_when_turned_off(
    without: PipelineResult, greedy: PipelineResult
) -> None:
    assert without.info["stacks"] is None
    assert "same-team stacks" not in without.report()
    # Drafts were set aside here, and used for room sharing: only the stacks are off.
    assert greedy.info["calibration_drafts"] > 0
    assert greedy.info["room_share"] is not None
    assert greedy.info["stacks"] is None


@pytest.mark.parametrize(
    ("info", "want"),
    [
        ({"adp_week_decay": 0.7}, 0.7),
        ({"adp_week_decay": 1}, 1.0),
        ({}, 1.0),
        ({"adp_week_decay": 0}, 1.0),
        ({"adp_week_decay": 2.0}, 1.0),
        ({"adp_week_decay": True}, 1.0),
        ({"adp_week_decay": "x"}, 1.0),
    ],
)
def test_the_trained_adp_decay_is_read_back_and_defaults_to_cumulative(
    tmp_path: Path, info: dict[str, object], want: float
) -> None:
    (tmp_path / "report.json").write_text(json.dumps({"info": info}))
    assert trained_adp_decay(tmp_path) == want


def test_a_folder_without_a_report_was_trained_on_cumulative_tables(tmp_path: Path) -> None:
    assert trained_adp_decay(tmp_path) == 1.0


def test_the_report_records_the_adp_decay_the_run_used(result: PipelineResult) -> None:
    assert result.info["adp_week_decay"] == 1.0


def test_room_sharing_is_fitted_on_the_set_aside_drafts_and_reported(
    corrected: PipelineResult,
) -> None:
    room = corrected.info["room_share"]
    assert set(room) >= {"adopted"}
    archetypes = corrected.models["archetypes"]
    assert isinstance(archetypes, LogitMixture)
    assert (archetypes.room_share is not None) == room["adopted"]
    assert "room sharing: " in corrected.report()


def test_no_room_sharing_without_set_aside_drafts_or_when_turned_off(
    without: PipelineResult,
) -> None:
    assert without.info["room_share"] is None
    assert "room sharing" not in without.report()
    off = run_pipeline(lambda: small_drafts(), _rough(room_share=False))
    assert off.info["room_share"] is None


def test_room_report_lines() -> None:
    tried = {"cross_fit_change_per_pick": -0.01, "cross_fit_interval": [-0.02, -0.005]}
    room = tried | {
        "adopted": True,
        "share": 0.9,
        "grid": {"0.9": -0.01},
        "drafts": 4,
        "format_start": tried | {"adopted": False},
    }
    lines = pipeline_module._room_lines(room)
    assert "room sharing: ADOPTED" in lines
    assert "on top of sharing: not adopted" in lines
    with_rates = pipeline_module._room_lines({"adopted": False, "reason": "switching"})
    assert "not adopted, switching" in with_rates
