from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ontheclock.domain import (
    DraftContext,
    DraftType,
    Keeper,
    LeagueKind,
    Manager,
    Position,
    RosterSlot,
    TradedPick,
)
from ontheclock.domain.enums import Presence
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import RosterRequirements, ScoringSettings
from ontheclock.engine import DraftEngine
from ontheclock.prediction.adp import AdpTable
from ontheclock.prediction.calibration import AvailabilityCalibration
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import AdpBook, spec_for
from ontheclock.prediction.live import (
    LivePredictor,
    PredictionUnavailableError,
    adp_for,
    check_predictable,
    live_max_rounds,
    load_predictor,
)
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, PickModel, save_model
from ontheclock.prediction.simulate import MAX_RUNS, SimulationStopped, simulate_availability
from ontheclock.prediction.state import BatchState
from ontheclock.prediction.synthetic import LINEUP
from ontheclock.prediction.training import replay
from ontheclock.prediction.universe import Universe, group_of
from tests.factories import make_context, make_pick, make_player
from tests.prediction_helpers import (
    best_or_worst,
    follower,
    make_draft,
    make_table,
    position_of,
)

STATE_ARRAYS = (
    "available",
    "counts",
    "kept",
    "own_picks",
    "last_group",
    "run_length",
    "last_pick_of_group",
    "recent",
)
LINEUP_LIST = [slot for slot, count in LINEUP.items() for _ in range(count)]


IDP_ROSTER = RosterRequirements.from_slot_list([*LINEUP_LIST, RosterSlot.LB, RosterSlot.IDP_FLEX])


def context_for(teams: int = 4, rounds: int = 6, **overrides: object) -> DraftContext:
    return make_context(teams=teams, rounds=rounds, lineup=LINEUP_LIST, **overrides)  # type: ignore[arg-type]


def engine_with(
    context: DraftContext, players: list[str], *, keeper_picks: frozenset[int] = frozenset()
) -> DraftEngine:
    """An engine whose pick ``n`` took ``players[n - 1]`` (``""`` leaves the pick open)."""
    engine = DraftEngine(context)
    for n, player_id in enumerate(players, start=1):
        if player_id:
            player = make_player(player_id, position_of(player_id))
            pick = make_pick(context, n, player, is_keeper=n in keeper_picks)
            engine.apply(PickMade(pick=pick))
    return engine


def predictor(model: PickModel | None = None, **kwargs: object) -> LivePredictor:
    """These tests draft in four-team leagues to stay small; the rule about league size
    has tests of its own."""
    kwargs.setdefault("team_range", None)
    return LivePredictor(model or follower(8.0), make_table(), runs=400, **kwargs)  # type: ignore[arg-type]


def check(context: DraftContext, **kwargs: object) -> None:
    kwargs.setdefault("team_range", None)
    check_predictable(context, **kwargs)  # type: ignore[arg-type]


RNG_SEED = 11


def rng() -> np.random.Generator:
    return np.random.default_rng(RNG_SEED)


# ------------------------------------------------------- same state as training


def corpus_and_engine(
    players: list[str], *, upto: int, keepers: frozenset[int] = frozenset()
) -> tuple[CorpusDraft, DraftEngine]:
    """The same draft as a corpus draft and as a live engine that has seen the first
    ``upto`` picks (keeper picks are on the board from the start, as on Sleeper)."""
    draft = make_draft(
        [(pid, position_of(pid)) for pid in players],
        teams=4,
        rounds=len(players) // 4,
        keepers=keepers,
    )
    context = context_for(rounds=draft.rounds)
    shown = [pid if n <= upto or n in keepers else "" for n, pid in enumerate(players, start=1)]
    return draft, engine_with(context, shown, keeper_picks=keepers)


def state_before(draft: CorpusDraft, universe: Universe, pick_no: int) -> BatchState:
    """The training replay's state just before ``pick_no`` (or after the last pick)."""
    spec = spec_for(draft)
    last = None
    for step in replay(draft, universe, spec):
        if step.pick.pick_no == pick_no:
            return step.state.copy()
        last = step
    assert last is not None
    return last.state.copy()  # the replay has advanced its one state past the last pick


PLAYERS = [
    "p003", "p000", "p007", "rookie",  # an unknown player at pick 4
    "p001", "p010", "p002", "p005",
    "p004", "p020", "p006", "p008",
    "p009", "p011", "p012", "p013",
]  # fmt: skip


@pytest.mark.parametrize("upto", [0, 1, 4, 7, 11, 16])
@pytest.mark.parametrize("keepers", [frozenset(), frozenset({6, 12})])
def test_live_state_matches_the_training_replay(upto: int, keepers: frozenset[int]) -> None:
    """Whatever the models learned from must be what they see live: every array of the
    state rebuilt from the engine equals the corpus replay's at the same point."""
    draft, engine = corpus_and_engine(PLAYERS, upto=upto, keepers=keepers)
    live = predictor().rebuild(engine)
    expected = state_before(draft, live.universe, upto + 1)
    for name in STATE_ARRAYS:
        np.testing.assert_array_equal(getattr(live.state, name), getattr(expected, name), name)
    assert live.state.picks_made == expected.picks_made
    np.testing.assert_array_equal(live.spec.order, spec_for(draft).order)
    assert live.spec.dedicated.tolist() == spec_for(draft).dedicated.tolist()


def test_live_style_probabilities_match_the_evaluations_updates() -> None:
    draft, engine = corpus_and_engine(PLAYERS, upto=12, keepers=frozenset({6}))
    model = best_or_worst()
    live = LivePredictor(model, make_table(), team_range=None).rebuild(engine)
    expected = {team: model.log_prior.copy() for team in range(4)}
    for step in replay(draft, live.universe, spec_for(draft)):
        if step.pick.pick_no > 12:
            break
        if step.pick.is_keeper or step.chosen < 0:
            continue
        per_style = model.component_log_probs(
            live.universe, step.state, step.team, step.pick.pick_no
        )
        expected[step.team] = model.update(expected[step.team], per_style[:, 0, step.chosen])
    assert set(live.log_posteriors) == set(expected)
    for team, log_p in expected.items():
        np.testing.assert_allclose(live.log_posteriors[team], log_p, atol=1e-12)
    assert live.unknown_players_drafted == 1


# ------------------------------------------------------------------- the report


def test_report_for_a_manager_waiting_for_their_turn() -> None:
    """4-team snake, 3 picks made. m2 has picked (pick 2) and picks again at 7 and 10.
    Picks 4, 5 and 6 come first; everyone takes the best player left."""
    context = context_for()
    engine = engine_with(context, ["p000", "p001", "p002"])
    report = predictor().predict(engine, "m2", rng=rng())
    assert (report.next_pick_no, report.following_pick_no) == (7, 10)
    assert (report.picks_before_next, report.picks_before_following) == (3, 5)
    assert not report.on_the_clock
    assert report.runs == 400
    assert (report.draft_id, report.manager_id) == ("d1", "m2")
    assert (report.model_name, report.adp_key) == ("follower8.0", "2027/std")
    assert report.engine_version == engine.version
    ids = [p.player_id for p in report.players]
    assert ids == [f"p{i:03d}" for i in range(3, 40)]  # everyone left, best ADP first
    by_id = {p.player_id: p for p in report.players}
    # The three best players left go in the next three picks; the next two after that.
    assert [by_id[f"p{i:03d}"].p_next for i in (3, 4, 5)] == pytest.approx([0, 0, 0], abs=0.02)
    assert by_id["p006"].p_next == pytest.approx(1.0, abs=0.02)
    assert by_id["p006"].p_following == pytest.approx(0.0, abs=0.02)
    assert by_id["p007"].p_following == pytest.approx(0.0, abs=0.02)
    assert by_id["p008"].p_following == pytest.approx(1.0, abs=0.02)
    for player in report.players:
        assert player.p_following is not None
        assert 0.0 <= player.p_following <= player.p_next <= 1.0  # same runs, later pick
    assert by_id["p006"].adp == 2.3  # ADP 7 in 12-team units, in a 4-team league
    assert by_id["p006"].position is Position.RB
    assert by_id["p006"].name == "Player 6"


