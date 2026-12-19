from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from ontheclock.domain.enums import DraftType, LeagueKind, Position
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.prediction.features import N_FEATURES, Weights
from ontheclock.prediction.models import LogitMixture, autopick_init, load_model, save_model
from ontheclock.prediction.simulate import simulate_availability
from ontheclock.prediction.stacks import (
    MAX_OFFSET,
    NS,
    STACK_NAMES,
    Stacks,
    _collect,
    _fit,
    _nll,
    fit_stacks,
    stack_features,
    stack_utility,
)
from ontheclock.prediction.state import EXTRA_ROSTER, BatchState
from ontheclock.prediction.synthetic import LINEUP
from ontheclock.prediction.training import Prepared
from ontheclock.prediction.universe import Universe
from tests.prediction_helpers import make_spec

QB_TO_CATCHER, CATCHER_TO_QB, RB_PAIR, WR_PAIR = range(NS)

# id, position, NFL team (None: not known). In ADP order.
PLAYERS: list[tuple[str, Position, str | None]] = [
    ("qb_kc", Position.QB, "KC"),
    ("wr_kc", Position.WR, "KC"),
    ("te_kc", Position.TE, "KC"),
    ("rb_kc", Position.RB, "KC"),
    ("rb_kc2", Position.RB, "KC"),
    ("wr_kc2", Position.WR, "KC"),
    ("qb_buf", Position.QB, "BUF"),
    ("wr_buf", Position.WR, "BUF"),
    ("te_buf", Position.TE, "BUF"),
    ("rb_buf", Position.RB, "BUF"),
    ("wr_none", Position.WR, None),
    ("qb_none", Position.QB, None),
    ("k_kc", Position.K, "KC"),
    ("def_kc", Position.DEF, "KC"),
    ("rb_x", Position.RB, "PHI"),
    ("wr_x", Position.WR, "PHI"),
]
IDX = {pid: i for i, (pid, _, _) in enumerate(PLAYERS)}


def _universe(players: list[tuple[str, Position, str | None]] = PLAYERS) -> Universe:
    return Universe.build(
        [p for p, _, _ in players],
        [p for p, _, _ in players],
        [pos for _, pos, _ in players],
        [float(i + 1) for i in range(len(players))],
        [3.0] * len(players),
        nfl_teams=[t for _, _, t in players],
    )


def _state(universe: Universe, teams: int = 2, rounds: int = 6) -> BatchState:
    return BatchState(make_spec(teams=teams, rounds=rounds), universe.size)


def _take(state: BatchState, universe: Universe, team: int, pid: str) -> None:
    j = IDX[pid]
    state.apply(team, j, int(universe.group[j]))


def _flags(universe: Universe, state: BatchState, team: int) -> dict[str, set[str]]:
    f = stack_features(universe, state, team)
    if f is None:
        return {name: set() for name in STACK_NAMES}
    return {
        name: {universe.player_ids[j] for j in np.flatnonzero(f[s, 0])}
        for s, name in enumerate(STACK_NAMES)
    }


# ------------------------------------------------------------------ features


def test_a_quarterback_makes_his_receivers_and_tight_ends_stacks() -> None:
    universe = _universe()
    state = _state(universe)
    _take(state, universe, 0, "qb_kc")
    flags = _flags(universe, state, 0)
    assert flags["qb_to_catcher"] == {"wr_kc", "te_kc", "wr_kc2"}
    assert flags["catcher_to_qb"] == set()
    assert flags["rb_pair"] == set()
    # Another team's roster changes nothing for this one.
    assert _flags(universe, state, 1) == {name: set() for name in STACK_NAMES}


def test_a_receiver_makes_his_quarterback_and_teammate_receivers_stacks() -> None:
    universe = _universe()
    state = _state(universe)
    _take(state, universe, 0, "wr_buf")
    _take(state, universe, 0, "rb_kc")
    flags = _flags(universe, state, 0)
    assert flags["catcher_to_qb"] == {"qb_buf"}
    assert flags["wr_pair"] == set()  # no other Buffalo receiver
    assert flags["rb_pair"] == {"rb_kc2"}  # not the one he already has: he's gone
    assert flags["qb_to_catcher"] == set()


def test_a_tight_end_makes_his_quarterback_a_stack_but_not_other_tight_ends() -> None:
    universe = _universe()
    state = _state(universe)
    _take(state, universe, 0, "te_kc")
    _take(state, universe, 0, "wr_kc")
    flags = _flags(universe, state, 0)
    assert flags["catcher_to_qb"] == {"qb_kc"}
    assert flags["wr_pair"] == {"wr_kc2"}


