from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from ontheclock.prediction.features import (
    CROSS_SLOPES,
    FEATURE_NAMES,
    N_FEATURES,
    SLOPE_BLOCK,
    Weights,
)
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, PickModel, autopick_init
from ontheclock.prediction.simulate import MAX_RUNS, SimulationStopped, simulate_availability
from ontheclock.prediction.state import BatchState
from tests.prediction_helpers import follower, make_spec, make_universe

_LOG_RANK = FEATURE_NAMES.index("log_rank")


def _weights(seed: int, scale: float = 0.5) -> Weights:
    return Weights.from_vector(np.random.default_rng(seed).normal(scale=scale, size=N_FEATURES))


def _setup(size: int = 24, teams: int = 4) -> tuple[BatchState, list[tuple[int, int]]]:
    spec = make_spec(teams=teams, rounds=6)
    state = BatchState(spec, universe_size=size)
    state.apply(0, 0, 1)
    upcoming = [(int(spec.order[n - 1]), n) for n in range(2, 2 * teams)]
    return state, upcoming


MODELS: list[PickModel] = [
    AdpNoiseModel(scale=1.5),
    LogitMixture.single(_weights(0)),
    LogitMixture(
        components=[_weights(1), _weights(2)],
        log_prior=np.log([0.3, 0.5, 0.2]),
        autopick=autopick_init(),
    ),
]


@pytest.mark.parametrize("model", MODELS, ids=["baseline", "choice", "archetypes"])
def test_one_pick_matches_the_models_own_probabilities(model: PickModel) -> None:
    """After a single simulated pick, P(available) must be 1 - P(picked)."""
    universe = make_universe(24)
    state, upcoming = _setup()
    team, pick_no = upcoming[0]
    result = simulate_availability(
        model, universe, state, [upcoming[0]], runs=40_000, rng=np.random.default_rng(0)
    )
    expected = 1 - np.exp(model.log_probs(universe, state, team, pick_no))
    assert result.p_available[1:] == pytest.approx(expected[1:], abs=0.012)
    assert result.p_available[0] == 0.0  # already taken before the simulation
    assert result.runs == 40_000
    assert result.picks_simulated == 1


def test_the_simulation_uses_the_stage_weights_as_the_models_own_odds_do() -> None:
    """Late in a draft, with weights that count value more as the draft goes on, a
    simulated pick follows the model's own odds, which are not the odds the same
    weights give without their stage part."""
    universe = make_universe(24)
    spec = make_spec(teams=4, rounds=6)
    state = BatchState(spec, universe_size=24)
    theta = _weights(3).vector()
    theta[SLOPE_BLOCK][-3:] = [-3.0, 0.5, 0.8]  # value, rounds, spread x progress
    theta[FEATURE_NAMES.index("value_g1")] = 1.5
    model = LogitMixture.single(Weights.from_vector(theta))
    team, pick_no = int(spec.order[19]), 20
    result = simulate_availability(
        model, universe, state, [(team, pick_no)], runs=40_000, rng=np.random.default_rng(1)
    )
    expected = 1 - np.exp(model.log_probs(universe, state, team, pick_no))
    assert result.p_available == pytest.approx(expected, abs=0.012)
    theta[SLOPE_BLOCK][-3:] = 0.0
    staged_out = LogitMixture.single(Weights.from_vector(theta))
    without = 1 - np.exp(staged_out.log_probs(universe, state, team, pick_no))
    assert np.abs(without - expected).max() > 0.1


def test_the_simulation_uses_the_value_by_state_weights_as_the_models_own_odds_do() -> None:
    """With weights that make a team reach for a position it has an open slot for, a
    simulated pick follows the model's own odds, which are not the odds the same
    weights give without that part."""
    universe = make_universe(24)
    spec = make_spec(teams=4, rounds=6)
    state = BatchState(spec, universe_size=24)
    theta = _weights(4).vector()
    names = list(FEATURE_NAMES)
    theta[names.index("value_x_open_dedicated")] = 2.5
    theta[names.index("rounds_x_board_share")] = -1.5
    theta[names.index("log_rel_spread_x_open_flex")] = 1.0
    model = LogitMixture.single(Weights.from_vector(theta))
    team, pick_no = int(spec.order[9]), 10
    result = simulate_availability(
        model, universe, state, [(team, pick_no)], runs=40_000, rng=np.random.default_rng(2)
    )
    expected = 1 - np.exp(model.log_probs(universe, state, team, pick_no))
    assert result.p_available == pytest.approx(expected, abs=0.012)
    theta[SLOPE_BLOCK][CROSS_SLOPES] = 0.0
    plain = LogitMixture.single(Weights.from_vector(theta))
    without = 1 - np.exp(plain.log_probs(universe, state, team, pick_no))
    assert np.abs(without - expected).max() > 0.1


