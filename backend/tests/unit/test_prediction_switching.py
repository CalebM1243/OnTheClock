"""Autopick that switches on and off pick by pick: the present/away chain, its fit, and
its use by the model, the simulation, the live predictor and the evaluation."""

from __future__ import annotations

import math

import numpy as np
import pytest
from numpy.typing import NDArray

from ontheclock.prediction.features import FEATURE_NAMES, N_FEATURES, Weights, logsumexp
from ontheclock.prediction.models import LogitMixture
from ontheclock.prediction.simulate import simulate_availability
from ontheclock.prediction.state import BatchState
from ontheclock.prediction.switching import (
    ACCOUNT,
    FIXED,
    MAX_SURPRISE,
    MIN_FLAGGED,
    NO_ACCOUNT,
    UNSEEN,
    Sequences,
    Switching,
    away_probability,
    fit_switching,
    flags_of,
    forward,
    never_probability,
    start,
    step,
    weights,
)
from tests.prediction_helpers import follower, make_spec, make_universe

Array = NDArray[np.float64]

ONE_STYLE = np.log(np.array([0.8, 0.2]))
"""One learned style and autopick: 80% have the style, 20% are never there."""
THREE_WAYS = np.log(np.array([0.7, 0.2, 0.1]))
"""A belief with one style: present 70%, away 20%, never there 10%."""


def flag(value: int) -> NDArray[np.int64]:
    return np.asarray(value, dtype=np.int64)


# ------------------------------------------------------------------ the rates


@pytest.mark.parametrize(
    "bad",
    [
        {"leave": -0.1, "back": 0.2},
        {"leave": 1.0, "back": 0.2},
        {"leave": 0.1, "back": 1.0},
        {"leave": 0.1, "back": 0.2, "away_at_start": 1.0},
        {"leave": 0.1, "back": 0.2, "no_account_never": 0.0},
        {"leave": 0.1, "back": 0.2, "no_account_away": 0.0},
        {"leave": 0.1, "back": 0.2, "no_account_present": 1.0},
    ],
)
def test_rates_out_of_range_are_refused(bad: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="must be"):
        Switching(**bad)


def test_rates_are_stored_and_read_back() -> None:
    rates = Switching(
        0.05,
        0.2,
        away_at_start=0.03,
        no_account_never=0.9,
        no_account_away=0.3,
        no_account_present=0.02,
    )
    assert Switching.from_dict(rates.to_dict()) == rates
    assert Switching.from_dict({"leave": 0.05, "back": 0.2}) == Switching(0.05, 0.2)
    assert rates.uses_flags
    assert not Switching(0.05, 0.2).uses_flags
    assert not FIXED.uses_flags


# ------------------------------------------------------------------- one step


def test_the_starting_belief_splits_each_style_into_present_and_away() -> None:
    prior = np.log(np.array([0.5, 0.3, 0.2]))
    belief = start(prior + 3.0, Switching(0.1, 0.2, away_at_start=0.25))
    # Present with each style, away with each style, never there.
    np.testing.assert_allclose(np.exp(belief), [0.375, 0.225, 0.125, 0.075, 0.2])
    assert never_probability(belief) == pytest.approx(0.2)
    assert away_probability(belief) == pytest.approx(0.4)  # away or never there
    np.testing.assert_allclose(np.exp(weights(belief)), [0.375, 0.225, 0.4])
    # Nobody away at the start unless the rates say so.
    np.testing.assert_allclose(np.exp(start(prior)), [0.5, 0.3, 0.0, 0.0, 0.2])
    # A batch, one manager a row, each on its own scale.
    other = np.log(np.array([0.2, 0.2, 0.6]))
    rows = start(np.stack([prior + 3.0, other - 1.0]))
    np.testing.assert_allclose(np.exp(rows[0]), [0.5, 0.3, 0.0, 0.0, 0.2])
    np.testing.assert_allclose(np.exp(rows[1]), [0.2, 0.2, 0.0, 0.0, 0.6])


