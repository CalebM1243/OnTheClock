from __future__ import annotations

import numpy as np
import pytest

from ontheclock.domain.enums import Position
from ontheclock.prediction.dataset import spec_for
from ontheclock.prediction.features import FG, N_FEATURES, Weights
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture
from ontheclock.prediction.training import (
    Examples,
    _loss_grad,
    build_examples,
    chosen_log_probs,
    fit_adp_noise,
    fit_components,
    fit_logit,
    mean_log_likelihood,
    replay,
)
from ontheclock.prediction.universe import G, group_of
from tests.prediction_helpers import (
    POSITION_CYCLE,
    make_draft,
    make_spec,
    make_universe,
    small_examples,
    small_prepared,
)


def _random_examples(n: int = 400, c: int = 6, units: int = 20, seed: int = 0) -> Examples:
    """Examples with random features (not from drafts), for testing the fitting maths."""
    rng = np.random.default_rng(seed)
    n_alts = rng.integers(2, c + 1, size=n)
    return Examples(
        value=rng.normal(size=(n, c)).astype(np.float32),
        rounds=rng.normal(size=(n, c)).astype(np.float32),
        rel_spread=rng.normal(size=(n, c)).astype(np.float32),
        group=rng.integers(0, G, size=(n, c)).astype(np.int8),
        n_alts=n_alts,
        xg=rng.normal(size=(n, G, FG)).astype(np.float32),
        y=rng.integers(0, n_alts),
        unit=rng.integers(0, units, size=n),
        n_units=units,
    )


def _sample_choices(ex: Examples, weights: Weights, seed: int) -> Examples:
    """Replace ``y`` with picks drawn from the softmax under ``weights``."""
    from ontheclock.prediction.training import _chunk_utilities

    rng = np.random.default_rng(seed)
    u, _, _ = _chunk_utilities(ex, slice(None), weights.vector()[None, :].astype(np.float32))
    y = np.argmax(u[:, :, 0] + rng.gumbel(size=u.shape[:2]), axis=1)
    return Examples(
        ex.value, ex.rounds, ex.rel_spread, ex.group, ex.n_alts, ex.xg, y, ex.unit, ex.n_units
    )


# ------------------------------------------------------------------------- replay


def test_replay_gives_the_state_before_each_pick() -> None:
    universe = make_universe(12)
    players = [("p003", Position.TE), ("p000", Position.RB), ("zzz", None), ("p000", Position.RB)]
    draft = make_draft(players, teams=2, rounds=2)
    steps = list(replay(draft, universe, spec_for(draft)))
    assert [s.chosen for s in steps] == [3, 0, -1, -1]  # unknown player; drafted twice
    assert [s.team for s in steps] == [0, 1, 1, 0]
    final = steps[-1].state  # the one state object, advanced through the draft
    assert final.picks_made == 4
    assert not final.available[0, 0]
    assert not final.available[0, 3]
    assert final.available[0].sum() == 10


def test_kept_players_are_off_the_board_and_on_the_roster_from_the_first_pick() -> None:
    """Team 2 keeps p000 (the best player, a RB) with its second-round slot (pick 3).
    Nobody could draft him at picks 1 and 2, and team 2 already has its RB."""
    universe = make_universe(12)
    players = [
        ("p001", Position.WR),
        ("p002", Position.QB),
        ("p000", Position.RB),  # kept
        ("p003", Position.TE),
    ]
    draft = make_draft(players, teams=2, rounds=2, keepers=frozenset({3}))
    rb = group_of(Position.RB)
    seen = []
    for step in replay(draft, universe, spec_for(draft)):
        state = step.state
        seen.append(
            (
                step.chosen,
                bool(state.available[0, 0]),
                int(state.counts[0, 1, rb]),
                state.picks_made,
                int(state.own_picks[0, 1]),
            )
        )
        after = step.state_after()
        assert after is not state
        assert after.picks_made == state.picks_made + (0 if step.pick.is_keeper else 1)
    # (chosen, p000 available, team 2 RBs, picks made, team 2's own picks) before each pick
    assert seen == [
        (1, False, 1, 0, 0),
        (2, False, 1, 1, 0),
        (-1, False, 1, 2, 1),  # the keeper's slot: not a choice
        (3, False, 1, 2, 1),  # and it changed nothing
    ]
    ex = build_examples([(draft, universe, spec_for(draft))], choice_set=4)
    assert ex.n == 3
    assert ex.y.tolist() == [0, 0, 0]  # each took the best player actually available
    assert ex.group[0].tolist() == [2, 0, 3, 4]  # WR QB TE K: the kept RB is not offered


