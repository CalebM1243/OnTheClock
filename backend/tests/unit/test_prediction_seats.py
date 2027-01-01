"""Seats nobody holds: the fitted share of them on autopick, and every place that share
has to reach (the model's starting belief, the live predictor, the evaluation, the
training pipeline, the picks and contexts that say which seats are empty).
"""

from __future__ import annotations

import contextlib
import io
import json
from collections.abc import Iterator
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ontheclock import cli
from ontheclock.backtest.replay import context_for as backtest_context
from ontheclock.domain import DraftContext
from ontheclock.domain.events import PickMade
from ontheclock.engine import DraftEngine
from ontheclock.prediction import pipeline
from ontheclock.prediction.corpus import CorpusDraft, write_drafts
from ontheclock.prediction.dataset import AdpBook, spec_for, universe_for
from ontheclock.prediction.evaluate import EvalConfig, evaluate
from ontheclock.prediction.features import logsumexp
from ontheclock.prediction.live import LivePredictor
from ontheclock.prediction.models import LogitMixture, load_model, save_model
from ontheclock.prediction.pipeline import PipelineConfig, PipelineResult, run_pipeline
from ontheclock.prediction.seats import (
    MIN_EMPTY_SEATS,
    SHARE_BOUNDS,
    fit_empty_seat_share,
    unit_log_likelihood,
    unit_priors,
)
from ontheclock.prediction.switching import (
    FIXED,
    Sequences,
    Switching,
    fit_switching,
    forward,
    start,
)
from ontheclock.prediction.synthetic import LINEUP, generate_drafts
from ontheclock.prediction.training import Prepared, build_examples
from tests import backtest_helpers as h
from tests.factories import make_context, make_pick, make_player
from tests.prediction_helpers import (
    BARELY_SCORED,
    ROUNDS,
    SMALL_DATASET,
    TEAMS,
    follower,
    make_table,
    position_of,
    quick_command_fits,
    rough_pipeline,
    small_drafts,
    small_world,
)

LINEUP_LIST = [slot for slot, count in LINEUP.items() for _ in range(count)]
RATES = Switching(leave=0.1, back=0.3, away_at_start=0.05)


def two_ways(share: float | None = 0.9, switching: Switching | None = None) -> LogitMixture:
    """A loose style of the managers' own (90% of seats) and a sharp autopick (10%),
    with ``share`` of the seats nobody holds on autopick."""
    return LogitMixture(
        components=[follower(0.5).components[0]],
        log_prior=np.log([0.9, 0.1]),
        autopick=follower(8.0).components[0],
        switching=switching,
        empty_seat_autopick=share,
        name="two-ways",
    )


# ------------------------------------------------------------------- the share


def test_a_units_picks_add_up_and_one_pick_counts_only_so_much() -> None:
    log_probs = np.log([[0.5, 0.1], [0.2, 0.4], [0.25, 1e-40]])
    per_unit = unit_log_likelihood(log_probs, np.array([1, 0, 1]), 3)
    np.testing.assert_allclose(per_unit[0], np.log([0.2, 0.4]))
    np.testing.assert_allclose(per_unit[1], [np.log(0.125), np.log(0.1) - 50.0])
    np.testing.assert_array_equal(per_unit[2], [0.0, 0.0])  # a unit without picks


def _seats(on_autopick: int, by_hand: int, unclear: int = 0) -> np.ndarray[Any, Any]:
    """Per-seat log-likelihoods (two styles and autopick) of seats whose picks are
    plainly off the list, plainly by hand, or say nothing."""
    clear_list = [[-60.0, -55.0, -20.0]] * on_autopick
    clear_hand = [[-25.0, -40.0, -70.0]] * by_hand
    nothing = [[-30.0, -30.0, -30.0]] * unclear
    return np.array(clear_list + clear_hand + nothing)


PRIOR = np.log([0.5, 0.4, 0.1])


def test_the_share_is_the_share_of_seats_whose_picks_came_off_the_list() -> None:
    seats = _seats(on_autopick=70, by_hand=30)
    share, count = fit_empty_seat_share(seats, np.ones(100, dtype=bool), PRIOR)
    assert count == 100
    assert share == pytest.approx(0.70, abs=1e-6)
    # Seats that say nothing take the share of those that do, not the 10% of all seats.
    more = _seats(on_autopick=70, by_hand=30, unclear=50)
    share, count = fit_empty_seat_share(more, np.ones(150, dtype=bool), PRIOR)
    assert count == 150
    assert share == pytest.approx(0.70, abs=1e-6)