def test_one_pick_by_hand() -> None:
    """Present 70%, away 20%, never there 10%. The pick was 10% likely by his style and
    60% by autopick, so it was 0.07 + 0.12 + 0.06 = 25% likely, and after it he is
    present 28%, away 48%, never there 24%. Then one in ten present managers leaves and
    one in four away ones returns: present 0.28 x 0.9 + 0.48 x 0.25 = 0.372, away
    0.28 x 0.1 + 0.48 x 0.75 = 0.388. Never there stays 0.24."""
    rates = Switching(leave=0.1, back=0.25)
    following, seen = step(THREE_WAYS, np.log(np.array([0.1, 0.6])), rates)
    assert math.exp(float(seen)) == pytest.approx(0.25)
    np.testing.assert_allclose(np.exp(following), [0.372, 0.388, 0.24])
    assert away_probability(following) == pytest.approx(0.628)
    assert never_probability(following) == pytest.approx(0.24)


def test_with_no_switching_it_is_the_fixed_style_update() -> None:
    rng = np.random.default_rng(3)
    prior = np.log(np.array([0.4, 0.35, 0.25]))
    model = LogitMixture(
        components=[Weights.zeros(), Weights.zeros()],
        log_prior=prior,
        autopick=Weights.zeros(),
    )
    fixed = model.start()
    belief = start(prior)
    for _ in range(6):
        evidence = np.log(rng.dirichlet(np.ones(5), size=3)[:, 0])
        fixed = model.update(fixed, evidence)
        belief, _ = step(belief, evidence, FIXED)
        np.testing.assert_allclose(weights(belief), fixed, atol=1e-12)


def test_a_pick_without_an_account_counts_by_its_fitted_odds() -> None:
    """Every case explains the pick equally, so only the flag speaks. No account is 90%
    likely for one who is never there, 30% away and 2% present: the three cases weigh
    0.1 x 0.9, 0.2 x 0.3 and 0.7 x 0.02, so never there goes from 10% to 0.09 / 0.164.
    An account weighs them 0.01, 0.14 and 0.686."""
    rates = Switching(
        leave=0.0, back=0.0, no_account_never=0.9, no_account_away=0.3, no_account_present=0.02
    )
    same = np.log(np.array([0.3, 0.3]))
    none, _ = step(THREE_WAYS, same, rates, flag(NO_ACCOUNT))
    assert never_probability(none) == pytest.approx(0.09 / 0.164)
    assert away_probability(none) == pytest.approx(0.15 / 0.164)
    account, _ = step(THREE_WAYS, same, rates, flag(ACCOUNT))
    assert never_probability(account) == pytest.approx(0.01 / 0.836)
    assert away_probability(account) == pytest.approx(0.15 / 0.836)
    for unseen in (flag(UNSEEN), None):
        untold, _ = step(THREE_WAYS, same, rates, unseen)
        assert away_probability(untold) == pytest.approx(0.3)
    # Equal odds: the flag says nothing.
    plain, _ = step(THREE_WAYS, same, Switching(0.0, 0.0), flag(NO_ACCOUNT))
    assert away_probability(plain) == pytest.approx(0.3)


def test_a_pick_nothing_explains_leaves_a_usable_belief() -> None:
    following, seen = step(THREE_WAYS, np.array([-np.inf, -np.inf]), Switching(0.1, 0.2))
    assert float(seen) == pytest.approx(-MAX_SURPRISE)
    assert np.all(np.isfinite(following))
    # No information in the pick: only the chain moved.
    np.testing.assert_allclose(np.exp(following), [0.67, 0.23, 0.1])