def test_a_kept_player_outside_the_adp_table_still_counts_on_the_roster() -> None:
    universe = make_universe(12)
    players = [("p000", Position.RB), ("rookie", Position.K)]
    draft = make_draft(players, teams=2, rounds=1, keepers=frozenset({2}))
    first = next(iter(replay(draft, universe, spec_for(draft))))
    assert first.state.counts[0, 1, group_of(Position.K)] == 1
    assert first.state.available[0].all()


def test_replay_ignores_picks_past_the_board() -> None:
    universe = make_universe(12)
    draft = make_draft([(f"p{i:03d}", Position.RB) for i in range(6)], teams=2, rounds=3)
    short = spec_for(draft.model_copy(update={"rounds": 2, "picks": draft.picks[:4]}))
    assert len(list(replay(draft, universe, short))) == 4


# ----------------------------------------------------------------------- examples


def test_examples_describe_each_pick() -> None:
    universe = make_universe(12)
    order = [5, 0, 1, 7, 2, 3]
    draft = make_draft([(f"p{i:03d}", POSITION_CYCLE[i % 6]) for i in order], teams=2, rounds=3)
    ex = build_examples([(draft, universe, spec_for(draft))], choice_set=8)
    assert ex.n == 6
    assert ex.choice_set == 8
    assert ex.n_units == 2
    assert ex.unit.tolist() == [0, 1, 1, 0, 0, 1]
    # y is the pick's rank (0-based) among the players still available.
    assert ex.y.tolist() == [5, 0, 0, 4, 0, 0]
    assert ex.chosen_group().tolist() == [5, 1, 2, 2, 0, 3]
    assert ex.n_alts.tolist() == [8] * 5 + [7]
    assert ex.valid()[-1].tolist() == [True] * 7 + [False]
    assert ex.valid(slice(0, 2)).shape == (2, 8)
    assert ex.group[0].tolist() == [1, 2, 0, 3, 4, 5, 1, 2]  # RB WR QB TE K DEF RB WR
    assert ex.xg.shape == (6, G, FG)
    assert ex.value.dtype == np.float32


def test_examples_skip_keepers_unknown_players_and_deep_reaches() -> None:
    universe = make_universe(12)
    players = [
        ("p000", Position.RB),  # keeper: not a choice
        ("unknown", Position.WR),  # outside the universe
        ("p011", Position.DEF),  # outside the choice set of 4
        ("p001", Position.WR),
    ]
    draft = make_draft(players, teams=2, rounds=2, keepers=frozenset({1}))
    ex = build_examples([(draft, universe, spec_for(draft))], choice_set=4)
    assert ex.n == 1
    assert ex.y.tolist() == [0]
    # The skipped picks still changed the roster: team 2 (index 1) already has a WR.
    assert ex.n_units == 1


def test_examples_finish_the_draft_they_started() -> None:
    prepared = small_prepared()
    picks_per_draft = len(prepared[0][0].picks)
    ex = build_examples(prepared, choice_set=40, max_examples=picks_per_draft + 1)
    assert picks_per_draft < ex.n <= 2 * picks_per_draft  # two whole drafts, not 81 picks
    assert ex.n_units == 16


def test_examples_validate_their_inputs() -> None:
    with pytest.raises(ValueError, match="choice_set"):
        build_examples([], choice_set=1)
    with pytest.raises(ValueError, match="max_examples"):
        build_examples([], max_examples=0)
    with pytest.raises(ValueError, match="no usable"):
        build_examples([])
    ex = _random_examples(10)
    with pytest.raises(ValueError, match="inconsistent"):
        Examples(
            ex.value, ex.rounds[:5], ex.rel_spread, ex.group, ex.n_alts, ex.xg, ex.y, ex.unit, 3
        )
    with pytest.raises(ValueError, match="outside the choice set"):
        Examples(
            ex.value, ex.rounds, ex.rel_spread, ex.group, ex.n_alts, ex.xg, ex.n_alts, ex.unit, 3
        )