def test_only_the_seats_nobody_holds_are_counted() -> None:
    seats = np.concatenate([_seats(40, 10), _seats(0, 200)])
    empty = np.arange(250) < 50
    share, count = fit_empty_seat_share(seats, empty, PRIOR)
    assert count == 50
    assert share == pytest.approx(0.80, abs=1e-6)


def test_the_share_is_the_most_likely_one() -> None:
    """Against a search over every share: seats with mixed evidence this time."""
    rng = np.random.default_rng(3)
    seats = rng.normal(-30.0, 2.0, size=(80, 3))
    seats[:50, 2] += 3.0
    share, _ = fit_empty_seat_share(seats, np.ones(80, dtype=bool), PRIOR)
    assert share is not None
    styles = PRIOR[:2] - logsumexp(PRIOR[:2])
    by_hand = logsumexp(seats[:, :2] + styles, axis=1)

    def likelihood(u: float) -> float:
        return float(np.logaddexp(np.log(u) + seats[:, 2], np.log1p(-u) + by_hand).sum())

    grid = np.linspace(0.01, 0.99, 981)
    best = float(grid[np.argmax([likelihood(u) for u in grid])])
    assert share == pytest.approx(best, abs=0.002)
    assert likelihood(share) >= likelihood(best) - 1e-9


def test_too_few_seats_fit_no_share_and_a_sure_thing_stays_inside_the_bounds() -> None:
    few = _seats(MIN_EMPTY_SEATS - 1, 0)
    assert fit_empty_seat_share(few, np.ones(len(few), dtype=bool), PRIOR) == (
        None,
        MIN_EMPTY_SEATS - 1,
    )
    enough = _seats(MIN_EMPTY_SEATS - 6, 6)
    share, count = fit_empty_seat_share(enough, np.ones(len(enough), dtype=bool), PRIOR)
    assert count == MIN_EMPTY_SEATS
    assert share == pytest.approx(1 - 6 / MIN_EMPTY_SEATS, abs=1e-6)
    none_empty = fit_empty_seat_share(_seats(40, 0), np.zeros(40, dtype=bool), PRIOR)
    assert none_empty == (None, 0)
    every, _ = fit_empty_seat_share(_seats(40, 0), np.ones(40, dtype=bool), PRIOR)
    nobody, _ = fit_empty_seat_share(_seats(0, 40), np.ones(40, dtype=bool), PRIOR)
    assert (nobody, every) == SHARE_BOUNDS


def test_each_unit_starts_from_its_own_seat() -> None:
    empty = np.array([False, True, False])
    assert unit_priors(PRIOR, None, empty) is PRIOR
    assert unit_priors(PRIOR, 0.8, None) is PRIOR
    assert unit_priors(PRIOR, 0.8, np.zeros(3, dtype=bool)) is PRIOR
    rows = np.exp(unit_priors(PRIOR, 0.8, empty))
    np.testing.assert_allclose(rows[0], [0.5, 0.4, 0.1])
    np.testing.assert_allclose(rows[2], [0.5, 0.4, 0.1])
    # 20% left for the styles, still 5 to 4.
    np.testing.assert_allclose(rows[1], [0.2 * 5 / 9, 0.2 * 4 / 9, 0.8])


def test_the_forward_pass_takes_a_starting_point_per_unit() -> None:
    rng = np.random.default_rng(1)
    log_probs = np.log(rng.dirichlet(np.ones(4), size=30)[:, :3])
    unit = np.repeat(np.arange(6), 5)
    sequences = Sequences.of(unit, 6)
    empty = np.array([True, False, True, False, False, True])
    starts = unit_priors(PRIOR, 0.8, empty)
    np.testing.assert_allclose(start(starts, RATES)[1], start(PRIOR, RATES))
    np.testing.assert_allclose(start(starts, RATES)[0], start(starts[0], RATES))
    for switching in (FIXED, RATES):
        together = forward(log_probs, sequences, starts, switching)
        for u in range(6):
            rows = unit == u
            alone = forward(
                log_probs[rows], Sequences.of(np.zeros(5, dtype=np.int64), 1), starts[u], switching
            )
            np.testing.assert_allclose(together.pick_log_prob[rows], alone.pick_log_prob)
        # The seats that start elsewhere are the only picks scored differently.
        alike = forward(log_probs, sequences, PRIOR, switching)
        changed = ~np.isclose(together.pick_log_prob, alike.pick_log_prob)
        assert changed[empty[unit]].all()
        assert not changed[~empty[unit]].any()


