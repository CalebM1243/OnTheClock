"""Own-guys offsets (issue 968): a manager takes players of his earlier drafts again."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from ontheclock.domain.enums import Position
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.features import N_FEATURES, Weights
from ontheclock.prediction.leans import (
    LEAN_NAMES,
    MAX_DRAFTS,
    NL,
    LeanSample,
    LeanWeights,
    build_leans,
    lean_draft,
    lean_features,
    lean_offset,
)
from ontheclock.prediction.live import LivePredictor
from ontheclock.prediction.models import LogitMixture, autopick_init, load_model, save_model
from ontheclock.prediction.priors import EvidenceKind, PastDraft, Starts, starting_points
from ontheclock.prediction.simulate import simulate_availability
from ontheclock.prediction.state import BatchState
from ontheclock.prediction.universe import Universe
from tests.prediction_helpers import follower, make_draft, make_spec, make_table
from tests.unit.test_prediction_priors import POOL, book, live_context, styled_draft

N = 12
CLUBS = ["KC", "KC", "BUF", "BUF", "PHI", "PHI", "DAL", "DAL", "SF", "SF", "MIA", "MIA"]


def _universe() -> Universe:
    """p00..p11 with ADP 6, 12, 18...: on a 2-team board the expected pick is 1, 2, 3..."""
    ids = [f"p{i:02d}" for i in range(N)]
    return Universe.build(
        ids,
        ids,
        [Position.RB] * N,
        [6.0 * (i + 1) for i in range(N)],
        [3.0] * N,
        nfl_teams=CLUBS,
    )


def _earlier(
    *,
    draft_hash: str = "e1",
    season: str = "2026",
    keepers: frozenset[int] = frozenset(),
    managers: dict[int, str | None] | None = None,
) -> CorpusDraft:
    """Two teams, 10 picks, snake: slot 1 holds picks 1, 4, 5, 8, 9; slot 2 the rest.
    Pick 2 takes p10 (so p01 is never taken). Everyone else goes in order."""
    order = ["p00", "p10", "p02", "p03", "p04", "p05", "p06", "p07", "p08", "p09"]
    draft = make_draft(
        [(pid, Position.RB) for pid in order],
        teams=2,
        rounds=5,
        draft_hash=draft_hash,
        season=season,
        keepers=keepers,
    )
    club = {pid: CLUBS[int(pid[1:])] for pid in order}
    picks = tuple(p.model_copy(update={"nfl_team": club[p.player_id]}) for p in draft.picks)
    return draft.model_copy(
        update={"picks": picks, "team_managers": managers or {1: "alice", 2: "bob"}}
    )


def _features(draft: CorpusDraft, account: str = "alice") -> np.ndarray:
    one = lean_draft(draft, account)
    assert one is not None
    from ontheclock.prediction.leans import Lean

    return lean_features(Lean((one,)), _universe())


def test_the_three_features_on_a_hand_made_draft() -> None:
    taken, passed, club = _features(_earlier())
    # Alice (slot 1) took picks 1, 4, 5, 8, 9: p00, p03, p04, p07, p08.
    assert {f"p{i:02d}" for i in np.flatnonzero(taken)} == {"p00", "p03", "p04", "p07", "p08"}
    # p01 (expected pick 2) was never taken: her pick 4 came after it and passed on him.
    # p10 (expected 11) was taken by Bob at 2; p11 (expected 12) was never taken but she
    # had no pick at or after 11. p02 (expected 3) went at 3, before her pick 4. Her own
    # players are not passed.
    assert {f"p{i:02d}" for i in np.flatnonzero(passed)} == {"p01"}
    # club: share of her 5 picks from the player's club, less 1/32, her own player removed.
    # Her clubs: p00 KC, p03 BUF, p04 PHI, p07 DAL, p08 SF: 1/5 each.
    assert club[1] == pytest.approx(1 / 5 - 1 / 32)  # p01 is KC; the KC pick is p00 himself
    assert club[0] == pytest.approx(0 / 5 - 1 / 32)  # p00's own pick is not counted for him
    assert club[10] == pytest.approx(0 - 1 / 32)  # MIA: none


def test_passed_needs_a_pick_at_or_after_the_expected_pick() -> None:
    _, passed, _ = _features(_earlier())
    assert passed[11] == 0.0  # expected pick 12, her last pick was 9
    assert passed[5] == 0.0  # p05 was taken by Bob at 6; she picked at 8 > 6, he was gone
    assert passed[1] == 1.0


def test_kept_players_are_left_out() -> None:
    draft = _earlier(keepers=frozenset({4}))  # pick 4 (p03) is a keeper of slot 1
    taken, _, _ = _features(draft)
    assert taken[3] == 0.0
    assert taken[0] == 1.0
    one = lean_draft(draft, "alice")
    assert one is not None
    assert 4 not in one.mine
    assert len(one.mine) == 4


def test_a_manager_with_no_pick_gets_no_draft() -> None:
    assert lean_draft(_earlier(), "nobody") is None


def test_drafts_average_over_the_earlier_drafts() -> None:
    from ontheclock.prediction.leans import Lean

    a, b = lean_draft(_earlier(), "alice"), lean_draft(_earlier(draft_hash="e2"), "bob")
    assert a is not None
    assert b is not None
    both = lean_features(Lean((a, b)), _universe())
    only = lean_features(Lean((a,)), _universe())
    assert both[0][0] == pytest.approx(0.5)  # alice took p00; bob did not
    assert only[0][0] == 1.0


def test_the_offset_is_the_weighted_sum_and_nothing_gives_none() -> None:
    from ontheclock.prediction.leans import Lean

    one = lean_draft(_earlier(), "alice")
    assert one is not None
    lean = Lean((one,))
    weights = LeanWeights(np.array([1.0, -0.5, 2.0]))
    offset = lean_offset(weights, lean, _universe())
    assert offset is not None
    assert offset.dtype == np.float32
    expected = weights.weights @ lean_features(lean, _universe())
    assert offset == pytest.approx(expected, abs=1e-6)
    assert lean_offset(None, lean, _universe()) is None
    assert lean_offset(LeanWeights(np.zeros(NL)), lean, _universe()) is None
    assert lean_offset(weights, None, _universe()) is None


def test_only_same_season_other_league_drafts_count() -> None:
    room = {"alice", "bob", "carol", "dave"}
    old = _earlier(draft_hash="old", season="2025")
    shared3 = _earlier(draft_hash="s3", managers={1: "alice", 2: "bob"}).model_copy(
        update={"team_managers": {1: "alice", 2: "bob", 3: "carol"}}
    )
    shared2 = _earlier(draft_hash="s2", managers={1: "alice", 2: "bob"})
    elsewhere = _earlier(draft_hash="e", managers={1: "alice", 2: "zed"})
    found = build_leans([old, shared3, shared2, elsewhere], room, ["alice"], "2026")
    assert set(found) == {"alice"}
    # old (other season) and s3 (3 shared managers) are out: s2 and e remain.
    assert len(found["alice"].drafts) == 2
    assert build_leans([old], room, ["alice"], "2026") == {}


def test_at_most_the_most_recent_drafts_are_read() -> None:
    drafts = [_earlier(draft_hash=f"d{i}", managers={1: "alice", 2: f"x{i}"}) for i in range(12)]
    found = build_leans(drafts, {"alice"}, ["alice"], "2026")
    assert len(found["alice"].drafts) == MAX_DRAFTS


def test_only_the_named_accounts_get_a_lean() -> None:
    found = build_leans([_earlier()], {"carol"}, ["alice"], "2026")
    assert set(found) == {"alice"}


# ------------------------------------------------------------------- the model


def _weights(seed: int) -> Weights:
    return Weights.from_vector(np.random.default_rng(seed).normal(scale=0.3, size=N_FEATURES))


def _mixture(leans: LeanWeights | None = None) -> LogitMixture:
    return LogitMixture(
        components=[_weights(1), _weights(2)],
        log_prior=np.log([0.4, 0.4, 0.2]),
        autopick=autopick_init(),
        leans=leans,
    )


def _state(universe: Universe) -> BatchState:
    return BatchState(make_spec(teams=2, rounds=6), universe.size)


def test_the_offset_moves_the_learned_styles_but_not_autopick() -> None:
    universe = _universe()
    state = _state(universe)
    offset = np.zeros(N, dtype=np.float32)
    offset[5] = 1.0
    plain = _mixture().component_log_probs(universe, state, 0, 1)[:, 0, :]
    leaned = _mixture().component_log_probs(universe, state, 0, 1, offset)[:, 0, :]
    for k in (0, 1):
        moved = (leaned[k, 5] - leaned[k, 6]) - (plain[k, 5] - plain[k, 6])
        assert moved == pytest.approx(1.0)
    assert leaned[2] == pytest.approx(plain[2])
    assert np.exp(leaned[:2]).sum(axis=1) == pytest.approx([1.0, 1.0])  # still a distribution


def test_no_offset_means_exactly_todays_numbers() -> None:
    universe = _universe()
    state = _state(universe)
    model = _mixture()
    a = model.component_log_probs(universe, state, 0, 1)
    b = model.component_log_probs(universe, state, 0, 1, None)
    assert np.array_equal(a, b)
    zero = np.zeros(N, dtype=np.float32)
    assert model.component_log_probs(universe, state, 0, 1, zero) == pytest.approx(a)


def test_the_simulation_follows_the_models_own_odds_with_offsets() -> None:
    universe = _universe()
    state = _state(universe)
    model = _mixture()
    offset = np.zeros(N, dtype=np.float32)
    offset[7], offset[3] = 1.5, -1.0
    expected = 1 - np.exp(model.log_probs(universe, state, 0, 1, lean=offset))
    result = simulate_availability(
        model,
        universe,
        state,
        [(0, 1)],
        runs=40_000,
        rng=np.random.default_rng(0),
        offsets={0: offset},
    )
    assert result.p_available == pytest.approx(expected, abs=0.012)
    plain = simulate_availability(
        model, universe, state, [(0, 1)], runs=40_000, rng=np.random.default_rng(0)
    )
    # The offset moved something, and only for the team that has it.
    assert result.p_available[7] < plain.p_available[7] - 0.01
    other = simulate_availability(
        model,
        universe,
        state,
        [(0, 1)],
        runs=40_000,
        rng=np.random.default_rng(0),
        offsets={1: offset},
    )
    assert other.p_available == pytest.approx(plain.p_available)


def test_model_files_keep_the_weights_and_old_files_load_without(tmp_path: Path) -> None:
    model = _mixture(LeanWeights(np.array([1.1, -0.4, 0.9])))
    path = tmp_path / "m.json"
    save_model(model, path)
    loaded = load_model(path)
    assert isinstance(loaded, LogitMixture)
    assert loaded.leans is not None
    assert loaded.leans.weights.tolist() == [1.1, -0.4, 0.9]
    data = json.loads(path.read_text())
    del data["leans"]
    path.write_text(json.dumps(data))
    old = load_model(path)
    assert isinstance(old, LogitMixture)
    assert old.leans is None


def test_weights_are_validated() -> None:
    with pytest.raises(ValueError, match="lean weights"):
        LeanWeights(np.zeros(2))
    with pytest.raises(ValueError, match="lean weights"):
        LeanWeights(np.array([np.nan, 0.0, 0.0]))
    with pytest.raises(ValueError, match="lean weights"):
        LeanWeights(np.array([9.0, 0.0, 0.0]))
    with pytest.raises(ValueError, match="different set"):
        LeanWeights.from_dict({"names": ["a", "b", "c"], "weights": [0, 0, 0]})
    assert LeanWeights(np.zeros(3)).active is False
    assert LeanWeights.from_dict(LeanWeights(np.ones(3)).to_dict()).active
    assert LEAN_NAMES == ("taken", "passed", "club")


# ------------------------------------------------------------- history wiring


def _model_with(leans: LeanWeights | None, strength: float = 8.0) -> LogitMixture:
    best, worst = follower(strength).components[0], follower(-strength).components[0]
    return LogitMixture(components=[best, worst], log_prior=np.log([0.5, 0.5]), leans=leans)


def _past(account: str = "user1") -> PastDraft:
    """An earlier 2026 draft of another league where only ``account`` is known."""
    draft = styled_draft(
        {1: "best"},
        accounts={1: account, 2: "x2", 3: "x3", 4: "x4"},
        draft_hash="elsewhere",
        season="2027",
    )
    return PastDraft(draft, EvidenceKind.SAME_FORMAT)


def test_starting_points_give_a_lean_only_when_the_model_has_weights() -> None:
    history = [_past()]
    off, _ = starting_points(_model_with(None), live_context(), history, book("2027", "2026"))
    zero, _ = starting_points(
        _model_with(LeanWeights(np.zeros(3))), live_context(), history, book("2027", "2026")
    )
    on, _ = starting_points(
        _model_with(LeanWeights(np.array([1.0, 0.0, 0.0]))),
        live_context(),
        history,
        book("2027", "2026"),
    )
    assert isinstance(off, Starts)
    assert off.leans == {}
    assert isinstance(zero, Starts)
    assert zero.leans == {}
    assert isinstance(on, Starts)
    assert set(on.leans) == {"m1"}  # the only manager with a draft elsewhere this season
    assert set(off) == set(on)  # the style starts are the same either way


def test_the_leagues_own_drafts_and_other_seasons_give_no_lean() -> None:
    model = _model_with(LeanWeights(np.array([1.0, 0.0, 0.0])))
    own = PastDraft(styled_draft({}, draft_hash="own", season="2027"), EvidenceKind.LEAGUE)
    last = PastDraft(
        styled_draft({}, season="2026", accounts={1: "user1", 2: "x2", 3: "x3", 4: "x4"}),
        EvidenceKind.SAME_FORMAT,
    )
    priors, _ = starting_points(model, live_context(), [own, last], book("2027", "2026"))
    assert isinstance(priors, Starts)
    assert priors.leans == {}


def test_an_excluded_account_gets_no_lean() -> None:
    model = _model_with(LeanWeights(np.array([1.0, 0.0, 0.0])))
    priors, _ = starting_points(
        model, live_context(), [_past("user1")], book("2027", "2026"), exclude={"user1"}
    )
    assert isinstance(priors, Starts)
    assert priors.leans == {}


def test_without_drops_a_managers_lean_too() -> None:
    model = _model_with(LeanWeights(np.array([1.0, 0.0, 0.0])))
    priors, _ = starting_points(model, live_context(), [_past()], book("2027", "2026"))
    assert isinstance(priors, Starts)
    assert "m1" in priors.leans
    assert "m1" not in priors.without("m1").leans


def test_the_live_predictor_uses_the_lean_and_a_manager_without_one_is_unchanged() -> None:
    from tests.unit.test_prediction_live import engine_with

    model = _model_with(LeanWeights(np.array([2.0, 0.0, 0.0])), strength=0.3)
    predictor = LivePredictor(model, make_table(POOL), runs=100, team_range=None)
    context = live_context()
    with_lean, _ = starting_points(model, context, [_past()], book("2027", "2026"))
    engine = engine_with(context, [])
    live = predictor.rebuild(engine, with_lean)
    assert set(live.offsets) == {live.teams["m1"]}
    plain = predictor.rebuild(engine, Starts(dict(with_lean)))
    assert plain.offsets == {}
    # The predictor runs end to end with offsets, and the lean changes the numbers.
    leaned = predictor.predict(engine, "m2", rng=np.random.default_rng(1), priors=with_lean)
    bare = predictor.predict(
        engine, "m2", rng=np.random.default_rng(1), priors=Starts(dict(with_lean))
    )
    assert [p.p_next for p in leaned.players] != [p.p_next for p in bare.players]


def _samples(truth: np.ndarray, n: int, seed: int) -> list[LeanSample]:
    """Picks drawn from a model whose offsets are ``truth`` times random features."""
    g = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        base = g.normal(size=(2, N))
        base = base - np.logaddexp.reduce(base, axis=-1, keepdims=True)
        feats = np.stack(
            [
                (g.random(N) < 0.2).astype(float),
                (g.random(N) < 0.2).astype(float),
                g.normal(scale=0.6, size=N),
            ]
        )
        mix = np.log(np.array([0.5, 0.5]))
        u = base + (truth @ feats)[None, :]
        u = u - np.logaddexp.reduce(u, axis=-1, keepdims=True)
        p = np.exp(np.logaddexp.reduce(u + mix[:, None], axis=0))
        out.append(LeanSample(base, mix, int(g.choice(N, p=p / p.sum())), feats))
    return out


def test_the_fit_finds_weights_that_made_the_picks() -> None:
    from ontheclock.prediction.leans import fit_lean_weights, lean_nll

    truth = np.array([1.5, -0.5, 1.0])
    samples = _samples(truth, 1500, 0)
    found = fit_lean_weights(samples, autopick=False)
    assert found == pytest.approx(truth, abs=0.4)
    assert lean_nll(found, samples, autopick=False) < lean_nll(np.zeros(3), samples, autopick=False)


def test_with_nothing_to_find_the_fit_stays_near_zero() -> None:
    from ontheclock.prediction.leans import fit_lean_weights

    found = fit_lean_weights(_samples(np.zeros(3), 1500, 1), autopick=False)
    assert np.all(np.abs(found) < 0.4)


def test_the_fit_needs_samples() -> None:
    from ontheclock.prediction.leans import lean_nll

    with pytest.raises(ValueError, match="no samples"):
        lean_nll(np.zeros(3), [], autopick=False)


def test_no_lean_is_built_when_history_is_not_kept_apart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dataclasses import replace

    from ontheclock.prediction import leans as leans_module
    from ontheclock.prediction import priors as priors_module
    from ontheclock.prediction.priors import PriorConfig

    calls: list[int] = []
    real = leans_module.build_leans

    def spy(*args: object, **kwargs: object) -> object:
        calls.append(1)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(priors_module, "build_leans", spy)
    model = _model_with(LeanWeights(np.array([1.0, 0.0, 0.0])))
    priors, _ = starting_points(
        model, live_context(), [_past()], book("2027", "2026"), replace(PriorConfig(), apart=False)
    )
    assert calls == []  # nothing about a person's players is even read
    assert not isinstance(priors, Starts)
    starting_points(model, live_context(), [_past()], book("2027", "2026"))
    assert calls == [1]  # the spy does see the normal case


def test_the_switch_turns_the_weights_off_without_touching_the_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ontheclock.prediction.leans import OFF_ENV, Lean, leans_enabled

    one = lean_draft(_earlier(), "alice")
    assert one is not None
    weights = LeanWeights(np.array([1.0, 0.0, 0.0]))
    assert lean_offset(weights, Lean((one,)), _universe()) is not None
    for word in ("off", "0", "False", " no "):
        monkeypatch.setenv(OFF_ENV, word)
        assert not leans_enabled()
        assert lean_offset(weights, Lean((one,)), _universe()) is None
    monkeypatch.setenv(OFF_ENV, "on")
    assert leans_enabled()
    priors, _ = starting_points(
        _model_with(weights), live_context(), [_past()], book("2027", "2026")
    )
    assert isinstance(priors, Starts)
    assert priors.leans
    monkeypatch.setenv(OFF_ENV, "off")
    priors, _ = starting_points(
        _model_with(weights), live_context(), [_past()], book("2027", "2026")
    )
    assert isinstance(priors, Starts)
    assert not priors.leans


def test_the_command_writes_and_removes_the_weights(tmp_path: Path) -> None:
    import argparse

    from ontheclock.prediction.cli import run

    save_model(_mixture(), tmp_path / "archetypes.json")

    ns = {"weights": [1.4, -0.7, 0.9]}
    assert run(argparse.Namespace(command="leans", models=tmp_path, off=False, **ns)) == 0
    on = load_model(tmp_path / "archetypes.json")
    assert isinstance(on, LogitMixture)
    assert on.leans is not None
    assert on.leans.weights.tolist() == [1.4, -0.7, 0.9]
    assert (tmp_path / "archetypes.json.before-leans").is_file()
    assert run(argparse.Namespace(command="leans", models=tmp_path, weights=None, off=True)) == 0
    off = load_model(tmp_path / "archetypes.json")
    assert isinstance(off, LogitMixture)
    assert off.leans is None
    # The first copy is kept: it still has no weights, and a second write leaves it alone.
    before = load_model(tmp_path / "archetypes.json.before-leans")
    assert isinstance(before, LogitMixture)
    assert before.leans is None
    with pytest.raises(SystemExit, match="within"):
        run(argparse.Namespace(command="leans", models=tmp_path, weights=[9, 0, 0], off=False))
    with pytest.raises(SystemExit, match=r"no archetypes\.json"):
        run(
            argparse.Namespace(
                command="leans", models=tmp_path / "nope", weights=[1, 0, 0], off=False
            )
        )


def test_the_command_refuses_a_model_without_styles_and_leaves_files_alone(
    tmp_path: Path,
) -> None:
    import argparse

    from ontheclock.prediction.cli import run
    from ontheclock.prediction.models import AdpNoiseModel

    path = tmp_path / "archetypes.json"
    save_model(AdpNoiseModel(), path)
    before = path.read_bytes()
    with pytest.raises(SystemExit, match="no draft styles"):
        run(argparse.Namespace(command="leans", models=tmp_path, weights=[1, 0, 0], off=False))
    assert path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["archetypes.json"]


def test_the_command_leaves_no_half_written_file_behind(tmp_path: Path) -> None:
    import argparse

    from ontheclock.prediction.cli import run

    save_model(_mixture(), tmp_path / "archetypes.json")
    run(argparse.Namespace(command="leans", models=tmp_path, weights=[1, 0, 0], off=False))
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "archetypes.json",
        "archetypes.json.before-leans",
    ]
