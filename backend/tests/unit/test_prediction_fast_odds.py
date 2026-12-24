"""The fast pick simulation gives exactly the reports the old one did.

``tests/prediction_reference.py`` keeps a plain copy of the old calculation. Every case
here runs it and the current one (the numpy steps, and the compiled loop when numba
works) on the same random stream and compares what comes out exactly: who is left, who
each pick took, and the whole simulated room.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.prediction import pickkernel
from ontheclock.prediction import simulate as simulate_module
from ontheclock.prediction.features import (
    CROSS_SLOPES,
    N_FEATURES,
    SLOPE_BLOCK,
    GroupWeights,
    Weights,
    cross_state,
    group_effects,
    group_features,
)
from ontheclock.prediction.models import LogitMixture, autopick_init
from ontheclock.prediction.simulate import simulate_availability, simulate_room
from ontheclock.prediction.stacks import NS, Stacks
from ontheclock.prediction.state import BatchState, DraftSpec
from ontheclock.prediction.switching import Switching
from ontheclock.prediction.synthetic import LINEUP
from ontheclock.prediction.universe import Universe
from tests.prediction_helpers import POSITION_CYCLE, make_spec
from tests.prediction_reference import reference_run_mixture

pytestmark = pytest.mark.timeout(120)

TEAMS_NFL = ("KC", "BUF", "PHI", "SF", None)
RATES = Switching(
    leave=0.2,
    back=0.3,
    away_at_start=0.1,
    no_account_never=0.9,
    no_account_away=0.9,
    no_account_present=0.02,
)


def _compiled_available() -> bool:
    try:
        pickkernel.enable()
    except ImportError:  # pragma: no cover - numba is a dependency
        return False
    return True


@pytest.fixture(scope="module", autouse=True)
def _load_the_loop() -> Iterator[None]:
    _compiled_available()
    yield
    pickkernel.disable()


def _weights(seed: int, *, cross: bool = True) -> Weights:
    theta = np.random.default_rng(seed).normal(scale=0.6, size=N_FEATURES)
    if not cross:
        theta[SLOPE_BLOCK][CROSS_SLOPES] = 0.0
    return Weights.from_vector(theta)


def _universe(size: int = 30, *, listed: bool = False) -> Universe:
    universe = Universe.build(
        [f"p{i:03d}" for i in range(size)],
        [f"Player {i}" for i in range(size)],
        [POSITION_CYCLE[i % len(POSITION_CYCLE)] for i in range(size)],
        [(i + 1) * 1.0 for i in range(size)],
        [3.0] * size,
        nfl_teams=[TEAMS_NFL[(i * 7) % len(TEAMS_NFL)] for i in range(size)],
    )
    if listed:
        g = np.random.default_rng(3)
        universe = universe.with_list(
            {pid: float(k) for k, pid in enumerate(g.permutation(universe.player_ids), 1)}
        )
        assert universe.list_order is not None
    return universe


def _model(kind: str) -> LogitMixture:
    base = LogitMixture(components=[_weights(1), _weights(2)], log_prior=np.log([0.3, 0.7]))
    match kind:
        case "plain":
            return LogitMixture(
                components=[_weights(1, cross=False), _weights(2, cross=False)],
                log_prior=np.log([0.3, 0.7]),
            )
        case "cross":
            return base
        case "stacks":
            return replace(base, stacks=Stacks(np.linspace(0.1, 0.5, NS)))
        case "autopick":
            return LogitMixture(
                components=[_weights(1), _weights(2)],
                log_prior=np.log([0.3, 0.5, 0.2]),
                autopick=autopick_init(),
                stacks=Stacks(np.linspace(-0.3, 0.4, NS)),
            )
        case "switching":
            return LogitMixture(
                components=[_weights(1)],
                log_prior=np.log([0.6, 0.4]),
                autopick=autopick_init(),
                switching=RATES,
            )
    raise AssertionError(kind)


def _board(
    universe: Universe, spec_args: dict[str, Any], taken: int, keepers: bool
) -> tuple[BatchState, list[tuple[int, int]]]:
    spec_args = dict(spec_args)
    if spec_args.pop("superflex", False):
        spec = DraftSpec.build(roster_slots={**LINEUP, RosterSlot.SUPER_FLEX: 1}, **spec_args)
        assert spec.superflex
    else:
        spec = make_spec(**spec_args)
    state = BatchState(spec, universe.size)
    if keepers:
        state.seed_roster(1, 2, int(universe.group[2]))
        state.seed_roster(0, 5, int(universe.group[5]))
    start = 1
    for n in range(start, start + taken):
        j = int(np.flatnonzero(state.available[0])[(n * 3) % 5])
        state.apply(int(spec.order[n - 1]), j, int(universe.group[j]))
    first = taken + 1
    upcoming = [(int(spec.order[n - 1]), n) for n in range(first, spec.total_picks + 1)]
    return state, upcoming


def _both(
    model: LogitMixture,
    universe: Universe,
    state: BatchState,
    upcoming: list[tuple[int, int]],
    monkeypatch: pytest.MonkeyPatch,
    *,
    runs: int = 300,
    offsets: dict[int, np.ndarray] | None = None,
) -> None:
    def run(mixture: Callable[..., None], compiled: bool | None) -> tuple[Any, ...]:
        with monkeypatch.context() as m:
            m.setattr(simulate_module, "_run_mixture", mixture)
            if compiled is None:
                pickkernel.disable()
            elif compiled:
                pickkernel.enable()
            else:
                pickkernel.disable()
            count = min(4, len(upcoming))
            room = simulate_room(
                model,
                universe,
                state,
                upcoming,
                runs=runs,
                rng=np.random.default_rng(5),
                offsets=offsets,
            )
            avail = simulate_availability(
                model,
                universe,
                state,
                upcoming,
                runs=runs,
                rng=np.random.default_rng(6),
                chunk=120,
                offsets=offsets,
                checkpoints=[0, len(upcoming)],
                count_picks=count,
            )
            return room, avail.p_available, avail.at_checkpoints, avail.picked

    expected = run(reference_run_mixture, None)
    ways = [False] + ([True] if _compiled_available() else [])
    for compiled in ways:
        got = run(simulate_module._run_mixture, compiled)
        for want, have in zip(expected, got, strict=True):
            assert np.array_equal(want, have)


SPECS: dict[str, dict[str, Any]] = {
    "plain": {"teams": 4, "rounds": 6},
    "limits": {"teams": 4, "rounds": 6, "position_limits": {Position.QB: 1, Position.K: 1}},
}


@pytest.mark.parametrize("kind", ["plain", "cross", "stacks", "autopick", "switching"])
@pytest.mark.parametrize("spec", ["plain", "limits"])
def test_the_fast_odds_equal_the_old_ones(
    kind: str, spec: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    universe = _universe(listed=kind in {"autopick", "switching"})
    state, upcoming = _board(universe, SPECS[spec], taken=5, keepers=spec == "limits")
    _both(_model(kind), universe, state, upcoming, monkeypatch)


@pytest.mark.parametrize("kind", ["cross", "stacks", "autopick"])
def test_the_fast_odds_equal_the_old_ones_with_own_guys_offsets(
    kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    universe = _universe(listed=kind == "autopick")
    state, upcoming = _board(universe, SPECS["plain"], taken=5, keepers=False)
    g = np.random.default_rng(11)
    offsets = {t: g.normal(scale=1.0, size=universe.size).astype(np.float32) for t in (0, 2)}
    _both(_model(kind), universe, state, upcoming, monkeypatch, offsets=offsets)


def test_the_fast_odds_equal_the_old_ones_in_superflex_with_keepers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    universe = _universe(listed=True)
    state, upcoming = _board(
        universe, {"teams": 4, "rounds": 6, "superflex": True}, taken=7, keepers=True
    )
    _both(_model("autopick"), universe, state, upcoming, monkeypatch)


def test_the_fast_odds_equal_the_old_ones_with_nobody_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """More picks than players: runs with nobody left take nobody."""
    universe = _universe(10)
    state, upcoming = _board(universe, {"teams": 4, "rounds": 6}, taken=2, keepers=False)
    _both(_model("cross"), universe, state, upcoming, monkeypatch)


def test_the_fast_odds_equal_the_old_ones_at_the_first_and_the_last_pick(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    universe = _universe()
    spec = {"teams": 4, "rounds": 6}
    state, upcoming = _board(universe, spec, taken=0, keepers=False)
    _both(_model("stacks"), universe, state, upcoming[:1], monkeypatch)
    state, upcoming = _board(universe, spec, taken=23, keepers=False)
    assert len(upcoming) == 1
    _both(_model("stacks"), universe, state, upcoming, monkeypatch)


def test_the_position_part_equals_the_table_times_the_weights() -> None:
    """``group_effects`` is ``group_features @ weights`` without the table, and its
    cross values are the table's own."""
    universe = _universe()
    state, _ = _board(universe, {"teams": 4, "rounds": 6, "superflex": True}, 9, True)
    state = state.copy(runs=40)
    comps = [_weights(1), _weights(2), _weights(3)]
    wgm = np.stack([c.group for c in comps])
    arch = np.random.default_rng(0).integers(0, 3, size=40)
    team, pick_no = 2, 11
    table = group_features(state, team, pick_no, universe.group)
    want = np.einsum("rgf,rf->rg", table, wgm[arch])
    got, cross = group_effects(state, team, pick_no, universe.group, GroupWeights(wgm), arch)
    assert got == pytest.approx(want, abs=1e-12)
    assert np.array_equal(cross, cross_state(table))