# -------------------------------------------------------------------- the model


def test_the_model_starts_an_empty_seat_from_the_share() -> None:
    model = two_ways(0.9)
    np.testing.assert_allclose(np.exp(model.start()), [0.9, 0.1])
    np.testing.assert_allclose(np.exp(model.start(empty_seat=True)), [0.1, 0.9])
    np.testing.assert_allclose(np.exp(model.shares_for(empty_seat=False)), [0.9, 0.1])
    # What is known of the manager from his past drafts wins over the seat.
    known = np.log([0.6, 0.4])
    np.testing.assert_allclose(np.exp(model.start(known, empty_seat=True)), [0.6, 0.4])
    # Without a fitted share every seat starts alike.
    plain = two_ways(None)
    np.testing.assert_allclose(np.exp(plain.start(empty_seat=True)), [0.9, 0.1])
    assert plain.shares_for(empty_seat=True) is plain.log_prior
    # With switching, the share is the "never there" cell.
    switching = two_ways(0.9, RATES)
    np.testing.assert_allclose(
        np.exp(switching.start(empty_seat=True)), [0.1 * 0.95, 0.1 * 0.05, 0.9]
    )


def test_the_share_is_checked_and_stored(tmp_path: Path) -> None:
    for bad in (0.0, 1.0, -0.2, 1.5):
        with pytest.raises(ValueError, match="strictly between 0 and 1"):
            two_ways(bad)
    with pytest.raises(ValueError, match="needs the autopick style"):
        replace(follower(2.0), empty_seat_autopick=0.5)
    save_model(two_ways(0.83), tmp_path / "model.json")
    loaded = load_model(tmp_path / "model.json")
    assert isinstance(loaded, LogitMixture)
    assert loaded.empty_seat_autopick == 0.83
    # A file from before the share existed has none.
    data = json.loads((tmp_path / "model.json").read_text())
    del data["empty_seat_autopick"]
    (tmp_path / "old.json").write_text(json.dumps(data))
    old = load_model(tmp_path / "old.json")
    assert isinstance(old, LogitMixture)
    assert old.empty_seat_autopick is None


# -------------------------------------------------------------- the live report


def _context(has_account: dict[str, bool | None]) -> DraftContext:
    context = make_context(teams=4, rounds=6, lineup=LINEUP_LIST)
    managers = tuple(
        m.model_copy(update={"has_account": has_account.get(m.platform_id)})
        for m in context.managers
    )
    return context.model_copy(update={"managers": managers})


def _autopick_odds(
    model: LogitMixture, context: DraftContext, priors: dict[str, Any] | None = None
) -> dict[str, float]:
    engine = DraftEngine(context)
    engine.apply(PickMade(pick=make_pick(context, 1, make_player("p030", position_of("p030")))))
    live = LivePredictor(model, make_table(), runs=50, team_range=None)
    report = live.predict(engine, "m1", rng=np.random.default_rng(2), priors=priors)
    return {o.manager_id: o.autopick_probability or 0.0 for o in report.opponents}


@pytest.mark.parametrize("switching", [None, RATES])
def test_live_a_seat_the_platform_calls_empty_starts_on_autopick(
    switching: Switching | None,
) -> None:
    """m2 has no account, m3 has one, about m4 the platform says nothing. Nobody but m1
    has picked yet."""
    context = _context({"m2": False, "m3": True, "m4": None})
    odds = _autopick_odds(two_ways(0.9, switching), context)
    # With switching, the rest of the seat can also start away like any manager.
    assert odds["m2"] == pytest.approx(0.9 + (0.1 * 0.05 if switching else 0.0), abs=1e-3)
    usual = 0.1 + (0.9 * 0.05 if switching else 0.0)
    assert odds["m3"] == pytest.approx(usual, abs=1e-3)
    assert odds["m4"] == pytest.approx(usual, abs=1e-3)
    # A model without the share treats the empty seat like any other.
    assert _autopick_odds(two_ways(None, switching), context)["m2"] == pytest.approx(
        usual, abs=1e-3
    )


