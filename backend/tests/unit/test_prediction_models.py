from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from ontheclock.prediction.calibration import AvailabilityCalibration
from ontheclock.prediction.features import (
    ADDED_FEATURES,
    CROSS_SLOPES,
    FEATURE_NAMES,
    N_FEATURES,
    RANK_BLOCK,
    SLOPE_BLOCK,
    SLOPE_NAMES,
    SPREAD_NAMES,
    STATE_BY_GROUP,
    STATE_BY_STAGE,
    Weights,
)
from ontheclock.prediction.models import (
    MAX_SURPRISE,
    AdpNoiseModel,
    LogitMixture,
    autopick_free_mask,
    autopick_init,
    load_model,
    save_model,
)
from ontheclock.prediction.state import BatchState
from ontheclock.prediction.universe import G
from tests.prediction_helpers import make_spec, make_universe

K, DEF = 4, 5


def _weights(seed: int, scale: float = 0.3) -> Weights:
    return Weights.from_vector(np.random.default_rng(seed).normal(scale=scale, size=N_FEATURES))


def _rank_follower(strength: float = 1.5) -> Weights:
    theta = np.zeros(N_FEATURES)
    theta[FEATURE_NAMES.index("log_rank")] = -strength
    return Weights.from_vector(theta)


def _state(size: int = 30, teams: int = 4) -> BatchState:
    return BatchState(make_spec(teams=teams, rounds=6), universe_size=size)


# ----------------------------------------------------------------- logit mixture


def test_mixture_validates_its_shape() -> None:
    with pytest.raises(ValueError, match="at least one"):
        LogitMixture(components=[], log_prior=np.zeros(0))
    with pytest.raises(ValueError, match="2 entries"):
        LogitMixture(components=[_weights(0)], log_prior=np.zeros(1), autopick=autopick_init())
    with pytest.raises(ValueError, match="finite"):
        LogitMixture(components=[_weights(0), _weights(1)], log_prior=np.array([0.0, -np.inf]))


def test_mixture_normalizes_the_prior() -> None:
    model = LogitMixture(components=[_weights(0), _weights(1)], log_prior=np.log([2.0, 6.0]))
    assert model.shares.tolist() == pytest.approx([0.25, 0.75])
    assert model.n_components == 2
    assert LogitMixture.single(_weights(0)).shares.tolist() == [1.0]


def test_log_probs_are_a_distribution_over_available_players() -> None:
    universe = make_universe(30)
    state = _state()
    state.apply(0, 4, int(universe.group[4]))
    model = LogitMixture(
        components=[_weights(0), _weights(1)], log_prior=np.log([0.3, 0.7]), autopick=None
    )
    lp = model.log_probs(universe, state, team=1, pick_no=2)
    assert lp.shape == (30,)
    assert lp[4] == -np.inf
    assert np.exp(lp).sum() == pytest.approx(1.0)
    per_component = model.component_log_probs(universe, state, 1, 2)
    assert per_component.shape == (2, 1, 30)
    assert np.exp(per_component).sum(axis=-1) == pytest.approx(np.ones((2, 1)))
    mixed = 0.3 * np.exp(per_component[0, 0]) + 0.7 * np.exp(per_component[1, 0])
    assert np.exp(lp) == pytest.approx(mixed)
    # A manager known to follow component 0 gets exactly that component's prediction.
    certain = model.log_probs(universe, state, 1, 2, log_posterior=np.log([1.0, 1e-300]))
    assert np.exp(certain) == pytest.approx(np.exp(per_component[0, 0]))
    with pytest.raises(ValueError, match="single-run"):
        model.log_probs(universe, state.copy(runs=2), 1, 2)


def test_rank_follower_prefers_the_best_available_player() -> None:
    universe = make_universe(20)
    state = _state(20)
    state.apply(0, 0, int(universe.group[0]))
    lp = LogitMixture.single(_rank_follower()).log_probs(universe, state, 1, 2)
    assert int(np.argmax(lp)) == 1  # the best ADP still on the board
    assert np.all(np.diff(lp[1:]) < 0)