def test_a_manager_who_walks_away_is_caught_and_one_who_returns_is_seen_at_once() -> None:
    """Six picks by hand (his style explains them ten times better), then picks straight
    off the list. With one style per draft the six hand picks have ruled autopick out
    and three list picks don't bring it back; with switching they do. One clear hand
    pick then brings him back."""
    rates = Switching(leave=0.05, back=0.2)
    by_hand = np.log(np.array([0.20, 0.02]))
    off_the_list = np.log(np.array([0.15, 0.60]))
    model = LogitMixture(
        components=[Weights.zeros()], log_prior=ONE_STYLE, autopick=Weights.zeros()
    )
    fixed = model.start()
    belief = start(ONE_STYLE, rates)
    for _ in range(6):
        fixed = model.update(fixed, by_hand)
        belief, _ = step(belief, by_hand, rates)
    assert away_probability(belief) < 0.1
    for _ in range(3):
        fixed = model.update(fixed, off_the_list)
        belief, _ = step(belief, off_the_list, rates)
    assert math.exp(fixed[-1]) < 0.001
    assert away_probability(belief) > 0.5
    # He stepped out: nobody thinks the seat was empty all along.
    assert never_probability(belief) < 0.001
    belief, _ = step(belief, np.log(np.array([0.10, 0.001])), rates)
    assert away_probability(belief) < 0.1


def test_a_late_arrival_is_not_taken_for_an_empty_seat_for_long() -> None:
    """Five picks off the list, then he shows up and makes two by hand. With one style
    per draft the seat still looks empty (five list picks outweigh two hand picks);
    with a few late arrivals allowed for, the two hand picks show he is here."""
    by_hand = np.log(np.array([0.10, 0.004]))
    off_the_list = np.log(np.array([0.05, 0.60]))

    def after(rates: Switching) -> float:
        belief = start(ONE_STYLE, rates)
        for evidence in (*[off_the_list] * 5, by_hand, by_hand):
            belief, _ = step(belief, evidence, rates)
        return away_probability(belief)

    assert after(FIXED) > 0.9
    assert after(Switching(leave=0.02, back=0.2, away_at_start=0.05)) < 0.2


# ------------------------------------------------------------- whole drafts


def test_sequences_keep_each_units_picks_in_order() -> None:
    unit = np.array([1, 0, 1, 1, 0], dtype=np.int64)
    sequences = Sequences.of(unit, 2)
    assert sequences.order.tolist() == [1, 4, 0, 2, 3]
    assert sequences.unit.tolist() == [0, 0, 1, 1, 1]
    assert sequences.position.tolist() == [0, 1, 0, 1, 2]


def made_up_drafts(
    units: int,
    *,
    picks: int = 12,
    styles: int = 2,
    leave: float = 0.08,
    back: float = 0.2,
    away_at_start: float = 0.1,
    never: float = 0.15,
    no_account: tuple[float, float, float] = (0.9, 0.3, 0.02),
    seed: int = 0,
) -> tuple[Array, NDArray[np.int64], NDArray[np.bool_], Array]:
    """Managers who really switch: (log-probability of each pick under each style and
    autopick, unit of each pick, whether it has an account, the prior). Every pick is
    one of 20 players; a style likes its own random few, autopick the top of the list.
    ``no_account``: the chance a pick has none when the manager is never there, away,
    present."""
    rng = np.random.default_rng(seed)
    rows, unit, known = [], [], []
    for u in range(units):
        style = int(rng.integers(styles))
        empty = bool(rng.random() < never)
        away = bool(rng.random() < away_at_start)
        for _ in range(picks):
            logits = rng.normal(size=(styles + 1, 20)) * 1.5
            logits[styles] = -1.2 * np.arange(20)
            p = np.exp(logits - logsumexp(logits, axis=1, keepdims=True))
            taken = int(rng.choice(20, p=p[styles if empty or away else style]))
            rows.append(np.log(p[:, taken]))
            unit.append(u)
            known.append(rng.random() >= no_account[0 if empty else 1 if away else 2])
            away = bool(rng.random() >= back) if away else bool(rng.random() < leave)
    prior = np.log(np.array([(1 - never) / styles] * styles + [never]))
    return np.array(rows), np.array(unit, dtype=np.int64), np.array(known), prior


