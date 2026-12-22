"""Style beliefs shared across a draft room, and the start by league format."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import cast

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.special import logsumexp

from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.domain.models import Manager, RosterRequirements, ScoringSettings
from ontheclock.prediction import history_check, history_recovery
from ontheclock.prediction import room as room_module
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.prediction.cpu_seats import model_for_room
from ontheclock.prediction.evaluate import EvalConfig, evaluate
from ontheclock.prediction.features import N_FEATURES, Weights
from ontheclock.prediction.live import LivePredictor, RebuildMemo
from ontheclock.prediction.models import LogitMixture, autopick_init, load_model, save_model
from ontheclock.prediction.priors import EvidenceKind, PriorConfig, StyleEvidence
from ontheclock.prediction.room import (
    FORMAT_NAMES,
    NF,
    SHARE_GRID,
    CrossFit,
    FormatStart,
    RoomFit,
    corpus_features,
    fit_room,
    live_features,
    shared_belief,
    shared_beliefs,
    sharing,
)
from ontheclock.prediction.state import BatchState
from ontheclock.prediction.switching import Switching
from ontheclock.prediction.synthetic import LINEUP
from ontheclock.prediction.training import Prepared, replay
from ontheclock.prediction.universe import Universe
from tests.factories import make_context
from tests.prediction_helpers import make_spec, make_table
from tests.unit.test_prediction_live import PLAYERS, corpus_and_engine

Array = NDArray[np.float64]

_TEAMS = 4
_ROUNDS = 6


def _weights(seed: int, scale: float = 0.3) -> Weights:
    return Weights.from_vector(np.random.default_rng(seed).normal(scale=scale, size=N_FEATURES))


def _model(**changes: object) -> LogitMixture:
    model = LogitMixture(
        components=[_weights(1), _weights(2)],
        log_prior=np.log([0.4, 0.4, 0.2]),
        autopick=autopick_init(),
    )
    return replace(model, **changes)  # type: ignore[arg-type]


def _belief(*p: float) -> Array:
    return np.asarray(np.log(p), dtype=np.float64)


def _room(*beliefs: Array) -> tuple[dict[int, Array], dict[int, Array]]:
    start = _belief(0.4, 0.4, 0.2)
    return dict(enumerate(beliefs)), dict.fromkeys(range(len(beliefs)), start)


# ------------------------------------------------------------------------ sharing


@pytest.mark.parametrize("share", [None, 0.0])
def test_no_share_leaves_the_beliefs_as_they_are(share: float | None) -> None:
    beliefs, starts = _room(_belief(0.7, 0.2, 0.1), _belief(0.1, 0.8, 0.1))
    model = _model(room_share=share)
    assert not sharing(model)
    out = shared_beliefs(model, beliefs, starts)
    assert all(out[t] is beliefs[t] for t in beliefs)


def test_the_formula() -> None:
    beliefs, starts = _room(_belief(0.7, 0.2, 0.1), _belief(0.1, 0.8, 0.1), _belief(0.3, 0.3, 0.4))
    others = (np.exp(beliefs[1]) + np.exp(beliefs[2])) / 2
    prior = 0.25 * np.exp(starts[0]) + 0.75 * others
    expected = np.log(prior) + beliefs[0] - starts[0]
    expected -= logsumexp(expected)
    out = shared_beliefs(_model(room_share=0.75), beliefs, starts)
    np.testing.assert_allclose(out[0], expected)
    assert logsumexp(out[2]) == pytest.approx(0.0)


def test_opposite_teams_pull_each_other_and_own_evidence_still_wins() -> None:
    model = _model(room_share=0.9)
    start = model.start()
    evidence = _belief(0.6, 0.2, 0.2)
    against = _belief(0.2, 0.6, 0.2)
    beliefs = {0: model.update(start, evidence), 1: model.update(start, against)}
    starts = {0: start, 1: start}
    out = shared_beliefs(model, beliefs, starts)
    assert out[0][0] < beliefs[0][0]
    assert out[1][1] < beliefs[1][1]
    for _ in range(30):
        beliefs[0] = model.update(beliefs[0], evidence)
        beliefs[1] = model.update(beliefs[1], against)
    out = shared_beliefs(model, beliefs, starts)
    assert np.exp(out[0][0]) > 0.99
    assert np.exp(out[1][1]) > 0.99


def test_a_room_of_one_and_a_model_with_switching_are_left_alone() -> None:
    beliefs, starts = _room(_belief(0.7, 0.2, 0.1))
    assert shared_beliefs(_model(room_share=0.9), beliefs, starts)[0] is beliefs[0]
    rates = Switching(leave=0.01, back=0.1)
    switching = _model(room_share=0.9, switching=rates)
    assert not sharing(switching)
    two, at = _room(_belief(0.7, 0.2, 0.1), _belief(0.1, 0.8, 0.1))
    assert shared_belief(switching, two, at, 0) is two[0]


# ------------------------------------------------------------------- format start


def _format(rounds_weight: float = 0.0, columns: int = 3) -> FormatStart:
    weights = np.zeros((NF, columns))
    weights[FORMAT_NAMES.index("rounds"), 0] = rounds_weight
    return FormatStart(weights)


def test_the_format_moves_the_start_and_the_empty_seat_share_keeps_its_place() -> None:
    model = _model(format_start=_format(2.0), empty_seat_autopick=0.5)
    features = np.zeros(NF)
    features[FORMAT_NAMES.index("rounds")] = 1.0
    moved = model.start(format_features=features)
    assert moved[0] > model.log_prior[0]
    np.testing.assert_allclose(model.start(), model.log_prior)
    empty = model.start(empty_seat=True, format_features=features)
    assert np.exp(empty[-1]) == pytest.approx(0.5)
    assert empty[0] - empty[1] == pytest.approx(moved[0] - moved[1])


def test_bad_values_are_refused() -> None:
    with pytest.raises(ValueError, match="room share"):
        _model(room_share=1.0)
    with pytest.raises(ValueError, match="columns"):
        _model(format_start=_format(columns=2))
    with pytest.raises(ValueError, match="finite"):
        FormatStart(np.zeros((2, 3)))
    data = _format().to_dict() | {"names": ["other"]}
    with pytest.raises(ValueError, match="retrain"):
        FormatStart.from_dict(data)


def test_the_live_draft_reads_the_same_features_as_the_corpus() -> None:
    draft, _ = corpus_and_engine(PLAYERS, upto=0)
    draft = draft.model_copy(
        update={"ppr": 1.0, "te_premium": 0.5, "start_week": "2026-W40", "superflex": False}
    )
    lineup = [slot for slot, n in draft.roster_slots.items() for _ in range(n)]
    context = make_context(teams=draft.teams, rounds=draft.rounds).model_copy(
        update={
            "roster": RosterRequirements.from_slot_list(lineup),
            "scoring": ScoringSettings(points_per_reception=1.0, te_reception_bonus=0.5),
            "start_time": None,
        }
    )
    late = draft.model_copy(update={"start_week": None})
    np.testing.assert_array_equal(live_features(context), corpus_features(late))
    in_season = corpus_features(draft)[FORMAT_NAMES.index("in_season")]
    assert in_season == 1.0
    assert corpus_features(draft)[FORMAT_NAMES.index("bench")] == pytest.approx(
        draft.roster_slots.get(RosterSlot.BENCH, 0) / 6 - 1
    )


# ------------------------------------------------------------------------ storage


def test_model_files_keep_both_and_old_files_give_identical_odds(tmp_path: Path) -> None:
    model = _model(room_share=0.9, format_start=_format(0.5))
    path = tmp_path / "m.json"
    save_model(model, path)
    loaded = load_model(path)
    assert isinstance(loaded, LogitMixture)
    assert loaded.room_share == 0.9
    assert loaded.format_start is not None
    assert loaded.format_start.weights.tolist() == _format(0.5).weights.tolist()
    data = json.loads(path.read_text())
    del data["room_share"], data["format_start"]
    path.write_text(json.dumps(data))
    old = load_model(path)
    assert isinstance(old, LogitMixture)
    assert old.room_share is None
    assert old.format_start is None
    _, engine = corpus_and_engine(PLAYERS, upto=9)
    reports = [
        LivePredictor(m, make_table(), runs=200, team_range=None).predict(
            engine, "m2", rng=np.random.default_rng(1)
        )
        for m in (old, _model())
    ]
    assert reports[0] == reports[1]


def test_a_room_of_computer_seats_does_not_share() -> None:
    model = _model(room_share=0.9, format_start=_format(0.5))
    mock = make_context(teams=2, rounds=6).model_copy(update={"league_id": None})
    empty = Manager(platform_id="m2", has_account=False)
    mock = mock.model_copy(update={"managers": (mock.managers[0], empty)})
    read = model_for_room(model, mock)
    assert isinstance(read, LogitMixture)
    assert read.room_share is None
    assert read.format_start is None


# ----------------------------------------------------- evaluation and live agree


def test_the_evaluation_and_the_live_draft_turn_beliefs_into_odds_alike() -> None:
    """Replays one draft both ways with sharing and a format start: the evaluation's
    summed log-loss must be what the live state's own beliefs give pick by pick."""
    model = _model(room_share=0.9, format_start=_format(1.5))
    draft, _ = corpus_and_engine(PLAYERS, upto=16)
    predictor = LivePredictor(model, make_table(), team_range=None)
    live_at = {}
    for upto in range(16):
        _, engine = corpus_and_engine(PLAYERS, upto=upto)
        live_at[upto + 1] = predictor.rebuild(engine)
    universe = live_at[1].universe
    spec = live_at[1].spec
    expected = 0.0
    for step in replay(draft, universe, spec):
        if step.chosen < 0:
            continue
        live = live_at[step.pick.pick_no]
        lp = model.log_probs(
            universe, step.state, step.team, step.pick.pick_no, live.beliefs()[step.team]
        )
        expected -= float(lp[step.chosen])
    config = EvalConfig(sim_runs=20)
    scored = evaluate({"shared": model}, [(draft, universe, spec)], config)["shared"]
    assert scored.log_loss * scored.picks == pytest.approx(expected)
    alone = evaluate({"alone": replace(model, room_share=None)}, [(draft, universe, spec)], config)
    assert alone["alone"].log_loss != pytest.approx(scored.log_loss)