def test_live_an_empty_seat_that_picks_by_hand_is_soon_read_as_a_manager() -> None:
    """The share is where the seat starts, not a verdict: m2's seat is empty, and its
    first pick is one the autopick would never make."""
    context = _context({"m2": False})
    engine = DraftEngine(context)
    for n, pid in enumerate(["p000", "p035"], start=1):
        engine.apply(PickMade(pick=make_pick(context, n, make_player(pid, position_of(pid)))))
    live = LivePredictor(two_ways(0.9), make_table(), runs=50, team_range=None)
    report = live.predict(engine, "m1", rng=np.random.default_rng(2))
    (m2,) = [o for o in report.opponents if o.manager_id == "m2"]
    assert m2.autopick_probability is not None
    assert m2.autopick_probability < 0.01


def test_live_history_of_the_account_wins_over_the_seat() -> None:
    context = _context({"m2": False})
    odds = _autopick_odds(two_ways(0.9), context, {"m2": np.log([0.7, 0.3])})
    assert odds["m2"] == pytest.approx(0.3, abs=1e-3)


# ------------------------------------------------ drafts that say which seats


def _drafts(count: int = 40, empty_seats: float = 1.0) -> list[CorpusDraft]:
    return generate_drafts(
        small_world(),
        drafts=count,
        seasons=(2025, 2026),
        teams=TEAMS,
        rounds=ROUNDS,
        seed=5,
        empty_seats=empty_seats,
    )


def test_made_up_empty_seats_are_autopick_seats_and_change_no_pick() -> None:
    plain = list(small_drafts(40))
    style_of = dict(zip(small_world().managers, small_world().styles, strict=True))
    marked = _drafts()
    empty = 0
    for before, after in zip(plain, marked, strict=True):
        assert after.picks == before.picks
        for slot, manager in before.team_managers.items():
            assert manager is not None
            if style_of[manager] == "autopick":
                assert after.team_managers[slot] is None
                empty += 1
            else:
                assert after.team_managers[slot] == manager
    assert empty >= MIN_EMPTY_SEATS
    some = sum(m is None for d in _drafts(empty_seats=0.5) for m in d.team_managers.values())
    assert 0 < some < empty
    with pytest.raises(ValueError, match="must be probabilities"):
        _drafts(1, empty_seats=1.5)


@cache
def _prepared(count: int = 40) -> tuple[Prepared, ...]:
    drafts = _drafts(count)
    half = count // 2
    book = AdpBook.build(drafts[:half], SMALL_DATASET)
    out = []
    for draft in drafts[half:]:
        table = book.table_for(draft)
        assert table is not None
        out.append((draft, universe_for(draft, table), spec_for(draft)))
    return tuple(out)


def test_examples_know_which_seats_nobody_held() -> None:
    prepared = _prepared()[:4]
    examples = build_examples(prepared, choice_set=40)
    assert examples.unit_empty is not None
    expected = [
        draft.team_managers[slot] is None
        for draft, _, _ in prepared
        for slot in range(1, TEAMS + 1)
    ]
    assert examples.unit_empty.tolist() == expected
    assert 0 < sum(expected) < len(expected)
    rows = examples.unit % 2 == 1
    sub = examples.subset(rows)
    assert sub.unit_empty is not None
    assert sub.unit_empty.tolist() == expected[1::2]
    with pytest.raises(ValueError, match="inconsistent shapes"):
        replace(examples, unit_empty=examples.unit_empty[:-1])


def test_a_replayed_corpus_draft_tells_the_predictor_which_seats_were_empty() -> None:
    board = h.draft()
    managers = dict(board.team_managers)
    managers[2] = None
    context = backtest_context(board.model_copy(update={"team_managers": managers}))
    said = {m.draft_slot: m.has_account for m in context.managers}
    assert said == {1: True, 2: False, 3: True, 4: True}


# --------------------------------------------------------------- the evaluation