def test_bayes_update_moves_toward_the_style_that_explains_the_pick() -> None:
    model = LogitMixture(components=[_weights(0), _weights(1)], log_prior=np.log([0.5, 0.5]))
    post = model.update(model.log_prior, np.log([0.4, 0.1]))
    assert np.exp(post).tolist() == pytest.approx([0.8, 0.2])
    again = model.update(post, np.log([0.4, 0.1]))
    assert np.exp(again).tolist() == pytest.approx([16 / 17, 1 / 17])


def test_bayes_update_survives_impossible_picks() -> None:
    model = LogitMixture(components=[_weights(0), _weights(1)], log_prior=np.log([0.5, 0.5]))
    # Every style says "impossible": no information, the probabilities stay put.
    post = model.update(model.log_prior, np.array([-np.inf, -np.inf]))
    assert np.exp(post).tolist() == pytest.approx([0.5, 0.5])
    # One style says impossible: it is heavily, but finitely, penalized.
    post = model.update(model.log_prior, np.array([-np.inf, np.log(0.2)]))
    assert np.all(np.isfinite(post))
    assert post[0] == pytest.approx(-MAX_SURPRISE - np.log(0.2), abs=1e-6)


def test_autopick_takes_the_top_player_that_fits() -> None:
    universe = make_universe(30)  # positions cycle RB, WR, QB, TE, K, DEF
    spec = make_spec(teams=2, rounds=15)
    state = BatchState(spec, universe_size=30)
    model = LogitMixture.single(autopick_init())
    lp = model.log_probs(universe, state, 0, 1)
    assert int(np.argmax(lp)) == 0
    assert np.exp(lp[0]) > 0.5
    # With the four best gone, the kicker is next by ADP, but autopick skips kickers
    # and defenses until the last two rounds.
    for player in range(4):
        state.apply(player % 2, player, int(universe.group[player]))
    assert universe.group[4] == K
    assert universe.group[5] == DEF
    assert int(np.argmax(model.log_probs(universe, state, 0, 5))) == 6
    assert int(np.argmax(model.log_probs(universe, state, 0, 27))) == 4  # round 14 of 15


def test_autopick_may_only_learn_ranking_and_roster_fit() -> None:
    free = autopick_free_mask()
    named = dict(zip(Weights.zeros().named(), free.tolist(), strict=True))
    assert named["log_rank"]
    assert named["rank1"]
    assert named["no_slot"]
    assert named["has_starters_g0"]
    assert named["final_two_rounds_g4"]
    assert not named["value"]
    assert not named["streak3"]
    # The value weights per position and per stage are value weights too.
    assert not free[SLOPE_BLOCK].any()
    # And of a position's own copies of the shared state features, none: its roster
    # rules stay the few named ones.
    assert not any(named[name] for name in (*STATE_BY_GROUP, *STATE_BY_STAGE))
    assert free[RANK_BLOCK].all()
    assert not named["progress_g1"]
    assert not named["run6_g0"]
    # Every weight the starting point sets is one it is allowed to keep learning.
    assert not np.any((autopick_init().vector() != 0) & ~free)


def test_mixture_round_trips_through_a_file(tmp_path: Path) -> None:
    model = LogitMixture(
        components=[_weights(0), _weights(1)],
        log_prior=np.log([0.2, 0.3, 0.5]),
        autopick=autopick_init(),
        name="archetypes",
        meta={"k": 2},
    )
    path = tmp_path / "models" / "archetypes.json"
    save_model(model, path)
    loaded = load_model(path)
    assert isinstance(loaded, LogitMixture)
    assert loaded.name == "archetypes"
    assert loaded.meta == {"k": 2}
    assert np.allclose(loaded.log_prior, model.log_prior)
    assert loaded.autopick is not None
    assert np.array_equal(loaded.autopick.vector(), autopick_init().vector())
    assert np.array_equal(loaded.components[1].vector(), model.components[1].vector())


def test_model_files_from_another_feature_set_are_refused(tmp_path: Path) -> None:
    data = LogitMixture.single(_weights(0)).to_dict()
    data["feature_names"] = data["feature_names"][:-1]
    path = tmp_path / "old.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="different feature set"):
        load_model(path)
    with pytest.raises(ValueError, match="not a logit mixture"):
        LogitMixture.from_dict({"kind": "logit_mixture", "format": 1})


