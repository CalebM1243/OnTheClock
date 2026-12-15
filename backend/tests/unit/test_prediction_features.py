from __future__ import annotations

import numpy as np
import pytest

from ontheclock.domain.enums import RosterSlot
from ontheclock.prediction.features import (
    ALT_BLOCK,
    ALT_NAMES,
    CROSS_SLOPES,
    CROSS_STATE,
    FA,
    FEATURE_NAMES,
    FG,
    FR,
    FS,
    FX,
    GROUP_NAMES,
    N_FEATURES,
    SLOPE_BLOCK,
    SLOPE_NAMES,
    SPREAD_NAMES,
    STAGE_NAMES,
    STATE_BY_GROUP,
    STATE_BY_STAGE,
    STATE_NAMES,
    VALUE_CLIP,
    Z_CLIP,
    Z_KNOTS,
    Weights,
    alt_features,
    alt_features_by_feature,
    alt_raw,
    alt_utility,
    alt_weights_by_group,
    board_counts,
    cross_state,
    cross_utility,
    draft_progress,
    group_feature_index,
    group_features,
    logsumexp,
    rank_features,
    rank_utility,
    spread_gap,
    utilities,
)
from ontheclock.prediction.state import BatchState, DraftSpec
from ontheclock.prediction.synthetic import LINEUP
from ontheclock.prediction.universe import G
from tests.prediction_helpers import make_spec, make_universe

QB, RB, WR, TE, K, DEF = range(6)


def _feature(features: np.ndarray, name: str, group: int, of_group: int | None = None) -> float:
    """Value of group feature ``name`` in ``group``'s row (run 0)."""
    return float(features[0, group, group_feature_index(name, of_group)])


def _groups(size: int) -> np.ndarray:
    """A board whose players take the positions in turn, best ADP first: QB, RB, WR,
    TE, K, DEF, QB..."""
    return np.arange(size) % 6


def _group_features(state: BatchState, team: int, pick_no: int) -> np.ndarray:
    return group_features(state, team, pick_no, _groups(state.size))


def test_feature_names_are_unique_and_sized() -> None:
    assert len(set(FEATURE_NAMES)) == len(FEATURE_NAMES) == N_FEATURES == FA + FG + FR + FS
    assert G * FA + len(STAGE_NAMES) + FX == FS
    assert len(STAGE_NAMES) * len(CROSS_STATE) == FX
    assert FEATURE_NAMES[SLOPE_BLOCK][CROSS_SLOPES] == SLOPE_NAMES[-FX:]
    assert SLOPE_NAMES[-FX] == "value_x_board_share"
    assert FEATURE_NAMES[SLOPE_BLOCK] == SLOPE_NAMES
    assert SLOPE_NAMES[FA] == "value_g1"
    assert SLOPE_NAMES[G * FA + len(STAGE_NAMES) - 1] == "log_rel_spread_x_progress"
    assert SLOPE_NAMES[-1] == "log_rel_spread_x_no_slot"
    assert group_feature_index("no_slot") == FG - 1 - len(STATE_BY_GROUP) - len(STATE_BY_STAGE)
    assert GROUP_NAMES[-len(STATE_BY_STAGE) :] == STATE_BY_STAGE
    assert GROUP_NAMES[-2 * len(STATE_BY_GROUP) : -len(STATE_BY_STAGE)] == STATE_BY_GROUP
    assert len(STATE_BY_GROUP) == len(STATE_BY_STAGE) == 6 * G
    assert "streak1_x_progress_g0" not in GROUP_NAMES
    assert "streak1_g0" not in GROUP_NAMES
    assert "superflex_qb_g0" not in GROUP_NAMES
    assert GROUP_NAMES[group_feature_index("intercept", 3)] == "intercept_g3"


def test_weights_round_trip_and_validate() -> None:
    theta = np.arange(N_FEATURES, dtype=float)
    weights = Weights.from_vector(theta)
    assert weights.alt.shape == (FA,)
    assert np.array_equal(weights.vector(), theta)
    assert weights.named()["value"] == 0.0
    assert weights.named()[FEATURE_NAMES[-1]] == N_FEATURES - 1
    assert not Weights.zeros().vector().any()
    with pytest.raises(ValueError, match="expected"):
        Weights.from_vector(np.zeros(3))
    with pytest.raises(ValueError, match="shapes"):
        Weights(np.zeros(1), np.zeros(FG), np.zeros(FR))