def test_subset_renumbers_units() -> None:
    ex = _random_examples(50, units=5)
    rows = ex.unit >= 3
    sub = ex.subset(rows)
    assert sub.n == int(rows.sum())
    assert sub.n_units == 2
    assert set(sub.unit.tolist()) == {0, 1}
    assert np.array_equal(sub.y, ex.y[rows])


def test_training_and_prediction_agree_on_probabilities() -> None:
    """The log-probability training computes for a real pick is the one the live model
    gives it (the choice set here covers every available player)."""
    draft, universe, spec = small_prepared()[0]
    weights = Weights.from_vector(np.random.default_rng(3).normal(scale=0.3, size=N_FEATURES))
    ex = build_examples([(draft, universe, spec)], choice_set=universe.size)
    trained = chosen_log_probs(ex, [weights])[:, 0]
    model = LogitMixture.single(weights)
    live = [
        model.log_probs(universe, step.state, step.team, step.pick.pick_no)[step.chosen]
        for step in replay(draft, universe, spec)
        if step.chosen >= 0
    ]
    assert len(live) == ex.n
    assert trained == pytest.approx(np.array(live), abs=2e-4)


# ------------------------------------------------------------------------ fitting


def test_gradient_matches_finite_differences() -> None:
    ex = _random_examples(60, c=5)
    rng = np.random.default_rng(1)
    theta = rng.normal(scale=0.2, size=(2, N_FEATURES))
    sw = rng.uniform(0.2, 1.0, size=(ex.n, 2))
    _, grad = _loss_grad(theta, ex, sw)
    eps = 2e-2  # the pass runs in float32, so the step must be coarse
    for k, j in [(0, 0), (0, 7), (1, 12), (1, 40), (0, N_FEATURES - 1), (1, N_FEATURES - 4)]:
        up, down = theta.copy(), theta.copy()
        up[k, j] += eps
        down[k, j] -= eps
        numeric = (_loss_grad(up, ex, sw)[0][k] - _loss_grad(down, ex, sw)[0][k]) / (2 * eps)
        assert grad[k, j] == pytest.approx(numeric, rel=0.03, abs=0.05)
    # Components don't interact: changing one leaves the other's loss alone.
    moved = theta.copy()
    moved[0] += 1.0
    assert _loss_grad(moved, ex, sw)[0][1] == pytest.approx(_loss_grad(theta, ex, sw)[0][1])


def test_fit_recovers_known_weights() -> None:
    truth = np.zeros(N_FEATURES)
    truth[0] = -1.5  # value
    truth[N_FEATURES - 5] = -1.0  # log_rank
    truth[9 + 2] = 1.2  # one group feature
    ex = _sample_choices(_random_examples(6000, c=8, seed=2), Weights.from_vector(truth), seed=3)
    fitted = fit_logit(ex, l2=1e-4).vector()
    assert fitted[0] == pytest.approx(-1.5, abs=0.2)
    assert fitted[N_FEATURES - 5] == pytest.approx(-1.0, abs=0.25)
    assert fitted[9 + 2] == pytest.approx(1.2, abs=0.2)
    assert np.abs(fitted - truth).max() < 0.45
    assert mean_log_likelihood(ex, Weights.from_vector(fitted)) > mean_log_likelihood(
        ex, Weights.zeros()
    )


def test_fit_is_capped_and_improves_on_real_shaped_examples() -> None:
    ex = small_examples()
    start = mean_log_likelihood(ex, Weights.zeros())
    one_step = fit_logit(ex, max_iter=1)
    converged = fit_logit(ex, max_iter=60)
    assert start < mean_log_likelihood(ex, one_step) < mean_log_likelihood(ex, converged)
    # Drafters mostly take one of the best players available.
    assert converged.rank[0] < 0 or converged.alt[0] < 0