# ------------------------------------------------------------------ history tools


def _evidence(model: LogitMixture) -> dict[int, list[StyleEvidence]]:
    seen = np.array([-5.0, -30.0, -30.0])[: model.n_components]
    return {0: [StyleEvidence("a", "2025", EvidenceKind.LEAGUE, 12, seen)]}


@pytest.mark.parametrize("share", [None, 0.9])
def test_history_check_scores_only_managers_with_history(share: float | None) -> None:
    model = _model(room_share=share)
    draft, _ = corpus_and_engine(PLAYERS, upto=16)
    config = history_check.HistoryCheckConfig()
    picks, _, sums = history_check._score_draft(
        model, draft, make_table(), _evidence(model), {"none": None, "live": PriorConfig()}, config
    )
    assert picks == 4
    assert sums["live"][0] != sums["none"][0]
    recovery = history_recovery.score_draft(
        model, draft, make_table(), _evidence(model), PriorConfig(), PriorConfig(max_weight=0.3)
    )
    assert recovery is not None
    cells = recovery.cells.values()
    assert sum(cell.picks for cell in cells) > 0
    assert sum(recovery.managers.values()) <= 1


def test_sharing_changes_what_history_check_scores() -> None:
    draft, _ = corpus_and_engine(PLAYERS, upto=16)
    config = history_check.HistoryCheckConfig()
    totals = [
        history_check._score_draft(
            model, draft, make_table(), _evidence(model), {"none": None}, config
        )[2]["none"][0]
        for model in (_model(), _model(room_share=0.9))
    ]
    assert totals[0] != pytest.approx(totals[1])