def test_alt_raw_measures_value_against_the_current_pick() -> None:
    universe = make_universe(48, spacing=1.0, sd=2.0)
    spec = make_spec(teams=12, rounds=4)
    raw = alt_raw(universe, spec, pick_no=12)
    assert raw.value[11] == pytest.approx(0.0)  # ADP 12 at pick 12: fair value
    assert raw.value[0] == pytest.approx(np.log(1 / 12))  # a faller
    assert raw.value[23] == pytest.approx(np.log(2.0))  # a reach
    assert raw.rounds[23] == pytest.approx(1.0)  # one round early
    assert raw.rel_spread[11] == pytest.approx(np.log(2 / 12 + 1e-3))
    early = alt_raw(universe, spec, pick_no=1)
    assert early.value.max() == VALUE_CLIP  # clipped


def test_alt_features_add_hinges_and_keep_dtype() -> None:
    value = np.array([-2.0, 0.25, 2.0], dtype=np.float32)
    rounds = np.array([-1.0, 0.0, 3.0], dtype=np.float32)
    spread = np.array([0.1, 0.2, 0.3], dtype=np.float32)
    features = alt_features(value, rounds, spread)
    assert features.shape == (3, FA)
    assert features.dtype == np.float32
    named = dict(zip(ALT_NAMES, features[1].tolist(), strict=True))
    assert named["value"] == pytest.approx(0.25)
    assert named["value_hinge_-1.0"] == pytest.approx(1.25)
    assert named["value_hinge_+0.0"] == pytest.approx(0.25)
    assert named["value_hinge_+0.5"] == 0.0
    assert features[0, ALT_NAMES.index("rounds_hinge_0")] == 0.0
    assert features[2, ALT_NAMES.index("rounds_hinge_0")] == 3.0


def test_the_spread_gap_is_the_distance_from_adp_in_units_of_the_players_spread() -> None:
    spec = make_spec(teams=4, rounds=6)
    universe = make_universe(40, sd=3.0)
    pick_no = 12
    raw = alt_raw(universe, spec, pick_no)
    z = spread_gap(raw.value, raw.rel_spread)
    expected = universe.expected_pick(spec.teams)
    plain = (expected - pick_no) / (universe.spread(spec.teams) + 1e-3 * expected)
    assert np.allclose(z, np.clip(plain, -Z_CLIP, Z_CLIP), atol=1e-9)
    assert z[np.argmin(np.abs(expected - pick_no))] == pytest.approx(0.0, abs=0.5)
    assert z.min() == -Z_CLIP or z.max() == Z_CLIP  # some player is far enough to clip
    # A player drafts agree on is further from his ADP, in his own units, than one
    # they disagree on, at the same distance in picks.
    sure = alt_raw(make_universe(40, sd=1.0), spec, pick_no)
    unsure = alt_raw(make_universe(40, sd=6.0), spec, pick_no)
    near = np.abs(expected - pick_no) < 4
    assert np.all(
        np.abs(spread_gap(sure.value, sure.rel_spread))[near]
        >= np.abs(spread_gap(unsure.value, unsure.rel_spread))[near]
    )


def test_the_spread_features_are_the_gap_its_hinges_and_the_value_numbers_times_spread() -> None:
    rng = np.random.default_rng(3)
    value = rng.normal(size=30)
    rounds = rng.normal(size=30) * 2
    spread = rng.normal(size=30) - 1.5
    named = dict(zip(ALT_NAMES, alt_features(value, rounds, spread).T, strict=True))
    z = spread_gap(value, spread)
    assert np.array_equal(named["z"], z)
    for knot in Z_KNOTS:
        assert np.array_equal(named[f"z_hinge_{knot:+.1f}"], np.maximum(z - knot, 0.0))
    for name in ALT_NAMES[: ALT_NAMES.index("log_rel_spread")]:
        assert np.allclose(named[f"{name}_x_spread"], named[name] * spread), name
    assert ALT_NAMES[-len(SPREAD_NAMES) :] == SPREAD_NAMES
    assert len(SPREAD_NAMES) == 1 + len(Z_KNOTS) + ALT_NAMES.index("log_rel_spread")


