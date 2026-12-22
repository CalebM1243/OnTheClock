"""A manager's past drafts kept apart from the room's shared belief."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.special import logsumexp

from ontheclock.prediction import history_check, history_recovery
from ontheclock.prediction.live import LivePredictor, LiveState, RebuildMemo
from ontheclock.prediction.models import LogitMixture
from ontheclock.prediction.priors import (
    EvidenceKind,
    PastDraft,
    PriorConfig,
    Starts,
    StyleEvidence,
    blend,
    from_league,
)
from ontheclock.prediction.room import Apart, shared_belief, shared_beliefs, stand_apart
from ontheclock.prediction.switching import Switching
from ontheclock.prediction.training import replay
from tests.prediction_helpers import best_or_worst, make_table
from tests.unit.test_prediction_live import PLAYERS, corpus_and_engine
from tests.unit.test_prediction_priors import (
    book,
    live_context,
    starting_points,
    styled_draft,
)
from tests.unit.test_prediction_room import _belief, _evidence, _format, _model

Array = NDArray[np.float64]

POPULATION = _belief(0.4, 0.4, 0.2)
HISTORY = _belief(0.7, 0.2, 0.1)
SHARE = 0.9


def _norm(log_p: Array) -> Array:
    return np.asarray(log_p - logsumexp(log_p))


def _apart(starts: dict[int, Array], league: set[int], *teams: int) -> dict[int, Apart]:
    model = _model(room_share=SHARE)
    return stand_apart(model, starts, dict.fromkeys(teams, POPULATION), league)


def test_the_formula_for_another_leagues_history() -> None:
    """The reference is the population: the room's start times history / population."""
    starts = {0: HISTORY, 1: POPULATION, 2: POPULATION}
    beliefs = {0: HISTORY, 1: _belief(0.1, 0.8, 0.1), 2: _belief(0.2, 0.6, 0.2)}
    apart = _apart(starts, set(), 0)
    np.testing.assert_allclose(apart[0].lean, HISTORY - POPULATION)
    mean = (np.exp(beliefs[1]) + np.exp(beliefs[2])) / 2
    room = (1 - SHARE) * np.exp(POPULATION) + SHARE * mean
    expected = _norm(np.log(room) + HISTORY - POPULATION)
    got = shared_belief(_model(room_share=SHARE), beliefs, starts, 0, apart)
    np.testing.assert_allclose(got, expected)
    # The teams without a history are shared as before, and see the history team's belief.
    plain = shared_beliefs(_model(room_share=SHARE), beliefs, starts)
    both = shared_beliefs(_model(room_share=SHARE), beliefs, starts, apart)
    np.testing.assert_allclose(both[1], plain[1])
    assert not np.allclose(both[0], plain[0])


def test_before_any_pick_a_history_from_elsewhere_is_the_teams_whole_start() -> None:
    """Nobody has picked: the room is the population, so the history start stands in
    full (as a start of its own it would count for a tenth here)."""
    starts = {0: HISTORY, 1: POPULATION, 2: POPULATION}
    model = _model(room_share=SHARE)
    got = shared_belief(model, starts, starts, 0, _apart(starts, set(), 0))
    np.testing.assert_allclose(got, HISTORY)
    diluted = shared_belief(model, starts, starts, 0)
    assert abs(np.exp(diluted[0]) - 0.4) < abs(np.exp(got[0]) - 0.4) / 5


def test_league_history_the_whole_room_shares_is_not_counted_twice() -> None:
    """Every team's past drafts of this league say the same thing: that is the room,
    which the others' beliefs already carry, so nothing is left to set a team apart."""
    starts = dict.fromkeys(range(3), HISTORY)
    apart = _apart(starts, {0, 1, 2}, 0, 1, 2)
    for team in range(3):
        np.testing.assert_allclose(apart[team].lean, np.zeros(3), atol=1e-12)
    beliefs = {0: HISTORY, 1: _belief(0.8, 0.1, 0.1), 2: _belief(0.6, 0.3, 0.1)}
    mean = (np.exp(beliefs[1]) + np.exp(beliefs[2])) / 2
    expected = np.log((1 - SHARE) * np.exp(POPULATION) + SHARE * mean)
    got = shared_belief(_model(room_share=SHARE), beliefs, starts, 0, apart)
    np.testing.assert_allclose(got, _norm(expected))
    # Held against the population instead, the same history would be put on top of a
    # room that already has it.
    twice = shared_belief(
        _model(room_share=SHARE), beliefs, starts, 0, _apart(starts, set(), 0, 1, 2)
    )
    assert twice[0] > got[0]


