from __future__ import annotations

import numpy as np
import pytest

from ontheclock.prediction.archetypes import (
    fit_archetypes,
    mixture_log_likelihood,
    unit_log_likelihoods,
    unit_posteriors,
)
from ontheclock.prediction.features import N_FEATURES, Weights
from ontheclock.prediction.models import LogitMixture, autopick_free_mask
from ontheclock.prediction.training import chosen_log_probs, fit_logit, mean_log_likelihood
from tests.prediction_helpers import TEAMS, small_examples, small_prepared, small_world


@pytest.fixture(scope="module")
def choice() -> Weights:
    return fit_logit(small_examples(), max_iter=40)


@pytest.fixture(scope="module")
def fitted(choice: Weights) -> LogitMixture:
    model, _ = fit_archetypes(small_examples(), 2, max_iter=6, init=choice, seed=1)
    return model


def _true_styles() -> list[str]:
    """Style of every unit, in unit order (draft by draft, team by team)."""
    world = small_world()
    style_of = dict(zip(world.managers, world.styles, strict=True))
    styles = []
    for draft, _, _ in small_prepared():
        for slot in range(1, TEAMS + 1):
            manager = draft.team_managers[slot]
            assert manager is not None
            styles.append(style_of[manager])
    return styles


def test_unit_log_likelihoods_sum_each_units_picks() -> None:
    ex = small_examples()
    weights = [Weights.zeros(), Weights.from_vector(np.full(N_FEATURES, 0.01))]
    per_unit = unit_log_likelihoods(ex, weights)
    assert per_unit.shape == (ex.n_units, 2)
    per_pick = chosen_log_probs(ex, weights)
    assert per_unit.sum(axis=0) == pytest.approx(per_pick.sum(axis=0))
    unit0 = per_pick[ex.unit == 0].sum(axis=0)
    assert per_unit[0] == pytest.approx(unit0)


def test_em_improves_the_likelihood_and_stops(choice: Weights) -> None:
    ex = small_examples()
    model, trace = fit_archetypes(ex, 2, max_iter=6, init=choice, seed=1)
    assert trace.iterations == len(trace.log_likelihood) <= 6
    gains = np.diff(trace.log_likelihood)
    assert np.all(gains > -1e-3)  # EM never makes the fit meaningfully worse
    assert trace.log_likelihood[-1] > mean_log_likelihood(ex, choice)
    assert model.name == "archetypes_k2"
    assert len(model.components) == 2
    assert model.autopick is not None
    assert model.shares.sum() == pytest.approx(1.0)
    assert np.all(model.shares > 0)
    assert model.meta["em_iterations"] == trace.iterations


def test_em_stops_early_when_the_gain_is_small(choice: Weights) -> None:
    _, trace = fit_archetypes(
        small_examples(), 1, autopick=False, max_iter=10, tol=10.0, init=choice
    )
    assert trace.converged
    assert trace.iterations == 2


def test_autopick_only_learns_its_free_weights(fitted: LogitMixture) -> None:
    assert fitted.autopick is not None
    frozen = ~autopick_free_mask()
    assert not fitted.autopick.vector()[frozen].any()
    assert fitted.autopick.rank[0] < 0  # still prefers the best-ranked players


def test_posteriors_find_the_autopick_drafters(fitted: LogitMixture) -> None:
    """Synthetic autopick teams take the best listed player every time; the model should
    give them a much higher autopick probability than everyone else."""
    post = unit_posteriors(small_examples(), fitted)
    assert post.shape == (small_examples().n_units, 3)
    assert post.sum(axis=1) == pytest.approx(np.ones(len(post)))
    is_auto = np.array([style == "autopick" for style in _true_styles()])
    assert 5 <= is_auto.sum() < len(is_auto)
    assert post[is_auto, -1].mean() > 0.6
    assert post[~is_auto, -1].mean() < 0.15


def test_marginal_likelihood_beats_the_single_model(choice: Weights, fitted: LogitMixture) -> None:
    ex = small_examples()
    single = LogitMixture.single(choice)
    assert mixture_log_likelihood(ex, single) == pytest.approx(mean_log_likelihood(ex, choice))
    assert mixture_log_likelihood(ex, fitted) > mixture_log_likelihood(ex, single)


def test_works_without_autopick_and_without_a_starting_model() -> None:
    model, trace = fit_archetypes(small_examples(), 2, autopick=False, max_iter=2, seed=0)
    assert model.autopick is None
    assert model.n_components == 2
    assert trace.iterations == 2
    assert not np.array_equal(model.components[0].vector(), model.components[1].vector())


def test_same_seed_same_model(choice: Weights) -> None:
    a, _ = fit_archetypes(small_examples(), 2, max_iter=2, init=choice, seed=4)
    b, _ = fit_archetypes(small_examples(), 2, max_iter=2, init=choice, seed=4)
    assert np.array_equal(a.log_prior, b.log_prior)
    assert np.array_equal(a.components[0].vector(), b.components[0].vector())


def test_more_styles_than_units_does_not_crash() -> None:
    ex = small_examples().subset(small_examples().unit < 2)
    model, _ = fit_archetypes(ex, 3, autopick=False, max_iter=1)
    assert model.n_components == 3


def test_bad_arguments_are_rejected() -> None:
    with pytest.raises(ValueError, match="k must"):
        fit_archetypes(small_examples(), 0)
    with pytest.raises(ValueError, match="max_iter"):
        fit_archetypes(small_examples(), 2, max_iter=0)