def test_alt_utility_matches_the_features() -> None:
    universe = make_universe(30)
    raw = alt_raw(universe, make_spec(), 5)
    rng = np.random.default_rng(0)
    features = alt_features(raw.value, raw.rounds, raw.rel_spread)
    by_group = rng.normal(size=(G, FA))
    expected = [features[p] @ by_group[universe.group[p]] for p in range(universe.size)]
    assert np.allclose(alt_utility(raw, by_group, universe.group), expected)
    # Several styles at once give each style's row.
    styles = rng.normal(size=(3, G, FA))
    both = alt_utility(raw, styles, universe.group)
    assert both.shape == (3, universe.size)
    assert np.allclose(both[1], alt_utility(raw, styles[1], universe.group))


def test_each_position_gets_its_own_value_weights_that_move_with_the_draft() -> None:
    theta = np.zeros(N_FEATURES)
    names = list(FEATURE_NAMES)
    theta[names.index("value")] = -1.0
    theta[names.index("rounds")] = 0.25
    theta[names.index("value_g3")] = 0.5  # only tight ends
    theta[names.index("rounds_hinge_0_g5")] = -2.0  # only defenses
    theta[names.index("value_x_progress")] = 0.4
    theta[names.index("log_rel_spread_x_progress")] = -0.2
    weights = Weights.from_vector(theta)
    value, rounds = ALT_NAMES.index("value"), ALT_NAMES.index("rounds")
    hinge, spread = ALT_NAMES.index("rounds_hinge_0"), ALT_NAMES.index("log_rel_spread")
    start = weights.alt_by_group(0.0)
    assert start.shape == (G, FA)
    assert start[:, value].tolist() == [-1.0, -1.0, -1.0, -0.5, -1.0, -1.0, -1.0]
    assert start[:, hinge].tolist() == [0.0, 0.0, 0.0, 0.0, 0.0, -2.0, 0.0]
    assert np.all(start[:, rounds] == 0.25)
    assert np.all(start[:, spread] == 0.0)
    half = weights.alt_by_group(0.5)
    assert half[:, value] == pytest.approx(start[:, value] + 0.2)
    assert half[:, spread] == pytest.approx(-0.1)
    assert np.array_equal(half[:, hinge], start[:, hinge])  # no stage weight of its own
    # Without slope weights every position gets the shared ones: the model it was.
    old = Weights(alt=weights.alt, group=weights.group, rank=weights.rank)
    assert np.array_equal(old.alt_by_group(0.7), np.tile(weights.alt, (G, 1)))
    # The same function serves the fits, with several styles in one array.
    stacked = alt_weights_by_group(theta[None, ALT_BLOCK], theta[None, SLOPE_BLOCK], 0.5)
    assert np.array_equal(stacked[0], half)
    assert draft_progress(make_spec(teams=2, rounds=6), 1) == 0.0
    assert draft_progress(make_spec(teams=2, rounds=6), 12) == 1.0


def test_rank_utility_matches_rank_features() -> None:
    rng = np.random.default_rng(1)
    ranks = np.array([[0, 1, 2, 3, 10, 11, 200]])
    assert rank_features(ranks).shape == (1, 7, FR)
    assert rank_features(ranks)[0, 0].tolist() == rank_features(ranks)[0, 1].tolist()  # 0 -> 1
    w = rng.normal(size=FR)
    assert np.allclose(rank_utility(ranks, w), rank_features(ranks) @ w)
    per_run = rng.normal(size=(2, FR))
    both = np.repeat(ranks, 2, axis=0)
    expected = np.einsum("rpf,rf->rp", rank_features(both), per_run)
    assert np.allclose(rank_utility(both, per_run), expected)


def test_group_features_at_the_first_pick() -> None:
    spec = make_spec(teams=4, rounds=10)
    features = _group_features(BatchState(spec, universe_size=20), team=0, pick_no=1)
    assert features.shape == (1, G, FG)
    assert _feature(features, "intercept", RB, RB) == 1.0
    assert _feature(features, "intercept", RB, WR) == 0.0  # one-hot by position
    assert _feature(features, "progress", RB, RB) == 0.0
    assert _feature(features, "open_dedicated", RB) == 1.0  # 2 RB slots, capped at 2 -> 1.0
    assert _feature(features, "open_dedicated", QB) == 0.5
    assert _feature(features, "open_flex", WR) == 0.5
    assert _feature(features, "open_flex", QB) == 0.0
    assert _feature(features, "never_taken", TE) == 1.0
    assert _feature(features, "no_slot", K) == 0.0
    assert _feature(features, "superflex_qb", QB) == 0.0
    assert not features[0, :, group_feature_index("streak1")].any()