def _as_written_before_the_board_features(model: LogitMixture) -> dict[str, object]:
    """The model's file as code from before the board features would have written it."""
    data = model.to_dict()
    keep = [i for i, name in enumerate(FEATURE_NAMES) if name not in ADDED_FEATURES]
    data["feature_names"] = [FEATURE_NAMES[i] for i in keep]
    data["components"] = [[stored[i] for i in keep] for stored in data["components"]]
    if data["autopick"] is not None:
        data["autopick"] = [data["autopick"][i] for i in keep]
    return data


def test_a_model_file_from_before_the_board_features_loads_as_the_model_it_was() -> None:
    """Its weights land under their own names and the new features weigh nothing, so
    it predicts what it always did."""
    rng = np.random.default_rng(3)
    added = np.array([name in ADDED_FEATURES for name in FEATURE_NAMES])
    assert 0 < added.sum() < N_FEATURES
    vectors = [np.where(added, 0.0, rng.normal(size=N_FEATURES)) for _ in range(2)]
    model = LogitMixture(
        components=[Weights.from_vector(v) for v in vectors],
        log_prior=np.log(np.array([0.3, 0.6, 0.1])),
        autopick=autopick_init(),
        name="archetypes",
    )
    old = _as_written_before_the_board_features(model)
    assert len(old["feature_names"]) == N_FEATURES - len(ADDED_FEATURES)  # type: ignore[arg-type]
    loaded = LogitMixture.from_dict(json.loads(json.dumps(old)))
    for got, want in zip(loaded.components, vectors, strict=True):
        assert np.array_equal(got.vector(), want)
    assert loaded.autopick is not None
    assert np.array_equal(loaded.autopick.vector(), autopick_init().vector())
    universe = make_universe(30)
    state = BatchState(make_spec(teams=4, rounds=6), universe.size)
    assert np.array_equal(
        loaded.component_log_probs(universe, state, 0, 1),
        model.component_log_probs(universe, state, 0, 1),
    )


def test_a_model_file_from_before_the_slope_weights_loads_as_the_model_it_was() -> None:
    """A file that has the board features but no value weights per position: what the
    retrains between the two additions wrote."""
    rng = np.random.default_rng(4)
    slope = np.array([name in SLOPE_NAMES for name in FEATURE_NAMES])
    vector = np.where(slope, 0.0, rng.normal(size=N_FEATURES))
    model = LogitMixture.single(Weights.from_vector(vector))
    data = model.to_dict()
    keep = np.flatnonzero(~slope)
    data["feature_names"] = [FEATURE_NAMES[i] for i in keep]
    data["components"] = [[stored[i] for i in keep] for stored in data["components"]]
    assert "board_share_g0" in data["feature_names"]
    loaded = LogitMixture.from_dict(json.loads(json.dumps(data)))
    assert np.array_equal(loaded.components[0].vector(), vector)
    universe = make_universe(30)
    state = BatchState(make_spec(teams=4, rounds=6), universe.size)
    assert np.array_equal(
        loaded.component_log_probs(universe, state, 0, 9),
        model.component_log_probs(universe, state, 0, 9),
    )


def test_a_model_file_from_before_the_spread_features_loads_as_the_model_it_was() -> None:
    """A file without the value-by-spread features or their per-position copies: what
    the server holds when this code first meets it."""
    rng = np.random.default_rng(7)
    gone = {*SPREAD_NAMES, *(f"{name}_g{g}" for name in SPREAD_NAMES for g in range(G))}
    newer = np.array([name in gone for name in FEATURE_NAMES])
    assert newer.sum() == len(SPREAD_NAMES) * (G + 1)
    vector = np.where(newer, 0.0, rng.normal(size=N_FEATURES))
    model = LogitMixture.single(Weights.from_vector(vector))
    data = model.to_dict()
    keep = np.flatnonzero(~newer)
    data["feature_names"] = [FEATURE_NAMES[i] for i in keep]
    data["components"] = [[stored[i] for i in keep] for stored in data["components"]]
    assert "log_rel_spread" in data["feature_names"]
    assert "value_g0" in data["feature_names"]
    assert "z" not in data["feature_names"]
    loaded = LogitMixture.from_dict(json.loads(json.dumps(data)))
    assert np.array_equal(loaded.components[0].vector(), vector)
    universe = make_universe(30)
    state = BatchState(make_spec(teams=4, rounds=6), universe.size)
    assert np.array_equal(
        loaded.component_log_probs(universe, state, 0, 13),
        model.component_log_probs(universe, state, 0, 13),
    )


