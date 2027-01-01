from __future__ import annotations

import dataclasses
import math
import multiprocessing
import pickle
import time
from typing import Any

import numpy as np
import pytest

from ontheclock.domain.enums import Position
from ontheclock.prediction import evaluate as evaluate_module
from ontheclock.prediction.calibration import (
    LATE_FROM,
    AvailabilityCalibration,
    fit_calibration,
)
from ontheclock.prediction.dataset import spec_for
from ontheclock.prediction.evaluate import (
    AHEAD_LABELS,
    BOOTSTRAP_SAMPLES,
    CALIBRATION_BINS,
    EARLY_ROUNDS,
    FINE_BINS,
    OVERDUE_LABELS,
    ROUND_LABELS,
    DraftTotals,
    EvalConfig,
    EvaluationStuckError,
    ModelScore,
    _Acc,
    compare,
    correction_effect,
    evaluate,
    format_report,
)
from ontheclock.prediction.features import FEATURE_NAMES, N_FEATURES, Weights
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, PickModel
from ontheclock.prediction.simulate import simulate_availability
from ontheclock.prediction.state import BatchState
from ontheclock.prediction.training import fit_logit
from ontheclock.prediction.universe import Universe, group_of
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
    theta[FEATURE_NAMES.index("log_rank")] = -strength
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


def test_the_report_splits_log_loss_by_league_size() -> None:
    """A change can help the common league sizes and leave a rare one behind."""
    score = _score("choice", [(30.0, 10, 1.0, 4), (50.0, 20, 1.0, 4), (90.0, 30, 1.0, 4)])
    sized = dataclasses.replace(
        score,
        per_draft=tuple(
            dataclasses.replace(row, teams=teams)
            for row, teams in zip(score.per_draft, (12, 8, 12), strict=True)
        ),
    )
    assert sized.by_league_size == {8: (2.5, 20, 1), 12: (3.0, 40, 2)}
    assert list(sized.by_league_size) == [8, 12]
    assert sized.to_dict()["by_league_size"] == {"8": [2.5, 20, 1], "12": [3.0, 40, 2]}
    report = format_report({"choice": sized}, [])
    assert (
        "log-loss choice by league size: 8 teams 2.5000 (1 drafts, 20 picks), "
        "12 teams 3.0000 (2 drafts, 40 picks)" in report
    )
    # Drafts without a recorded size, or all of one size: nothing to split.
    assert score.by_league_size == {}
    assert "by league size" not in format_report({"choice": score}, [])
    one_size = dataclasses.replace(sized, per_draft=sized.per_draft[::2])
    assert "by league size" not in format_report({"choice": one_size}, [])


def test_every_scored_draft_records_its_league_size(scores: dict[str, ModelScore]) -> None:
    """Each row carries its own draft's size, in the drafts' order, with drafts of
    three sizes scored together."""
    universe = make_universe(60)
    prepared = []
    for teams, rounds in ((4, 6), (6, 4), (4, 5), (3, 6)):
        players = [(universe.player_ids[i], POSITION_CYCLE[i % 6]) for i in range(teams * rounds)]
        draft = make_draft(players, teams=teams, rounds=rounds, draft_hash=f"s{teams}{rounds}")
        prepared.append((draft, universe, spec_for(draft)))
    mixed = evaluate({"sharp": _follower(8.0)}, prepared, EvalConfig(sim_runs=40))["sharp"]
    assert [row.teams for row in mixed.per_draft] == [4, 6, 4, 3]
    assert {size: (picks, drafts) for size, (_, picks, drafts) in mixed.by_league_size.items()} == {
        3: (18, 1),
        4: (24 + 20, 2),
        6: (24, 1),
    }
    assert "log-loss sharp by league size: 3 teams" in format_report({"sharp": mixed}, [])
    expected = [spec.teams for _, _, spec in small_prepared()[:6]]
    for score in scores.values():
        assert [row.teams for row in score.per_draft] == expected
        sizes = score.by_league_size
        assert sum(picks for _, picks, _ in sizes.values()) == score.picks
        assert sum(drafts for _, _, drafts in sizes.values()) == len(
            [row for row in score.per_draft if row.picks]
        )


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