def test_the_forward_pass_is_the_steps_one_after_another() -> None:
    log_probs, unit, known, prior = made_up_drafts(5, picks=4, seed=2)
    # Shuffle the units' picks among each other, keeping each unit's own order.
    order = np.argsort(np.arange(len(unit)) % 4, kind="stable")
    log_probs, unit, known = log_probs[order], unit[order], known[order]
    rates = Switching(
        0.1,
        0.3,
        away_at_start=0.2,
        no_account_never=0.8,
        no_account_away=0.6,
        no_account_present=0.05,
    )
    flags = flags_of(known)
    assert flags is not None
    result = forward(log_probs, Sequences.of(unit, 5), prior, rates, flags)
    total = 0.0
    for u in range(5):
        belief = start(prior, rates)
        for row in np.flatnonzero(unit == u):
            mix = weights(belief)
            assert result.pick_log_prob[row] == pytest.approx(
                float(logsumexp(mix + log_probs[row]))
            )
            assert result.away_before[row] == pytest.approx(away_probability(belief))
            belief, seen = step(belief, log_probs[row], rates, flags[row])
            total += float(seen)
    assert result.seen_log_likelihood == pytest.approx(total)


def test_with_no_switching_the_forward_pass_is_the_mixture_likelihood() -> None:
    log_probs, unit, _, prior = made_up_drafts(40, seed=4)
    result = forward(log_probs, Sequences.of(unit, 40), prior, FIXED)
    per_unit = np.stack(
        [np.bincount(unit, weights=log_probs[:, j], minlength=40) for j in range(3)], axis=1
    )
    marginal = float(logsumexp(per_unit + prior[None, :], axis=1).sum())
    assert float(result.pick_log_prob.sum()) == pytest.approx(marginal)
    assert result.seen_log_likelihood == pytest.approx(marginal)


def test_no_picks_is_not_an_error() -> None:
    empty = forward(
        np.zeros((0, 3)), Sequences.of(np.zeros(0, dtype=np.int64), 0), ONE_STYLE, FIXED
    )
    assert empty.pick_log_prob.shape == (0,)
    assert empty.seen_log_likelihood == 0.0
    assert flags_of(None) is None


# ---------------------------------------------------------------------- the fit


@pytest.mark.timeout(90)
def test_the_fit_finds_the_rates_the_drafts_were_made_with() -> None:
    log_probs, unit, known, prior = made_up_drafts(2000)
    sequences = Sequences.of(unit, 2000)
    fit = fit_switching(log_probs, sequences, prior, flags_of(known))
    rates = fit.switching
    assert fit.converged
    assert rates.leave == pytest.approx(0.08, abs=0.02)
    assert rates.back == pytest.approx(0.2, abs=0.05)
    assert rates.away_at_start == pytest.approx(0.1, abs=0.04)
    assert rates.no_account_never == pytest.approx(0.9, abs=0.05)
    assert rates.no_account_away == pytest.approx(0.3, abs=0.08)
    assert rates.no_account_present == pytest.approx(0.02, abs=0.015)
    assert fit.flagged == int((~known).sum()) >= MIN_FLAGGED
    # On drafts it has not seen, it predicts the picks better than one style per
    # draft, and the flags add to that.
    fresh, fresh_unit, fresh_known, _ = made_up_drafts(400, seed=9)
    seq = Sequences.of(fresh_unit, 400)

    def score(switching: Switching, flags: NDArray[np.int64] | None) -> float:
        return float(forward(fresh, seq, prior, switching, flags).pick_log_prob.mean())

    fixed, hidden = score(FIXED, None), score(rates, None)
    shown = score(rates, flags_of(fresh_known))
    assert fixed + 0.1 < hidden < shown
    # Judged before each pick: the platform far more often makes a pick without an
    # account.
    flags = flags_of(fresh_known)
    assert flags is not None
    away = forward(fresh, seq, prior, rates, flags).away_before
    assert away[~fresh_known].mean() > away[fresh_known].mean() + 0.2


@pytest.mark.timeout(60)
def test_flags_are_left_out_when_too_few_picks_lack_an_account() -> None:
    log_probs, unit, known, prior = made_up_drafts(300, no_account=(0.0, 0.0, 0.0))
    known[: MIN_FLAGGED - 1] = False
    sequences = Sequences.of(unit, 300)
    fit = fit_switching(log_probs, sequences, prior, flags_of(known))
    assert fit.flagged == MIN_FLAGGED - 1
    assert not fit.switching.uses_flags
    untold = fit_switching(log_probs, sequences, prior)
    assert untold.flagged == 0
    assert untold.switching == fit.switching  # the same search without the flags
    assert untold.switching.leave == pytest.approx(0.08, abs=0.04)