def test_a_model_file_from_before_the_by_stage_state_weights_loads_as_the_model_it_was() -> None:
    """A file with a position's own state weights but none of the by-stage ones: what
    the server holds when this code first meets it."""
    rng = np.random.default_rng(6)
    newer = np.array([name in STATE_BY_STAGE for name in FEATURE_NAMES])
    assert newer.sum() == len(STATE_BY_STAGE)
    vector = np.where(newer, 0.0, rng.normal(size=N_FEATURES))
    model = LogitMixture.single(Weights.from_vector(vector))
    data = model.to_dict()
    keep = np.flatnonzero(~newer)
    data["feature_names"] = [FEATURE_NAMES[i] for i in keep]
    data["components"] = [[stored[i] for i in keep] for stored in data["components"]]
    assert "open_dedicated_g0" in data["feature_names"]
    assert "open_dedicated_x_progress_g0" not in data["feature_names"]
    loaded = LogitMixture.from_dict(json.loads(json.dumps(data)))
    assert np.array_equal(loaded.components[0].vector(), vector)
    universe = make_universe(30)
    state = BatchState(make_spec(teams=4, rounds=6), universe.size)
    assert np.array_equal(
        loaded.component_log_probs(universe, state, 0, 13),
        model.component_log_probs(universe, state, 0, 13),
    )


def test_a_model_file_from_before_the_state_weights_loads_as_the_model_it_was() -> None:
    """A file with the slope weights but none of a position's own state weights: what
    the server holds when this code first meets it."""
    rng = np.random.default_rng(5)
    newer = np.array([name in (*STATE_BY_GROUP, *STATE_BY_STAGE) for name in FEATURE_NAMES])
    assert newer.sum() == 2 * len(STATE_BY_GROUP)
    vector = np.where(newer, 0.0, rng.normal(size=N_FEATURES))
    model = LogitMixture.single(Weights.from_vector(vector))
    data = model.to_dict()
    keep = np.flatnonzero(~newer)
    data["feature_names"] = [FEATURE_NAMES[i] for i in keep]
    data["components"] = [[stored[i] for i in keep] for stored in data["components"]]
    assert "value_g0" in data["feature_names"]
    assert "open_dedicated" in data["feature_names"]
    assert "open_dedicated_g0" not in data["feature_names"]
    loaded = LogitMixture.from_dict(json.loads(json.dumps(data)))
    assert np.array_equal(loaded.components[0].vector(), vector)
    universe = make_universe(30)
    state = BatchState(make_spec(teams=4, rounds=6), universe.size)
    assert np.array_equal(
        loaded.component_log_probs(universe, state, 0, 9),
        model.component_log_probs(universe, state, 0, 9),
    )


def test_a_model_file_from_before_the_value_by_state_weights_loads_as_the_model_it_was() -> None:
    rng = np.random.default_rng(6)
    cross_names = FEATURE_NAMES[SLOPE_BLOCK][CROSS_SLOPES]
    newer = np.array([name in cross_names for name in FEATURE_NAMES])
    assert newer.sum() == len(cross_names) == 18
    vector = np.where(newer, 0.0, rng.normal(size=N_FEATURES))
    model = LogitMixture.single(Weights.from_vector(vector))
    data = model.to_dict()
    keep = np.flatnonzero(~newer)
    data["feature_names"] = [FEATURE_NAMES[i] for i in keep]
    data["components"] = [[stored[i] for i in keep] for stored in data["components"]]
    assert "value_x_progress" in data["feature_names"]
    assert "open_dedicated_g0" in data["feature_names"]
    assert "value_x_open_dedicated" not in data["feature_names"]
    loaded = LogitMixture.from_dict(json.loads(json.dumps(data)))
    assert np.array_equal(loaded.components[0].vector(), vector)
    universe = make_universe(30)
    state = BatchState(make_spec(teams=4, rounds=6), universe.size)
    assert np.array_equal(
        loaded.component_log_probs(universe, state, 0, 9),
        model.component_log_probs(universe, state, 0, 9),
    )