def test_group_features_follow_the_roster_and_streaks() -> None:
    spec = make_spec(teams=2, rounds=10)
    state = BatchState(spec, universe_size=40)
    for player, (team, group) in enumerate([(0, RB), (1, QB), (1, WR), (0, RB), (0, RB)]):
        state.apply(team, player, group)
    features = _group_features(state, team=0, pick_no=6)
    assert _feature(features, "has_starters", RB, RB) == 1.0
    assert _feature(features, "has_starters", WR, WR) == 0.0
    progress = 5 / 19
    assert _feature(features, "has_starters_x_progress", RB, RB) == pytest.approx(progress)
    assert _feature(features, "progress2", TE, TE) == pytest.approx(progress**2)
    assert _feature(features, "saturation", RB, RB) == pytest.approx(3 / 3)
    assert _feature(features, "two_spare", RB, RB) == 0.0
    assert _feature(features, "streak3", RB) == 1.0
    assert _feature(features, "streak3", WR) == 0.0  # the streak belongs to RBs only
    assert _feature(features, "streak2", RB) == 0.0
    assert _feature(features, "open_dedicated", RB) == 0.0
    assert _feature(features, "open_flex", RB) == 0.0  # the third RB took the flex
    assert _feature(features, "open_flex", WR) == 0.0
    assert _feature(features, "never_taken", RB) == 0.0
    assert _feature(features, "log_picks_since", RB) == pytest.approx(np.log1p(1))
    assert _feature(features, "log_picks_since", QB) == pytest.approx(np.log1p(4))
    assert _feature(features, "run6", RB, RB) == 3.0  # league-wide, last 6 picks
    assert _feature(features, "run6", QB, QB) == 1.0
    assert _feature(features, "run12_share", RB) == pytest.approx(3 / 12)
    # The other team sees its own roster.
    other = _group_features(state, team=1, pick_no=6)
    assert _feature(other, "has_starters", QB, QB) == 1.0
    assert _feature(other, "streak1", WR) == 1.0


def test_group_features_mark_the_end_of_the_draft_and_full_rosters() -> None:
    spec = make_spec(teams=2, rounds=15)
    state = BatchState(spec, universe_size=40)
    mid = _group_features(state, team=0, pick_no=16)  # round 8 of 15
    assert _feature(mid, "final_two_rounds", K, K) == 0.0
    assert _feature(mid, "late", K, K) == 0.0
    late = _group_features(state, team=0, pick_no=27)  # round 14: the last two rounds
    assert _feature(late, "final_two_rounds", K, K) == 1.0
    assert 0.0 < _feature(late, "late", K, K) < 1.0
    assert _feature(_group_features(state, team=0, pick_no=30), "late", K, K) == 1.0

    for player in range(4):  # 4 QBs: one starter, three on the bench
        state.apply(0, player, QB)
    features = _group_features(state, team=0, pick_no=9)
    assert _feature(features, "two_spare", QB, QB) == 1.0
    assert _feature(features, "streak4", QB) == 1.0
    tiny = DraftSpec.build(teams=2, rounds=2, roster_slots={RosterSlot.QB: 1})
    full = BatchState(tiny, universe_size=4)
    full.apply(0, 0, QB)
    assert _feature(_group_features(full, team=0, pick_no=2), "no_slot", QB) == 1.0
    assert _feature(_group_features(full, team=1, pick_no=2), "no_slot", QB) == 0.0
    for player in range(5):
        state.apply(0, 10 + player, QB)
    assert _feature(_group_features(state, team=0, pick_no=19), "streak5plus", QB) == 1.0


def test_superflex_feature_is_only_on_quarterbacks() -> None:
    lineup = {**LINEUP, RosterSlot.SUPER_FLEX: 1}
    spec = DraftSpec.build(teams=2, rounds=4, roster_slots=lineup)
    features = _group_features(BatchState(spec, universe_size=10), team=0, pick_no=1)
    assert _feature(features, "superflex_qb", QB) == 1.0
    assert _feature(features, "superflex_qb", RB) == 0.0
    assert _feature(features, "open_flex", QB) == 0.5  # the superflex slot