@pytest.mark.parametrize("model", MODELS, ids=["baseline", "choice", "archetypes"])
def test_each_simulated_pick_removes_exactly_one_player(model: PickModel) -> None:
    universe = make_universe(24)
    state, upcoming = _setup()
    result = simulate_availability(
        model, universe, state, upcoming, runs=500, rng=np.random.default_rng(1)
    )
    assert result.p_available.sum() == pytest.approx(24 - 1 - len(upcoming))
    assert np.all((result.p_available >= 0) & (result.p_available <= 1))
    # The start state is untouched.
    assert state.picks_made == 1
    assert state.available[0].sum() == 23


def test_simulation_is_reproducible_and_chunking_does_not_matter() -> None:
    universe = make_universe(24)
    state, upcoming = _setup()
    model = MODELS[2]

    def run(seed: int, chunk: int) -> np.ndarray:
        return simulate_availability(
            model, universe, state, upcoming, runs=600, rng=np.random.default_rng(seed), chunk=chunk
        ).p_available

    assert np.array_equal(run(3, 600), run(3, 600))
    assert not np.array_equal(run(3, 600), run(4, 600))
    # Different chunking draws different random numbers but estimates the same thing.
    assert run(3, 100) == pytest.approx(run(3, 600), abs=0.12)
    assert simulate_availability(model, universe, state, upcoming, runs=50).runs == 50  # no rng


def test_archetype_probabilities_steer_the_simulation() -> None:
    """A team believed to follow the ranking takes the top player; one believed to
    follow a random style spreads its picks."""
    universe = make_universe(24)
    state, upcoming = _setup()
    follower = np.zeros(N_FEATURES)
    follower[_LOG_RANK] = -6.0  # log_rank: all but certain to take the best available
    model = LogitMixture(
        components=[Weights.from_vector(follower), Weights.zeros()], log_prior=np.log([0.5, 0.5])
    )
    team, pick_no = upcoming[0]

    def top_player_available(posterior: list[float]) -> float:
        result = simulate_availability(
            model,
            universe,
            state,
            [(team, pick_no)],
            runs=4000,
            rng=np.random.default_rng(5),
            log_posteriors={team: np.log(posterior)},
        )
        return float(result.p_available[1])

    assert top_player_available([0.999, 0.001]) < 0.05
    assert top_player_available([0.001, 0.999]) > 0.9
    with pytest.raises(ValueError, match="archetype probabilities"):
        simulate_availability(
            model, universe, state, upcoming, runs=10, log_posteriors={team: np.zeros(3)}
        )


def test_a_team_keeps_one_style_for_the_whole_run() -> None:
    """With two picks by the same team, the style is drawn once per run: a team that is
    50/50 between "always the best" and "always the worst" takes two from the same end."""
    universe = make_universe(10)
    spec = make_spec(teams=2, rounds=5)
    state = BatchState(spec, universe_size=10)
    best = np.zeros(N_FEATURES)
    best[_LOG_RANK] = -400.0
    worst = np.zeros(N_FEATURES)
    worst[_LOG_RANK] = 400.0
    model = LogitMixture(
        components=[Weights.from_vector(best), Weights.from_vector(worst)],
        log_prior=np.log([0.5, 0.5]),
    )
    result = simulate_availability(
        model, universe, state, [(1, 2), (1, 3)], runs=4000, rng=np.random.default_rng(6)
    )
    # Either players 0 and 1 go, or players 8 and 9; never one from each end.
    assert result.p_available[[0, 1, 8, 9]] == pytest.approx([0.5] * 4, abs=0.04)
    assert result.p_available[2:8] == pytest.approx(np.ones(6))


