from __future__ import annotations

import math

import numpy as np
import pytest

from ontheclock.domain.enums import Position
from ontheclock.prediction.dataset import spec_for
from ontheclock.prediction.evaluate import (
    BOOTSTRAP_SAMPLES,
    CALIBRATION_BINS,
    DraftTotals,
    EvalConfig,
    ModelScore,
    compare,
    evaluate,
    format_report,
)
from ontheclock.prediction.features import N_FEATURES, Weights
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, PickModel
from ontheclock.prediction.training import fit_logit
from tests.prediction_helpers import (
    POSITION_CYCLE,
    make_draft,
    make_universe,
    small_examples,
    small_prepared,
)


def _score(
    name: str,
    per_draft: list[tuple[float, int, float, int]],
) -> ModelScore:
    totals = tuple(DraftTotals(*row) for row in per_draft)
    picks = sum(t.picks for t in totals)
    points = sum(t.brier_n for t in totals)
    return ModelScore(
        name=name,
        picks=picks,
        log_loss=sum(t.nll for t in totals) / picks,
        top1=0.0,
        top5=0.0,
        availability_points=points,
        brier=sum(t.brier_sum for t in totals) / points if points else math.nan,
        calibration=(),
        run_tests={},
        per_draft=totals,
    )


def _follower(strength: float) -> LogitMixture:
    theta = np.zeros(N_FEATURES)
    theta[-5] = -strength
    return LogitMixture.single(Weights.from_vector(theta), name=f"follower{strength}")


# ------------------------------------------------------------------------ compare


def test_a_clearly_better_model_beats() -> None:
    rng = np.random.default_rng(0)
    base = rng.uniform(250, 350, size=40)
    scores = {
        "old": _score("old", [(x, 100, 10.0, 100) for x in base]),
        "new": _score("new", [(x - 20, 100, 9.0, 100) for x in base]),
    }
    result = compare(scores, "new", "old")
    assert result["beats"]
    assert result["log_loss_delta"] == pytest.approx(-0.2)
    lo, hi = result["log_loss_delta_ci95"]
    assert lo <= -0.2 <= hi < 0
    assert result["brier_delta"] == pytest.approx(-0.01)
    assert not compare(scores, "old", "new")["beats"]


def test_a_lucky_average_does_not_beat() -> None:
    """Lower log-loss on average, but only because of one draft: not a real win."""
    old = [(300.0, 100, 10.0, 100)] * 20
    new = [(301.0, 100, 10.0, 100)] * 19 + [(200.0, 100, 10.0, 100)]
    scores = {"old": _score("old", old), "new": _score("new", new)}
    result = compare(scores, "new", "old")
    assert result["log_loss_delta"] < 0
    assert result["log_loss_delta_ci95"][1] > 0
    assert not result["beats"]


def test_better_picks_with_worse_availability_does_not_beat() -> None:
    rng = np.random.default_rng(1)
    base = rng.uniform(250, 350, size=40)
    scores = {
        "old": _score("old", [(x, 100, 10.0, 100) for x in base]),
        "new": _score("new", [(x - 20, 100, 11.0, 100) for x in base]),
    }
    result = compare(scores, "new", "old")
    assert result["log_loss_delta"] < 0
    assert result["brier_delta_ci95"][0] > 0  # reliably worse
    assert not result["beats"]


def test_noise_level_brier_differences_are_tolerated() -> None:
    rng = np.random.default_rng(2)
    base = rng.uniform(250, 350, size=40)
    noise = rng.normal(scale=1.0, size=40)
    scores = {
        "old": _score("old", [(x, 100, 10.0, 100) for x in base]),
        "new": _score(
            "new", [(x - 20, 100, 10.0 + e, 100) for x, e in zip(base, noise, strict=True)]
        ),
    }
    result = compare(scores, "new", "old")
    lo, hi = result["brier_delta_ci95"]
    assert lo < 0 < hi
    assert result["beats"]