def test_on_the_clock_everyone_is_available_now_and_the_next_turn_is_what_matters() -> None:
    context = context_for()
    engine = engine_with(context, ["p000", "p001", "p002"])
    report = predictor().predict(engine, "m4", rng=rng())  # picks 4 and 5 (snake turn)
    assert report.on_the_clock
    assert (report.next_pick_no, report.following_pick_no) == (4, 5)
    assert (report.picks_before_next, report.picks_before_following) == (0, 0)
    assert all(p.p_next == 1.0 and p.p_following == 1.0 for p in report.players)
    assert report.current_pick_likely == ()  # it is this manager's own pick


def test_the_report_looks_one_turn_past_the_following_pick() -> None:
    """m2 waits for picks 7, 10 and 15: three picks come before the first, two more
    before the second and four more before the third. Everyone takes the best left."""
    context = context_for()
    engine = engine_with(context, ["p000", "p001", "p002"])
    report = predictor().predict(engine, "m2", rng=rng())
    assert (report.following_pick_no, report.after_pick_no) == (10, 15)
    assert (report.picks_before_following, report.picks_before_after) == (5, 9)
    by_id = {p.player_id: p for p in report.players}
    assert by_id["p008"].p_following == pytest.approx(1.0, abs=0.02)
    assert by_id["p008"].p_after == pytest.approx(0.0, abs=0.02)
    assert by_id["p011"].p_after == pytest.approx(0.0, abs=0.02)
    assert by_id["p012"].p_after == pytest.approx(1.0, abs=0.02)
    for player in report.players:
        assert player.p_following is not None
        assert player.p_after is not None
        assert 0.0 <= player.p_after <= player.p_following  # same runs, later pick
    # Looking further changes nothing about the picks before: the same runs.
    assert report.upcoming_picks[0].pick_no == 4


def test_at_the_first_of_two_back_to_back_picks_the_wait_after_them_is_reported() -> None:
    """m4 is on the clock at 4 and picks again at 5 with nobody in between: every
    player is there for both. The wait that matters is the one to pick 12."""
    context = context_for()
    engine = engine_with(context, ["p000", "p001", "p002"])
    report = predictor().predict(engine, "m4", rng=rng())
    assert (report.next_pick_no, report.following_pick_no, report.after_pick_no) == (4, 5, 12)
    assert (report.picks_before_following, report.picks_before_after) == (0, 6)
    by_id = {p.player_id: p for p in report.players}
    assert all(p.p_following == 1.0 for p in report.players)
    assert by_id["p008"].p_after == pytest.approx(0.0, abs=0.02)  # six picks: p003-p008
    assert by_id["p009"].p_after == pytest.approx(1.0, abs=0.02)


def test_with_two_picks_left_there_is_no_pick_after_the_following_one() -> None:
    context = context_for(rounds=3)
    engine = engine_with(context, [f"p{i:03d}" for i in range(5)])
    report = predictor().predict(engine, "m1", rng=rng())  # m1 picks at 8 and 9
    assert (report.next_pick_no, report.following_pick_no, report.after_pick_no) == (8, 9, None)
    assert report.picks_before_after is None
    assert all(p.p_following is not None and p.p_after is None for p in report.players)


def test_a_team_with_no_picks_left_still_counts_the_picks_to_come() -> None:
    context = context_for(rounds=2)
    engine = engine_with(context, [f"p{i:03d}" for i in range(5)])  # m4 picked 4 and 5
    report = predictor().predict(engine, "m4", rng=rng())
    assert (report.next_pick_no, report.following_pick_no, report.after_pick_no) == (
        None,
        None,
        None,
    )
    assert report.picks_before_next == 3  # picks 6, 7 and 8
    assert sorted(o.picks_before_next for o in report.opponents) == [1, 1, 1]
    assert report.runs == 0
    assert all(p.p_next == 1.0 and p.p_following is None for p in report.players)


def test_likely_picks_for_the_team_on_the_clock() -> None:
    context = context_for()
    engine = engine_with(context, ["p000", "p001", "p002"])
    report = predictor(follower(2.0), likely_picks=5).predict(engine, "m1", rng=rng())
    likely = report.current_pick_likely
    assert [p.player_id for p in likely] == ["p003", "p004", "p005", "p006", "p007"]
    probabilities = [p.probability for p in likely]
    assert probabilities == sorted(probabilities, reverse=True)
    assert 0.5 < sum(probabilities) <= 1.0
    assert likely[0].position is Position.TE
    assert predictor(likely_picks=0).predict(engine, "m1", rng=rng()).current_pick_likely == ()
    baseline = predictor(AdpNoiseModel()).predict(engine, "m1", rng=rng())
    assert baseline.current_pick_likely[0].player_id == "p003"
    assert all(o.style_probabilities == () for o in baseline.opponents)
    assert all(o.autopick_probability is None for o in baseline.opponents)


def test_the_last_turn_has_no_following_pick_and_a_finished_draft_has_none() -> None:
    context = context_for(rounds=2)
    engine = engine_with(context, [f"p{i:03d}" for i in range(6)])
    report = predictor().predict(engine, "m1", rng=rng())  # m1's last pick is 8
    assert (report.next_pick_no, report.following_pick_no) == (8, None)
    assert (report.picks_before_next, report.picks_before_following) == (1, None)
    assert all(p.p_following is None for p in report.players)
    done = engine_with(context, [f"p{i:03d}" for i in range(8)])
    finished = predictor().predict(done, "m1", rng=rng())
    assert (finished.next_pick_no, finished.following_pick_no) == (None, None)
    assert finished.runs == 0
    assert not finished.on_the_clock
    assert all(p.p_next == 1.0 and p.p_following is None for p in finished.players)
    assert finished.current_pick_likely == ()


def test_the_same_seed_gives_the_same_report() -> None:
    engine = engine_with(context_for(), ["p000", "p001", "p002"])
    live = predictor(follower(1.0))
    assert live.predict(engine, "m2", rng=rng()) == live.predict(engine, "m2", rng=rng())
    assert live.predict(engine, "m2").runs == 400  # works without a generator too


def test_unknown_players_fill_rosters_and_are_counted() -> None:
    engine = engine_with(context_for(), ["p000", "someone-new", "p002"])
    live = predictor()
    report = live.predict(engine, "m3", rng=rng())
    assert report.unknown_players_drafted == 1
    state = live.rebuild(engine).state
    assert state.counts[0, 1, group_of(Position.WR)] == 1
    assert state.available[0].sum() == 38


def test_a_player_drafted_twice_counts_once() -> None:
    context = context_for()
    engine = engine_with(context, ["p000", "p001", "p000"])
    state = predictor().rebuild(engine)
    assert state.unknown_players_drafted == 1  # the repeat is treated as unknown
    assert state.state.available[0].sum() == 38
    assert state.state.picks_made == 3


# ------------------------------------------------------------- opponents' styles