@cache
def _styles() -> LogitMixture:
    archetypes = rough_pipeline().models["archetypes"]
    assert isinstance(archetypes, LogitMixture)
    assert archetypes.empty_seat_autopick is None  # the shared drafts have no empty seats
    return archetypes


def test_the_evaluation_starts_empty_seats_from_the_share() -> None:
    """Every empty seat in these drafts is on autopick, so starting them there must
    predict their early picks better; drafts without empty seats score the same."""
    prepared = _prepared()[:8]
    models = {
        "alike": replace(_styles(), name="alike"),
        "apart": replace(_styles(), empty_seat_autopick=0.95, name="apart"),
    }
    # Only the scores of the picks are read: one window of simulated odds is plenty.
    config = EvalConfig(sim_runs=10, max_windows_per_draft=1, seed=1)
    scores = evaluate(models, prepared, config)
    assert scores["apart"].picks == scores["alike"].picks
    assert scores["apart"].log_loss < scores["alike"].log_loss - 0.005
    no_empty = tuple(
        (draft.model_copy(update={"team_managers": plain.team_managers}), universe, spec)
        for (draft, universe, spec), plain in zip(prepared, small_drafts(40)[20:28], strict=True)
    )
    same = evaluate(models, no_empty, config)
    assert same["apart"].log_loss == pytest.approx(same["alike"].log_loss, abs=1e-12)


# ------------------------------------------------------------------ the pipeline


def _config(**changes: Any) -> PipelineConfig:
    """Every run here is judged by what it fitted and which drafts it kept for that, never by
    the scores it reports at the end."""
    return replace(BARELY_SCORED, **changes)


def test_drafts_without_empty_seats_fit_no_share() -> None:
    info = rough_pipeline().info["empty_seats"]
    assert info == {"seats_without_account": 0, "adopted": False}


@pytest.fixture(scope="module")
def tried() -> PipelineResult:
    # One seat in seven is empty and a fifth of the fitting seats are held back: it takes
    # this many drafts for the fitting part to hold enough of them.
    drafts = _drafts(300)
    # (Only the fitting side is judged: one draft set aside for the other corrections.)
    return run_pipeline(lambda: drafts, _config(calibration_drafts=1))


@pytest.mark.timeout(90)
def test_the_pipeline_fits_the_share_and_adopts_it_on_a_clear_gain(
    tried: PipelineResult,
) -> None:
    """All the empty seats of these drafts are on autopick, a few to a draft: the
    share comes out high and starting them there predicts the validation picks
    better, by more than chance."""
    info = tried.info["empty_seats"]
    assert info["seats_without_account"] >= MIN_EMPTY_SEATS
    assert info["selection_share"] > 0.8
    assert info["validation_seats"] > 0
    low, high = info["validation_gain_ci95"]
    assert 0 < low <= info["validation_gain"] <= high
    assert 1 < info["validation_drafts"] <= 300
    assert info["adopted"] is True
    archetypes = tried.models["archetypes"]
    assert isinstance(archetypes, LogitMixture)
    assert archetypes.empty_seat_autopick == info["final_share"] > 0.8
    json.dumps(tried.info)


def _verdict(**info: Any) -> Any:
    def judge(*args: object) -> dict[str, Any]:
        return dict(info)

    return judge


@pytest.mark.timeout(90)
def test_a_declined_share_leaves_the_model_as_it_was(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        pipeline, "_try_empty_seats", _verdict(seats_without_account=40, adopted=False)
    )
    drafts = _drafts(60)
    result = run_pipeline(lambda: drafts, _config())
    archetypes = result.models["archetypes"]
    assert isinstance(archetypes, LogitMixture)
    assert archetypes.empty_seat_autopick is None
    assert result.info["empty_seats"] == {"seats_without_account": 40, "adopted": False}