def test_compare_without_enough_drafts_uses_plain_differences() -> None:
    one = {
        "old": _score("old", [(300.0, 100, 10.0, 100)]),
        "new": _score("new", [(290.0, 100, 9.0, 100)]),
    }
    result = compare(one, "new", "old")
    assert result["beats"]
    assert all(math.isnan(x) for x in result["log_loss_delta_ci95"])
    worse_brier = {**one, "new": _score("new", [(290.0, 100, 11.0, 100)])}
    assert not compare(worse_brier, "new", "old")["beats"]
    # No availability windows at all: only the pick log-loss decides.
    no_windows = {
        "old": _score("old", [(300.0, 100, 0.0, 0)] * 5),
        "new": _score("new", [(290.0, 100, 0.0, 0)] * 5),
    }
    assert compare(no_windows, "new", "old")["beats"]
    # Scores from different draft sets can't be paired.
    mismatched = {"old": _score("old", [(300.0, 100, 10.0, 100)] * 3), "new": one["new"]}
    assert all(math.isnan(x) for x in compare(mismatched, "new", "old")["log_loss_delta_ci95"])
    assert BOOTSTRAP_SAMPLES >= 1000


# ----------------------------------------------------------------------- evaluate


@pytest.fixture(scope="module")
def scores() -> dict[str, ModelScore]:
    models: dict[str, PickModel] = {
        "baseline": AdpNoiseModel(scale=1.5),
        "choice": LogitMixture.single(fit_logit(small_examples(), max_iter=40)),
    }
    return evaluate(models, small_prepared()[:6], EvalConfig(sim_runs=120, seed=1))


def test_evaluate_scores_every_model_on_the_same_picks(scores: dict[str, ModelScore]) -> None:
    baseline, choice = scores["baseline"], scores["choice"]
    # A few picks of rarely drafted players are outside the ADP table and not scored.
    assert 6 * 70 < baseline.picks == choice.picks <= 6 * 80
    assert baseline.availability_points == choice.availability_points > 0
    assert len(choice.per_draft) == 6
    assert sum(t.picks for t in choice.per_draft) == choice.picks
    assert sum(t.nll for t in choice.per_draft) / choice.picks == pytest.approx(choice.log_loss)
    assert sum(t.brier_n for t in choice.per_draft) == choice.availability_points
    for score in scores.values():
        assert 0 <= score.top1 <= score.top5 <= 1
        assert 0 < score.brier < 0.25
        assert 0 < score.log_loss < math.log(200)
        assert len(score.calibration) == CALIBRATION_BINS
        assert sum(n for _, _, n in score.calibration) == score.availability_points
        for predicted, observed, n in score.calibration:
            assert 0 <= predicted <= 1
            assert 0 <= observed <= 1
            assert n >= 0


def test_the_fitted_model_beats_the_baseline_on_synthetic_drafts(
    scores: dict[str, ModelScore],
) -> None:
    """These drafts come from managers with roster needs, which the baseline ignores."""
    assert scores["choice"].log_loss < scores["baseline"].log_loss - 0.2
    assert scores["choice"].top5 > scores["baseline"].top5
    assert compare(scores, "choice", "baseline")["beats"]


def test_run_tests_cover_streaks(scores: dict[str, ModelScore]) -> None:
    runs = scores["choice"].run_tests
    assert 2 in runs
    predicted, observed, n = runs[2]
    assert n > 10
    assert 0 <= predicted <= 1
    assert 0 <= observed <= 1
    assert set(runs) <= {2, 3, 4, 5}


def test_report_and_dict_include_the_numbers(scores: dict[str, ModelScore]) -> None:
    comparison = compare(scores, "choice", "baseline")
    report = format_report(scores, [comparison])
    assert "choice BEATS baseline" in report
    assert "run test choice" in report
    assert f"{scores['choice'].log_loss:.4f}" in report
    flipped = format_report(scores, [compare(scores, "baseline", "choice")])
    assert "baseline does NOT beat choice" in flipped
    data = scores["choice"].to_dict()
    assert data["picks"] == scores["choice"].picks
    assert len(data["calibration"]) == CALIBRATION_BINS
    assert set(data["run_tests"]) <= {"2", "3", "4", "5"}