def test_players_without_a_known_team_are_never_stacks() -> None:
    universe = _universe()
    state = _state(universe)
    _take(state, universe, 0, "qb_none")
    _take(state, universe, 0, "wr_none")
    assert stack_features(universe, state, 0) is None


def test_a_universe_without_teams_has_no_stacks() -> None:
    universe = _universe([(p, pos, None) for p, pos, _ in PLAYERS])
    state = _state(universe)
    _take(state, universe, 0, "qb_kc")
    assert stack_features(universe, state, 0) is None
    assert (universe.nfl_team_index == -1).all()


def test_kept_players_count_and_runs_are_kept_apart() -> None:
    universe = _universe()
    one = _state(universe)
    one.seed_roster(0, IDX["qb_kc"], int(universe.group[IDX["qb_kc"]]))
    many = one.copy(runs=3)
    # Run 1 takes a Buffalo quarterback as well; the others don't.
    j = IDX["qb_buf"]
    many.apply(0, np.array([-1, j, IDX["k_kc"]]), np.array([6, 0, 4]))
    f = stack_features(universe, many, 0)
    assert f is not None
    assert f[QB_TO_CATCHER, :, IDX["wr_kc"]].tolist() == [True, True, True]
    assert f[QB_TO_CATCHER, :, IDX["wr_buf"]].tolist() == [False, True, False]


def test_the_roster_list_ignores_players_past_its_room() -> None:
    universe = _universe()
    state = _state(universe, rounds=1)
    for pid in ("qb_kc", "wr_kc", "te_kc", "rb_kc", "rb_kc2", "wr_kc2", "qb_buf"):
        _take(state, universe, 0, pid)  # more than the rounds and the extra room
    assert int(state.roster_len[0, 0]) == 1 + EXTRA_ROSTER
    assert state.roster[0, 0].tolist() == [
        IDX[p] for p in ("qb_kc", "wr_kc", "te_kc", "rb_kc", "rb_kc2")
    ]


def test_stack_utility_weighs_each_offset() -> None:
    universe = _universe()
    state = _state(universe)
    _take(state, universe, 0, "qb_kc")
    _take(state, universe, 0, "rb_kc")
    stacks = Stacks(np.array([0.5, 0.0, -0.25, 1.0]))
    u = stack_utility(stacks, universe, state, 0)
    assert u is not None
    assert u[0, IDX["wr_kc"]] == pytest.approx(0.5)
    assert u[0, IDX["rb_kc2"]] == pytest.approx(-0.25)
    assert u[0, IDX["wr_buf"]] == 0.0
    assert stack_utility(None, universe, state, 0) is None
    assert stack_utility(Stacks(np.zeros(NS)), universe, state, 0) is None


def test_stacks_need_four_finite_numbers_and_the_same_names() -> None:
    with pytest.raises(ValueError, match="finite"):
        Stacks(np.zeros(3))
    with pytest.raises(ValueError, match="finite"):
        Stacks(np.array([0.0, np.nan, 0.0, 0.0]))
    with pytest.raises(ValueError, match="different set"):
        Stacks.from_dict({"names": ["a", "b", "c", "d"], "weights": [0, 0, 0, 0]})
    s = Stacks(np.array([0.1, 0.2, 0.3, -0.4]))
    assert Stacks.from_dict(s.to_dict()).weights.tolist() == s.weights.tolist()


# ------------------------------------------------------------------ the model


def _weights(seed: int) -> Weights:
    return Weights.from_vector(np.random.default_rng(seed).normal(scale=0.3, size=N_FEATURES))


def _mixture(stacks: Stacks | None = None) -> LogitMixture:
    return LogitMixture(
        components=[_weights(1), _weights(2)],
        log_prior=np.log([0.4, 0.4, 0.2]),
        autopick=autopick_init(),
        stacks=stacks,
    )


def test_the_offsets_move_the_learned_styles_but_not_autopick() -> None:
    universe = _universe()
    state = _state(universe)
    _take(state, universe, 0, "qb_kc")
    team, pick_no = 0, 4
    plain = _mixture().component_log_probs(universe, state, team, pick_no)[:, 0, :]
    stacked = _mixture(Stacks(np.array([1.0, 0.0, 0.0, 0.0]))).component_log_probs(
        universe, state, team, pick_no
    )[:, 0, :]
    wr, other = IDX["wr_kc"], IDX["wr_buf"]
    for k in (0, 1):
        moved = (stacked[k, wr] - stacked[k, other]) - (plain[k, wr] - plain[k, other])
        assert moved == pytest.approx(1.0)
    assert stacked[2] == pytest.approx(plain[2])  # autopick
    assert np.isneginf(stacked[:, IDX["qb_kc"]]).all()  # taken stays impossible