def test_each_shared_state_feature_is_repeated_in_its_positions_own_column() -> None:
    """A position's own copy holds what the shared column holds in that position's
    row, and nothing in the other positions' rows."""
    state = BatchState(make_spec(teams=2, rounds=8), universe_size=20, runs=2)
    state.apply(0, np.array([0, 1]), np.array([RB, WR]))
    state.apply(1, np.array([2, 3]), np.array([QB, QB]))
    state.apply(1, np.array([4, 5]), np.array([RB, RB]))
    state.apply(0, np.array([6, 7]), np.array([RB, TE]))
    features = _group_features(state, team=0, pick_no=5)
    seen_nonzero = 0
    for name in STATE_NAMES:
        shared = features[:, :, group_feature_index(name)]
        for g in range(G):
            own = features[:, :, group_feature_index(name, g)]
            assert np.array_equal(own[:, g], shared[:, g]), (name, g)
            others = np.delete(own, g, axis=1)
            assert not others.any(), (name, g)
        seen_nonzero += int(shared.any())
    assert seen_nonzero >= 4  # the state above lights up most of them


def test_each_positions_state_feature_also_comes_times_the_stage_of_the_draft() -> None:
    """The by-stage copy is the position's own copy times the draft's progress, at an
    early pick and at a late one."""
    spec = make_spec(teams=2, rounds=8)
    state = BatchState(spec, universe_size=20, runs=2)
    state.apply(0, np.array([0, 1]), np.array([RB, WR]))
    state.apply(1, np.array([2, 3]), np.array([QB, QB]))
    state.apply(1, np.array([4, 5]), np.array([RB, RB]))
    state.apply(0, np.array([6, 7]), np.array([RB, TE]))
    seen_nonzero = 0
    for pick_no in (5, 13):
        progress = draft_progress(spec, pick_no)
        assert progress > 0
        features = _group_features(state, team=0, pick_no=pick_no)
        for name in STATE_NAMES:
            for g in range(G):
                own = features[:, :, group_feature_index(name, g)]
                staged = features[:, :, group_feature_index(f"{name}_x_progress", g)]
                assert np.allclose(staged, own * progress), (name, g, pick_no)
                seen_nonzero += int(staged.any())
    assert seen_nonzero >= 20


def test_cross_state_reads_each_positions_own_state() -> None:
    state = BatchState(make_spec(teams=2, rounds=8), universe_size=20, runs=2)
    state.apply(0, np.array([0, 1]), np.array([RB, WR]))
    state.apply(1, np.array([2, 3]), np.array([QB, QB]))
    features = _group_features(state, team=0, pick_no=3)
    picked = cross_state(features)
    assert picked.shape == (2, G, len(CROSS_STATE))
    for g in range(G):
        for i, name in enumerate(CROSS_STATE):
            own_column = name.startswith("board")
            column = group_feature_index(name, g if own_column else None)
            assert np.array_equal(picked[:, g, i], features[:, g, column]), (name, g)
    assert picked.any()
    # One style's weights, or one row of weights per run, give the same numbers.
    universe = make_universe(20)
    raw = alt_raw(universe, state.spec, 3)
    slope = np.random.default_rng(4).normal(size=FS)
    one = cross_utility(raw, slope, picked, universe.group)
    assert one.shape == (2, 20)
    per_run = cross_utility(raw, np.stack([slope, np.zeros(FS)]), picked, universe.group)
    assert np.allclose(per_run[0], one[0])
    assert not per_run[1].any()
    # Only the value x state part of the block counts here.
    other = slope.copy()
    other[: CROSS_SLOPES.start] = 0.0
    assert np.array_equal(cross_utility(raw, other, picked, universe.group), one)


def test_group_features_are_per_run() -> None:
    state = BatchState(make_spec(teams=2, rounds=6), universe_size=10, runs=3)
    state.apply(0, np.array([0, 1, 2]), np.array([RB, WR, RB]))
    features = _group_features(state, team=0, pick_no=3)
    column = group_feature_index("streak1")
    assert features[:, RB, column].tolist() == [1.0, 0.0, 1.0]
    assert features[:, WR, column].tolist() == [0.0, 1.0, 0.0]