def test_opponents_styles_are_learned_from_their_picks() -> None:
    """m1 always takes the worst player left, everyone else the best. After three
    rounds the report knows who is who."""
    context = context_for()
    left = [f"p{i:03d}" for i in range(40)]
    players = []
    for n in range(1, 13):
        taker = context.owner_of_pick(n)
        players.append(left.pop(-1 if taker == "m1" else 0))
    engine = engine_with(context, players)
    report = LivePredictor(best_or_worst(), make_table(), runs=200, team_range=None).predict(
        engine, "m4", rng=rng()
    )
    styles = {o.manager_id: o.style_probabilities for o in report.opponents}
    assert set(styles) == {"m1", "m2", "m3"}  # not the manager themselves
    assert styles["m1"][1] > 0.99  # the "worst player" style
    assert styles["m2"][0] > 0.99
    assert styles["m3"][0] > 0.99
    assert all(o.autopick_probability is None for o in report.opponents)
    # m4 picks at 13; m1 picks at 16, between m4's picks 13 and 20.
    assert (report.next_pick_no, report.following_pick_no) == (13, 20)
    assert {o.manager_id: o.picks_before_next for o in report.opponents} == {
        "m1": 0,
        "m2": 0,
        "m3": 0,
    }
    # m1 picks twice before m4's following turn and goes for the bottom of the list;
    # a model that thinks everyone takes the best player would call the bottom safe.
    by_id = {p.player_id: p for p in report.players}
    worst_left, middle = left[-1], left[len(left) // 2]
    naive = predictor().predict(engine, "m4", rng=rng())
    assert {p.player_id: p for p in naive.players}[worst_left].p_following == 1.0
    at_risk = by_id[worst_left].p_following
    assert at_risk is not None
    assert at_risk < 0.8
    assert by_id[middle].p_following == pytest.approx(1.0, abs=0.05)


def test_priors_start_a_manager_somewhere_else_and_are_checked() -> None:
    engine = engine_with(context_for(), [])
    live = LivePredictor(best_or_worst(), make_table(), runs=50, team_range=None)
    plain = live.rebuild(engine)
    np.testing.assert_allclose(np.exp(plain.log_posteriors[0]), [0.5, 0.5])
    nudged = live.rebuild(engine, {"m1": np.log(np.array([1.0, 3.0]))})  # unnormalized
    np.testing.assert_allclose(np.exp(nudged.log_posteriors[0]), [0.25, 0.75])
    np.testing.assert_allclose(np.exp(nudged.log_posteriors[1]), [0.5, 0.5])
    report = live.predict(engine, "m2", rng=rng(), priors={"m1": np.log(np.array([1.0, 3.0]))})
    assert report.opponents[0].style_probabilities == (0.25, 0.75)
    with pytest.raises(ValueError, match="wrong number of styles"):
        live.rebuild(engine, {"m1": np.zeros(3)})


def test_the_autopick_share_is_reported_when_the_model_has_that_style() -> None:
    best = follower(8.0).components[0]
    model = LogitMixture(
        components=[follower(0.5).components[0]],
        log_prior=np.log([0.7, 0.3]),
        autopick=best,
        name="with-autopick",
    )
    engine = engine_with(context_for(), ["p000", "p001", "p002", "p003"])
    report = LivePredictor(model, make_table(), runs=50, team_range=None).predict(
        engine, "m1", rng=rng()
    )
    for opponent in report.opponents:
        assert opponent.autopick_probability == opponent.style_probabilities[-1]
        assert opponent.autopick_probability > 0.3  # each took the top of the list


# ------------------------------------------------------------------------ keepers


def test_keepers_named_by_the_league_are_gone_before_they_show_on_the_board() -> None:
    """m2 keeps p000 with their second-round pick (pick 7). Nothing is on the board
    yet: p000 is already unavailable, on m2's roster, and pick 7 is nobody's turn."""
    keepers = (Keeper(manager_id="m2", player_platform_id="p000", round=2),)
    engine = engine_with(context_for(keepers=keepers), [])
    live = predictor()
    rebuilt = live.rebuild(engine)
    assert not rebuilt.state.available[0, 0]
    assert rebuilt.state.counts[0, 1, group_of(Position.RB)] == 1  # position from the ADP table
    assert rebuilt.state.picks_made == 0
    report = live.predict(engine, "m2", rng=rng())
    assert "p000" not in {p.player_id for p in report.players}
    assert (report.next_pick_no, report.following_pick_no) == (2, 10)  # 7 is the keeper's
    assert (report.picks_before_next, report.picks_before_following) == (1, 7)


def test_a_keeper_pick_on_the_board_is_not_a_choice() -> None:
    """Sleeper shows the keeper as a pick on the board; a league setting may only name
    it. Both must give the same state, and the keeper pick must not count as a choice
    that says something about the team's style."""
    first_four = ["p001", "p002", "p003", "p004"]
    on_board = engine_with(
        context_for(), [*first_four, "", "", "p039"], keeper_picks=frozenset({7})
    )
    named = engine_with(
        context_for(keepers=(Keeper(manager_id="m2", player_platform_id="p039", round=2),)),
        first_four,
    )
    live = LivePredictor(best_or_worst(), make_table(), runs=50, team_range=None)
    a, b = live.rebuild(on_board), live.rebuild(named)
    for team in range(4):
        np.testing.assert_allclose(a.log_posteriors[team], b.log_posteriors[team])
    for name in STATE_ARRAYS:
        np.testing.assert_array_equal(getattr(a.state, name), getattr(b.state, name), name)
    assert not a.state.available[0, 39]
    assert a.state.counts[0, 1].sum() == 2  # the keeper and m2's one real pick
    assert a.state.picks_made == b.state.picks_made == 4
    for engine in (on_board, named):
        report = live.predict(engine, "m2", rng=rng())
        assert (report.next_pick_no, report.following_pick_no) == (10, 15)
        assert "p039" not in {p.player_id for p in report.players}


def test_a_keeper_outside_the_adp_table_and_a_team_without_a_slot() -> None:
    keepers = (Keeper(manager_id="m3", player_platform_id="rookie-k", round=None),)
    engine = DraftEngine(
        context_for(keepers=keepers), player_pool=[make_player("rookie-k", Position.K)]
    )
    rebuilt = predictor().rebuild(engine)
    assert rebuilt.state.available[0].all()
    assert rebuilt.state.counts[0, 2, group_of(Position.K)] == 1


def test_players_taken_by_a_team_without_a_draft_slot_are_just_gone() -> None:
    """A fifth team that is in the league but has no column on the board (the engine
    records it as an anomaly): its keeper and its stray pick leave the pool and touch
    nobody's roster or style."""
    extra = Manager(platform_id="m5")
    base = context_for()
    context = base.model_copy(
        update={
            "managers": (*base.managers, extra),
            "keepers": (Keeper(manager_id="m5", player_platform_id="p000", round=None),),
        }
    )
    engine = engine_with(context, ["p001"])
    stray = make_pick(context, 2, make_player("p002", Position.QB)).model_copy(
        update={"manager": extra}
    )
    engine.apply(PickMade(pick=stray))
    live = LivePredictor(best_or_worst(), make_table(), runs=50, team_range=None)
    rebuilt = live.rebuild(engine)
    assert rebuilt.state.available[0, :4].tolist() == [False, False, False, True]
    assert rebuilt.state.counts[0].sum() == 1  # only m1's real pick is on a roster
    assert rebuilt.state.picks_made == 1
    assert set(rebuilt.log_posteriors) == {0, 1, 2, 3}
    report = live.predict(engine, "m3", rng=rng())
    assert [p.player_id for p in report.players][:2] == ["p003", "p004"]


# --------------------------------------------------------------- position limits


def limited(limits: dict[Position, int], keepers: tuple[Keeper, ...] = ()) -> DraftContext:
    roster = RosterRequirements.from_slot_list(LINEUP_LIST, position_limits=limits)
    return context_for(roster=roster, keepers=keepers)


# m1 took the quarterback p002 first and is on the clock again at picks 8 and 9. The
# best players left are p007 (a receiver) and p008 (a quarterback).
SEVEN_PICKS = ["p002", "p000", "p001", "p003", "p004", "p005", "p006"]


def test_a_team_at_a_position_limit_is_not_predicted_to_take_that_position() -> None:
    held = engine_with(limited({Position.QB: 1}), SEVEN_PICKS)
    free = engine_with(context_for(), SEVEN_PICKS)
    with_limit = predictor(follower(2.0), likely_picks=5).predict(held, "m2", rng=rng())
    without = predictor(follower(2.0), likely_picks=5).predict(free, "m2", rng=rng())
    assert with_limit.position_limits == {Position.QB: 1}
    assert without.position_limits == {}
    assert with_limit.model_dump(mode="json")["positionLimits"] == {"QB": 1}
    assert [p.player_id for p in without.current_pick_likely][:3] == ["p007", "p008", "p009"]
    likely = with_limit.current_pick_likely
    assert [p.player_id for p in likely] == ["p007", "p009", "p010", "p011", "p012"]
    assert all(p.position is not Position.QB for p in likely)
    # m2 picks at 10, after m1's two picks. A sure follower takes the two best players
    # it may: without the limit that includes the quarterback, with it never.
    sure, sure_free = (predictor().predict(e, "m2", rng=rng()) for e in (held, free))
    odds = {p.player_id: p.p_next for p in sure.players}
    odds_free = {p.player_id: p.p_next for p in sure_free.players}
    assert odds["p008"] == 1.0
    assert odds["p009"] == pytest.approx(0.0, abs=0.02)
    assert odds_free["p008"] == pytest.approx(0.0, abs=0.02)
    assert odds_free["p009"] == pytest.approx(1.0, abs=0.02)
    # He is still on the board for everyone else, and listed for the asker.
    assert "p008" in odds


def test_a_limit_the_draft_has_already_broken_is_not_applied() -> None:
    """m1 holds two quarterbacks in a draft that says one is the most. Then the draft
    room is not enforcing that, and calling the next one impossible would be wrong."""
    picks = [*SEVEN_PICKS, "p008"]
    broken = engine_with(limited({Position.QB: 1, Position.K: 1}), picks)
    free = engine_with(context_for(), picks)
    live = predictor(follower(2.0), likely_picks=5)
    report, plain = live.predict(broken, "m2", rng=rng()), live.predict(free, "m2", rng=rng())
    assert report.position_limits == {Position.K: 1}  # the limit that still holds
    assert report.current_pick_likely == plain.current_pick_likely
    assert [p.p_next for p in report.players] == [p.p_next for p in plain.players]
    only = engine_with(limited({Position.QB: 1}), picks)
    assert live.predict(only, "m2", rng=rng()).position_limits == {}
    assert live.rebuild(only).spec.limits is None


def test_kept_players_do_not_count_towards_a_position_limit() -> None:
    """Whether Sleeper counts keepers is not verified. Until it is, a kept quarterback
    leaves his team free to draft up to the limit, and two kept ones break nothing."""
    quarterback = group_of(Position.QB)
    keepers = (Keeper(manager_id="m2", player_platform_id="p002", round=2),)
    engine = engine_with(limited({Position.QB: 1}, keepers=keepers), [])
    rebuilt = predictor().rebuild(engine)
    assert rebuilt.spec.position_limits == {Position.QB: 1}
    assert rebuilt.state.counts[0, 1, quarterback] == rebuilt.state.kept[0, 1, quarterback] == 1
    assert rebuilt.state.open_to(1, rebuilt.universe.group)[0, 8]
    two = (*keepers, Keeper(manager_id="m2", player_platform_id="p008", round=3))
    twice = engine_with(limited({Position.QB: 1}, keepers=two), [])
    assert predictor().rebuild(twice).spec.position_limits == {Position.QB: 1}
    # Once m2 drafts a quarterback, it is full.
    drafted = engine_with(limited({Position.QB: 1}, keepers=keepers), ["p000", "p008"])
    after = predictor().rebuild(drafted)
    assert after.state.counts[0, 1, quarterback] == 2
    closed = after.state.open_to(1, after.universe.group)[0]
    assert not closed[after.universe.group == quarterback].any()


def test_limits_look_past_teams_without_a_draft_slot() -> None:
    """A fifth team with no column takes two quarterbacks: that says nothing about the
    limit of the teams that draft."""
    extra = Manager(platform_id="m5")
    base = limited({Position.QB: 1})
    context = base.model_copy(update={"managers": (*base.managers, extra)})
    engine = engine_with(context, ["p000"])
    for pick_no, player_id in ((2, "p002"), (3, "p008")):
        stray = make_pick(context, pick_no, make_player(player_id, Position.QB)).model_copy(
            update={"manager": extra}
        )
        engine.apply(PickMade(pick=stray))
    rebuilt = predictor().rebuild(engine)
    assert rebuilt.spec.position_limits == {Position.QB: 1}
    assert not rebuilt.state.available[0, [2, 8]].any()


# ------------------------------------------------------------ order and refusals


def test_traded_picks_change_who_is_simulated() -> None:
    """m1 traded their round-2 pick (pick 8) to m4: m4 now picks at 5 and 8."""
    traded = (TradedPick(round=2, original_manager_id="m1", owner_manager_id="m4"),)
    engine = engine_with(context_for(traded=traded), ["p000", "p001", "p002", "p003"])
    live = predictor()
    assert live.rebuild(engine).spec.order[:9].tolist() == [0, 1, 2, 3, 3, 2, 1, 3, 0]
    report = live.predict(engine, "m4", rng=rng())
    assert (report.next_pick_no, report.following_pick_no) == (5, 8)
    assert (report.picks_before_next, report.picks_before_following) == (0, 2)
    m1 = live.predict(engine, "m1", rng=rng())
    assert (m1.next_pick_no, m1.picks_before_next) == (9, 4)


def test_drafts_that_cannot_be_predicted_say_why() -> None:
    live = predictor()
    auction = DraftEngine(context_for(draft_type=DraftType.AUCTION))
    with pytest.raises(PredictionUnavailableError, match="auction"):
        live.predict(auction, "m1")
    no_order = DraftEngine(context_for(slot_to_manager_id={}))
    with pytest.raises(PredictionUnavailableError, match="order has not been set"):
        live.predict(no_order, "m1")
    half_full = DraftEngine(context_for(slot_to_manager_id={1: "m1", 2: "m2"}))
    with pytest.raises(PredictionUnavailableError, match="not every draft slot"):
        live.predict(half_full, "m1")
    with pytest.raises(KeyError, match="no manager 'nobody'"):
        live.predict(engine_with(context_for(), []), "nobody")


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"league_kind": LeagueKind.DYNASTY}, "dynasty drafts are not predicted yet"),
        # A league set up as redraft or keeper whose draft room runs on dynasty rankings.
        ({"scoring": ScoringSettings(platform_label="dynasty_2qb")}, "dynasty drafts"),
        (
            {
                "league_kind": LeagueKind.KEEPER,
                "scoring": ScoringSettings(platform_label="Dynasty_PPR"),
            },
            "dynasty drafts",
        ),
        ({"scoring": ScoringSettings(platform_label="idp")}, "IDP drafts are not predicted yet"),
        ({"scoring": ScoringSettings(platform_label="idp_1qb")}, "IDP drafts"),
        ({"roster": IDP_ROSTER}, "IDP drafts"),
    ],
)
def test_a_kind_of_draft_the_models_never_saw_is_refused_not_guessed_at(
    changes: dict[str, object], reason: str
) -> None:
    """The same rules the training corpus is filtered by. Without them a dynasty
    startup would get confident numbers from a model fitted on redraft."""
    engine = DraftEngine(context_for(**changes))  # type: ignore[arg-type]
    with pytest.raises(PredictionUnavailableError, match=reason):
        predictor().predict(engine, "m1")
    with pytest.raises(PredictionUnavailableError, match=reason):
        check(engine.context)


