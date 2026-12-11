"""Position limits as hard rules: a team that holds as many players of a position as
the draft room allows is given no chance of taking another, by any model, in a single
prediction, in a simulation and in training alike."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from ontheclock import cli
from ontheclock.domain.enums import Position
from ontheclock.prediction.corpus import write_drafts
from ontheclock.prediction.dataset import position_limit_status, spec_for
from ontheclock.prediction.features import N_FEATURES, Weights
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, PickModel, autopick_init
from ontheclock.prediction.simulate import simulate_availability
from ontheclock.prediction.state import NO_LIMIT, BatchState, limits_array, limits_kept
from ontheclock.prediction.training import build_examples, chosen_log_probs, replay
from ontheclock.prediction.universe import OTHER, G, Universe
from tests.prediction_helpers import (
    POSITION_CYCLE,
    follower,
    make_draft,
    make_spec,
    make_universe,
    small_prepared,
)

QB, RB, WR, TE, K = 0, 1, 2, 3, 4
ONE_QB = {Position.QB: 1}


def _weights(seed: int, scale: float = 0.5) -> Weights:
    return Weights.from_vector(np.random.default_rng(seed).normal(scale=scale, size=N_FEATURES))


MODELS: list[PickModel] = [
    AdpNoiseModel(scale=1.5),
    LogitMixture.single(_weights(0)),
    LogitMixture(
        components=[_weights(1), _weights(2)],
        log_prior=np.log([0.3, 0.5, 0.2]),
        autopick=autopick_init(),
    ),
]
IDS = ["baseline", "choice", "archetypes"]


def _with_a_quarterback(limits: dict[Position, int] | None, size: int = 30) -> BatchState:
    """Four teams; team 0 has taken the quarterback p002 with the first pick."""
    state = BatchState(make_spec(teams=4, rounds=6, position_limits=limits), universe_size=size)
    state.apply(0, 2, QB)
    return state


# ---------------------------------------------------------------------- the limits


def test_limits_are_kept_per_position_group() -> None:
    spec = make_spec(position_limits={Position.QB: 2, Position.K: 1})
    assert spec.limits is not None
    assert spec.limits.tolist() == [2, NO_LIMIT, NO_LIMIT, NO_LIMIT, 1, NO_LIMIT, NO_LIMIT]
    assert spec.position_limits == {Position.QB: 2, Position.K: 1}


def test_a_draft_without_limits_has_none() -> None:
    for spec in (make_spec(), make_spec(position_limits={}), make_spec(position_limits=None)):
        assert spec.limits is None
        assert spec.position_limits == {}


def test_limits_on_defensive_positions_are_left_out() -> None:
    # They share one group with every unknown player, so they can't be told apart.
    assert limits_array({Position.LB: 2, Position.DB: 4}) is None
    mixed = limits_array({Position.LB: 2, Position.TE: 3})
    assert mixed is not None
    assert (mixed[TE], mixed[OTHER]) == (3, NO_LIMIT)


def test_a_limit_below_one_is_refused() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        limits_array({Position.RB: 0})


def test_a_limit_the_draft_has_broken_is_dropped_and_the_rest_stay() -> None:
    limits = limits_array({Position.QB: 1, Position.TE: 2})
    assert limits is not None
    counts = np.zeros((3, G), dtype=np.int64)
    counts[1, QB], counts[2, TE] = 1, 2
    assert limits_kept(limits, counts) is limits  # at a limit is not over it
    counts[0, QB] = 2
    kept = limits_kept(limits, counts)
    assert kept is not None
    assert (kept[QB], kept[TE]) == (NO_LIMIT, 2)
    assert limits[QB] == 1  # the original is not changed
    counts[0, TE] = 3
    assert limits_kept(limits, counts) is None
    assert limits_kept(None, counts) is None


# ------------------------------------------------------------- who a team may take


def test_without_a_full_team_everyone_available_is_open() -> None:
    universe = make_universe(12)
    free = BatchState(make_spec(), universe_size=12)
    assert free.open_to(0, universe.group) is free.available
    limited = _with_a_quarterback({Position.QB: 2}, size=12)
    assert limited.open_to(0, universe.group) is limited.available  # one of two
    assert limited.open_to(1, universe.group) is limited.available


def test_a_full_team_is_closed_to_that_position_and_nobody_else_is() -> None:
    universe = make_universe(12)  # quarterbacks: p002 and p008
    state = _with_a_quarterback(ONE_QB, size=12).copy(runs=3)
    mine = state.open_to(0, universe.group)
    assert mine.shape == (3, 12)
    assert not mine[:, universe.group == QB].any()
    assert mine[:, universe.group != QB].all()
    assert state.open_to(1, universe.group) is state.available
    assert state.available[0].sum() == 11  # asking changes nothing
    # Ranks among what the team may take skip the quarterback still on the board.
    assert state.ranks()[0, 9] == 9
    assert state.ranks(mine)[0, 9] == 8
    assert state.ranks(mine)[0, :2].tolist() == [1, 2]


def test_kept_players_do_not_count_towards_a_limit() -> None:
    # Whether a platform counts keepers is not verified, and closing a position to a
    # team that may still draft there is the worse mistake.
    universe = make_universe(12)
    state = BatchState(make_spec(position_limits=ONE_QB), universe_size=12)
    state.seed_roster(1, 8, QB)
    assert state.counts[0, 1, QB] == state.kept[0, 1, QB] == 1
    assert state.open_to(1, universe.group) is state.available  # may still draft one
    state.apply(1, 2, QB)
    assert state.counts[0, 1, QB] == 2
    assert not state.open_to(1, universe.group)[0, universe.group == QB].any()
    copy = state.copy(runs=3)
    assert copy.kept.shape == (3, 4, G)
    assert copy.kept[:, 1, QB].tolist() == [1, 1, 1]


def test_a_team_the_limits_leave_nobody_for_may_take_anyone() -> None:
    universe = Universe.build(
        ["a", "b", "c", "d"],
        ["A", "B", "C", "D"],
        [Position.QB, Position.QB, Position.RB, Position.RB],
        [1.0, 2.0, 3.0, 4.0],
        [1.0] * 4,
    )
    spec = make_spec(teams=2, rounds=4, position_limits={Position.QB: 1, Position.RB: 1})
    state = BatchState(spec, universe_size=4, runs=2)
    state.apply(0, 0, QB)
    # Run 0: team 0 now takes a running back and is full at both. Run 1: a second
    # quarterback (as an observed pick may be), so only running backs are open.
    state.apply(0, np.array([2, 1]), np.array([RB, QB]))
    assert state.open_to(0, universe.group).tolist() == [
        [False, True, False, True],
        [False, False, True, True],
    ]


# ------------------------------------------------------------------------- models


@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_no_model_gives_a_full_team_a_chance_at_that_position(model: PickModel) -> None:
    universe = make_universe(30)
    state = _with_a_quarterback(ONE_QB)
    quarterbacks = universe.group == QB
    mine = model.log_probs(universe, state, 0, 8)
    assert np.all(np.isneginf(mine[quarterbacks]))
    assert np.exp(mine).sum() == pytest.approx(1.0)
    assert np.all(np.isfinite(mine[~quarterbacks]))
    theirs = model.log_probs(universe, state, 1, 2)
    assert np.all(np.isfinite(theirs[[8, 14, 20, 26]]))  # the quarterbacks left
    assert np.isneginf(theirs[2])  # the one who is gone
    assert np.exp(theirs).sum() == pytest.approx(1.0)


@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_a_limit_nobody_has_reached_changes_nothing(model: PickModel) -> None:
    universe = make_universe(30)
    free, limited = _with_a_quarterback(None), _with_a_quarterback({Position.QB: 2})
    for team, pick_no in ((0, 8), (1, 2)):
        assert np.array_equal(
            model.log_probs(universe, limited, team, pick_no),
            model.log_probs(universe, free, team, pick_no),
        )


@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_a_closed_position_is_as_good_as_off_the_board_for_that_team(model: PickModel) -> None:
    """For a team full at quarterback, the chances of everyone else are what they would
    be if no quarterback were left: the best player the team may take is its number
    one, whatever sits above him on the board."""
    universe = make_universe(30)
    closed = _with_a_quarterback(ONE_QB)
    gone = _with_a_quarterback(None)
    gone.available[:, universe.group == QB] = False
    assert model.log_probs(universe, closed, 0, 8) == pytest.approx(
        model.log_probs(universe, gone, 0, 8)
    )


def test_a_pick_past_a_limit_still_updates_a_managers_styles_without_breaking() -> None:
    # An observed pick that the limits call impossible carries no information: the
    # probabilities stay finite and unchanged.
    model = MODELS[2]
    assert isinstance(model, LogitMixture)
    universe = make_universe(30)
    state = _with_a_quarterback(ONE_QB)
    per_style = model.component_log_probs(universe, state, 0, 8)[:, 0, 8]
    assert np.all(np.isneginf(per_style))
    after = model.update(model.log_prior, per_style)
    assert after == pytest.approx(model.log_prior)


# --------------------------------------------------------------------- simulation


def _quarterbacks_on_top(limits: dict[Position, int] | None) -> tuple[Universe, BatchState]:
    """The best players left are quarterbacks (p008, then p014 after five others)."""
    universe = make_universe(30)
    state = _with_a_quarterback(limits)
    state.available[:, :8] = False
    return universe, state


@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_a_full_team_takes_no_more_of_that_position_in_any_run(model: PickModel) -> None:
    universe, state = _quarterbacks_on_top(ONE_QB)
    quarterbacks = np.flatnonzero((universe.group == QB) & state.available[0])
    result = simulate_availability(
        model, universe, state, [(0, 8), (0, 9)], runs=3000, rng=np.random.default_rng(0)
    )
    assert np.all(result.p_available[quarterbacks] == 1.0)
    assert result.p_available.sum() == pytest.approx(state.available[0].sum() - 2)


@pytest.mark.parametrize("model", [AdpNoiseModel(scale=1.5), follower(3.0)], ids=["baseline", "f"])
def test_without_the_limit_the_same_team_would_have(model: PickModel) -> None:
    universe, state = _quarterbacks_on_top(None)
    result = simulate_availability(
        model, universe, state, [(0, 8), (0, 9)], runs=3000, rng=np.random.default_rng(0)
    )
    assert result.p_available[8] < 0.75  # the best player left goes in many runs


def _three_quarterbacks_first(limits: dict[Position, int] | None) -> tuple[Universe, BatchState]:
    """The three best players left are quarterbacks (p008, p014, p020)."""
    universe, state = _quarterbacks_on_top(limits)
    state.available[:, (universe.group != QB) & (np.arange(universe.size) < 21)] = False
    return universe, state


@pytest.mark.parametrize("model", MODELS, ids=IDS)
def test_a_limit_reached_during_a_simulation_holds_from_then_on(model: PickModel) -> None:
    # Team 1 has no quarterback yet and picks three times: in every run it can take
    # one, and then no more.
    picks = [(1, 2), (1, 7), (1, 10)]
    universe, state = _three_quarterbacks_first(ONE_QB)
    quarterbacks = np.flatnonzero((universe.group == QB) & state.available[0])
    result = simulate_availability(
        model, universe, state, picks, runs=3000, rng=np.random.default_rng(1)
    )
    assert float((1 - result.p_available[quarterbacks]).sum()) <= 1.0 + 1e-9
    assert result.p_available.sum() == pytest.approx(state.available[0].sum() - 3)


def test_without_the_limit_a_team_keeps_taking_the_position() -> None:
    picks = [(1, 2), (1, 7), (1, 10)]
    universe, state = _three_quarterbacks_first(None)
    quarterbacks = np.flatnonzero((universe.group == QB) & state.available[0])
    free = simulate_availability(
        follower(3.0), universe, state, picks, runs=3000, rng=np.random.default_rng(1)
    )
    assert float((1 - free.p_available[quarterbacks]).sum()) > 2.0
    limited_universe, limited = _three_quarterbacks_first(ONE_QB)
    held = simulate_availability(
        follower(3.0), limited_universe, limited, picks, runs=3000, rng=np.random.default_rng(1)
    )
    # Held to one, the follower takes the best quarterback and then the best of the rest.
    assert held.p_available[8] < 0.2
    assert float((1 - held.p_available[quarterbacks]).sum()) == pytest.approx(1.0)


def test_other_teams_are_not_held_to_a_limit_they_have_not_reached() -> None:
    universe, state = _quarterbacks_on_top(ONE_QB)
    result = simulate_availability(
        follower(3.0), universe, state, [(1, 2)], runs=2000, rng=np.random.default_rng(2)
    )
    assert result.p_available[8] < 0.5


# ---------------------------------------------------------- corpus drafts, training


def _players(order: list[int]) -> list[tuple[str, Position | None]]:
    return [(f"p{i:03d}", POSITION_CYCLE[i % 6]) for i in order]


def test_a_corpus_drafts_limits_apply_if_its_own_picks_kept_to_them() -> None:
    # Two teams, three rounds: team 1 takes p002 (QB), p001, p003; team 2 p000, p004, p008 (QB).
    order = [2, 0, 4, 1, 3, 8]
    kept_to = make_draft(_players(order), teams=2, rounds=3, position_limits={Position.QB: 1})
    assert spec_for(kept_to).position_limits == {Position.QB: 1}
    assert position_limit_status(kept_to) == "kept to"
    # Team 1 takes both quarterbacks: whatever the settings say, that was allowed.
    broken = make_draft(
        _players([2, 0, 4, 8, 3, 1]),
        teams=2,
        rounds=3,
        position_limits={Position.QB: 1, Position.K: 2},
    )
    assert spec_for(broken).position_limits == {Position.K: 2}
    assert position_limit_status(broken) == "broken by the draft's own picks"
    none = make_draft(_players(order), teams=2, rounds=3, position_limits={})
    assert spec_for(none).limits is None
    assert position_limit_status(none) == "none"
    unknown = make_draft(_players(order), teams=2, rounds=3)
    assert spec_for(unknown).limits is None
    assert position_limit_status(unknown) == "not recorded"


def test_a_kept_player_past_a_limit_does_not_break_it() -> None:
    # Team 1 keeps the quarterback p002 and drafts p008: one drafted, which the limit
    # allows as far as we know. Had it drafted both, the limit would be broken.
    draft = make_draft(
        _players([2, 0, 4, 8, 3, 1]),
        teams=2,
        rounds=3,
        keepers=frozenset({1}),
        position_limits=ONE_QB,
    )
    assert spec_for(draft).position_limits == ONE_QB
    assert position_limit_status(draft) == "kept to"


def test_a_corpus_draft_with_a_limit_of_nothing_is_refused() -> None:
    with pytest.raises(ValueError, match="position limit for QB must be at least 1"):
        make_draft(_players([2, 0]), teams=2, rounds=1, position_limits={Position.QB: 0})


def test_picks_past_the_board_say_nothing_about_a_limit() -> None:
    # Eight picks recorded for a six-pick board; the extra ones are ignored everywhere,
    # so the second quarterback among them does not break team 1's limit.
    draft = make_draft(
        _players([2, 0, 4, 1, 3, 5, 6, 8]), teams=2, rounds=3, position_limits=ONE_QB
    )
    assert draft.picks[7].team == 1
    assert spec_for(draft).position_limits == ONE_QB
    assert position_limit_status(draft) == "kept to"


def test_training_examples_leave_out_what_the_team_could_not_take() -> None:
    universe = make_universe(12)
    # Team 1 picks 1, 4 and 5: the quarterback p002, then p001 and p009. Team 2 the rest.
    order = [2, 0, 4, 1, 9, 3]
    limited = make_draft(_players(order), teams=2, rounds=3, position_limits=ONE_QB)
    free = make_draft(_players(order), teams=2, rounds=3)
    with_limit = build_examples([(limited, universe, spec_for(limited))], choice_set=12)
    without = build_examples([(free, universe, spec_for(free))], choice_set=12)
    assert with_limit.n == without.n == 6
    # After pick 1 team 1 is full at quarterback, and p008 is on the board to the end.
    assert without.n_alts.tolist() == [12, 11, 10, 9, 8, 7]
    assert with_limit.n_alts.tolist() == [12, 11, 10, 8, 7, 7]
    for row in (3, 4):
        assert QB not in with_limit.group[row, : with_limit.n_alts[row]].tolist()
    # p009 is the sixth best player left at pick 5, but the fifth best team 1 may take.
    assert without.y.tolist() == [2, 0, 2, 0, 5, 0]
    assert with_limit.y.tolist() == [2, 0, 2, 0, 4, 0]
    # Team 2 has no quarterback: he stays in its choice set.
    assert QB in with_limit.group[5, : with_limit.n_alts[5]].tolist()


def test_training_and_prediction_agree_under_limits() -> None:
    """With limits that bind, the log-probability training gives a real pick is still
    the one the live model gives it."""
    draft, universe, spec = small_prepared()[0]
    # The tightest limits the draft itself kept to: the most any team ended with.
    counts = np.zeros((draft.teams, G), dtype=np.int64)
    for step in replay(draft, universe, spec):
        if step.chosen >= 0:
            counts[step.team, universe.group[step.chosen]] += 1
    limits = np.where(counts.max(axis=0) > 0, counts.max(axis=0), NO_LIMIT)
    limited = replace(spec, limits=limits)
    assert limits_kept(limits, counts) is limits
    weights = Weights.from_vector(np.random.default_rng(3).normal(scale=0.3, size=N_FEATURES))
    ex = build_examples([(draft, universe, limited)], choice_set=universe.size)
    free = build_examples([(draft, universe, spec)], choice_set=universe.size)
    assert ex.n == free.n
    assert int((ex.n_alts < free.n_alts).sum()) > 10  # the limits did bind
    trained = chosen_log_probs(ex, [weights])[:, 0]
    model = LogitMixture.single(weights)
    live = [
        model.log_probs(universe, step.state, step.team, step.pick.pick_no)[step.chosen]
        for step in replay(draft, universe, limited)
        if step.chosen >= 0
    ]
    assert len(live) == ex.n
    assert trained == pytest.approx(np.array(live), abs=2e-4)
    assert not np.allclose(trained, chosen_log_probs(free, [weights])[:, 0], atol=1e-3)


def test_stats_say_what_the_corpus_knows_about_position_limits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    order = [2, 0, 4, 1, 3, 8]
    drafts = [
        make_draft(_players(order), teams=2, rounds=3, draft_hash="a"),
        make_draft(_players(order), teams=2, rounds=3, draft_hash="b", position_limits={}),
        make_draft(_players(order), teams=2, rounds=3, draft_hash="c", position_limits=ONE_QB),
        make_draft(
            _players([2, 0, 4, 8, 3, 1]),
            teams=2,
            rounds=3,
            draft_hash="d",
            position_limits=ONE_QB,
        ),
    ]
    write_drafts(tmp_path / "corpus", drafts)
    assert cli.main(["predict", "stats", "--corpus", str(tmp_path / "corpus")]) == 0
    assert (
        "by position limits: broken by the draft's own picks: 1, kept to: 1, none: 1, "
        "not recorded: 1"
    ) in capsys.readouterr().out