def test_in_a_league_only_what_differs_from_the_leaguemates_is_kept() -> None:
    mine, theirs = _belief(0.2, 0.7, 0.1), HISTORY
    starts = {0: mine, 1: theirs, 2: theirs}
    apart = _apart(starts, {0, 1, 2}, 0, 1, 2)
    np.testing.assert_allclose(apart[0].lean, mine - theirs)
    got = shared_belief(_model(room_share=SHARE), starts, starts, 0, apart)
    plain = shared_belief(_model(room_share=SHARE), starts, starts, 0)
    assert got[1] > plain[1]  # the manager's own lean towards the second style is kept
    # A league seat with nobody else in the room is held against the population.
    alone = _apart({0: mine}, {0}, 0)
    np.testing.assert_allclose(alone[0].lean, mine - POPULATION)


def test_the_teams_own_picks_still_overturn_its_history() -> None:
    starts = {0: HISTORY, 1: POPULATION, 2: POPULATION}
    evidence = np.array([-40.0, -2.0, -40.0])
    beliefs = {**starts, 0: _norm(HISTORY + evidence)}
    got = shared_belief(_model(room_share=SHARE), beliefs, starts, 0, _apart(starts, set(), 0))
    assert np.exp(got[1]) > 0.999


@pytest.mark.parametrize(
    "changes",
    [{"room_share": None}, {"room_share": 0.0}, {"room_share": 0.9, "switching": True}],
)
def test_a_model_that_does_not_share_keeps_the_history_start(changes: dict[str, object]) -> None:
    if changes.get("switching"):
        changes = {**changes, "switching": Switching(leave=0.01, back=0.1)}
    model = _model(**changes)
    starts = {0: model.start(HISTORY), 1: model.start(), 2: model.start()}
    apart = stand_apart(model, starts, {0: model.start()}, {0})
    assert apart == {}
    np.testing.assert_array_equal(shared_belief(model, starts, starts, 0, apart), starts[0])


def test_a_room_of_one_keeps_the_history_start() -> None:
    starts = {0: HISTORY}
    got = shared_belief(_model(room_share=SHARE), starts, starts, 0, _apart(starts, set(), 0))
    np.testing.assert_array_equal(got, HISTORY)


# --------------------------------------------------------------------- the priors


def _league_item(kind: EvidenceKind, picks: int = 12, season: str = "2025") -> StyleEvidence:
    return StyleEvidence("a", season, kind, picks, np.zeros(3))


def test_only_league_drafts_that_count_make_a_history_the_leagues_own() -> None:
    assert from_league([_league_item(EvidenceKind.LEAGUE)], "2026")
    assert not from_league([_league_item(EvidenceKind.SAME_FORMAT)], "2026")
    assert not from_league([_league_item(EvidenceKind.LEAGUE, picks=2)], "2026")
    assert not from_league([_league_item(EvidenceKind.LEAGUE, season="2027")], "2026")
    no_league = PriorConfig(league_weight=0.0)
    assert not from_league([_league_item(EvidenceKind.LEAGUE)], "2026", no_league)
    assert not from_league([], "2026")


def test_starting_points_say_whose_history_is_the_leagues_own() -> None:
    model = best_or_worst()
    context = live_context({1: "user1", 2: "user2", 3: "user3", 4: "user4"})
    league = [PastDraft(styled_draft({2: "worst"}))]
    priors, _ = starting_points(model, context, league, book("2026"))
    assert isinstance(priors, Starts)
    assert priors.same_league == frozenset(priors) != frozenset()
    elsewhere = [PastDraft(styled_draft({2: "worst"}), EvidenceKind.SAME_FORMAT)]
    priors, _ = starting_points(model, context, elsewhere, book("2026"))
    assert isinstance(priors, Starts)
    assert priors
    assert priors.same_league == frozenset()
    before, _ = starting_points(model, context, league, book("2026"), PriorConfig(apart=False))
    assert not isinstance(before, Starts)
    assert before
    assert Starts().same_league == frozenset()
    assert Starts() == {}


def test_leaving_a_manager_out_keeps_the_rest_and_whose_history_is_the_leagues() -> None:
    starts = Starts({"m1": HISTORY, "m2": HISTORY, "m3": POPULATION}, {"m1", "m2"})
    left = starts.without("m2")
    assert isinstance(left, Starts)
    assert set(left) == {"m1", "m3"}
    assert left.same_league == {"m1"}
    assert set(starts) == {"m1", "m2", "m3"}  # the original is not changed
    assert starts.without("nobody") == starts
    assert starts.without("nobody").same_league == starts.same_league