def test_the_slope_weights_change_who_a_style_takes() -> None:
    """A style that pays no mind to value, except that it likes tight ends who are
    past their ADP, takes the best tight end once the draft is past him."""
    universe = make_universe(30)
    spec = make_spec(teams=4, rounds=6)
    state = BatchState(spec, universe.size)
    theta = np.zeros(N_FEATURES)
    theta[FEATURE_NAMES.index("value_g3")] = -8.0
    model = LogitMixture.single(Weights.from_vector(theta))
    odds = np.exp(model.log_probs(universe, state, 0, 20))
    tight_ends = universe.group == 3
    best_tight_end = int(np.flatnonzero(tight_ends)[0])
    assert int(np.argmax(odds)) == best_tight_end
    others = odds[~tight_ends]
    assert others == pytest.approx(others[0])  # nobody else's value counts
    # The same weight as a stage weight only bites as the draft goes on.
    theta = np.zeros(N_FEATURES)
    theta[FEATURE_NAMES.index("value_x_progress")] = -8.0
    staged = LogitMixture.single(Weights.from_vector(theta))
    first = np.exp(staged.log_probs(universe, state, 0, 1))
    assert first == pytest.approx(first[0])  # progress 0: no effect at the first pick
    late = np.exp(staged.log_probs(universe, state, 0, 20))
    assert int(np.argmax(late)) == 0


def test_only_the_known_later_features_may_be_missing_from_a_model_file() -> None:
    model = LogitMixture.single(_weights(0))
    old = _as_written_before_the_board_features(model)
    # One of the later features is there and the rest are not: not a file any code wrote.
    some = dict(old)
    first_added = next(name for name in FEATURE_NAMES if name in ADDED_FEATURES)
    some["feature_names"] = [*old["feature_names"], first_added]  # type: ignore[misc]
    some["components"] = [[*stored, 0.0] for stored in old["components"]]  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="different feature set"):
        LogitMixture.from_dict(some)
    # Names in another order, a weight short, and a feature that was never optional.
    swapped = dict(old)
    swapped["feature_names"] = old["feature_names"][::-1]  # type: ignore[index]
    with pytest.raises(ValueError, match="different feature set"):
        LogitMixture.from_dict(swapped)
    short = dict(old)
    short["components"] = [stored[:-1] for stored in old["components"]]  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="different feature set"):
        LogitMixture.from_dict(short)
    fewer = dict(old)
    fewer["feature_names"] = old["feature_names"][1:]  # type: ignore[index]
    fewer["components"] = [stored[1:] for stored in old["components"]]  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="different feature set"):
        LogitMixture.from_dict(fewer)


# -------------------------------------------------------------------- baseline


def test_baseline_probabilities_sum_to_one_and_favor_early_adp() -> None:
    universe = make_universe(40, sd=4.0)
    state = _state(40, teams=12)
    state.apply(0, 1, int(universe.group[1]))
    lp = AdpNoiseModel().log_probs(universe, state, team=1, pick_no=2)
    assert lp[1] == -np.inf
    assert np.exp(lp).sum() == pytest.approx(1.0)
    available = np.delete(lp, 1)
    assert np.all(np.diff(available[:15]) < 0)  # equal spreads: earlier ADP is likelier


def test_baseline_probabilities_match_its_own_simulation() -> None:
    """The closed-form P(player has the earliest draw) agrees with drawing the slots."""
    universe = make_universe(12, spacing=2.0, sd=5.0)
    spec = make_spec(teams=12, rounds=1)
    state = BatchState(spec, universe_size=12)
    model = AdpNoiseModel(scale=1.3)
    draws = model.draw(universe, spec, runs=40_000, rng=np.random.default_rng(0))
    assert draws.shape == (40_000, 12)
    simulated = np.bincount(np.argmin(draws, axis=1), minlength=12) / 40_000
    assert np.exp(model.log_probs(universe, state, 0, 1)) == pytest.approx(simulated, abs=0.01)