def test_a_board_deeper_than_the_predictions_were_measured_on_is_refused() -> None:
    deep = context_for(rounds=31)
    reason = r"drafts of more than 30 rounds are not predicted yet \(this one has 31\)"
    with pytest.raises(PredictionUnavailableError, match=reason):
        check(deep)
    with pytest.raises(PredictionUnavailableError, match=reason):
        predictor().predict(DraftEngine(deep), "m1")
    check(context_for(rounds=30))
    # Another limit, or none, is taken as given.
    check(deep, max_rounds=None)
    with pytest.raises(PredictionUnavailableError, match="more than 5 rounds"):
        check(context_for(), max_rounds=5)
    unlimited = predictor(max_rounds=None)
    assert unlimited.max_rounds is None
    assert unlimited.rebuild(DraftEngine(deep)).spec.rounds == 31


@pytest.mark.parametrize(("trained", "live"), [(22, 30), (5, 30), (30, 30), (40, 40), (None, None)])
def test_the_live_limit_is_never_under_thirty_rounds(trained: int | None, live: int | None) -> None:
    assert live_max_rounds(trained) == live


@pytest.mark.parametrize(
    "scoring",
    [
        ScoringSettings(points_per_reception=1.0, te_reception_bonus=99999.0),
        ScoringSettings(points_per_reception=40.0),
        ScoringSettings(points_per_reception=-1.0),
    ],
)
def test_scoring_no_league_plays_with_is_refused(scoring: ScoringSettings) -> None:
    with pytest.raises(PredictionUnavailableError, match="reception scoring is out of range"):
        check(context_for(scoring=scoring))
    check(context_for(scoring=ScoringSettings(points_per_reception=1.0, te_reception_bonus=1.5)))


