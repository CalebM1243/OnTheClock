from __future__ import annotations

import itertools
import logging
from typing import Any

import numpy as np
import pytest
from scipy.optimize import minimize

from ontheclock.domain.enums import Position
from ontheclock.prediction import training
from ontheclock.prediction.dataset import spec_for
from ontheclock.prediction.features import (
    FA,
    FEATURE_NAMES,
    FG,
    FR,
    FX,
    GROUP_BLOCK,
    N_FEATURES,
    RANK_BLOCK,
    SLOPE_BLOCK,
    STAGE_COLUMNS,
    Weights,
    alt_features,
    cross_state,
    group_feature_index,
    logsumexp,
    rank_features,
)
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture
from ontheclock.prediction.training import (
    Examples,
    _curvature,
    _loss,
    _newton_direction,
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


def _dense(ex: Examples) -> np.ndarray:
    """(N, C, F) every alternative's features in float64, built the slow, obvious way:
    what the fits must agree with."""
    c = ex.choice_set
    alt = alt_features(
        ex.value.astype(np.float64), ex.rounds.astype(np.float64), ex.rel_spread.astype(np.float64)
    )
    group = ex.xg.astype(np.float64)[np.arange(ex.n)[:, None], ex.group.astype(np.intp)]
    rank = np.broadcast_to(rank_features(np.arange(1, c + 1)), (ex.n, c, FR))
    # The slope block: the alt features in the columns of the alternative's own
    # position group (zeros in the other groups'), then the three raw value numbers
    # times the pick's progress.
    own = np.zeros((ex.n, c, G, FA))
    for g in range(G):
        own[:, :, g, :] = np.where((ex.group == g)[:, :, None], alt, 0.0)
    progress = ex.xg.astype(np.float64)[:, 0, group_feature_index("progress", 0)]
    stage = alt[:, :, list(STAGE_COLUMNS)] * progress[:, None, None]
    # Then the same three numbers times each state feature of the alternative's own
    # position at that pick.
    state = cross_state(ex.xg.astype(np.float64))[
        np.arange(ex.n)[:, None], ex.group.astype(np.intp)
    ]
    crossed = (alt[:, :, list(STAGE_COLUMNS), None] * state[:, :, None, :]).reshape(ex.n, c, FX)
    dense = np.concatenate([alt, group, rank, own.reshape(ex.n, c, G * FA), stage, crossed], axis=2)
    assert dense.shape == (ex.n, c, N_FEATURES)
    return dense


def _all_utilities(ex: Examples, theta: np.ndarray, dense: np.ndarray | None = None) -> np.ndarray:
    """(N, C) utilities under one weight vector, ``-inf`` for padding (``dense``: the
    examples' ``_dense`` features, when the caller already has them)."""
    u = (_dense(ex) if dense is None else dense) @ theta
    u[~ex.valid()] = -np.inf
    return np.asarray(u)


def _reference(
    theta: np.ndarray,
    ex: Examples,
    sw: np.ndarray,
    hessian: bool = True,
    dense: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Loss (K,), gradient (K, F) and Hessian (K, F, F) straight from the definitions
    (``hessian=False``: zeros in its place, for callers that only walk downhill).
    ``dense`` is ``_dense(ex)`` for callers that ask many times about the same examples:
    building it is most of the cost."""
    x = _dense(ex) if dense is None else dense
    rows = np.arange(ex.n)
    nll, grad, hess = [], [], []
    for k in range(theta.shape[0]):
        u = _all_utilities(ex, theta[k], x)
        logp = u - logsumexp(u, axis=1, keepdims=True)
        p = np.exp(logp)
        w = sw[:, k]
        mean = np.einsum("nc,ncf->nf", p, x)
        nll.append(-(w * logp[rows, ex.y]).sum())
        grad.append((w[:, None] * (mean - x[rows, ex.y])).sum(axis=0))
        if not hessian:
            hess.append(np.zeros((x.shape[2], x.shape[2])))
            continue
        cells = x.reshape(-1, x.shape[2])
        weighted = cells * (w[:, None] * p).reshape(-1, 1)
        hess.append(cells.T @ weighted - mean.T @ (mean * w[:, None]))
    return np.array(nll), np.array(grad), np.array(hess)


def _sample_choices(ex: Examples, weights: Weights, seed: int) -> Examples:
    """Replace ``y`` with picks drawn from the softmax under ``weights``."""
    rng = np.random.default_rng(seed)
    u = _all_utilities(ex, weights.vector())
    y = np.argmax(u + rng.gumbel(size=u.shape), axis=1)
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


def _weighted_problem(n: int = 90, c: int = 6, k: int = 3) -> tuple[Examples, Any, Any]:
    ex = _random_examples(n, c=c)
    rng = np.random.default_rng(1)
    theta = rng.normal(scale=0.2, size=(k, N_FEATURES))
    sw = rng.uniform(0.2, 1.0, size=(ex.n, k))
    sw[rng.random(ex.n) < 0.2, 0] = 0.0  # picks that count for nothing in one style
    return ex, theta, sw


def test_loss_gradient_and_hessian_match_their_definitions() -> None:
    ex, theta, sw = _weighted_problem()
    assert (ex.n_alts < ex.choice_set).any()  # some picks have padding
    nll, grad, hess = _curvature(theta, ex, sw)
    want_nll, want_grad, want_hess = _reference(theta, ex, sw)
    # (The pass runs in float32.)
    assert nll == pytest.approx(want_nll, rel=1e-5)
    assert grad == pytest.approx(want_grad, abs=2e-3)
    assert hess == pytest.approx(want_hess, abs=2e-3)
    assert np.abs(want_grad).max() > 1.0  # the comparison means something
    assert np.abs(want_hess).max() > 1.0
    assert hess == pytest.approx(hess.transpose(0, 2, 1), abs=1e-4)
    assert _loss(theta, ex, sw) == pytest.approx(want_nll, rel=1e-5)
    # Components don't interact: changing one leaves the other's loss alone.
    moved = theta.copy()
    moved[0] += 1.0
    assert _loss(moved, ex, sw)[1] == pytest.approx(nll[1])
    assert _loss(moved, ex, sw)[0] != pytest.approx(nll[0])


def test_gradient_matches_finite_differences_of_the_loss() -> None:
    ex, theta, sw = _weighted_problem(60, c=5, k=2)
    _, grad, _ = _curvature(theta, ex, sw)
    eps = 2e-2  # the pass runs in float32, so the step must be coarse
    for k, j in [(0, 0), (0, 7), (1, 12), (1, 40), (0, N_FEATURES - 1), (1, N_FEATURES - 4)]:
        up, down = theta.copy(), theta.copy()
        up[k, j] += eps
        down[k, j] -= eps
        numeric = (_loss(up, ex, sw)[k] - _loss(down, ex, sw)[k]) / (2 * eps)
        assert grad[k, j] == pytest.approx(numeric, rel=0.03, abs=0.05)


def test_only_the_wanted_components_get_a_gradient_and_hessian() -> None:
    ex, theta, sw = _weighted_problem()
    full = _curvature(theta, ex, sw)
    some = _curvature(theta, ex, sw, np.array([True, False, True]))
    assert some[0] == pytest.approx(full[0])  # every loss all the same
    assert not some[1][1].any()
    assert not some[2][1].any()
    for j in (0, 2):
        assert np.array_equal(some[1][j], full[1][j])
        assert np.array_equal(some[2][j], full[2][j])


@pytest.mark.parametrize("cells", [1, 700, 10**7])
def test_the_pass_gives_the_same_sums_however_it_is_cut_up(
    cells: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    ex, theta, sw = _weighted_problem(n=130)
    want = _reference(theta, ex, sw)
    monkeypatch.setattr(training, "_TARGET_CHUNK_CELLS", cells)
    got = _curvature(theta, ex, sw)
    assert got[0] == pytest.approx(want[0], rel=1e-5)
    assert got[1] == pytest.approx(want[1], abs=3e-3)
    assert got[2] == pytest.approx(want[2], abs=3e-3)
    assert _loss(theta, ex, sw) == pytest.approx(want[0], rel=1e-5)
    per_pick = chosen_log_probs(ex, [Weights.from_vector(row) for row in theta])
    assert -(sw * per_pick).sum(axis=0) == pytest.approx(want[0], rel=1e-5)


def test_fit_reaches_the_optimum_in_a_few_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    ex = _sample_choices(_random_examples(800, c=8, seed=2), Weights.zeros(), seed=3)
    passes = 0
    real = training._curvature

    def counting(*args: Any, **kwargs: Any) -> Any:
        nonlocal passes
        passes += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(training, "_curvature", counting)
    l2 = 1e-3
    fitted = fit_logit(ex, l2=l2).vector()
    assert passes <= 10
    # At the optimum the penalized loss has no slope left, by the exact gradient.
    _, grad, _ = _reference(fitted[None, :], ex, np.ones((ex.n, 1)))
    slope = grad[0] / ex.n + l2 * fitted
    assert np.abs(slope).max() < 2e-5


# The general-purpose optimizer below calls the slow reference loss ~300 times. Built
# afresh each call, the dense features made that about 14 s of pure CPU, which a loaded
# parallel CI run stretched past the default 30 s limit (it timed out twice on
# 2026-12-15); they are built once now (12-16). The 180 s limit stays as a margin.
@pytest.mark.timeout(180)
def test_a_general_purpose_optimizer_ends_where_the_fit_does() -> None:
    ex = _sample_choices(_random_examples(800, c=8, seed=2), Weights.zeros(), seed=3)
    l2 = 1e-3
    fitted = fit_logit(ex, l2=l2).vector()
    dense = _dense(ex)

    def exact(x: np.ndarray) -> tuple[float, np.ndarray]:
        nll, grad, _ = _reference(x[None, :], ex, np.ones((ex.n, 1)), hessian=False, dense=dense)
        return float(nll[0] / ex.n + 0.5 * l2 * x @ x), grad[0] / ex.n + l2 * x

    other = minimize(exact, np.zeros(N_FEATURES), jac=True, method="L-BFGS-B", tol=1e-12)
    assert fitted == pytest.approx(other.x, abs=5e-3)
    assert exact(fitted)[0] <= other.fun + 1e-7


def test_every_step_lowers_the_loss_and_the_cap_holds() -> None:
    ex = small_examples()
    losses = [-mean_log_likelihood(ex, Weights.zeros())]
    for steps in (1, 2, 3, 8):
        losses.append(-mean_log_likelihood(ex, fit_logit(ex, max_iter=steps, l2=0.0)))
    assert all(later < earlier for earlier, later in itertools.pairwise(losses[:4]))
    assert losses[4] <= losses[3]


def test_a_fit_that_cannot_lower_the_loss_stops_where_it_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # (As at the optimum, where float32 can no longer tell better from worse.)
    ex = _random_examples(80)
    start = Weights.from_vector(np.random.default_rng(8).normal(scale=0.1, size=N_FEATURES))
    passes = 0
    real = training._curvature

    def counting(*args: Any, **kwargs: Any) -> Any:
        nonlocal passes
        passes += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(training, "_curvature", counting)
    monkeypatch.setattr(training, "_loss", lambda theta, *_: np.full(theta.shape[0], np.inf))
    fitted = fit_logit(ex, init=start, max_iter=30)
    assert np.array_equal(fitted.vector(), start.vector())
    assert passes == 1  # it does not keep trying


def test_the_cap_on_steps_is_logged_for_debugging(caplog: pytest.LogCaptureFixture) -> None:
    ex = _random_examples(80)
    with caplog.at_level(logging.DEBUG, logger="ontheclock.prediction.training"):
        fit_logit(ex, max_iter=1)
        assert [r.getMessage() for r in caplog.records] == [
            "logit fit stopped at the cap of 1 Newton steps"
        ]
        caplog.clear()
        fit_logit(ex, max_iter=30)
        assert caplog.records == []


def test_a_flat_or_singular_curvature_still_gives_a_usable_step() -> None:
    g = np.array([1.0, -2.0])
    assert _newton_direction(np.array([[2.0, 0.0], [0.0, 4.0]]), g) == pytest.approx([-0.5, 0.5])
    singular = _newton_direction(np.array([[1.0, 1.0], [1.0, 1.0]]), np.array([1.0, 1.0]))
    assert np.all(np.isfinite(singular))
    assert singular @ np.array([1.0, 1.0]) < 0  # downhill
    for odd in (np.zeros((2, 2)), -np.eye(2), np.full((2, 2), np.nan)):
        step = _newton_direction(odd, g)
        assert np.all(np.isfinite(step))
        assert step @ g < 0
    # Without a penalty the softmax has directions that change nothing (the same amount
    # added to every position's intercept): the fit still ends, at finite weights.
    ex = _sample_choices(_random_examples(300, c=6, seed=6), Weights.zeros(), seed=7)
    fitted = fit_logit(ex, l2=0.0, max_iter=30)
    assert np.all(np.isfinite(fitted.vector()))
    assert mean_log_likelihood(ex, fitted) > mean_log_likelihood(ex, Weights.zeros())


def test_fit_recovers_known_weights() -> None:
    truth = np.zeros(N_FEATURES)
    truth[0] = -1.5  # value
    log_rank = FEATURE_NAMES.index("log_rank")
    truth[log_rank] = -1.0
    truth[FA + 2] = 1.2  # one group feature
    true_weights = Weights.from_vector(truth)
    ex = _sample_choices(_random_examples(12000, c=8, seed=2), true_weights, seed=3)
    found = fit_logit(ex, l2=1e-4)
    fitted = found.vector()
    assert fitted[log_rank] == pytest.approx(-1.0, abs=0.25)
    assert fitted[FA + 2] == pytest.approx(1.2, abs=0.2)
    assert np.abs(fitted - truth)[GROUP_BLOCK].max() < 0.45
    assert np.abs(fitted - truth)[RANK_BLOCK].max() < 0.45
    # A value weight is shared out between the common one and each position's own, and
    # the hinges can stand in for each other, so those are judged by what they say
    # about picks the fit never saw: nearly as much as the truth does.
    fresh = _sample_choices(_random_examples(6000, c=8, seed=8), true_weights, seed=9)
    assert mean_log_likelihood(fresh, found) > mean_log_likelihood(fresh, true_weights) - 0.02
    assert (
        mean_log_likelihood(fresh, true_weights) > mean_log_likelihood(fresh, Weights.zeros()) + 0.3
    )
    assert mean_log_likelihood(ex, found) > mean_log_likelihood(ex, Weights.zeros())


def test_the_fit_learns_that_a_position_or_a_stage_weighs_value_differently() -> None:
    """Managers who chase value everywhere but in one position, and less and less as
    the draft goes on: weights that are the same for every position and stage can't
    say that, and the slope weights can."""
    truth = np.zeros(N_FEATURES)
    truth[FEATURE_NAMES.index("value")] = -1.5
    truth[FEATURE_NAMES.index("value_g2")] = 1.5  # position 2: value means nothing
    truth[FEATURE_NAMES.index("rounds_x_progress")] = 1.0
    true_weights = Weights.from_vector(truth)
    ex = _sample_choices(_random_examples(12000, c=8, seed=11), true_weights, seed=12)
    fresh = _sample_choices(_random_examples(6000, c=8, seed=13), true_weights, seed=14)
    free = np.ones((1, N_FEATURES), dtype=bool)
    free[0, SLOPE_BLOCK] = False
    without = fit_components(ex, [Weights.zeros()], free=free, l2=1e-4)[0]
    assert not without.slope.any()
    found = fit_logit(ex, l2=1e-4)
    best = mean_log_likelihood(fresh, true_weights)
    assert mean_log_likelihood(fresh, found) > best - 0.02
    assert mean_log_likelihood(fresh, without) < best - 0.05
    by_group = found.alt_by_group(0.0)
    value = sorted(by_group[:, 0].tolist())
    assert int(np.argmax(by_group[:, 0])) == 2  # the position that ignores value
    assert value[-1] - value[-2] > 0.5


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