def test_baseline_simulation_spread_is_separate() -> None:
    universe = make_universe(12, spacing=2.0, sd=5.0)
    spec = make_spec(teams=12, rounds=1)
    same = AdpNoiseModel(scale=2.0).draw(universe, spec, 20_000, np.random.default_rng(1))
    wide = AdpNoiseModel(scale=2.0, sim_scale=4.0)
    draws = wide.draw(universe, spec, 20_000, np.random.default_rng(1))
    assert draws.std(axis=0) == pytest.approx(2 * same.std(axis=0), rel=1e-6)
    state = BatchState(spec, universe_size=12)
    assert np.array_equal(  # pick probabilities ignore the simulation spread
        wide.log_probs(universe, state, 0, 1),
        AdpNoiseModel(scale=2.0).log_probs(universe, state, 0, 1),
    )
    with pytest.raises(ValueError, match="scale"):
        AdpNoiseModel(sim_scale=0.0)


def test_baseline_spread_scale_changes_confidence() -> None:
    universe = make_universe(20, sd=3.0)
    state = _state(20)
    tight = AdpNoiseModel(scale=0.5).log_probs(universe, state, 0, 1)
    loose = AdpNoiseModel(scale=3.0).log_probs(universe, state, 0, 1)
    assert tight[0] > loose[0]
    with pytest.raises(ValueError, match="scale"):
        AdpNoiseModel(scale=0)


def test_baseline_edge_cases() -> None:
    universe = make_universe(3)
    state = _state(3)
    model = AdpNoiseModel()
    with pytest.raises(ValueError, match="single-run"):
        model.log_probs(universe, state.copy(runs=2), 0, 1)
    for player in range(2):
        state.apply(0, player, 0)
    assert np.exp(model.log_probs(universe, state, 0, 3)).tolist() == pytest.approx([0, 0, 1])
    state.apply(0, 2, 0)
    assert np.all(model.log_probs(universe, state, 0, 4) == -np.inf)


def test_baseline_round_trips_through_a_file(tmp_path: Path) -> None:
    path = tmp_path / "baseline.json"
    save_model(AdpNoiseModel(scale=1.25, sim_scale=0.75), path)
    loaded = load_model(path)
    assert isinstance(loaded, AdpNoiseModel)
    assert loaded.scale == 1.25
    assert loaded.sim_scale == 0.75
    assert AdpNoiseModel.from_dict({"kind": "adp_noise", "scale": 2}).sim_scale is None
    with pytest.raises(ValueError, match="not an ADP-noise"):
        AdpNoiseModel.from_dict({"kind": "other"})


def test_a_mixture_keeps_its_availability_correction_through_a_file(tmp_path: Path) -> None:
    correction = AvailabilityCalibration((0.02, 0.5, 1.0), (0.08, 0.53, 1.0), points=9000, drafts=7)
    model = LogitMixture.single(_weights(0), name="choice")
    assert model.availability_calibration is None
    assert model.to_dict()["availability_calibration"] is None
    model.availability_calibration = correction
    path = tmp_path / "choice.json"
    save_model(model, path)
    loaded = load_model(path)
    assert isinstance(loaded, LogitMixture)
    assert loaded.availability_calibration == correction


def test_a_model_file_from_before_corrections_loads_without_one(tmp_path: Path) -> None:
    data = LogitMixture.single(_weights(0)).to_dict()
    del data["availability_calibration"]
    path = tmp_path / "old.json"
    path.write_text(json.dumps(data))
    loaded = load_model(path)
    assert isinstance(loaded, LogitMixture)
    assert loaded.availability_calibration is None


@pytest.mark.parametrize(
    "damaged",
    [
        "yes",
        [0.0, 1.0],
        {"simulated": [0.0, 1.0]},
        {"simulated": [0.0, 1.0], "observed": [0.9, 0.1]},
        {"simulated": [0.0, 1.0], "observed": [0.0, 7.0]},
    ],
)
def test_a_model_file_with_a_damaged_correction_is_refused(tmp_path: Path, damaged: object) -> None:
    """Loading it as "no correction" would quietly serve other odds than were tested."""
    data = LogitMixture.single(_weights(0)).to_dict()
    data["availability_calibration"] = damaged
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match=r"calibration|knots"):
        load_model(path)