@pytest.mark.parametrize("label", [None, "ppr", "half_ppr", "std", "2qb"])
def test_ordinary_formats_are_predicted_whatever_their_label(label: str | None) -> None:
    context = context_for(scoring=ScoringSettings(points_per_reception=1.0, platform_label=label))
    check(context)
    for kind in (LeagueKind.REDRAFT, LeagueKind.KEEPER, LeagueKind.MOCK):
        check(context.model_copy(update={"league_kind": kind}))


def test_a_pick_traded_to_a_team_without_a_draft_slot_is_refused_clearly() -> None:
    """m5 is in the league and owns m2's round-3 pick (pick 10), but has no column on
    the board, so there is no roster to predict for that pick."""
    context = context_for(
        managers=(*context_for().managers, Manager(platform_id="m5")),
        traded=(TradedPick(round=3, original_manager_id="m2", owner_manager_id="m5"),),
    )
    engine = engine_with(context, ["p000"])
    live = predictor()
    with pytest.raises(
        PredictionUnavailableError, match=r"pick 10 belongs to a team with no draft slot \(m5\)"
    ):
        live.predict(engine, "m1")
    with pytest.raises(PredictionUnavailableError, match="pick 10"):
        live.rebuild(engine)


def test_predictor_validates_its_settings() -> None:
    with pytest.raises(ValueError, match="runs must be in"):
        LivePredictor(follower(1.0), make_table(), runs=0)
    with pytest.raises(ValueError, match="runs must be in"):
        LivePredictor(follower(1.0), make_table(), runs=MAX_RUNS + 1)
    with pytest.raises(ValueError, match="ADP table is empty"):
        LivePredictor(follower(1.0), AdpTable(key="k", drafts=0, entries=()))


def test_a_custom_player_id_mapping_is_used() -> None:
    """Another platform's ids are mapped to the ADP table's ids."""
    context = context_for()
    engine = DraftEngine(context)
    engine.apply(PickMade(pick=make_pick(context, 1, make_player("espn-17", Position.RB))))
    live = predictor(player_id_of=lambda player: {"espn-17": "p000"}.get(player.platform_id, ""))
    assert not live.rebuild(engine).state.available[0, 0]
    assert predictor().rebuild(engine).unknown_players_drafted == 1


# ------------------------------------------------------------------------ loading


def test_adp_for_a_draft_follows_its_season_and_scoring() -> None:
    book = AdpBook(
        {
            "2027/ppr": make_table(key="2027/ppr"),
            "2027/std-sf": make_table(key="2027/std-sf"),
            "2027": make_table(key="2027"),
            "2027/ppr@2027-W33": make_table(key="2027/ppr@2027-W33"),
            "2026/ppr": make_table(key="2026/ppr"),
        }
    )
    ppr = context_for(scoring=ScoringSettings(points_per_reception=1.0))
    assert adp_for(book, ppr).key == "2027/ppr"  # the whole season, never a weekly table
    assert adp_for(book, context_for()).key == "2027"  # standard scoring: pooled table
    superflex = make_context(lineup=[RosterSlot.QB, RosterSlot.SUPER_FLEX, RosterSlot.BENCH])
    assert adp_for(book, superflex).key == "2027/std-sf"
    with pytest.raises(PredictionUnavailableError, match="no ADP for the 2031 season"):
        adp_for(book, context_for(season="2031"))
    half_superflex = make_context(
        lineup=[RosterSlot.QB, RosterSlot.SUPER_FLEX],
        scoring=ScoringSettings(points_per_reception=0.5),
        season="2026",
    )
    with pytest.raises(
        PredictionUnavailableError, match=r"scoring half-sf \(have: 2026/ppr, 2027, 2027/ppr"
    ):
        adp_for(book, half_superflex)
    with pytest.raises(PredictionUnavailableError, match="have: none"):
        adp_for(AdpBook(), context_for())


def test_a_draft_held_before_its_season_has_adp_uses_the_latest_earlier_season() -> None:
    """A mock draft in December is for next season, which nobody has drafted yet.
    The table's key says which season stands in."""
    book = AdpBook(
        {
            "2025/ppr": make_table(key="2025/ppr"),
            "2026/ppr": make_table(key="2026/ppr"),
            "2026": make_table(key="2026"),
            "2026/ppr@2026-W33": make_table(key="2026/ppr@2026-W33"),
            "2029/ppr": make_table(key="2029/ppr"),
            "junk/ppr": make_table(key="junk/ppr"),
        }
    )
    ppr = ScoringSettings(points_per_reception=1.0)
    assert adp_for(book, context_for(season="2027", scoring=ppr)).key == "2026/ppr"
    assert adp_for(book, context_for(season="2027")).key == "2026"  # the pooled table
    assert adp_for(book, context_for(season="2028", scoring=ppr)).key == "2026/ppr"  # two back
    # Its own season's table always wins, and a later season's is never used.
    assert adp_for(book, context_for(season="2026", scoring=ppr)).key == "2026/ppr"
    assert adp_for(book, context_for(season="2025", scoring=ppr)).key == "2025/ppr"
    with pytest.raises(PredictionUnavailableError, match="no ADP for the 2024 season"):
        adp_for(book, context_for(season="2024", scoring=ppr))
    # Three seasons back is too old; 2029's own table is not "earlier" than 2029.
    with pytest.raises(PredictionUnavailableError, match="no ADP for the 2032 season"):
        adp_for(AdpBook({"2029/ppr": make_table(key="2029/ppr")}), context_for(season="2032"))
    # An earlier season whose table is empty is passed over.
    emptied = AdpBook(
        {
            "2026/ppr": make_table(key="2026/ppr").model_copy(update={"entries": ()}),
            "2025/ppr": make_table(key="2025/ppr"),
        }
    )
    assert adp_for(emptied, context_for(season="2027", scoring=ppr)).key == "2025/ppr"
    with pytest.raises(PredictionUnavailableError, match="no ADP for the next season"):
        adp_for(book, context_for(season="next", scoring=ppr))