def test_the_numpy_steps_and_the_compiled_loop_choose_alike() -> None:
    """The same arrays in, the same choices out, with ties and nobody allowed."""
    if not _compiled_available():  # pragma: no cover
        pytest.skip("numba is not available")
    g = np.random.default_rng(1)
    runs, size, styles = 50, 20, 3
    values = g.normal(size=(styles, size)).astype(np.float32)
    values[:, 4] = values[:, 3]  # a tie
    allowed = g.random((runs, size)) < 0.6
    allowed[7] = False  # nobody
    args: dict[str, Any] = dict(
        values=values,
        cross=g.normal(size=(runs, size)).astype(np.float32),
        position=g.normal(size=(runs, 6)).astype(np.float32),
        groups=g.integers(0, 6, size=size),
        allowed=allowed,
        auto=g.random(runs) < 0.3,
        order=g.permutation(size),
        table=g.normal(size=(styles, size + 1)).astype(np.float32),
        arch=g.integers(0, styles, size=runs),
        stack=g.normal(size=(runs, size)).astype(np.float32),
        learned=g.random(runs) < 0.5,
        noise=g.normal(size=(runs, size)).astype(np.float32),
    )
    for drop in ((), ("cross",), ("stack",), ("cross", "stack")):
        use = {k: (pickkernel.EMPTY if k in drop else v) for k, v in args.items()}
        assert np.array_equal(
            pickkernel.choose(**use, compiled=False),  # type: ignore[arg-type]
            pickkernel.choose(**use, compiled=True),  # type: ignore[arg-type]
        )