def test_scores_are_the_same_however_many_processes_score_the_drafts() -> None:
    models: dict[str, PickModel] = {
        "m": _follower(1.5),
        "corrected": _with(AvailabilityCalibration(simulated=(0.0, 1.0), observed=(0.2, 1.0))),
        "baseline": AdpNoiseModel(scale=1.5),
    }
    drafts = small_prepared()[:5]
    config = EvalConfig(sim_runs=50, seed=3)
    here = evaluate(models, drafts, config)
    assert evaluate(models, drafts, config, workers=2) == here
    assert evaluate(models, drafts, config, workers=3) == here
    assert [len(score.per_draft) for score in here.values()] == [5, 5, 5]
    # One draft is not worth a pool, and no drafts is not an error.
    assert evaluate(models, drafts[:1], config, workers=4)["m"].per_draft == here["m"].per_draft[:1]
    assert evaluate(models, [], config, workers=2)["m"].picks == 0
    with pytest.raises(ValueError, match="workers"):
        evaluate(models, drafts, config, workers=-1)


def test_adding_totals_up_carries_every_field_across() -> None:
    """Scores are added up draft by draft, so a field left out of the sum would
    silently stay at zero. Every field of the totals is filled, added to empty totals
    and to itself, and checked."""
    filled = _Acc()
    for number, spec in enumerate(dataclasses.fields(_Acc), start=1):
        value = getattr(filled, spec.name)
        if isinstance(value, np.ndarray):
            value[...] = number + np.arange(value.size).reshape(value.shape)
        elif isinstance(value, dict):
            value[2], value[5] = number, number + 1
        elif isinstance(value, list):
            value.append(DraftTotals(float(number), 1, 2.0, 3, 4.0))
        else:
            setattr(filled, spec.name, type(value)(number))
    total = _Acc()
    total.add(filled)
    for spec in dataclasses.fields(_Acc):
        mine, given = getattr(total, spec.name), getattr(filled, spec.name)
        if isinstance(given, np.ndarray):
            assert np.all(given != 0), spec.name
            assert np.array_equal(mine, given), spec.name
        else:
            assert given, spec.name
            assert mine == given, spec.name
    total.add(filled)
    for spec in dataclasses.fields(_Acc):
        mine, given = getattr(total, spec.name), getattr(filled, spec.name)
        if isinstance(given, np.ndarray):
            assert np.array_equal(mine, 2 * given), spec.name
        elif isinstance(given, dict):
            assert mine == {length: 2 * value for length, value in given.items()}, spec.name
        elif isinstance(given, list):
            assert mine == given + given, spec.name
        else:
            assert mine == 2 * given, spec.name
    # Adding changed nothing in what was added.
    assert filled.per_draft == [DraftTotals(float(len(dataclasses.fields(_Acc))), 1, 2.0, 3, 4.0)]


def test_a_models_and_a_drafts_scores_survive_the_trip_between_processes() -> None:
    """Windows starts workers afresh and sends them everything pickled."""
    models: dict[str, PickModel] = {"m": _follower(1.5), "baseline": AdpNoiseModel(scale=1.5)}
    drafts = small_prepared()[:2]
    config = EvalConfig(sim_runs=30, seed=3)
    sent_models, sent_drafts, sent_config = pickle.loads(  # noqa: S301 - our own bytes
        pickle.dumps((models, drafts, config))
    )
    there = evaluate(sent_models, sent_drafts, sent_config)
    back = pickle.loads(pickle.dumps(there))  # noqa: S301 - our own bytes
    assert back == evaluate(models, drafts, config)


@pytest.mark.timeout(20)
def test_a_worker_that_never_answers_ends_the_scoring(monkeypatch: pytest.MonkeyPatch) -> None:
    if multiprocessing.get_start_method() != "fork":  # pragma: no cover - Linux forks
        pytest.skip("the slow stand-in reaches the workers only when they are forked")
    monkeypatch.setattr(evaluate_module, "_evaluate_draft", lambda *_: time.sleep(15))
    monkeypatch.setattr(evaluate_module, "DRAFT_WAIT_S", 0.3)
    with pytest.raises(EvaluationStuckError, match="a worker is stuck"):
        evaluate({"m": _follower(1.5)}, small_prepared()[:3], EvalConfig(sim_runs=5), workers=2)