@pytest.mark.timeout(90)
def test_an_adopted_share_is_saved_and_the_switching_fit_starts_from_it(
    tried: PipelineResult, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tried.save(tmp_path / "models")
    loaded = load_model(tmp_path / "models" / "archetypes.json")
    assert isinstance(loaded, LogitMixture)
    assert loaded.empty_seat_autopick == tried.info["empty_seats"]["final_share"]
    # The rates are fitted with the empty seats already starting on autopick.
    examples = build_examples(_prepared()[:4], choice_set=40)
    starts = pipeline._starts(loaded, examples)
    assert starts.shape == (examples.n_units, loaded.log_prior.shape[0])
    assert examples.unit_empty is not None
    assert loaded.empty_seat_autopick is not None
    np.testing.assert_allclose(
        np.exp(starts[examples.unit_empty][:, -1]), loaded.empty_seat_autopick
    )
    assert pipeline._starts(_styles(), examples) is _styles().log_prior
    seen: list[Any] = []
    real = fit_switching

    def watched(log_probs: Any, sequences: Any, log_prior: Any, flags: Any = None) -> Any:
        seen.append(log_prior)
        return real(log_probs, sequences, log_prior, flags)

    monkeypatch.setattr(pipeline, "fit_switching", watched)
    pipeline._switching_fit(loaded, examples)
    assert seen[0].shape == starts.shape


@pytest.mark.timeout(90)
def test_the_share_can_be_switched_off_and_needs_the_autopick_style() -> None:
    drafts = _drafts(60)
    off = run_pipeline(lambda: drafts, _config(empty_seats=False))
    assert off.info["empty_seats"] is None
    archetypes = off.models["archetypes"]
    assert isinstance(archetypes, LogitMixture)
    assert archetypes.empty_seat_autopick is None
    no_style = run_pipeline(lambda: drafts, _config(autopick=False))
    assert no_style.info["empty_seats"] is None
    assert no_style.info["switching"] is None


def test_the_gain_of_the_share_is_judged_by_whole_drafts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Too few seats: nothing is scored. Enough seats, all in one draft's worth of
    luck: the share is fitted, and the interval decides."""
    examples = build_examples(_prepared()[:6], choice_set=40)
    assert examples.unit_empty is not None
    few = replace(examples, unit_empty=np.arange(examples.n_units) < 3)
    assert pipeline._try_empty_seats(_styles(), few, few, 0) == {
        "seats_without_account": 3,
        "adopted": False,
    }
    unknown = replace(examples, unit_empty=None)
    assert pipeline._try_empty_seats(_styles(), unknown, unknown, 0) == {
        "seats_without_account": 0,
        "adopted": False,
    }
    monkeypatch.setattr(pipeline, "_empty_seat_share", lambda model, ex: (0.9, 40))
    info = pipeline._try_empty_seats(_styles(), examples, examples, 0)
    assert info["selection_share"] == 0.9
    assert info["validation_drafts"] == 6
    assert info["validation_seats"] == int(examples.unit_empty.sum())
    low, high = info["validation_gain_ci95"]
    assert low <= info["validation_gain"] <= high
    assert info["adopted"] is bool(info["validation_gain"] > 0 and low > 0)
    # Seats that are really drafted by hand: the same share now costs, and is declined.
    by_hand = replace(examples, unit_empty=~examples.unit_empty)
    declined = pipeline._try_empty_seats(_styles(), by_hand, by_hand, 0)
    assert declined["validation_gain"] < 0
    assert declined["adopted"] is False


FAST_FLAGS = ["--archetypes", "2", "--em-rounds", "2", "--sim-runs", "10", "--max-eval-drafts", "2"]


@pytest.fixture(scope="module", autouse=True)
def quick_fits() -> Iterator[None]:
    with quick_command_fits():
        yield


@pytest.mark.timeout(120)
def test_the_train_command_fits_the_share_unless_told_not_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    corpus = tmp_path / "corpus"
    write_drafts(corpus, small_drafts())
    seen: list[bool] = []
    real = pipeline.run_pipeline

    def watched(source: Any, config: PipelineConfig | None = None) -> PipelineResult:
        assert config is not None
        seen.append(config.empty_seats)
        return real(source, replace(config, switching=False))

    monkeypatch.setattr("ontheclock.prediction.cli.run_pipeline", watched)
    args = ["predict", "train", "--corpus", str(corpus), *FAST_FLAGS, "--min-adp-drafts", "3"]
    with contextlib.redirect_stdout(io.StringIO()):
        assert cli.main([*args, "--out", str(tmp_path / "a")]) == 0
        assert cli.main([*args, "--out", str(tmp_path / "b"), "--no-empty-seats"]) == 0
    assert seen == [True, False]