def test_running_out_of_players_is_not_an_error() -> None:
    universe = make_universe(3)
    spec = make_spec(teams=2, rounds=4)
    state = BatchState(spec, universe_size=3)
    upcoming = [(int(spec.order[n - 1]), n) for n in range(1, 6)]
    for model in MODELS:
        result = simulate_availability(model, universe, state, upcoming, runs=20)
        assert np.all(result.p_available == 0)


def test_no_upcoming_picks_means_everyone_left_stays() -> None:
    universe = make_universe(24)
    state, _ = _setup()
    result = simulate_availability(MODELS[1], universe, state, [], runs=10)
    assert result.p_available[0] == 0
    assert np.all(result.p_available[1:] == 1)
    assert np.all(result.standard_error() == 0)


def test_standard_error_shrinks_with_runs() -> None:
    universe = make_universe(24)
    state, upcoming = _setup()
    few = simulate_availability(MODELS[1], universe, state, upcoming, runs=100)
    many = simulate_availability(MODELS[1], universe, state, upcoming, runs=4000)
    assert many.standard_error().max() < few.standard_error().max()
    assert many.standard_error().max() <= 0.5 / np.sqrt(4000) + 1e-12


def test_bad_arguments_are_rejected() -> None:
    universe = make_universe(24)
    state, upcoming = _setup()
    with pytest.raises(ValueError, match="single-run"):
        simulate_availability(MODELS[0], universe, state.copy(runs=2), upcoming)
    with pytest.raises(ValueError, match="runs"):
        simulate_availability(MODELS[0], universe, state, upcoming, runs=0)
    with pytest.raises(ValueError, match="runs"):
        simulate_availability(MODELS[0], universe, state, upcoming, runs=MAX_RUNS + 1)
    with pytest.raises(ValueError, match="chunk"):
        simulate_availability(MODELS[0], universe, state, upcoming, chunk=0)
    with pytest.raises(ValueError, match="team"):
        simulate_availability(MODELS[0], universe, state, [(9, 2)], runs=10)


def test_baseline_keeps_each_players_draw_for_the_whole_run() -> None:
    """Draws are made once per run, so a player whose draw came out late stays late.
    With fresh draws at every pick, the favorite would almost never survive 8 picks."""
    universe = make_universe(10, spacing=1.0, sd=30.0)  # very noisy: order is near random
    spec = make_spec(teams=12, rounds=1)
    state = BatchState(spec, universe_size=10)
    upcoming = [(team, team + 1) for team in range(8)]
    result = simulate_availability(
        AdpNoiseModel(), universe, state, upcoming, runs=4000, rng=np.random.default_rng(2)
    )
    # 8 of 10 near-exchangeable players go: each survives about 20% of the time.
    assert result.p_available == pytest.approx(np.full(10, 0.2), abs=0.05)


@pytest.mark.parametrize("model", MODELS, ids=["baseline", "choice", "archetypes"])
def test_checkpoints_report_availability_part_way(model: PickModel) -> None:
    universe = make_universe(24)
    state, upcoming = _setup()
    result = simulate_availability(
        model,
        universe,
        state,
        upcoming,
        runs=600,
        rng=np.random.default_rng(8),
        checkpoints=[0, 3, len(upcoming)],
    )
    at = result.at_checkpoints
    assert at is not None
    assert at.shape == (3, 24)
    assert np.array_equal(at[0], state.available[0].astype(float))  # nothing simulated yet
    assert at[1].sum() == pytest.approx(23 - 3)
    assert np.array_equal(at[2], result.p_available)
    assert np.all(at[1] >= at[2])  # players only ever leave
    plain = simulate_availability(model, universe, state, upcoming, runs=10)
    assert plain.at_checkpoints is None
    with pytest.raises(ValueError, match="checkpoints"):
        simulate_availability(model, universe, state, upcoming, runs=10, checkpoints=[99])


def test_seeded_roster_players_are_not_picks() -> None:
    state = BatchState(make_spec(teams=2, rounds=4), universe_size=6)
    state.seed_roster(0, 2, 1)
    state.seed_roster(1, -1, 0)  # a kept player outside the universe
    assert not state.available[0, 2]
    assert state.available[0].sum() == 5
    assert state.counts[0, 0, 1] == 1
    assert state.counts[0, 1, 0] == 1
    assert state.picks_made == 0
    assert state.own_picks[0].tolist() == [0, 0]
    assert state.last_group[0].tolist() == [-1, -1]
    assert np.all(state.recent == -1)