def _kernel_args(size: int, runs: int = 3, groups: int = 1) -> dict[str, Any]:
    return dict(
        values=np.zeros((1, size), np.float32),
        cross=pickkernel.EMPTY,
        position=np.zeros((runs, groups), np.float32),
        groups=np.zeros(size, np.int64),
        allowed=np.ones((runs, size), np.bool_),
        auto=np.zeros(runs, np.bool_),
        order=np.arange(size),
        table=np.zeros((1, size + 1), np.float32),
        arch=np.zeros(runs, np.int64),
        stack=pickkernel.EMPTY,
        learned=np.ones(runs, np.bool_),
        noise=np.zeros((runs, size), np.float32),
    )


def _ways() -> list[bool]:
    return [False] + ([True] if _compiled_available() else [])


def test_two_players_equal_in_every_part_go_to_the_first() -> None:
    """Equal in value, position, rank part and noise: the first wins, as in numpy's
    argmax (a ``>=`` in the loop would take the last)."""
    kwargs = _kernel_args(4)
    kwargs["values"] = np.array([[0.0, 1.5, 1.5, 0.0]], np.float32)
    kwargs["allowed"] = np.array([[False, True, True, False]] * 3)
    kwargs["noise"] = np.full((3, 4), 0.25, np.float32)
    for compiled in _ways():
        assert pickkernel.choose(**kwargs, compiled=compiled).tolist() == [1, 1, 1]