@pytest.mark.timeout(60)
def test_drafts_where_nobody_switches_get_rates_near_zero() -> None:
    log_probs, unit, _, prior = made_up_drafts(600, leave=0.0, back=0.0, away_at_start=0.0)
    fit = fit_switching(log_probs, Sequences.of(unit, 600), prior)
    assert fit.switching.leave < 0.01
    assert fit.switching.away_at_start < 0.01


# -------------------------------------------------------------------- the model


def switching_model(rates: Switching, **kwargs: object) -> LogitMixture:
    """One learned style that takes the worst player left, and an autopick that takes
    the best."""
    return LogitMixture(
        components=[follower(-400.0).components[0]],
        log_prior=ONE_STYLE,
        autopick=follower(400.0).components[0],
        switching=rates,
        **kwargs,  # type: ignore[arg-type]
    )


def test_the_model_carries_its_rates_and_old_files_have_none() -> None:
    rates = Switching(0.05, 0.2, away_at_start=0.03, no_account_never=0.9)
    model = switching_model(rates)
    stored = model.to_dict()
    assert stored["switching"] == rates.to_dict()
    assert LogitMixture.from_dict(stored).switching == rates
    del stored["switching"]  # a file written before switching existed
    assert LogitMixture.from_dict(stored).switching is None
    with pytest.raises(ValueError, match="autopick"):
        LogitMixture(components=[Weights.zeros()], log_prior=np.zeros(1), switching=rates)


def test_the_models_belief_follows_its_rates() -> None:
    rates = Switching(leave=0.1, back=0.25, no_account_never=0.9, no_account_present=0.02)
    model = switching_model(rates)
    belief = model.start()
    assert belief.shape == (3,)  # present, away, never there
    np.testing.assert_allclose(np.exp(model.weights(belief)), [0.8, 0.2])
    np.testing.assert_allclose(np.exp(model.weights(model.start(np.log([1.0, 3.0])))), [0.25, 0.75])
    with pytest.raises(ValueError, match="entries"):
        model.start(np.zeros(3))
    evidence = np.log(np.array([0.1, 0.6]))
    plain, _ = step(belief, evidence, rates)
    np.testing.assert_allclose(model.update(belief, evidence), plain)
    for known, value in ((True, ACCOUNT), (False, NO_ACCOUNT)):
        expected, _ = step(belief, evidence, rates, flag(value))
        np.testing.assert_allclose(model.update(belief, evidence, account_known=known), expected)
    # A model without rates ignores the flag.
    fixed = LogitMixture(
        components=[Weights.zeros()], log_prior=ONE_STYLE, autopick=Weights.zeros()
    )
    np.testing.assert_allclose(
        fixed.update(fixed.start(), evidence, account_known=False),
        fixed.update(fixed.start(), evidence),
    )


def test_pick_odds_mix_the_styles_by_the_belief() -> None:
    universe = make_universe(12)
    state = BatchState(make_spec(teams=2, rounds=4), universe_size=12)
    model = switching_model(Switching(0.1, 0.25))
    by_default = np.exp(model.log_probs(universe, state, 0, 1))
    assert by_default.sum() == pytest.approx(1.0)
    assert by_default[0] == pytest.approx(0.2)  # away: the best player
    assert by_default[-1] == pytest.approx(0.8)  # present: the worst
    surely_away = model.start(np.log([1e-9, 1.0]))  # an empty seat
    assert np.exp(model.log_probs(universe, state, 0, 1, surely_away))[0] == pytest.approx(1.0)


# --------------------------------------------------------------- the simulation