def test_one_models_scores_do_not_depend_on_the_other_models_or_draft_order() -> None:
    """Each draft has its own random streams per purpose, so the same model on the same
    drafts scores the same whoever it is compared with."""
    drafts = small_prepared()[:3]
    config = EvalConfig(sim_runs=50, seed=3)
    follower: PickModel = _follower(1.5)
    alone = evaluate({"m": follower}, drafts, config)["m"]
    first = evaluate({"m": follower, "other": AdpNoiseModel()}, drafts, config)["m"]
    last = evaluate({"other": _follower(0.2), "m": follower}, drafts, config)["m"]
    assert alone == first == last
    backwards = evaluate({"m": follower}, drafts[::-1], config)["m"]
    for a, b in zip(backwards.per_draft, alone.per_draft[::-1], strict=True):
        assert (a.picks, a.brier_n) == (b.picks, b.brier_n)
        assert (a.nll, a.brier_sum) == pytest.approx((b.nll, b.brier_sum), rel=1e-12)
    other_seed = evaluate({"m": follower}, drafts, EvalConfig(sim_runs=50, seed=4))["m"]
    assert other_seed.brier != alone.brier


def test_an_unknown_players_position_still_counts_on_the_roster(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every pick is a kicker the ADP table has never heard of. The state the
    availability simulation starts from must show kickers on each roster, not the
    position of whichever player happens to be first in the table (a running back)."""
    universe = make_universe(20)
    players = [(f"unknown-kicker-{i}", Position.K) for i in range(12)]
    draft = make_draft(players, teams=4, rounds=3)
    spec = spec_for(draft)
    kicker, running_back = group_of(Position.K), group_of(Position.RB)
    assert universe.group[0] == running_back
    seen: list[tuple[int, int, int]] = []

    def spy(
        model: PickModel,
        universe: Universe,
        state: BatchState,
        upcoming: list[tuple[int, int]],
        **kwargs: object,
    ) -> object:
        counts = state.counts[0]
        seen.append(
            (state.picks_made, int(counts[:, kicker].sum()), int(counts[:, running_back].sum()))
        )
        return real(model, universe, state, upcoming, **kwargs)  # type: ignore[arg-type]

    real = simulate_availability
    monkeypatch.setattr("ontheclock.prediction.evaluate.simulate_availability", spy)
    result = evaluate({"m": _follower(1.0)}, [(draft, universe, spec)], EvalConfig(sim_runs=20))
    assert seen  # at least one window was simulated
    for picks_made, kickers, running_backs in seen:
        assert (kickers, running_backs) == (picks_made, 0)
    assert result["m"].picks == 0  # unknown players are not scored as picks
    assert result["m"].availability_points > 0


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


def test_keeper_slots_are_not_simulated_and_kept_players_are_never_on_offer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Four teams, three rounds; every team keeps a player with its second-round slot.
    Each user's window runs from their first pick to their third-round pick: the keeper
    slots in between are nobody's decision, and the kept players are gone from the
    start."""
    universe = make_universe(30)
    ids = universe.player_ids
    kept = [ids[0], ids[1], ids[2], ids[3]]  # the four best players
    players = [
        *[(ids[i], POSITION_CYCLE[i % 6]) for i in range(4, 8)],
        *[(pid, POSITION_CYCLE[i % 6]) for i, pid in enumerate(kept)],
        *[(ids[i], POSITION_CYCLE[i % 6]) for i in range(8, 12)],
    ]
    draft = make_draft(players, teams=4, rounds=3, keepers=frozenset({5, 6, 7, 8}))
    spec = spec_for(draft)
    calls: list[tuple[list[int], bool, int]] = []

    def spy(
        model: PickModel,
        universe: Universe,
        state: BatchState,
        upcoming: list[tuple[int, int]],
        **kwargs: object,
    ) -> object:
        calls.append(
            (
                [n for _, n in upcoming],
                bool(state.available[0, :4].any()),
                int(state.counts[0].sum()),
            )
        )
        return real(model, universe, state, upcoming, **kwargs)  # type: ignore[arg-type]

    real = simulate_availability
    monkeypatch.setattr("ontheclock.prediction.evaluate.simulate_availability", spy)
    for seed in range(6):  # different seeds play different teams as the user
        evaluate({"m": _follower(1.0)}, [(draft, universe, spec)], EvalConfig(seed=seed))
    assert calls
    for upcoming, kept_on_offer, rostered in calls:
        assert not set(upcoming) & {5, 6, 7, 8}
        assert not kept_on_offer
        assert upcoming == list(range(upcoming[0], 5)) + list(range(9, upcoming[-1] + 1))
        # Four keepers plus the real picks so far, the user's included.
        real_picks_so_far = sum(n not in {5, 6, 7, 8} for n in range(1, upcoming[0]))
        assert rostered == 4 + real_picks_so_far
    result = evaluate({"m": _follower(1.0)}, [(draft, universe, spec)], EvalConfig(seed=0))
    assert result["m"].picks == 8  # keeper slots are not scored as picks


def test_a_delay_is_measured_from_the_first_pick_simulated_not_from_a_keeper_slot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Team 4 picks at 4, keeps a player at 5, and picks again at 12. Its window opens
    at pick 9 (5 to 8 are keeper slots), so that is where a delay is counted from, as
    live odds count it. Counted from pick 5, every player would look four picks less
    late than he is."""
    universe = make_universe(30)
    ids = universe.player_ids
    players = [
        *[(ids[i], POSITION_CYCLE[i % 6]) for i in range(4, 8)],
        *[(ids[i], POSITION_CYCLE[i % 6]) for i in range(4)],
        *[(ids[i], POSITION_CYCLE[i % 6]) for i in range(8, 12)],
    ]
    draft = make_draft(players, teams=4, rounds=3, keepers=frozenset({5, 6, 7, 8}))
    spec = spec_for(draft)
    seen: list[tuple[int, float]] = []
    opened: list[int] = []

    def spy_window(
        model: PickModel,
        universe: Universe,
        state: BatchState,
        upcoming: list[tuple[int, int]],
        **kwargs: object,
    ) -> object:
        opened.append(upcoming[0][1])
        return real(model, universe, state, upcoming, **kwargs)  # type: ignore[arg-type]

    def spy_apply(self: AvailabilityCalibration, p: Any, late: Any = None) -> Any:
        seen.append((opened[-1], float(np.max(late))))
        return applied(self, p, late)

    real, applied = simulate_availability, AvailabilityCalibration.apply
    monkeypatch.setattr("ontheclock.prediction.evaluate.simulate_availability", spy_window)
    monkeypatch.setattr(AvailabilityCalibration, "apply", spy_apply)
    for seed in range(12):  # different seeds play different teams as the user
        evaluate({"m": _with(SAME)}, [(draft, universe, spec)], EvalConfig(seed=seed))
    after_keepers = [latest for first, latest in seen if first == 9]
    assert after_keepers  # some seed played team 4
    # Players 0 to 7 are gone by then, so the most overdue player left is number 8.
    best_left = float(universe.expected_pick(4)[8])
    assert after_keepers == pytest.approx([9 - best_left] * len(after_keepers))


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


# ------------------------------------------------------- the availability correction

HALF = AvailabilityCalibration((0.0, 1.0), (0.5, 0.5))
"""Says 50% whatever the simulation said."""
SAME = AvailabilityCalibration((0.0, 1.0), (0.0, 1.0))


def _with(correction: AvailabilityCalibration | None, strength: float = 1.5) -> LogitMixture:
    model = _follower(strength)
    model.availability_calibration = correction
    return model


def test_a_model_without_a_correction_has_no_corrected_scores(
    scores: dict[str, ModelScore],
) -> None:
    for score in scores.values():
        assert score.corrected_brier is None
        assert score.corrected_calibration == ()
        assert all(t.corrected_brier_sum == t.brier_sum for t in score.per_draft)
        assert all(pc is None for _, pc, _, _ in score.by_picks_ahead.values())
        assert correction_effect(score) is None
        data = score.to_dict()
        assert "corrected_brier" not in data
        assert "corrected_calibration" not in data


def test_narrow_bins_hold_the_same_points_as_the_ten_wide_ones(
    scores: dict[str, ModelScore],
) -> None:
    for score in scores.values():
        fine = score.calibration_fine
        assert 1 <= len(fine) <= FINE_BINS
        assert all(n > 0 for _, _, n in fine)
        assert [x for x, _, _ in fine] == sorted(x for x, _, _ in fine)
        assert sum(n for _, _, n in fine) == score.availability_points
        for name in ("odds", "outcomes"):
            i = 0 if name == "odds" else 1
            wide = sum(row[i] * row[2] for row in score.calibration)
            assert sum(row[i] * row[2] for row in fine) == pytest.approx(wide)
        # A correction can be fitted straight from a score.
        fitted = fit_calibration(fine, min_points=1, min_bin=20)
        assert fitted is not None
        assert fitted.points == score.availability_points


def test_breakdowns_cover_every_point_once(scores: dict[str, ModelScore]) -> None:
    for score in scores.values():
        for buckets, labels in (
            (score.by_picks_ahead, AHEAD_LABELS),
            (score.by_overdue, OVERDUE_LABELS),
        ):
            assert set(buckets) <= set(labels)
            assert list(buckets) == [label for label in labels if label in buckets]
            assert sum(n for _, _, _, n in buckets.values()) == score.availability_points
            total = sum(p * n for p, _, _, n in buckets.values())
            assert total == pytest.approx(sum(p * n for p, _, n in score.calibration))
            hits = sum(hit * n for _, _, hit, n in buckets.values())
            assert hits == pytest.approx(sum(hit * n for _, hit, n in score.calibration))
    # 8 teams: a window is at most 14 picks, and players get likelier to last the
    # further they are from being due.
    choice = scores["choice"]
    assert "16+" not in choice.by_picks_ahead
    assert len(choice.by_picks_ahead) >= 2
    early, due = choice.by_overdue["not due yet"], choice.by_overdue["about due"]
    assert early[2] > due[2]
    assert early[0] > due[0]


def test_the_breakdown_by_picks_ahead_follows_the_window_length() -> None:
    """One 4-team, 3-round draft where team 0 plays the user: its windows are 6 picks
    (after pick 1) and 0 picks (picks 8 and 9 are back to back, not scored)."""
    universe = make_universe(30)
    draft = make_draft([(f"p{i:03d}", POSITION_CYCLE[i % 6]) for i in range(12)], teams=4, rounds=3)
    score = evaluate({"m": _with(SAME)}, [(draft, universe, spec_for(draft))], EvalConfig(50))["m"]
    lengths = {"1-3": 0, "4-8": 0, "9-15": 0, "16+": 0}
    for label, (_, _, _, n) in score.by_picks_ahead.items():
        lengths[label] = n
    assert sum(lengths.values()) == score.availability_points > 0
    assert lengths["9-15"] == lengths["16+"] == 0  # no window in a 4-team draft is that long


def test_a_correction_is_scored_beside_the_odds_as_simulated() -> None:
    drafts = small_prepared()[:4]
    config = EvalConfig(sim_runs=80, seed=2)
    plain = evaluate({"m": _with(None)}, drafts, config)["m"]
    halved = evaluate({"m": _with(HALF)}, drafts, config)["m"]
    # Everything about the odds as simulated is untouched by having a correction.
    assert (halved.brier, halved.calibration, halved.calibration_fine) == (
        plain.brier,
        plain.calibration,
        plain.calibration_fine,
    )
    assert halved.log_loss == plain.log_loss
    # Saying 50% for everything scores exactly a quarter.
    assert halved.corrected_brier == pytest.approx(0.25)
    assert sum(t.corrected_brier_sum for t in halved.per_draft) == pytest.approx(
        0.25 * halved.availability_points
    )
    assert [t.brier_sum for t in halved.per_draft] == [t.brier_sum for t in plain.per_draft]
    bins = halved.corrected_calibration
    assert len(bins) == CALIBRATION_BINS
    assert [n for _, _, n in bins].count(0) == CALIBRATION_BINS - 1
    said, real, n = bins[5]
    assert said == pytest.approx(0.5)
    assert n == halved.availability_points
    assert real == pytest.approx(
        sum(hit * count for _, hit, count in plain.calibration) / plain.availability_points
    )
    for buckets in (halved.by_picks_ahead, halved.by_overdue):
        assert all(pc == pytest.approx(0.5) for _, pc, _, _ in buckets.values())
    data = halved.to_dict()
    assert data["corrected_brier"] == pytest.approx(0.25)
    assert len(data["corrected_calibration"]) == CALIBRATION_BINS
    assert set(data["by_picks_ahead"]) == set(halved.by_picks_ahead)
    assert sum(row[2] for row in data["calibration_fine"]) == halved.availability_points


def test_a_correction_that_changes_nothing_scores_the_same() -> None:
    drafts = small_prepared()[:3]
    score = evaluate({"m": _with(SAME)}, drafts, EvalConfig(sim_runs=80, seed=2))["m"]
    assert score.corrected_brier == pytest.approx(score.brier)
    assert score.corrected_calibration == score.calibration
    effect = correction_effect(score)
    assert effect is not None
    assert effect["brier_delta"] == pytest.approx(0.0, abs=1e-12)
    assert not effect["helps"]


def test_a_correction_fitted_on_other_drafts_helps_a_model_that_is_too_sure() -> None:
    """A model far surer than these made-up managers deserve: its low odds come true
    more often than it says. The correction is fitted on some drafts and judged on
    others. This checks the machinery; it says nothing about real drafts."""
    prepared = small_prepared(count=60)
    fit_on, judge_on = prepared[:15], prepared[15:]
    config = EvalConfig(sim_runs=100, seed=5)
    too_sure = _with(None, strength=12.0)
    before = evaluate({"m": too_sure}, fit_on, config)["m"]
    too_sure.availability_calibration = fit_calibration(
        before.calibration_fine, drafts=len(fit_on), min_points=1000, min_bin=100
    )
    assert too_sure.availability_calibration is not None
    after = evaluate({"m": too_sure}, judge_on, config)["m"]
    assert after.corrected_brier is not None
    assert after.corrected_brier < after.brier - 0.01
    effect = correction_effect(after, seed=1)
    assert effect is not None
    assert effect["helps"]
    lo, hi = effect["brier_delta_ci95"]
    assert lo <= effect["brier_delta"] <= hi < 0
    assert (effect["brier"], effect["corrected_brier"]) == (after.brier, after.corrected_brier)
    # Where it said "almost never", the corrected odds are nearer to what happened.
    said, real, n = after.calibration[0]
    said_c, real_c, n_c = next(row for row in after.corrected_calibration if row[2])
    assert n > 100
    assert n_c > 100
    assert abs(said_c - real_c) < abs(said - real)
    report = format_report({"m": after}, [], [effect])
    assert "availability correction HELPS m (brier " in report
    assert "availability m corrected, said -> real: " in report
    assert "availability m by picks ahead: " in report
    assert "availability m by how overdue: " in report
    assert ", corrected 0." in report


def _corrected(per_draft: list[tuple[float, float, int]]) -> ModelScore:
    """A score from (Brier sum, corrected Brier sum, points) per draft."""
    totals = tuple(DraftTotals(1.0, 1, raw, n, fixed) for raw, fixed, n in per_draft)
    points = sum(t.brier_n for t in totals)
    return ModelScore(
        name="m",
        picks=len(totals),
        log_loss=1.0,
        top1=0.0,
        top5=0.0,
        availability_points=points,
        brier=sum(t.brier_sum for t in totals) / points if points else math.nan,
        calibration=(),
        run_tests={},
        per_draft=totals,
        corrected_brier=(
            sum(t.corrected_brier_sum for t in totals) / points if points else math.nan
        ),
    )


def test_a_correction_helps_only_if_resampling_the_drafts_cannot_undo_it() -> None:
    rng = np.random.default_rng(0)
    steady = _corrected([(12.0, 12.0 - gain, 100) for gain in rng.uniform(0.5, 1.5, 40)])
    effect = correction_effect(steady)
    assert effect is not None
    assert effect["helps"]
    assert effect["brier_delta"] == pytest.approx(steady.corrected_brier - steady.brier)  # type: ignore[operator]
    # Better on average, but only thanks to a few drafts: not reliable.
    lucky = _corrected([(12.0, 12.4, 100)] * 36 + [(12.0, 6.0, 100)] * 4)
    effect = correction_effect(lucky)
    assert effect is not None
    assert effect["brier_delta"] < 0
    assert effect["brier_delta_ci95"][1] > 0
    assert not effect["helps"]
    worse = correction_effect(_corrected([(12.0, 13.0, 100)] * 10))
    assert worse is not None
    assert not worse["helps"]
    report = format_report({}, [], [worse])
    assert "availability correction does NOT reliably help m" in report


def test_with_one_draft_the_plain_difference_decides_and_no_points_means_no_verdict() -> None:
    one = correction_effect(_corrected([(12.0, 11.0, 100)]))
    assert one is not None
    assert all(math.isnan(v) for v in one["brier_delta_ci95"])
    assert one["helps"]
    assert correction_effect(_corrected([(0.0, 0.0, 0)])) is None
    assert correction_effect(_corrected([])) is None


def test_the_report_lists_availability_for_every_scored_model(
    scores: dict[str, ModelScore],
) -> None:
    report = format_report(scores, [])
    for name in scores:
        assert f"availability {name}, said -> real: " in report
        assert f"availability {name} by picks ahead: " in report
        assert f"availability {name} corrected" not in report
    assert "availability correction" not in report
    unscored = _score("quiet", [(100.0, 50, 0.0, 0)])
    assert "availability quiet" not in format_report({"quiet": unscored}, [])


def test_late_players_are_scored_apart_and_corrected_by_their_own_map() -> None:
    """Managers who pick almost at random leave good players on the board long past
    their usual pick, which is what this needs. It checks the machinery only."""
    prepared = small_prepared(count=30)
    config = EvalConfig(sim_runs=60, seed=5)
    model = _with(SAME, strength=0.05)
    before = evaluate({"m": model}, prepared, config)["m"]
    after = before
    judge_on = prepared
    too_sure = model
    # The points of late players are also kept apart, for maps of their own.
    assert set(before.calibration_fine_late) == set(LATE_FROM)
    in_bands = sum(n for bins in before.calibration_fine_late.values() for _, _, n in bins)
    late_labels = OVERDUE_LABELS[-len(LATE_FROM) :]
    assert in_bands == sum(
        before.by_overdue[label][3] for label in late_labels if label in before.by_overdue
    )
    assert 0 < in_bands < sum(n for _, _, n in before.calibration_fine)
    assert set(before.to_dict()["calibration_fine_late"]) == {f"{start:g}" for start in LATE_FROM}
    # A late map is used when the score is corrected: one that says "always there"
    # for late players moves their bucket to 1 and no other.
    always = AvailabilityCalibration((0.0, 1.0), (1.0, 1.0))
    plain = SAME
    too_sure.availability_calibration = AvailabilityCalibration(
        plain.simulated, plain.observed, late=((LATE_FROM[0], always),)
    )
    banded = evaluate({"m": too_sure}, judge_on, config)["m"]
    for label, (_, corrected, _, _) in banded.by_overdue.items():
        if label in late_labels:
            assert corrected == pytest.approx(1.0)
        else:
            assert corrected == pytest.approx(after.by_overdue[label][1])


# ----------------------------------------------------------------------- by round


def _drafts(rounds: int, count: int = 3) -> list[evaluate_module.Prepared]:
    universe = make_universe(60)
    players = [(universe.player_ids[i], POSITION_CYCLE[i % 6]) for i in range(4 * rounds)]
    drafts = [
        make_draft(players, teams=4, rounds=rounds, draft_hash=f"r{rounds}-{i}")
        for i in range(count)
    ]
    return [(d, universe, spec_for(d)) for d in drafts]


@pytest.mark.parametrize("rounds", [3, 10])
def test_the_rounds_add_up_to_the_whole_draft(rounds: int) -> None:
    models: dict[str, PickModel] = {"m": _with(HALF), "plain": _follower(1.5)}
    scored = evaluate(models, _drafts(rounds), EvalConfig(sim_runs=40))
    for score in scored.values():
        assert list(score.by_round) == list(ROUND_LABELS[: min(rounds, 9)])
        rows = score.by_round.values()
        assert sum(r.picks for r in rows) == score.picks
        assert sum(r.availability_points for r in rows) == score.availability_points
        for name, total in (
            ("log_loss", score.log_loss),
            ("top1", score.top1),
            ("top5", score.top5),
        ):
            added = sum((getattr(r, name) or 0.0) * r.picks for r in rows)
            assert added / score.picks == pytest.approx(total)
        windowed = [r for r in rows if r.availability_points]
        added = sum((r.brier or 0.0) * r.availability_points for r in windowed)
        assert added / score.availability_points == pytest.approx(score.brier)
        # Every round but the last opens a window, at these sizes.
        assert score.by_round[str(min(rounds, 8))].picks == 3 * 4
        early = score.early
        assert early is not None
        first = list(rows)[:EARLY_ROUNDS]
        assert early.picks == sum(r.picks for r in first)
        assert early.picks == sum(t.early_picks for t in score.per_draft)
        assert sum(t.early_nll for t in score.per_draft) / early.picks == pytest.approx(
            early.log_loss
        )
        assert early.availability_points == sum(t.early_brier_n for t in score.per_draft)
        shown = early.brier if early.corrected_brier is None else early.corrected_brier
        assert sum(
            t.early_brier_sum for t in score.per_draft
        ) / early.availability_points == pytest.approx(shown)
    corrected, plain = scored["m"], scored["plain"]
    assert corrected.early is not None
    assert plain.early is not None
    assert corrected.early.said == pytest.approx(0.5)
    assert corrected.early.corrected_brier == pytest.approx(0.25)
    added = sum(
        (r.corrected_brier or 0.0) * r.availability_points
        for r in corrected.by_round.values()
        if r.availability_points
    )
    assert added / corrected.availability_points == pytest.approx(corrected.corrected_brier)
    assert all(r.corrected_brier is None for r in plain.by_round.values())
    data = corrected.to_dict()
    assert data["early"]["picks"] == corrected.early.picks
    assert list(data["by_round"]) == list(corrected.by_round)
    report = format_report(scored, [])
    assert "rounds 1-4 m: log-loss" in report
    assert "by round plain: 1: log-loss" in report
    assert "nan" not in report


def test_availability_only_scoring_reports_the_odds_by_round_and_no_nan() -> None:
    config = EvalConfig(sim_runs=30, score_picks=False)
    score = evaluate({"m": _follower(1.5)}, _drafts(3), config)["m"]
    assert score.early is not None
    assert score.early.picks == 0
    assert score.early.log_loss is None
    assert score.early.availability_points > 0
    line = next(
        x for x in format_report({"m": score}, []).splitlines() if x.startswith("rounds 1-4")
    )
    assert "brier" in line
    assert "log-loss" not in line
    assert "nan" not in line


def _split(name: str, early: float, late: float) -> ModelScore:
    base = np.random.default_rng(0).uniform(250, 350, size=40)
    rows = [
        DraftTotals(
            x + early + late,
            100,
            10.0,
            100,
            early_nll=x / 2 + early,
            early_picks=40,
            early_brier_sum=4.0 + early / 100,
            early_brier_n=40,
        )
        for x in base
    ]
    picks = 100 * len(rows)
    return ModelScore(
        name, picks, sum(r.nll for r in rows) / picks, 0.0, 0.0, picks, 0.1, (), {}, tuple(rows)
    )


def test_better_overall_but_worse_early_is_flagged() -> None:
    scores = {"old": _split("old", 0.0, 0.0), "new": _split("new", 5.0, -25.0)}
    result = compare(scores, "new", "old")
    assert result["beats"]
    assert result["worse_early"]
    assert result["early_log_loss_delta"] == pytest.approx(0.125)
    assert result["early_log_loss_delta_ci95"][0] > 0
    assert result["early_brier_delta"] == pytest.approx(0.00125)
    assert (
        "WORSE IN ROUNDS 1-4: rounds 1-4, new minus old: log-loss +0.1250, 95% interval"
        in format_report(scores, [result])
    )
    back = compare(scores, "old", "new")
    assert not back["worse_early"]
    assert "WORSE IN" not in format_report(scores, [back])


def test_totals_without_early_rounds_still_compare() -> None:
    """Rows made before there were early fields: nothing early to say."""
    old = [(300.0, 100, 10.0, 100)] * 3
    scores = {"old": _score("old", old), "new": _score("new", old)}
    result = compare(scores, "new", "old")
    assert math.isnan(result["early_log_loss_delta"])
    assert not result["worse_early"]
    assert "rounds 1-4" not in format_report(scores, [result])


def test_unequal_early_counts_give_no_range() -> None:
    row = DraftTotals(300.0, 100, 10.0, 100, early_nll=100.0, early_picks=40)
    other = dataclasses.replace(row, early_picks=39)
    score = _score("old", [(300.0, 100, 10.0, 100)])
    scores = {
        "old": dataclasses.replace(score, per_draft=(row, row)),
        "new": dataclasses.replace(score, name="new", per_draft=(other, other)),
    }
    result = compare(scores, "new", "old")
    assert not result["worse_early"]
    assert "rounds 1-4, new minus old: log-loss +0.0641, no range" in format_report(
        scores, [result]
    )