def trained_on(folder: Path, **info: object) -> None:
    """A training report that says which drafts the models were fitted on (four-team
    leagues included, for these tests)."""
    report = {"info": {"min_teams": 4, "max_teams": 16, **info}}
    (folder / "report.json").write_text(json.dumps(report))


def test_load_predictor_reads_what_training_wrote(tmp_path: Path) -> None:
    context = context_for()
    trained_on(tmp_path)
    with pytest.raises(PredictionUnavailableError, match=r"missing .*archetypes\.json"):
        load_predictor(tmp_path, context)
    with pytest.raises(PredictionUnavailableError, match="auction"):
        load_predictor(tmp_path, context_for(draft_type=DraftType.AUCTION))
    save_model(follower(8.0), tmp_path / "archetypes.json")
    with pytest.raises(PredictionUnavailableError, match=r"missing .*adp\.json"):
        load_predictor(tmp_path, context)
    book = AdpBook({"2027": make_table(key="2027")})
    (tmp_path / "adp.json").write_text(json.dumps(book.to_dict(history=False)))
    live = load_predictor(tmp_path, context, runs=100)
    assert live.runs == 100
    assert live.adp.key == "2027"
    report = live.predict(engine_with(context, ["p000"]), "m1", rng=rng())
    assert report.next_pick_no == 8
    save_model(AdpNoiseModel(), tmp_path / "baseline.json")
    assert isinstance(load_predictor(tmp_path, context, model="baseline").model, AdpNoiseModel)

    # Deeper boards than the training report's are predicted, up to the live limit.
    assert live.max_rounds == 30  # the report doesn't say: trained on the default, 22
    trained_on(tmp_path, max_rounds=22)
    for rounds in (23, 30):
        board = context_for(rounds=rounds)
        deep = load_predictor(tmp_path, board, runs=100)
        report = deep.predict(engine_with(board, ["p000"]), "m1", rng=rng())
        assert (deep.max_rounds, report.next_pick_no) == (30, 8)
    with pytest.raises(PredictionUnavailableError, match="more than 30 rounds"):
        load_predictor(tmp_path, context_for(rounds=31))
    trained_on(tmp_path, max_rounds=40)
    assert load_predictor(tmp_path, context_for(rounds=31), runs=100).max_rounds == 40
    trained_on(tmp_path, max_rounds=None)
    assert load_predictor(tmp_path, context_for(rounds=31), runs=100).max_rounds is None

    # So do the league sizes. A folder that doesn't say was fitted on 8 to 16 teams.
    assert live.team_range == (4, 16)
    (tmp_path / "report.json").unlink()
    with pytest.raises(PredictionUnavailableError, match=r"with 4 teams .* fitted on 8 to 16"):
        load_predictor(tmp_path, context)
    eight = load_predictor(tmp_path, context_for(teams=8, rounds=5), runs=100)
    assert eight.team_range == (8, 16)
    report = eight.predict(engine_with(eight_teams := context_for(teams=8, rounds=5), []), "m3")
    assert (report.next_pick_no, len(eight_teams.managers)) == (3, 8)


def test_a_league_of_a_size_the_models_were_not_fitted_on_is_refused() -> None:
    """Training leaves out drafts of fewer than 8 or more than 16 teams. How long a
    player lasts between a team's picks is most of what is predicted, so a 4-team or a
    20-team draft would get confident numbers from models that never saw one."""
    for teams in (4, 7, 17, 20):
        reason = rf"drafts with {teams} teams are not predicted yet \(.* fitted on 8 to 16\)"
        context = context_for(teams=teams, rounds=2)
        with pytest.raises(PredictionUnavailableError, match=reason):
            check_predictable(context)
        with pytest.raises(PredictionUnavailableError, match=reason):
            LivePredictor(follower(8.0), make_table(), runs=50).predict(DraftEngine(context), "m1")
    for teams in (8, 12, 16):
        check_predictable(context_for(teams=teams, rounds=2))
    # Models fitted on other sizes, or with no limit, answer for what they were fitted on.
    check_predictable(context_for(teams=20, rounds=2), team_range=(8, 20))
    check_predictable(context_for(teams=4, rounds=2), team_range=None)
    with pytest.raises(PredictionUnavailableError, match=r"with 8 teams .* fitted on 10 to 12"):
        check_predictable(context_for(teams=8, rounds=2), team_range=(10, 12))
    assert LivePredictor(follower(8.0), make_table()).team_range == (8, 16)


# ------------------------------------------------------- the availability correction

BENT = AvailabilityCalibration((0.0, 0.5, 1.0), (0.1, 0.7, 0.9))
"""Hand-made, and on purpose not what a fit gives: it would turn a certain 1.0 into
0.9, so a test can see where it was applied."""


def corrected_model(strength: float = 1.0) -> LogitMixture:
    model = follower(strength)
    model.availability_calibration = BENT
    return model


def test_live_odds_go_through_the_models_correction() -> None:
    context = context_for()
    engine = engine_with(context, ["p000", "p001", "p002"])
    raw = predictor(follower(1.0)).predict(engine, "m2", rng=rng())
    fixed = predictor(corrected_model()).predict(engine, "m2", rng=rng())
    assert not raw.odds_corrected
    assert fixed.odds_corrected
    assert [p.player_id for p in fixed.players] == [p.player_id for p in raw.players]
    p_next = np.array([p.p_next for p in raw.players])
    p_following = np.array([p.p_following for p in raw.players], dtype=float)
    assert 0.05 < p_next.min() < 0.9  # the soft follower leaves real doubt
    assert [p.p_next for p in fixed.players] == pytest.approx(BENT.apply(p_next))
    assert [p.p_following for p in fixed.players] == pytest.approx(BENT.apply(p_following))
    # A monotone correction never reorders players.
    order = np.argsort(p_next, kind="stable")
    assert np.all(np.diff(np.array([p.p_next for p in fixed.players])[order]) >= 0)
    assert fixed.model_dump(by_alias=True)["oddsCorrected"] is True


def test_players_already_late_get_the_correction_fitted_on_late_players() -> None:
    context = context_for()
    # Three picks from further down the board, so the best players have slid.
    engine = engine_with(context, ["p005", "p006", "p007"])
    raw = predictor(follower(1.0)).predict(engine, "m2", rng=rng())
    # m4 is on the clock at pick 4, so the window opens there.
    late = 4 - np.array([p.adp for p in raw.players])
    start = 0.5  # between the reported delays of 0.3 and 0.7
    slid = late >= start
    assert 0 < slid.sum() < len(late)
    assert not np.any(np.isclose(late, start, atol=0.1))  # nobody sits on the line
    model = follower(1.0)
    flat = AvailabilityCalibration((0.0, 1.0), (0.33, 0.33))
    model.availability_calibration = AvailabilityCalibration(
        BENT.simulated, BENT.observed, late=((start, flat),)
    )
    fixed = predictor(model).predict(engine, "m2", rng=rng())
    p_next = np.array([p.p_next for p in raw.players])
    p_following = np.array([p.p_following for p in raw.players], dtype=float)
    got_next = np.array([p.p_next for p in fixed.players])
    got_following = np.array([p.p_following for p in fixed.players], dtype=float)
    assert got_next[slid].tolist() == pytest.approx([0.33] * int(slid.sum()))
    assert got_following[slid].tolist() == pytest.approx([0.33] * int(slid.sum()))
    assert got_next[~slid].tolist() == pytest.approx(BENT.apply(p_next[~slid]))
    assert got_following[~slid].tolist() == pytest.approx(BENT.apply(p_following[~slid]))