def test_evaluate_is_reproducible() -> None:
    models: dict[str, PickModel] = {"m": _follower(1.5)}
    drafts = small_prepared()[:2]
    a = evaluate(models, drafts, EvalConfig(sim_runs=50, seed=3))["m"]
    b = evaluate(models, drafts, EvalConfig(sim_runs=50, seed=3))["m"]
    assert a == b
    limited = evaluate(models, drafts, EvalConfig(sim_runs=50, max_windows_per_draft=1))["m"]
    assert 0 < limited.availability_points < a.availability_points


def test_a_sharper_correct_model_scores_better() -> None:
    """Drafts where everyone takes the best player left: the model most sure of that
    wins, and its availability odds are near certain and right."""
    universe = make_universe(40)
    players = [(universe.player_ids[i], POSITION_CYCLE[i % 6]) for i in range(24)]
    drafts = [make_draft(players, teams=4, rounds=6, draft_hash=f"d{i}") for i in range(3)]
    prepared = [(d, universe, spec_for(d)) for d in drafts]
    models: dict[str, PickModel] = {"vague": _follower(0.5), "sharp": _follower(8.0)}
    result = evaluate(models, prepared, EvalConfig(sim_runs=100, availability_top=10))
    assert result["sharp"].top1 == 1.0
    assert result["sharp"].log_loss < 0.1 < result["vague"].log_loss
    assert result["sharp"].brier < 0.02 < result["vague"].brier
    assert compare(result, "sharp", "vague")["beats"]


def test_archetype_models_update_per_manager_during_evaluation() -> None:
    """Team 1 always takes the worst player left, everyone else the best. A mixture of
    "best" and "worst" styles learns who is who within the draft and ends up far better
    than either style alone."""
    universe = make_universe(24)
    available = list(range(24))
    players = []
    for n in range(24):
        team = make_draft([("x", None)] * 0, teams=4, rounds=6).teams  # 4
        slot = n % team if (n // team) % 2 == 0 else team - 1 - n % team
        choice = available.pop(-1 if slot == 0 else 0)
        players.append((universe.player_ids[choice], Position.RB))
    draft = make_draft(players, teams=4, rounds=6)
    prepared = [(draft, universe, spec_for(draft))]
    best, worst = _follower(8.0).components[0], _follower(-8.0).components[0]
    models: dict[str, PickModel] = {
        "best": LogitMixture.single(best),
        "mixture": LogitMixture(components=[best, worst], log_prior=np.log([0.5, 0.5])),
    }
    result = evaluate(models, prepared, EvalConfig(sim_runs=50))
    assert result["mixture"].log_loss < 0.3
    assert result["best"].log_loss > 3.0


def test_keepers_and_unknown_players_are_not_scored() -> None:
    universe = make_universe(20)
    players = [(universe.player_ids[i], POSITION_CYCLE[i % 6]) for i in range(8)]
    players[2] = ("someone-unknown", Position.WR)
    draft = make_draft(players, teams=4, rounds=2, keepers=frozenset({1}))
    result = evaluate({"m": _follower(1.0)}, [(draft, universe, spec_for(draft))])
    assert result["m"].picks == 6
    empty = evaluate({"m": _follower(1.0)}, [])
    assert math.isnan(empty["m"].log_loss)
    assert math.isnan(empty["m"].brier)


def test_availability_only_scoring_skips_pick_scores_but_still_adapts() -> None:
    best, worst = _follower(8.0).components[0], _follower(-8.0).components[0]
    models: dict[str, PickModel] = {
        "baseline": AdpNoiseModel(),
        "mixture": LogitMixture(components=[best, worst], log_prior=np.log([0.5, 0.5])),
    }
    drafts = small_prepared()[:2]
    full = evaluate(models, drafts, EvalConfig(sim_runs=80, seed=2))
    quick = evaluate(models, drafts, EvalConfig(sim_runs=80, seed=2, score_picks=False))
    for name in models:
        assert quick[name].picks == 0
        assert math.isnan(quick[name].log_loss)
        assert quick[name].run_tests == {}
        assert quick[name].availability_points == full[name].availability_points
    # Same random numbers, same per-manager updates: identical availability scores.
    assert quick["mixture"].brier == full["mixture"].brier
    assert quick["baseline"].brier == full["baseline"].brier