# ----------------------------------------------------------------- the live draft


def _live(priors: dict[str, Array] | None, upto: int = 0) -> tuple[LivePredictor, LiveState]:
    predictor = LivePredictor(_model(room_share=SHARE), make_table(), runs=200, team_range=None)
    _, engine = corpus_and_engine(PLAYERS, upto=upto)
    return predictor, predictor.rebuild(engine, priors)


def test_the_live_draft_keeps_a_history_apart_only_when_the_priors_say_whose() -> None:
    plain = {"m2": HISTORY}
    _, before = _live(plain)
    _, elsewhere = _live(Starts(plain))
    _, league = _live(Starts(plain, {"m2"}))
    team = before.teams["m2"]
    assert before.apart == {}
    assert set(elsewhere.apart) == set(league.apart) == {team}
    # Nobody has picked: a history from elsewhere stands whole, and a league history
    # held against leaguemates without one (the population) does too.
    np.testing.assert_allclose(elsewhere.beliefs()[team], HISTORY)
    np.testing.assert_allclose(league.beliefs()[team], HISTORY)
    assert not np.allclose(before.beliefs()[team], HISTORY)
    # The stored beliefs, which the others' means are taken from, are the same.
    for state in (elsewhere, league):
        for t, belief in before.log_posteriors.items():
            np.testing.assert_allclose(state.log_posteriors[t], belief)


def test_league_histories_that_agree_leave_the_live_room_as_it_was_shared() -> None:
    everyone = {f"m{i}": HISTORY for i in range(1, 5)}
    _, before = _live(everyone, upto=6)
    _, league = _live(Starts(everyone, set(everyone)), upto=6)
    for team, belief in league.beliefs().items():
        base = league.apart[team].base
        np.testing.assert_allclose(base, POPULATION)
        np.testing.assert_allclose(league.apart[team].lean, 0.0, atol=1e-12)
        assert belief.shape == before.beliefs()[team].shape


def test_a_carried_forward_state_is_rebuilt_when_whose_history_it_is_changes() -> None:
    predictor = LivePredictor(_model(room_share=SHARE), make_table(), runs=200, team_range=None)
    memo = RebuildMemo()
    plain = {"m1": HISTORY, "m3": _belief(0.2, 0.7, 0.1)}
    reports = []
    for priors in (plain, Starts(plain), Starts(plain, {"m1", "m3"}), Starts(plain, {"m1", "m3"})):
        _, engine = corpus_and_engine(PLAYERS, upto=5)
        carried, fresh = (
            predictor.predict(engine, "m2", priors=priors, rng=np.random.default_rng(1), memo=held)
            for held in (memo, None)
        )
        assert carried == fresh
        reports.append(carried)
    assert reports[0] != reports[1] != reports[2]
    assert reports[2] == reports[3]


# ------------------------------------------------------------------ history tools


def _both(model: LogitMixture) -> tuple[float, float]:
    draft, _ = corpus_and_engine(PLAYERS, upto=16)
    variants: dict[str, PriorConfig | None] = {
        "apart": PriorConfig(),
        "start only": PriorConfig(apart=False),
    }
    sums = history_check._score_draft(
        model, draft, make_table(), _evidence(model), variants, history_check.HistoryCheckConfig()
    )[2]
    return sums["apart"][0], sums["start only"][0]


def test_the_history_check_holds_the_two_forms_against_each_other() -> None:
    apart, start_only = _both(_model(room_share=SHARE))
    assert apart != pytest.approx(start_only)
    apart, start_only = _both(_model())
    assert apart == pytest.approx(start_only)


def test_the_recovery_breakdown_scores_the_baseline_in_its_own_form() -> None:
    model = _model(room_share=SHARE)
    draft, _ = corpus_and_engine(PLAYERS, upto=16)

    def baseline_loss(baseline: PriorConfig) -> float:
        out = history_recovery.score_draft(
            model, draft, make_table(), _evidence(model), PriorConfig(), baseline
        )
        assert out is not None
        return sum(cell.baseline for cell in out.cells.values())

    same = baseline_loss(PriorConfig())
    assert baseline_loss(PriorConfig(apart=False)) != pytest.approx(same)


def _two_histories(model: LogitMixture, second: EvidenceKind) -> dict[int, list[StyleEvidence]]:
    """Team 0 has a league draft; team 2 a draft of the ``second`` kind that points
    somewhere else, so that team 0's leaguemates do not start at the population."""
    return {
        0: [StyleEvidence("a", "2025", EvidenceKind.LEAGUE, 12, np.array([-5.0, -30.0, -30.0]))],
        2: [StyleEvidence("c", "2025", second, 12, np.array([-30.0, -5.0, -30.0]))],
    }