def test_the_parts_are_added_in_the_models_order() -> None:
    """value 1, cross 1e8, position -1e8: (1 + 1e8) - 1e8 is 0 in float32, but adding
    the last two first gives 1. Player 1's 0.5 sits between."""
    kwargs = _kernel_args(2, groups=2)
    kwargs["groups"] = np.array([0, 1], np.int64)
    kwargs["values"] = np.array([[1.0, 0.5]], np.float32)
    kwargs["cross"] = np.array([[1e8, 0.0]] * 3, np.float32)
    kwargs["position"] = np.array([[-1e8, 0.0]] * 3, np.float32)
    for compiled in _ways():
        assert pickkernel.choose(**kwargs, compiled=compiled).tolist() == [1, 1, 1]


def test_the_position_part_equals_the_table_when_the_caps_bind() -> None:
    """A team with ten of one position (counts / (starters + 1) is past the cap of 3)
    and a streak of ten of it (past the streak cap of 5)."""
    universe = _universe(120)
    spec = make_spec(teams=2, rounds=18)
    state = BatchState(spec, universe.size)
    rbs = [j for j in range(universe.size) if universe.group[j] == universe.group[1]]
    others = [j for j in range(universe.size) if universe.group[j] == universe.group[2]]
    for j, k in zip(rbs[:10], others[:10], strict=True):
        state.apply(0, j, int(universe.group[j]))
        state.apply(1, k, int(universe.group[k]))
    state = state.copy(runs=30)
    assert int(state.run_length[0, 0]) == 10
    group = int(universe.group[1])
    assert state.counts[0, 0, group] / (spec.dedicated[group] + 1.0) > 3.0
    comps = [_weights(1), _weights(2)]
    wgm = np.stack([c.group for c in comps])
    arch = np.random.default_rng(0).integers(0, 2, size=30)
    table = group_features(state, 0, 21, universe.group)
    want = np.einsum("rgf,rf->rg", table, wgm[arch])
    got, cross = group_effects(state, 0, 21, universe.group, GroupWeights(wgm), arch)
    assert got == pytest.approx(want, abs=1e-12)
    assert np.array_equal(cross, cross_state(table))


def test_warming_the_planner_loads_the_compiled_odds_and_needs_both_from_the_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The image's smoke test trusts this answer: it is True only when the planner's
    loop and the odds' loop both came from the cache."""
    from ontheclock.recommend import planner

    pickkernel.disable()
    planner.warm()
    assert pickkernel.enabled()
    for planner_cached in (True, False):
        for odds_cached in (True, False):
            monkeypatch.setattr(planner, "_planner_from_cache", lambda c=planner_cached: c)
            monkeypatch.setattr(pickkernel, "enable", lambda c=odds_cached: c)
            assert planner.warm() is (planner_cached and odds_cached)