@pytest.mark.parametrize("model", MODELS, ids=["baseline", "choice", "archetypes"])
def test_counted_picks_say_who_each_pick_took(model: PickModel) -> None:
    universe = make_universe(24)
    state, upcoming = _setup()
    result = simulate_availability(
        model,
        universe,
        state,
        upcoming,
        runs=3_000,
        rng=np.random.default_rng(5),
        count_picks=3,
        checkpoints=[3],
    )
    assert result.picked is not None
    assert result.picked.shape == (3, 24)
    # Every run takes somebody at every pick, never the player already gone, and a
    # player is taken at most once per run, so the shares add up both ways.
    assert result.picked.sum(axis=1) == pytest.approx([1.0, 1.0, 1.0])
    assert np.all(result.picked[:, 0] == 0.0)
    assert np.all(result.picked.sum(axis=0) <= 1.0 + 1e-9)
    # The first pick is the model's own choice from the board as it stands.
    team, pick_no = upcoming[0]
    own = np.exp(model.log_probs(universe, state, team, pick_no))
    assert result.picked[0][1:] == pytest.approx(own[1:], abs=0.03)
    # Taken in the first three picks = no longer there after them, in the same runs.
    assert result.at_checkpoints is not None
    gone = 1 - result.at_checkpoints[0]
    assert result.picked.sum(axis=0)[1:] == pytest.approx(gone[1:], abs=1e-9)


def test_picks_are_only_counted_when_asked_and_a_run_with_nobody_left_takes_nobody() -> None:
    universe = make_universe(4)
    spec = make_spec(teams=4, rounds=6)
    state = BatchState(spec, universe_size=4)
    upcoming = [(int(spec.order[n - 1]), n) for n in range(1, 7)]
    plain = simulate_availability(AdpNoiseModel(), universe, state, upcoming, runs=10)
    assert plain.picked is None
    counted = simulate_availability(
        AdpNoiseModel(), universe, state, upcoming, runs=10, count_picks=6
    )
    assert counted.picked is not None
    assert counted.picked.sum(axis=1) == pytest.approx([1.0, 1.0, 1.0, 1.0, 0.0, 0.0])
    for bad in (-1, 7):
        with pytest.raises(ValueError, match="count_picks"):
            simulate_availability(
                AdpNoiseModel(), universe, state, upcoming, runs=10, count_picks=bad
            )


def test_a_simulation_stops_when_told_to() -> None:
    universe, spec = make_universe(), make_spec(teams=4, rounds=6)
    state = BatchState(spec, universe.size)
    upcoming = [(team, n + 1) for n, team in enumerate([0, 1, 2, 3, 3, 2, 1, 0])]
    asked = 0

    def stop() -> bool:
        nonlocal asked
        asked += 1
        return asked > 5

    with pytest.raises(SimulationStopped):
        simulate_availability(
            follower(8.0), universe, state, upcoming, runs=300, chunk=100, stop=stop
        )
    assert asked == 6  # asked after every simulated pick, and stopped at once
    done = simulate_availability(
        follower(8.0), universe, state, upcoming, runs=300, chunk=100, stop=lambda: False
    )
    assert done.runs == 300


def test_a_prediction_told_to_stop_stops_before_going_over_the_picks_so_far() -> None:
    from ontheclock.domain.events import PickMade
    from ontheclock.engine import DraftEngine
    from ontheclock.prediction.live import LivePredictor
    from tests.factories import make_context, make_pick, make_player
    from tests.prediction_helpers import make_table, position_of

    context = make_context(teams=4, rounds=6)
    engine = DraftEngine(context)
    engine.apply(PickMade(pick=make_pick(context, 1, make_player("p000", position_of("p000")))))
    predictor = LivePredictor(follower(8.0), make_table(), runs=100, team_range=None)
    rebuilt: list[int] = []
    original = predictor.rebuild

    def counted(*args: Any, **kwargs: Any) -> Any:
        rebuilt.append(1)
        return original(*args, **kwargs)

    predictor.rebuild = counted  # type: ignore[method-assign]
    with pytest.raises(SimulationStopped):
        predictor.predict(engine, "m3", stop=lambda: True)
    assert rebuilt == []
    assert predictor.predict(engine, "m3", stop=lambda: False).manager_id == "m3"
    assert rebuilt == [1]