def test_utilities_combine_blocks_and_hide_taken_players() -> None:
    universe = make_universe(12)
    spec = make_spec(teams=2, rounds=6)
    state = BatchState(spec, universe_size=12)
    state.apply(0, 0, int(universe.group[0]))
    rng = np.random.default_rng(2)
    weights = Weights.from_vector(rng.normal(size=N_FEATURES))
    raw = alt_raw(universe, spec, 2)
    group_f = _group_features(state, 1, 2)
    progress = draft_progress(spec, 2)
    u = utilities(weights, raw, group_f, state.ranks(), universe.group, state.available, progress)
    assert u.shape == (1, 12)
    assert u[0, 0] == -np.inf
    j = 7
    # Value x state, the slow way: every (number, state) pair times its named weight.
    named = weights.named()
    numbers = {"value": raw.value[j], "rounds": raw.rounds[j], "log_rel_spread": raw.rel_spread[j]}
    row = group_f[0, universe.group[j]]
    crossed = 0.0
    for number, x in numbers.items():
        for state_name in CROSS_STATE:
            per_group = state_name.startswith("board")
            column = group_feature_index(state_name, int(universe.group[j]) if per_group else None)
            crossed += named[f"{number}_x_{state_name}"] * x * row[column]
    assert abs(crossed) > 1e-3
    expected = (
        alt_features(raw.value, raw.rounds, raw.rel_spread)[j]
        @ weights.alt_by_group(progress)[universe.group[j]]
        + crossed
        + group_f[0, universe.group[j]] @ weights.group
        + rank_features(state.ranks())[0, j] @ weights.rank
    )
    assert u[0, j] == pytest.approx(expected)


def test_logsumexp_handles_empty_rows() -> None:
    a = np.array([[0.0, np.log(3.0)], [-np.inf, -np.inf]])
    out = logsumexp(a, axis=1)
    assert out[0] == pytest.approx(np.log(4.0))
    assert out[1] == -np.inf
    assert logsumexp(a, axis=1, keepdims=True).shape == (2, 1)
    assert logsumexp(np.array([1000.0, 1000.0])) == pytest.approx(1000 + np.log(2))


def test_the_training_layout_of_the_alt_features_is_the_same_numbers() -> None:
    rng = np.random.default_rng(5)
    value = rng.normal(scale=1.5, size=(7, 11)).astype(np.float32)
    rounds = rng.normal(scale=3.0, size=(7, 11)).astype(np.float32)
    spread = rng.normal(size=(7, 11)).astype(np.float32)
    by_cell = alt_features(value, rounds, spread)  # (7, 11, FA)
    by_feature = alt_features_by_feature(value, rounds, spread)  # (FA, 77)
    assert by_feature.shape == (FA, 77)
    assert by_feature.dtype == np.float32
    assert np.array_equal(by_feature.T, by_cell.reshape(77, FA))
    assert (by_cell[:, :, 1:6] > 0).any()  # some hinges are open,
    assert (by_cell[:, :, 1:6] == 0).any()  # and some are shut


def test_the_board_features_count_each_position_among_the_best_left() -> None:
    """Four teams: the best four players left are what counts. On a board that takes
    the positions in turn they are a QB, an RB, a WR and a TE."""
    spec = make_spec(teams=4, rounds=10)
    state = BatchState(spec, universe_size=24)
    assert board_counts(state, _groups(24)).tolist() == [[1, 1, 1, 1, 0, 0, 0]]
    features = _group_features(state, team=0, pick_no=1)
    assert _feature(features, "board_share", RB, RB) == 0.25
    assert _feature(features, "board_one", RB, RB) == 1.0
    assert _feature(features, "board_none", RB, RB) == 0.0
    assert _feature(features, "board_none", K, K) == 1.0
    assert _feature(features, "board_share", RB, WR) == 0.0  # one-hot by position
    # The QB and the RB go: the best four are now WR, TE, K, DEF.
    state.apply(0, 0, QB)
    state.apply(1, 1, RB)
    assert board_counts(state, _groups(24)).tolist() == [[0, 0, 1, 1, 1, 1, 0]]
    features = _group_features(state, team=2, pick_no=3)
    assert _feature(features, "board_none", RB, RB) == 1.0
    assert _feature(features, "board_one", K, K) == 1.0
    # Two of a position near the top: neither "the last one" nor "none".
    crowded = np.array([RB, RB, RB, WR, QB, TE, K, DEF])
    counts = board_counts(BatchState(spec, universe_size=8), crowded)
    assert counts.tolist() == [[0, 3, 1, 0, 0, 0, 0]]


def test_the_board_features_are_counted_run_by_run() -> None:
    spec = make_spec(teams=2, rounds=10)
    state = BatchState(spec, universe_size=12).copy(runs=2)
    state.available[1, :2] = False  # in the second run the best two are gone
    assert board_counts(state, _groups(12)).tolist() == [
        [1, 1, 0, 0, 0, 0, 0],
        [0, 0, 1, 1, 0, 0, 0],
    ]
    # Fewer players left than one round's worth: all of them count.
    state.available[0, 1:] = False
    assert board_counts(state, _groups(12))[0].tolist() == [1, 0, 0, 0, 0, 0, 0]