def test_components_respect_weights_masks_and_empty_columns() -> None:
    ex = _random_examples(300)
    rng = np.random.default_rng(4)
    init = [Weights.from_vector(rng.normal(scale=0.1, size=N_FEATURES)) for _ in range(3)]
    sw = np.ones((ex.n, 3))
    sw[:, 2] = 0.0  # a style nobody follows keeps its weights
    free = np.ones((3, N_FEATURES), dtype=bool)
    free[1, 5:] = False  # the second style may only move its first five weights
    fitted = fit_components(ex, init, sample_weight=sw, free=free, max_iter=20)
    assert not np.array_equal(fitted[0].vector(), init[0].vector())
    assert np.array_equal(fitted[2].vector(), init[2].vector())
    assert np.array_equal(fitted[1].vector()[5:], init[1].vector()[5:])
    assert not np.array_equal(fitted[1].vector()[:5], init[1].vector()[:5])
    # Fitting a component alongside others gives the same answer as fitting it alone.
    alone = fit_components(ex, [init[0]], max_iter=20)[0]
    assert fitted[0].vector() == pytest.approx(alone.vector(), abs=0.05)


def test_sample_weight_counts_picks() -> None:
    """Weight 2 on a pick is the same as having it twice."""
    ex = _random_examples(120, seed=5)
    doubled = np.where(np.arange(ex.n) < 40, 2.0, 1.0)
    rows = np.concatenate([np.arange(ex.n), np.arange(40)])
    repeated = Examples(
        ex.value[rows],
        ex.rounds[rows],
        ex.rel_spread[rows],
        ex.group[rows],
        ex.n_alts[rows],
        ex.xg[rows],
        ex.y[rows],
        ex.unit[rows],
        ex.n_units,
    )
    a = fit_logit(ex, sample_weight=doubled, l2=0.05).vector()
    b = fit_logit(repeated, l2=0.05).vector()
    assert a == pytest.approx(b, abs=0.02)


def test_fit_rejects_bad_arguments() -> None:
    ex = _random_examples(20)
    with pytest.raises(ValueError, match="at least one"):
        fit_components(ex, [])
    with pytest.raises(ValueError, match="max_iter"):
        fit_logit(ex, max_iter=0)
    with pytest.raises(ValueError, match="sample_weight"):
        fit_logit(ex, sample_weight=-np.ones(ex.n))
    with pytest.raises(ValueError, match="sample_weight"):
        fit_logit(ex, sample_weight=np.ones(3))
    with pytest.raises(ValueError, match="zero everywhere"):
        fit_logit(ex, sample_weight=np.zeros(ex.n))
    with pytest.raises(ValueError, match="free"):
        fit_components(ex, [Weights.zeros()], free=np.ones((2, N_FEATURES), dtype=bool))


# ----------------------------------------------------------------------- baseline


def test_baseline_fit_finds_the_spread_that_generated_the_picks() -> None:
    universe = make_universe(40, spacing=3.0, sd=4.0)
    rng = np.random.default_rng(7)
    truth = AdpNoiseModel(scale=2.0)
    spec = make_spec(teams=12, rounds=2)
    prepared = []
    for d in range(12):
        available = np.ones(universe.size, dtype=bool)
        players = []
        for _ in range(spec.total_picks):  # the baseline's own process: fresh draws per pick
            draws = np.where(available, truth.draw(universe, spec, 1, rng)[0], np.inf)
            choice = int(np.argmin(draws))
            available[choice] = False
            players.append((universe.player_ids[choice], POSITION_CYCLE[choice % 6]))
        draft = make_draft(players, teams=12, rounds=2, draft_hash=f"d{d}")
        prepared.append((draft, universe, spec_for(draft)))
    steps = ((u, step) for d, u, s in prepared for step in replay(d, u, s))
    fitted = fit_adp_noise(steps, scales=(0.5, 1.0, 2.0, 4.0), max_picks=150, every=2)
    assert fitted.scale == 2.0


def test_baseline_fit_rejects_bad_arguments() -> None:
    with pytest.raises(ValueError, match="no picks"):
        fit_adp_noise(iter(()))
    with pytest.raises(ValueError, match="every"):
        fit_adp_noise(iter(()), every=0)
    draft, universe, spec = small_prepared()[0]
    with pytest.raises(ValueError, match="no scales"):
        fit_adp_noise(((universe, s) for s in replay(draft, universe, spec)), scales=())