def test_the_simulation_follows_the_models_own_odds_with_stacks() -> None:
    universe = _universe()
    state = _state(universe)
    _take(state, universe, 0, "qb_kc")
    model = _mixture(Stacks(np.array([1.5, 0.0, 0.0, 0.0])))
    expected = 1 - np.exp(model.log_probs(universe, state, 0, 4))
    result = simulate_availability(
        model, universe, state, [(0, 4)], runs=40_000, rng=np.random.default_rng(0)
    )
    assert result.p_available[1:] == pytest.approx(expected[1:], abs=0.012)
    assert result.p_available[0] == 0.0  # taken before the simulation
    # The stack moved something: the Kansas City receivers go sooner than without.
    plain = 1 - np.exp(_mixture().log_probs(universe, state, 0, 4))
    assert expected[IDX["wr_kc"]] < plain[IDX["wr_kc"]] - 0.01


def test_model_files_keep_the_offsets_and_old_files_load_without(tmp_path: Path) -> None:
    model = _mixture(Stacks(np.array([0.3, 0.2, 0.1, -0.2])))
    path = tmp_path / "m.json"
    save_model(model, path)
    loaded = load_model(path)
    assert isinstance(loaded, LogitMixture)
    assert loaded.stacks is not None
    assert loaded.stacks.weights.tolist() == [0.3, 0.2, 0.1, -0.2]
    data = json.loads(path.read_text())
    del data["stacks"]
    path.write_text(json.dumps(data))
    old = load_model(path)
    assert isinstance(old, LogitMixture)
    assert old.stacks is None


# ------------------------------------------------------------------ fitting

_TEAMS = ("KC", "BUF", "PHI", "DAL", "SF", "MIA")
_SPEC_TEAMS = 4
_ROUNDS = 6


def _fit_universe() -> Universe:
    players: list[tuple[str, Position, str | None]] = []
    for t in _TEAMS:
        players += [
            (f"qb_{t}", Position.QB, t),
            (f"wr_{t}", Position.WR, t),
            (f"wr2_{t}", Position.WR, t),
            (f"te_{t}", Position.TE, t),
            (f"rb_{t}", Position.RB, t),
        ]
    rng = np.random.default_rng(1)
    order = rng.permutation(len(players))
    players = [players[i] for i in order]
    return Universe.build(
        [p for p, _, _ in players],
        [p for p, _, _ in players],
        [pos for _, pos, _ in players],
        [float(i + 1) for i in range(len(players))],
        [6.0] * len(players),
        nfl_teams=[t for _, _, t in players],
    )


def _simulated_drafts(
    model: LogitMixture, universe: Universe, count: int, seed: int
) -> list[Prepared]:
    """Drafts whose every pick is drawn from ``model``'s own odds."""
    spec = make_spec(teams=_SPEC_TEAMS, rounds=_ROUNDS)
    rng = np.random.default_rng(seed)
    out = []
    for d in range(count):
        state = BatchState(spec, universe.size)
        beliefs = {t: model.start() for t in range(spec.teams)}
        picks = []
        for n in range(1, spec.total_picks + 1):
            team = int(spec.order[n - 1])
            comp = model.component_log_probs(universe, state, team, n)[:, 0, :]
            lp = np.logaddexp.reduce(comp + model.weights(beliefs[team])[:, None], axis=0)
            p = np.exp(lp - np.max(lp))
            j = int(rng.choice(universe.size, p=p / p.sum()))
            beliefs[team] = model.update(beliefs[team], comp[:, j])
            state.apply(team, j, int(universe.group[j]))
            picks.append(
                CorpusPick(
                    pick_no=n,
                    round=(n - 1) // spec.teams + 1,
                    team=team + 1,
                    player_id=universe.player_ids[j],
                    name=universe.player_ids[j],
                    position=[Position.QB, Position.RB, Position.WR, Position.TE][
                        int(universe.group[j])
                    ],
                    nfl_team=universe.nfl_teams[j],
                )
            )
        draft = CorpusDraft(
            platform="test",
            draft_hash=f"s{seed}-{d}",
            league_hash=f"l{d}",
            season="2026",
            start_week=None,
            draft_type=DraftType.SNAKE,
            league_kind=LeagueKind.REDRAFT,
            teams=spec.teams,
            rounds=spec.rounds,
            ppr=1.0,
            roster_slots=LINEUP,
            team_managers={t: f"m{t}" for t in range(1, spec.teams + 1)},
            picks=tuple(picks),
        )
        out.append((draft, universe, spec))
    return out


def _simple_model(stacks: Stacks | None) -> LogitMixture:
    w = Weights.zeros()
    return LogitMixture(components=[w], log_prior=np.zeros(1), stacks=stacks)