def test_a_window_with_no_picks_in_it_stays_certain() -> None:
    """m4 picks at 4 and 5 (the snake turn): nothing is simulated before either, so
    there is nothing to correct."""
    context = context_for()
    engine = engine_with(context, ["p000", "p001", "p002"])
    report = predictor(corrected_model()).predict(engine, "m4", rng=rng())
    assert (report.picks_before_next, report.picks_before_following) == (0, 0)
    assert all(p.p_next == 1.0 and p.p_following == 1.0 for p in report.players)
    # The wait after the pair has picks in it, and is corrected.
    raw = predictor(follower(1.0)).predict(engine, "m4", rng=rng())
    after = np.array([p.p_after for p in raw.players], dtype=float)
    assert [p.p_after for p in report.players] == pytest.approx(BENT.apply(after))


def test_on_the_clock_only_the_following_pick_is_corrected() -> None:
    """m1 is on the clock at pick 5 (after a full round of 4, snake: m4 m4 ... no:
    picks 1-4 are m1..m4, 5-8 are m4..m1). m3 is on the clock at pick 6 and picks
    again at 11: now is certain, the following pick is corrected."""
    context = context_for()
    engine = engine_with(context, ["p000", "p001", "p002", "p003", "p004"])
    raw = predictor(follower(1.0)).predict(engine, "m3", rng=rng())
    fixed = predictor(corrected_model()).predict(engine, "m3", rng=rng())
    assert fixed.on_the_clock
    assert (fixed.next_pick_no, fixed.following_pick_no) == (6, 11)
    assert all(p.p_next == 1.0 for p in fixed.players)
    following = np.array([p.p_following for p in raw.players], dtype=float)
    assert [p.p_following for p in fixed.players] == pytest.approx(BENT.apply(following))
    after = np.array([p.p_after for p in raw.players], dtype=float)
    assert [p.p_after for p in fixed.players] == pytest.approx(BENT.apply(after))
    assert fixed.odds_corrected


def test_back_to_back_picks_share_one_corrected_window() -> None:
    """m4 waits for picks 4 and 5: the same three picks come before both."""
    context = context_for()
    engine = engine_with(context, ["p000"])
    raw = predictor(follower(1.0)).predict(engine, "m4", rng=rng())
    fixed = predictor(corrected_model()).predict(engine, "m4", rng=rng())
    assert (fixed.picks_before_next, fixed.picks_before_following) == (2, 2)
    for before, after in zip(raw.players, fixed.players, strict=True):
        assert after.p_next == pytest.approx(float(BENT.apply(np.array([before.p_next]))[0]))
        assert after.p_following == after.p_next


def test_a_finished_draft_and_a_model_without_a_correction_are_not_marked_corrected() -> None:
    context = context_for(rounds=2)
    done = engine_with(context, [f"p{i:03d}" for i in range(8)])
    finished = predictor(corrected_model()).predict(done, "m1", rng=rng())
    assert not finished.odds_corrected
    assert all(p.p_next == 1.0 for p in finished.players)
    engine = engine_with(context_for(), ["p000"])
    assert not predictor(AdpNoiseModel()).predict(engine, "m2", rng=rng()).odds_corrected
    assert predictor(follower(8.0)).predict(engine, "m2", rng=rng()).odds_corrected is False


def test_the_last_turn_is_corrected_and_has_no_following_pick() -> None:
    context = context_for(rounds=2)
    engine = engine_with(context, [f"p{i:03d}" for i in range(6)])
    report = predictor(corrected_model()).predict(engine, "m1", rng=rng())
    assert (report.next_pick_no, report.following_pick_no) == (8, None)
    assert report.odds_corrected
    assert all(p.p_following is None for p in report.players)
    assert all(0.1 <= p.p_next <= 0.9 for p in report.players)


def test_load_predictor_brings_the_correction_with_the_model(tmp_path: Path) -> None:
    table = make_table()
    (tmp_path / "adp.json").write_text(json.dumps(AdpBook({table.key: table}).to_dict()))
    save_model(corrected_model(), tmp_path / "archetypes.json")
    loaded = load_predictor(tmp_path, context_for(teams=8), runs=200)
    assert isinstance(loaded.model, LogitMixture)
    assert loaded.model.availability_calibration == BENT


# ------------------------------------------------- what the clients show per pick


def test_every_pick_before_the_next_turn_lists_who_it_will_likely_take() -> None:
    """m2 picks at 7: picks 4, 5 and 6 come first. A sure follower takes p003, p004 and
    p005 in that order."""
    engine = engine_with(context_for(), ["p000", "p001", "p002"])
    report = predictor().predict(engine, "m2", rng=rng())
    upcoming = report.upcoming_picks
    assert [(one.pick_no, one.manager_id, one.team_slot) for one in upcoming] == [
        (4, "m4", 4), (5, "m4", 4), (6, "m3", 3)
    ]  # fmt: skip
    assert len(upcoming) == report.picks_before_next
    for one, expected in zip(upcoming, ("p003", "p004", "p005"), strict=True):
        assert one.likely[0].player_id == expected
        assert one.likely[0].probability == pytest.approx(1.0, abs=0.03)
        assert 1 <= len(one.likely) <= 3
        assert sum(p.probability for p in one.likely) <= 1.0 + 1e-9
    assert upcoming[0].likely[0].name == "Player 3"
    assert upcoming[0].likely[0].position is Position.TE


def test_a_looser_model_spreads_each_upcoming_pick_over_three_players() -> None:
    engine = engine_with(context_for(), ["p000", "p001", "p002"])
    report = predictor(follower(1.0)).predict(engine, "m2", rng=rng())
    for one in report.upcoming_picks:
        assert len(one.likely) == 3
        probabilities = [p.probability for p in one.likely]
        assert probabilities == sorted(probabilities, reverse=True)
        assert len({p.player_id for p in one.likely}) == 3
    # The first pick's likeliest are the model's own, as for the pick on the clock.
    first = [p.player_id for p in report.upcoming_picks[0].likely]
    assert first == [p.player_id for p in report.current_pick_likely[:3]]


def test_no_upcoming_picks_between_two_turns_that_end_the_draft_or_after_it() -> None:
    context = context_for(rounds=2)
    engine = engine_with(context, ["p000", "p001", "p002"])
    # m4 is on the clock and picks again at once: nobody else picks after.
    assert predictor().predict(engine, "m4", rng=rng()).upcoming_picks == ()
    done = engine_with(context, [f"p{i:03d}" for i in range(8)])
    assert predictor().predict(done, "m1", rng=rng()).upcoming_picks == ()


def on_the_clock_at(pick_no: int, **context: object) -> DraftEngine:
    """A 12-team, three-round draft where ``pick_no`` is the next pick to make."""
    players = [f"p{i:03d}" for i in range(pick_no - 1)]
    return engine_with(context_for(teams=12, rounds=3, **context), players)


@pytest.mark.parametrize(
    ("spot", "pick_no", "named"),
    [
        (1, 1, range(2, 24)),  # to their own pick at 24
        (6, 6, range(7, 19)),  # to 19
        (12, 12, range(14, 36)),  # they pick at 12 and 13: the picks after both
        (12, 13, range(14, 36)),
    ],
)
def test_on_the_clock_the_picks_before_the_turn_after_are_named(
    spot: int, pick_no: int, named: range
) -> None:
    report = predictor().predict(on_the_clock_at(pick_no), f"m{spot}", rng=rng())
    assert report.on_the_clock
    assert [one.pick_no for one in report.upcoming_picks] == list(named)
    assert all(one.manager_id != f"m{spot}" and one.likely for one in report.upcoming_picks)
    assert report.current_pick_likely == ()