SAME_PULL = PriorConfig(same_format_weight=PriorConfig().league_weight)
"""A draft from elsewhere pulls like a league draft: the starts are the same whatever
the kind, and only what each history is held against differs."""


def test_the_history_check_holds_a_league_history_against_the_leaguemates() -> None:
    model = _model(room_share=SHARE)
    draft, _ = corpus_and_engine(PLAYERS, upto=16)
    spec_teams = range(4)
    nones = {t: model.start() for t in spec_teams}
    evidence = _two_histories(model, EvidenceKind.SAME_FORMAT)
    starts = {
        t: model.start(blend(model, evidence[t], draft.season, SAME_PULL)[0])
        if t in evidence
        else nones[t]
        for t in spec_teams
    }
    apart = history_recovery.apart_for(model, draft.season, starts, nones, evidence, SAME_PULL)
    assert set(apart) == {0, 2}
    leaguemates = np.log(np.mean([np.exp(starts[t]) for t in (1, 2, 3)], axis=0))
    np.testing.assert_allclose(apart[0].lean, starts[0] - leaguemates)
    np.testing.assert_allclose(apart[2].lean, starts[2] - POPULATION)
    assert history_recovery.apart_for(model, draft.season, starts, nones, evidence, None) == {}
    start_only = replace(SAME_PULL, apart=False)
    assert (
        history_recovery.apart_for(model, draft.season, starts, nones, evidence, start_only) == {}
    )

    def scored(kind: EvidenceKind) -> float:
        both = _two_histories(model, EvidenceKind.LEAGUE)
        both[0] = [replace(both[0][0], kind=kind)]
        return history_check._score_draft(
            model,
            draft,
            make_table(),
            both,
            {"live": SAME_PULL},
            history_check.HistoryCheckConfig(),
        )[2]["live"][0]

    # The same starts either way: only the reference of team 0's history differs.
    assert scored(EvidenceKind.LEAGUE) != pytest.approx(scored(EvidenceKind.SAME_FORMAT))


def test_the_live_draft_and_the_history_check_score_a_room_alike() -> None:
    """One room with a format start (so that a team's start without history is not
    the population), a league history and one from elsewhere: the history check's
    summed log-loss is what the live state's own beliefs give pick by pick."""
    model = _model(room_share=SHARE, format_start=_format(1.5))
    draft, _ = corpus_and_engine(PLAYERS, upto=16)
    evidence = _two_histories(model, EvidenceKind.SAME_FORMAT)
    config = PriorConfig()
    priors = Starts(
        {
            f"m{t + 1}": blend(model, items, draft.season, config)[0]
            for t, items in evidence.items()
        },
        {"m1"},
    )
    predictor = LivePredictor(model, make_table(), team_range=None)
    live_at = {}
    for upto in range(16):
        _, engine = corpus_and_engine(PLAYERS, upto=upto)
        live_at[upto + 1] = predictor.rebuild(engine, priors)
    first = live_at[1]
    assert {first.teams["m1"], first.teams["m3"]} == {0, 2}
    assert not np.allclose(first.apart[0].base, POPULATION)  # the format moved it
    expected = 0.0
    for step in replay(draft, first.universe, first.spec):
        if step.chosen < 0 or step.team not in evidence:
            continue
        live = live_at[step.pick.pick_no]
        lp = model.log_probs(
            live.universe, step.state, step.team, step.pick.pick_no, live.beliefs()[step.team]
        )
        expected -= float(lp[step.chosen])
    picks, _, sums = history_check._score_draft(
        model, draft, make_table(), evidence, {"live": config}, history_check.HistoryCheckConfig()
    )
    assert picks == 8
    assert sums["live"][0] == pytest.approx(expected)


def test_the_baseline_can_be_the_form_before() -> None:
    config = history_check.HistoryCheckConfig(baseline=(1.0, 0.6), baseline_start_only=True)
    assert config.baseline_name == "baseline x1, cap 0.6, start only"
    assert config.baseline_prior == replace(PriorConfig(), apart=False)
    assert config.variants()[config.baseline_name] == config.baseline_prior
    assert config.variants()[history_check.CURRENT] == PriorConfig()
    kept = history_check.HistoryCheckConfig(baseline=(1.0, 0.6))
    assert kept.baseline_name == "baseline x1, cap 0.6"
    assert kept.baseline_prior == PriorConfig()
    with pytest.raises(ValueError, match="needs a baseline"):
        history_check.HistoryCheckConfig(baseline_start_only=True)