@pytest.mark.timeout(120)
def test_the_fit_finds_a_planted_stack_and_adopts_it() -> None:
    universe = _fit_universe()
    planted = Stacks(np.array([1.5, 0.0, 0.0, 0.0]))
    drafts = _simulated_drafts(_simple_model(planted), universe, 40, seed=3)
    fit = fit_stacks(_simple_model(None), drafts)
    assert fit.stacks is not None
    assert fit.fitted[QB_TO_CATCHER] == pytest.approx(1.5, abs=0.5)
    assert fit.cross_gain < 0
    assert fit.cross_interval[1] < 0
    info = fit.to_dict()
    assert info["adopted"] is True
    assert set(info["fitted"]) == set(STACK_NAMES)


@pytest.mark.timeout(120)
def test_the_fit_does_not_adopt_offsets_where_there_are_none() -> None:
    universe = _fit_universe()
    drafts = _simulated_drafts(_simple_model(None), universe, 30, seed=4)
    fit = fit_stacks(_simple_model(None), drafts)
    assert fit.stacks is None
    assert np.all(np.abs(fit.fitted) < 0.6)


def test_no_drafts_fit_nothing() -> None:
    fit = fit_stacks(_simple_model(None), [])
    assert fit.stacks is None
    assert fit.picks == 0
    assert fit.fitted.tolist() == [0.0] * NS


@pytest.mark.timeout(120)
def test_the_likelihood_gradient_matches_finite_differences() -> None:
    universe = _fit_universe()
    model = LogitMixture(
        components=[_weights(5), _weights(6)],
        log_prior=np.log([0.5, 0.3, 0.2]),
        autopick=autopick_init(),
    )
    drafts = _simulated_drafts(replace(model, stacks=Stacks(np.full(NS, 0.7))), universe, 3, 9)
    picks = _collect(model, drafts)
    assert picks
    beta = np.array([0.4, -0.3, 0.2, 0.1])
    _, grads = _nll(beta, picks, learned=2)
    g = np.sum(grads, axis=0)
    eps = 1e-6
    for i in range(NS):
        step = np.zeros(NS)
        step[i] = eps
        up = _nll(beta + step, picks, 2)[0].sum()
        down = _nll(beta - step, picks, 2)[0].sum()
        assert g[i] == pytest.approx((up - down) / (2 * eps), rel=1e-4, abs=1e-6)


def test_the_fast_utility_equals_the_weighted_features_on_the_board() -> None:
    universe = _universe()
    one = _state(universe)
    _take(one, universe, 0, "qb_kc")
    _take(one, universe, 1, "wr_buf")
    many = one.copy(runs=4)
    many.apply(
        0,
        np.array([IDX["rb_kc"], IDX["wr_kc"], -1, IDX["qb_buf"]]),
        np.array([1, 2, 6, 0]),
    )
    stacks = Stacks(np.array([0.7, -0.3, 0.2, 0.9]))
    f = stack_features(universe, many, 0)
    assert f is not None
    u = stack_utility(stacks, universe, many, 0)
    assert u is not None
    want = np.tensordot(stacks.weights, f.astype(np.float64), axes=(0, 0))
    on_board = many.available
    assert u[on_board] == pytest.approx(want[on_board])


def test_all_zero_offsets_are_not_active_and_any_other_is() -> None:
    assert not Stacks(np.zeros(NS)).active
    assert Stacks(np.array([0.0, 0.0, 0.0, 1e-9])).active


@pytest.mark.timeout(120)
def test_a_planted_offset_past_the_limit_is_clamped() -> None:
    universe = _fit_universe()
    drafts = _simulated_drafts(
        _simple_model(Stacks(np.array([4.0, 0.0, 0.0, 0.0]))), universe, 30, 7
    )
    fit = fit_stacks(_simple_model(None), drafts)
    assert fit.fitted[QB_TO_CATCHER] == pytest.approx(MAX_OFFSET, abs=1e-6)
    assert float(np.max(np.abs(fit.fitted))) <= MAX_OFFSET


def test_an_offset_no_pick_informs_stays_exactly_zero() -> None:
    universe = _fit_universe()
    # Two drafts of a model with no stacks: offsets with no applicable players (rb_pair
    # needs two backs on one team, which this universe never offers) cannot move.
    drafts = _simulated_drafts(_simple_model(None), universe, 4, 11)
    picks = _collect(_simple_model(None), drafts)
    only_rb = [p for p in picks if p.f_chosen[RB_PAIR] or p.f_stack[RB_PAIR].any()]
    assert only_rb == []
    assert _fit(picks, 1)[RB_PAIR] == 0.0
    assert _fit([], 1).tolist() == [0.0] * NS