@pytest.mark.parametrize(
    ("spot", "named"), [(1, []), (6, [4, 5]), (12, [4, 5, 6, 7, 8, 9, 10, 11])]
)
def test_off_the_clock_only_the_picks_before_the_next_turn_are_named(
    spot: int, named: list[int]
) -> None:
    """Pick 4 is up: spot 1 waits to 24."""
    report = predictor().predict(on_the_clock_at(4), f"m{spot}", rng=rng())
    expected = named if spot != 1 else list(range(4, 24))
    assert [one.pick_no for one in report.upcoming_picks] == expected


def test_on_the_clock_in_the_last_round_nobody_is_left_to_name() -> None:
    report = predictor().predict(on_the_clock_at(30), "m6", rng=rng())  # their last
    assert (report.on_the_clock, report.upcoming_picks) == (True, ())


def test_on_the_clock_a_traded_pick_is_named_under_its_new_owner() -> None:
    traded = (TradedPick(round=2, original_manager_id="m8", owner_manager_id="m3"),)
    engine = on_the_clock_at(6, traded=traded)
    report = predictor().predict(engine, "m6", rng=rng())
    owners = {one.pick_no: (one.manager_id, one.team_slot) for one in report.upcoming_picks}
    assert owners[17] == ("m3", 3)  # round 2 runs backwards: 17 was m8's


@pytest.mark.parametrize(("spot", "pick_no"), [(1, 1), (6, 6), (12, 12), (6, 4)])
def test_naming_the_picks_moves_no_odds(
    monkeypatch: pytest.MonkeyPatch, spot: int, pick_no: int
) -> None:
    named = predictor().predict(on_the_clock_at(pick_no), f"m{spot}", rng=rng())

    def uncounted(*args: Any, **kwargs: Any) -> Any:
        return simulate_availability(*args, **{**kwargs, "count_picks": 0})

    monkeypatch.setattr("ontheclock.prediction.live.simulate_availability", uncounted)
    bare = predictor().predict(on_the_clock_at(pick_no), f"m{spot}", rng=rng())
    assert named.upcoming_picks
    assert not bare.upcoming_picks
    assert named.players == bare.players


def test_traded_picks_are_listed_under_the_team_that_makes_them() -> None:
    traded = (TradedPick(round=2, original_manager_id="m1", owner_manager_id="m3"),)
    context = context_for(traded=traded)
    engine = engine_with(context, ["p000", "p001", "p002", "p003", "p004", "p005", "p006"])
    report = predictor().predict(engine, "m2", rng=rng())  # m2's next pick is 10
    owners = [(one.pick_no, one.manager_id, one.team_slot) for one in report.upcoming_picks]
    # Pick 8 is round 2's last, in m1's slot but now m3's; pick 9 is m1's own.
    assert owners == [(8, "m3", 3), (9, "m1", 1)]


def test_players_carry_the_adp_tables_nfl_team() -> None:
    entries = make_table().entries
    table = make_table().model_copy(
        update={
            "entries": tuple(
                entry.model_copy(update={"nfl_team": ("KC", "jac", "<i>", None)[i % 4]})
                for i, entry in enumerate(entries)
            )
        }
    )
    live = LivePredictor(follower(8.0), table, runs=50, team_range=None)
    engine = engine_with(context_for(), ["p000", "p001", "p002"])
    report = live.predict(engine, "m2", rng=rng())
    teams = {p.player_id: p.nfl_team for p in report.players}
    assert (teams["p004"], teams["p005"], teams["p006"], teams["p007"]) == (
        "KC", "JAX", None, None
    )  # fmt: skip
    assert report.upcoming_picks[1].likely[0].nfl_team == "KC"  # p004
    on_clock = live.predict(engine, "m1", rng=rng()).current_pick_likely
    assert on_clock[0].player_id == "p003"
    assert on_clock[0].nfl_team is None
    sent = report.model_dump(mode="json")
    assert sent["upcomingPicks"][1]["likely"][0]["nflTeam"] == "KC"
    assert set(sent["upcomingPicks"][0]) == {"pickNo", "managerId", "teamSlot", "likely"}


# ------------------------------------------------------- gaps a mutation run found


def test_the_best_player_taken_by_a_team_without_a_draft_slot_is_gone_too() -> None:
    extra = Manager(platform_id="m5")
    base = context_for()
    context = base.model_copy(update={"managers": (*base.managers, extra)})
    engine = DraftEngine(context)
    stray = make_pick(context, 1, make_player("p000", position_of("p000"))).model_copy(
        update={"manager": extra}
    )
    engine.apply(PickMade(pick=stray))
    rebuilt = predictor().rebuild(engine)
    assert rebuilt.state.available[0, :3].tolist() == [False, True, True]
    assert rebuilt.state.counts[0].sum() == 0
    assert rebuilt.unknown_players_drafted == 0


def test_a_stop_asked_for_before_the_start_does_no_work(monkeypatch: pytest.MonkeyPatch) -> None:
    live = predictor()

    def never(*args: object, **kwargs: object) -> None:
        raise AssertionError("the picks so far were read after the stop")

    monkeypatch.setattr(live, "rebuild", never)
    with pytest.raises(SimulationStopped):
        live.predict(DraftEngine(context_for()), "m1", rng=rng(), stop=lambda: True)


def test_what_the_user_says_about_a_team_is_shown_whatever_the_model() -> None:
    engine = engine_with(context_for(), ["p000"])
    said = {"m3": Presence.AUTOPICK, "nobody": Presence.PRESENT}
    report = predictor(AdpNoiseModel()).predict(engine, "m1", rng=rng(), presence=said)
    by_manager = {o.manager_id: o for o in report.opponents}
    assert by_manager["m3"].presence is Presence.AUTOPICK
    assert by_manager["m2"].presence is Presence.AUTO
    assert all(o.style_probabilities == () for o in report.opponents)


def test_one_likely_pick_can_be_asked_for() -> None:
    engine = engine_with(context_for(), ["p000", "p001", "p002"])
    report = predictor(follower(2.0), likely_picks=1).predict(engine, "m1", rng=rng())
    assert [p.player_id for p in report.current_pick_likely] == ["p003"]


def test_an_upcoming_pick_lists_only_players_the_simulation_saw_taken() -> None:
    engine = engine_with(context_for(), ["p000", "p001", "p002"])
    report = predictor(follower(60.0)).predict(engine, "m2", rng=rng())
    assert report.upcoming_picks
    for one in report.upcoming_picks:
        assert all(p.probability > 0 for p in one.likely)
    assert len(report.upcoming_picks[0].likely) < 3  # a sharp model leaves no doubt


def test_early_picks_cover_every_pick_of_the_first_rounds_before_the_draft() -> None:
    context = context_for()  # four teams, snake
    early = predictor(follower(8.0)).early_picks(DraftEngine(context), 2, rng=rng())
    assert [p.pick_no for p in early] == list(range(1, 9))
    assert [p.team_slot for p in early] == [1, 2, 3, 4, 4, 3, 2, 1]
    assert [p.manager_id for p in early[:2]] == ["m1", "m2"]
    # A strong ADP follower takes the best player left: pick 1 is p000.
    assert early[0].likely[0].player_id == "p000"
    assert all(len(p.likely) <= 3 for p in early)
    assert all(0 < p.likely[0].probability <= 1 for p in early)


def test_early_picks_leave_out_picks_already_made_and_stop_at_the_board() -> None:
    context = context_for(rounds=2)
    engine = engine_with(context, ["p000", "p001", "p002"])
    early = predictor().early_picks(engine, 5, rng=rng())
    assert [p.pick_no for p in early] == [4, 5, 6, 7, 8]
    done = engine_with(context, [f"p{i:03d}" for i in range(8)])
    assert predictor().early_picks(done, 2, rng=rng()) == ()