# ------------------------------------------------------------------------ fitting


def _universe() -> Universe:
    positions = [Position.QB, Position.RB, Position.WR, Position.TE]
    players = [f"p{i}" for i in range(40)]
    return Universe.build(
        players,
        players,
        [positions[i % 4] for i in range(40)],
        [float(i + 1) for i in range(40)],
        [6.0] * 40,
    )


def _styles() -> LogitMixture:
    return LogitMixture(components=[_weights(3, 0.8), _weights(4, 0.8)], log_prior=np.log([1, 1]))


def _drafts(
    style_of: Callable[[np.random.Generator, int], list[int]], count: int = 40
) -> list[Prepared]:
    """Drafts in which team ``t`` draws every pick from the style ``style_of`` gives it;
    every other pair of drafts has a round more."""
    model, universe = _styles(), _universe()
    rng = np.random.default_rng(7)
    out = []
    for d in range(count):
        spec = make_spec(teams=_TEAMS, rounds=_ROUNDS + d // 2 % 2)
        styles = style_of(rng, d)
        state = BatchState(spec, universe.size)
        picks = []
        for n in range(1, spec.total_picks + 1):
            team = int(spec.order[n - 1])
            lp = model.component_log_probs(universe, state, team, n)[styles[team], 0, :]
            p = np.exp(lp - np.max(lp))
            j = int(rng.choice(universe.size, p=p / p.sum()))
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
                )
            )
        draft = CorpusDraft(
            platform="test",
            draft_hash=f"r{d}",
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


@pytest.mark.timeout(120)
def test_rooms_that_share_a_style_adopt_sharing() -> None:
    fit = fit_room(_styles(), _drafts(lambda rng, d: [int(rng.integers(2))] * _TEAMS))
    assert fit.room_share is not None
    assert fit.room_share >= 0.5
    assert fit.share_test.gain
    assert [s for s, _ in fit.grid] == list(SHARE_GRID)
    assert fit.to_dict()["adopted"] is True
    # A coin toss per room has nothing to do with its format.
    assert fit.format_start is None


@pytest.mark.timeout(120)
def test_independent_styles_adopt_nothing() -> None:
    fit = fit_room(_styles(), _drafts(lambda rng, d: rng.integers(2, size=_TEAMS).tolist()))
    assert fit.room_share is None
    assert fit.format_start is None
    assert fit.format_test is None
    assert fit.to_dict()["format_start"] is None


@pytest.mark.timeout(120)
def test_a_format_that_decides_the_style_adopts_the_format_start() -> None:
    fit = fit_room(_styles(), _drafts(lambda rng, d: [d // 2 % 2] * _TEAMS, 60))
    assert fit.room_share is not None
    assert fit.format_start is not None
    assert fit.format_test is not None
    assert fit.format_test.gain
    assert fit.to_dict()["format_start"]["adopted"] is True


def test_nothing_to_fit_on_adopts_nothing() -> None:
    fit = fit_room(_styles(), [])
    assert fit.room_share is None
    assert fit.drafts == 0


def test_the_others_in_the_room_count_with_their_own_histories() -> None:
    """A leaguemate's history prior reaches my odds through the room mean, not only
    their own: the others' beliefs start where their histories put them."""
    model = _model(room_share=0.9)
    _, engine = corpus_and_engine(PLAYERS, upto=0)
    predictor = LivePredictor(model, make_table(), team_range=None)
    plain = predictor.rebuild(engine)
    leaguemate = predictor.rebuild(engine, {"m2": _belief(0.9, 0.05, 0.05)})
    me, them = plain.teams["m1"], plain.teams["m2"]
    np.testing.assert_allclose(leaguemate.log_posteriors[me], plain.log_posteriors[me])
    assert leaguemate.beliefs()[me][0] > plain.beliefs()[me][0]
    np.testing.assert_allclose(leaguemate.starts[them], _belief(0.9, 0.05, 0.05))


# ------------------------------------------------------------------- adoption rule


@pytest.mark.parametrize(
    ("change", "interval", "gain"),
    [
        (-0.01, (-0.02, -0.005), True),
        (-0.01, (-0.02, 0.001), False),
        (0.01, (-0.02, -0.005), False),
    ],
)
def test_a_gain_needs_a_lower_loss_and_an_interval_below_zero(
    change: float, interval: tuple[float, float], gain: bool
) -> None:
    assert CrossFit(change, interval).gain is gain


def _fit_losses(monkeypatch: pytest.MonkeyPatch, table: list[dict[float, float]]) -> RoomFit:
    """``fit_room`` on made-up rooms whose summed loss at each share is given (shares
    left out lose nothing)."""
    rooms = [
        room_module._Room((False,) * _TEAMS, np.zeros(NF), ((i, np.zeros(1)),) * 10)
        for i in range(len(table))
    ]
    monkeypatch.setattr(room_module, "_collect", lambda model, prepared: rooms)
    monkeypatch.setattr(
        room_module,
        "_loss",
        lambda model, room, share: table[room.picks[0][0]].get(share, 0.0),
    )
    monkeypatch.setattr(room_module, "_fit_format", lambda model, rooms: _format())
    return fit_room(_styles(), [])


def test_a_gain_that_one_draft_could_explain_is_not_adopted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    table = [{0.5: 0.1} for _ in range(20)]
    table[0] = table[1] = {0.5: -5.0}
    fit = _fit_losses(monkeypatch, table)
    assert fit.share_test.change < 0 < fit.share_test.interval[1]
    assert fit.room_share is None


def test_each_half_is_scored_with_the_share_chosen_on_the_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Each half likes its own share and dislikes the other's; over all drafts 0.5 is
    # best, and scoring it in sample would look like a gain.
    even, odd = {0.25: -1.0, 0.9: 1.0, 0.5: -0.1}, {0.25: 1.0, 0.9: -1.0, 0.5: -0.1}
    fit = _fit_losses(monkeypatch, [even, odd] * 10)
    assert fit.fitted_share == 0.5
    assert fit.share_test.change > 0
    assert fit.room_share is None


# ----------------------------------------------------------------- format details


def _context_features(**changes: object) -> Array:
    """The features of a live draft that differs from a plain one by ``changes``."""
    given: dict[str, object] = {
        "ppr": 0.5,
        "tep": 0.0,
        "week": 30,
        "kicker": True,
        "defense": True,
        "teams": 12,
        "rounds": 16,
    } | changes
    lineup = [RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, *[RosterSlot.BENCH] * 6]
    lineup += [RosterSlot.K] if given["kicker"] else [RosterSlot.RB]
    lineup += [RosterSlot.DEF] if given["defense"] else [RosterSlot.WR]
    teams, rounds = cast(int, given["teams"]), cast(int, given["rounds"])
    context = make_context(teams=teams, rounds=rounds).model_copy(
        update={
            "roster": RosterRequirements.from_slot_list(lineup),
            "scoring": ScoringSettings(
                points_per_reception=cast(float, given["ppr"]),
                te_reception_bonus=cast(float, given["tep"]),
            ),
            "start_time": datetime.fromisocalendar(2026, cast(int, given["week"]), 3),
        }
    )
    return live_features(context)


@pytest.mark.parametrize(
    ("changes", "name", "value"),
    [
        ({"week": 38}, "in_season", 1.0),
        ({"week": 9}, "in_season", 1.0),
        ({"week": 10}, "in_season", 0.0),
        ({"week": 37}, "in_season", 0.0),
        ({"ppr": 0.75}, "full_ppr", 1.0),
        ({"ppr": 0.74}, "full_ppr", 0.0),
        ({"kicker": False}, "kicker", 0.0),
        ({"defense": False}, "defense", 0.0),
        ({"tep": 0.5}, "te_premium", 1.0),
        ({}, "te_premium", 0.0),
        ({}, "kicker", 1.0),
        ({}, "defense", 1.0),
        ({"teams": 6}, "teams", -0.5),
        ({"rounds": 8}, "rounds", -0.5),
    ],
)
def test_each_format_feature_reads_its_own_setting(
    changes: dict[str, object], name: str, value: float
) -> None:
    base, moved = _context_features(), _context_features(**changes)
    at = FORMAT_NAMES.index(name)
    assert moved[at] == value
    np.testing.assert_array_equal(np.delete(moved, at), np.delete(base, at))


@pytest.mark.parametrize("penalty", [0.05, 1.0])
def test_the_format_fit_minimises_the_penalised_loss(
    monkeypatch: pytest.MonkeyPatch, penalty: float
) -> None:
    monkeypatch.setattr(room_module, "FORMAT_L2", penalty)
    model = _styles()
    rooms = room_module._collect(model, _drafts(lambda rng, d: [d // 2 % 2] * _TEAMS, 12))
    weights = room_module._fit_format(model, rooms).weights
    x = np.stack([r.features for r in rooms])
    y = np.stack([room_module._room_mean(model, r) for r in rooms])
    z = x @ weights + model.log_prior
    predicted = np.exp(z - logsumexp(z, axis=1, keepdims=True))
    gradient = x.T @ (predicted - y) / len(x)
    gradient[1:] += 2 * penalty * weights[1:]
    np.testing.assert_allclose(gradient, 0.0, atol=1e-4)
    assert np.abs(weights[1:]).max() > 0


def test_a_carried_forward_state_shares_like_a_rebuilt_one() -> None:
    predictor = LivePredictor(_model(room_share=0.9), make_table(), runs=200, team_range=None)
    memo = RebuildMemo()
    for upto in (3, 9):
        _, engine = corpus_and_engine(PLAYERS, upto=upto)
        carried, fresh = (
            predictor.predict(engine, "m2", rng=np.random.default_rng(1), memo=held)
            for held in (memo, None)
        )
        assert carried == fresh