def _two_picks(
    rates: Switching, present: float, away: float, never: float = 0.0
) -> tuple[float, float, float]:
    """Team 0 makes two picks in a row, starting present, away or never there with the
    given chances; shares of runs in which it took (the best player first, the best one
    left second, the best both times)."""
    universe = make_universe(10)
    state = BatchState(make_spec(teams=2, rounds=5), universe_size=10)
    model = switching_model(rates)
    belief = np.log(np.maximum([present, away, never], 1e-300))
    result = simulate_availability(
        model,
        universe,
        state,
        [(0, 1), (0, 4)],
        runs=4000,
        rng=np.random.default_rng(1),
        log_posteriors={0: belief},
        count_picks=2,
    )
    assert result.picked is not None
    first, second = result.picked
    # The best left at the second pick is p001 after p000 went, else still p000.
    return float(first[0]), float(second[0] + second[1]), float(second[1])


def test_a_simulated_manager_who_is_away_stays_away_by_the_rates() -> None:
    # Away and never back: the best player at both picks.
    first, second, both = _two_picks(Switching(leave=0.0, back=0.0), 0.0, 1.0)
    assert (first, second, both) == (1.0, 1.0, 1.0)
    # Away and all but sure to be back for the second pick.
    first, second, _ = _two_picks(Switching(leave=0.0, back=0.99), 0.0, 1.0)
    assert first == 1.0
    assert second < 0.03
    # Never there: no rate of coming back fills an empty seat.
    first, second, both = _two_picks(Switching(leave=0.0, back=0.99), 0.0, 0.0, 1.0)
    assert (first, second, both) == (1.0, 1.0, 1.0)
    # Present and all but sure to leave before the second.
    first, second, _ = _two_picks(Switching(leave=0.99, back=0.0), 1.0, 0.0)
    assert first == 0.0
    assert second > 0.97
    # Half the runs start away, and each state mostly lasts: the two picks agree.
    first, second, both = _two_picks(Switching(leave=0.1, back=0.1), 0.5, 0.5)
    assert first == pytest.approx(0.5, abs=0.03)
    assert second == pytest.approx(0.5, abs=0.03)
    assert both == pytest.approx(0.45, abs=0.03)  # 0.5 x 0.9


def test_the_simulation_checks_the_shape_of_a_belief() -> None:
    universe = make_universe(10)
    state = BatchState(make_spec(teams=2, rounds=5), universe_size=10)
    model = switching_model(Switching(0.1, 0.2))
    with pytest.raises(ValueError, match="archetype probabilities"):
        simulate_availability(
            model, universe, state, [(0, 1)], runs=5, log_posteriors={0: np.zeros(2)}
        )
    # A team without a belief of its own starts from the population's.
    result = simulate_availability(
        model, universe, state, [(0, 1)], runs=2000, rng=np.random.default_rng(2)
    )
    assert 1.0 - float(result.p_available[0]) == pytest.approx(0.2, abs=0.03)


def test_rates_do_not_change_what_a_model_without_them_simulates() -> None:
    universe = make_universe(24)
    state = BatchState(make_spec(teams=3, rounds=4), universe_size=24)
    theta = np.zeros(N_FEATURES)
    theta[FEATURE_NAMES.index("log_rank")] = -1.5
    plain = LogitMixture(
        components=[Weights.from_vector(theta)],
        log_prior=ONE_STYLE,
        autopick=follower(3.0).components[0],
    )
    never = LogitMixture(
        components=plain.components,
        log_prior=ONE_STYLE,
        autopick=plain.autopick,
        switching=FIXED,
    )
    upcoming = [(0, 1), (1, 2), (2, 3), (2, 4), (1, 5), (0, 6)]
    a = simulate_availability(
        plain, universe, state, upcoming, runs=6000, rng=np.random.default_rng(8)
    )
    b = simulate_availability(
        never, universe, state, upcoming, runs=6000, rng=np.random.default_rng(9)
    )
    np.testing.assert_allclose(a.p_available, b.p_available, atol=0.03)


@pytest.mark.timeout(60)
def test_flags_are_used_from_the_fewest_picks_that_count() -> None:
    log_probs, unit, known, prior = made_up_drafts(40, no_account=(0.0, 0.0, 0.0))
    known[:] = True
    known[:MIN_FLAGGED] = False
    fit = fit_switching(log_probs, Sequences.of(unit, 40), prior, flags_of(known))
    assert fit.flagged == MIN_FLAGGED
    assert fit.switching.uses_flags
