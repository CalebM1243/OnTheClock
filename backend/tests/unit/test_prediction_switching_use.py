"""Switching autopick where it is used: the live predictor, the evaluation report, the
training pipeline, the made-up drafts, and the picks that carry the account flag.

The arithmetic of the present / away / never-there belief has its own tests
(``test_prediction_switching.py``); these check that every caller hands it the right
picks and flags and reads the answer the right way.
"""

from __future__ import annotations

import contextlib
import io
import json
from collections.abc import Iterator
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from ontheclock import cli
from ontheclock.backtest.replay import Ranking, ranking_from
from ontheclock.backtest.replay import replay as backtest_replay
from ontheclock.domain import DraftContext, DraftPick, PlayerRef
from ontheclock.domain.events import PickMade
from ontheclock.engine import DraftEngine
from ontheclock.prediction import pipeline
from ontheclock.prediction.corpus import CorpusDraft, write_drafts
from ontheclock.prediction.dataset import AdpBook, spec_for, universe_for
from ontheclock.prediction.evaluate import (
    EvalConfig,
    bootstrap_interval,
    evaluate,
    format_report,
)
from ontheclock.prediction.history_check import HistoryCheckConfig, run_history_check
from ontheclock.prediction.live import LivePredictor
from ontheclock.prediction.models import LogitMixture, load_model
from ontheclock.prediction.pipeline import PipelineConfig, PipelineResult, run_pipeline
from ontheclock.prediction.switching import FIXED, Forward, Switching, SwitchingFit
from ontheclock.prediction.synthetic import LINEUP, generate_drafts
from ontheclock.prediction.training import Prepared, build_examples
from tests import backtest_helpers as h
from tests.factories import make_context, make_pick, make_player
from tests.prediction_helpers import (
    BARELY_SCORED,
    ROUNDS,
    SMALL_DATASET,
    TEAMS,
    follower,
    make_table,
    nothing_sealed,
    position_of,
    quick_command_fits,
    rough_pipeline,
    small_drafts,
    small_world,
)

# Every test here runs whole (small) pipeline fits or history checks: 8 to 19 s each
# with coverage on 4 busy workers (12-16), and CI machines run up to 1.5 times slower,
# which put several past the default 30 s limit (issue 287). Still a hang guard.
pytestmark = pytest.mark.timeout(120)

RATES = Switching(
    leave=0.1,
    back=0.3,
    away_at_start=0.05,
    no_account_never=0.9,
    no_account_away=0.9,
    no_account_present=0.02,
)
"""Rates that use the account flag: a pick without an account is 45 times likelier
from the platform's autopick than from a manager at the keyboard."""
LINEUP_LIST = [slot for slot, count in LINEUP.items() for _ in range(count)]


def by_hand_or_off_the_list(switching: Switching | None = RATES) -> LogitMixture:
    """One loose style of the managers' own (70%) and a sharp autopick that takes the
    top of the list."""
    return LogitMixture(
        components=[follower(0.5).components[0]],
        log_prior=np.log([0.7, 0.3]),
        autopick=follower(8.0).components[0],
        switching=switching,
        name="switching" if switching else "fixed",
    )


# -------------------------------------------------------------- the live predictor


def _context() -> DraftContext:
    return make_context(teams=4, rounds=6, lineup=LINEUP_LIST)


def _picks(
    context: DraftContext, players: list[str], no_account: frozenset[int] = frozenset()
) -> list[DraftPick]:
    """Pick ``n`` takes ``players[n - 1]``; the picks in ``no_account`` say the platform
    recorded no account, the rest say it did."""
    return [
        make_pick(context, n, make_player(pid, position_of(pid))).model_copy(
            update={"account_recorded": n not in no_account}
        )
        for n, pid in enumerate(players, start=1)
    ]


def _engine(context: DraftContext, picks: list[DraftPick]) -> DraftEngine:
    engine = DraftEngine(context)
    for pick in picks:
        engine.apply(PickMade(pick=pick))
    return engine


def _live(model: LogitMixture) -> LivePredictor:
    return LivePredictor(model, make_table(), runs=50, team_range=None)


TOP_OF_THE_LIST = ["p000", "p001", "p002", "p003", "p004", "p005", "p006", "p007"]


def _autopick_odds(model: LogitMixture, picks: list[DraftPick]) -> dict[str, float]:
    """Manager -> the chance his next pick comes off the list, as m1 sees it."""
    context = _context()
    report = _live(model).predict(_engine(context, picks), "m1", rng=np.random.default_rng(3))
    out = {}
    for opponent in report.opponents:
        assert opponent.autopick_probability is not None
        assert opponent.autopick_probability == opponent.style_probabilities[-1]
        assert sum(opponent.style_probabilities) == pytest.approx(1.0)
        out[opponent.manager_id] = opponent.autopick_probability
    return out


def test_live_a_pick_without_an_account_points_to_autopick() -> None:
    """Everybody takes the top of the list twice. m2's two picks carry no account
    (picks 2 and 7); m3's carry one. The picks alone say the same about both."""
    context = _context()
    flagged = _autopick_odds(
        by_hand_or_off_the_list(), _picks(context, TOP_OF_THE_LIST, frozenset({2, 7}))
    )
    assert flagged["m2"] > 0.9
    assert flagged["m3"] < 0.5
    # A model whose rates don't use the flag reads the two managers alike.
    blind = replace(by_hand_or_off_the_list(), switching=Switching(leave=0.1, back=0.3))
    same = _autopick_odds(blind, _picks(context, TOP_OF_THE_LIST, frozenset({2, 7})))
    assert same["m2"] == pytest.approx(same["m3"], abs=0.05)
    assert flagged["m3"] < same["m3"]


def test_live_a_pick_that_does_not_say_is_read_from_the_pick_alone() -> None:
    """``account_recorded`` None (ESPN, simulated drafts): the flag is left out, which
    is not the same as "an account made it"."""
    context = _context()
    said = _picks(context, TOP_OF_THE_LIST)
    unsaid = [p.model_copy(update={"account_recorded": None}) for p in said]
    with_account = _autopick_odds(by_hand_or_off_the_list(), said)
    silent = _autopick_odds(by_hand_or_off_the_list(), unsaid)
    for manager in ("m2", "m3", "m4"):
        assert with_account[manager] < silent[manager]


def test_live_a_manager_who_walks_away_shows_within_two_picks() -> None:
    """m2 takes two players nobody on autopick would (far down the list), then the
    very top of the list twice. One style for the whole draft cannot come back from
    the hand picks; the switching model can. It says "away", not "never there", so the
    chance that his *next* pick comes off the list stops near 1 - back = 70%."""
    context = make_context(teams=4, rounds=8, lineup=LINEUP_LIST)
    by_m2 = {2: "p030", 7: "p031", 10: "p000", 15: "p001"}
    others = iter(f"p{n:03d}" for n in range(8, 30))
    players = [by_m2.get(n) or next(others) for n in range(1, 16)]

    def odds(model: LogitMixture) -> float:
        report = _live(model).predict(
            _engine(context, _picks(context, players, frozenset({10, 15}))),
            "m1",
            rng=np.random.default_rng(3),
        )
        (m2,) = [o for o in report.opponents if o.manager_id == "m2"]
        assert m2.autopick_probability is not None
        return m2.autopick_probability

    assert odds(by_hand_or_off_the_list(None)) < 0.05
    assert 0.6 < odds(by_hand_or_off_the_list()) <= 0.7


@pytest.mark.parametrize("upto", [0, 3, 8])
def test_live_advancing_pick_by_pick_is_rebuilding_from_the_board(upto: int) -> None:
    context = _context()
    picks = _picks(context, TOP_OF_THE_LIST, frozenset({2, 7}))
    live = _live(by_hand_or_off_the_list())
    advanced = live.advance(live.rebuild(_engine(context, picks[:upto])), picks[upto:])
    rebuilt = live.rebuild(_engine(context, picks))
    assert advanced.log_posteriors.keys() == rebuilt.log_posteriors.keys()
    for team, belief in rebuilt.log_posteriors.items():
        assert belief.shape == (3,)  # present, away, never there (one style)
        np.testing.assert_allclose(advanced.log_posteriors[team], belief)


def test_live_a_prior_from_history_starts_the_belief() -> None:
    """A manager known from earlier drafts to pick by hand starts far from "never
    there"; the shape of a prior is still the styles, not the cells."""
    context = _context()
    live = _live(by_hand_or_off_the_list())
    engine = _engine(context, [])
    plain = live.rebuild(engine)
    known = live.rebuild(engine, {"m2": np.log([0.99, 0.01])})
    model = by_hand_or_off_the_list()
    team = known.teams["m2"]
    assert np.exp(model.weights(known.log_posteriors[team]))[-1] < 0.1
    assert np.exp(model.weights(plain.log_posteriors[team]))[-1] > 0.3
    with pytest.raises(ValueError, match="wrong number of styles"):
        live.rebuild(engine, {"m2": np.log([0.5, 0.3, 0.2])})


# ------------------------------------------------------- made-up drafts that switch


def _switching_drafts(count: int = 40, seed: int = 5) -> list[CorpusDraft]:
    return generate_drafts(
        small_world(),
        drafts=count,
        seasons=(2025, 2026),
        teams=TEAMS,
        rounds=ROUNDS,
        seed=seed,
        walk_away=0.08,
        come_back=0.25,
        no_account=0.9,
    )


def test_made_up_drafts_are_what_they_were_until_somebody_walks_away() -> None:
    plain = generate_drafts(
        small_world(), drafts=4, seasons=(2025, 2026), teams=TEAMS, rounds=ROUNDS, seed=5
    )
    assert plain == list(small_drafts()[:4])
    assert all(pick.picked_by_known for draft in plain for pick in draft.picks)
    # Flags alone never change who is picked: they come from a stream of their own.
    flagged = generate_drafts(
        small_world(),
        drafts=4,
        seasons=(2025, 2026),
        teams=TEAMS,
        rounds=ROUNDS,
        seed=5,
        no_account=1.0,
    )
    style_of = dict(zip(small_world().managers, small_world().styles, strict=True))
    for before, after in zip(plain, flagged, strict=True):
        assert [p.player_id for p in after.picks] == [p.player_id for p in before.picks]
        for pick in after.picks:
            on_autopick = style_of[after.team_managers[pick.team] or ""] == "autopick"
            assert pick.picked_by_known is not on_autopick


def test_made_up_managers_walk_away_and_come_back() -> None:
    drafts = _switching_drafts()
    assert drafts == _switching_drafts()  # reproducible
    plain = small_drafts(40)
    assert [p.player_id for p in drafts[0].picks] != [p.player_id for p in plain[0].picks]
    style_of = dict(zip(small_world().managers, small_world().styles, strict=True))
    by_hand_slots = left = came_back = 0
    for draft in drafts:
        assert len({p.player_id for p in draft.picks}) == draft.total_picks
        for slot, manager in draft.team_managers.items():
            flags = [p.picked_by_known for p in draft.picks if p.team == slot]
            if style_of[manager or ""] == "autopick":
                continue
            by_hand_slots += 1
            assert flags[0]  # everybody with a style of his own starts at the keyboard
            if not all(flags):
                left += 1
                came_back += any(flags[flags.index(False) :])
    # Leaving after 8% of picks over nine chances: roughly half the managers do.
    assert 0.3 < left / by_hand_slots < 0.75
    assert 0 < came_back < left


@pytest.mark.parametrize(
    ("walk_away", "come_back", "no_account"),
    [(-0.1, 0.0, 0.0), (1.0, 0.0, 0.0), (0.1, 1.5, 0.0), (0.1, 0.2, -1.0)],
)
def test_made_up_rates_must_be_probabilities(
    walk_away: float, come_back: float, no_account: float
) -> None:
    with pytest.raises(ValueError, match="must be probabilities"):
        generate_drafts(
            small_world(),
            drafts=1,
            seasons=(2026,),
            walk_away=walk_away,
            come_back=come_back,
            no_account=no_account,
        )


# --------------------------------------------------------- examples carry the flag


@cache
def _prepared(count: int = 40) -> tuple[Prepared, ...]:
    """The second half of the switching drafts, with ADP from the first half."""
    drafts = _switching_drafts(count)
    half = count // 2
    book = AdpBook.build(drafts[:half], SMALL_DATASET)
    out = []
    for draft in drafts[half:]:
        table = book.table_for(draft)
        assert table is not None
        out.append((draft, universe_for(draft, table), spec_for(draft)))
    return tuple(out)


def test_examples_carry_the_account_flag_of_each_pick() -> None:
    prepared = _prepared()
    examples = build_examples(prepared, choice_set=40)
    assert examples.account_known is not None
    assert examples.account_known.shape == (examples.n,)
    in_drafts = sum(not p.picked_by_known for draft, _, _ in prepared for p in draft.picks)
    # Nearly every pick becomes an example (a few deep reaches are skipped).
    missing = int((~examples.account_known).sum())
    assert 0 < missing <= in_drafts
    assert missing > 0.9 * in_drafts
    rows = examples.unit % 2 == 0
    sub = examples.subset(rows)
    assert sub.account_known is not None
    np.testing.assert_array_equal(sub.account_known, examples.account_known[rows])
    with pytest.raises(ValueError, match="inconsistent shapes"):
        replace(examples, account_known=examples.account_known[:-1])


def test_examples_know_which_draft_each_manager_sat_in() -> None:
    prepared = _prepared()[:3]
    examples = build_examples(prepared, choice_set=40)
    assert examples.unit_draft is not None
    assert examples.n_units == 3 * TEAMS
    assert examples.unit_draft.tolist() == [d for d in range(3) for _ in range(TEAMS)]
    # A unit's picks all come from its draft, in the order the drafts were given.
    per_draft = np.bincount(examples.unit_draft[examples.unit])
    assert per_draft.sum() == examples.n
    assert all(
        0 < n <= draft.total_picks for n, (draft, _, _) in zip(per_draft, prepared, strict=True)
    )
    # A subset keeps each remaining manager's draft.
    rows = examples.unit_draft[examples.unit] != 1
    sub = examples.subset(rows)
    assert sub.unit_draft is not None
    assert sub.unit_draft.tolist() == [d for d in (0, 2) for _ in range(TEAMS)]
    with pytest.raises(ValueError, match="inconsistent shapes"):
        replace(examples, unit_draft=examples.unit_draft[:-1])


# ---------------------------------------------------------------- the evaluation


@cache
def _trained_styles() -> LogitMixture:
    archetypes = rough_pipeline().models["archetypes"]
    assert isinstance(archetypes, LogitMixture)
    assert archetypes.switching is None  # the shared run keeps one style per draft
    return archetypes


def test_the_report_checks_the_away_chance_against_the_account_flags() -> None:
    """In the made-up drafts a pick without an account is always an autopick, so the
    chance a manager is away, judged *before* the pick, must be higher ahead of those
    picks: he was usually away the pick before too."""
    prepared = _prepared()[:8]
    models = {
        "switching": replace(_trained_styles(), switching=RATES, name="switching"),
        "fixed": replace(_trained_styles(), name="fixed"),
    }
    scores = evaluate(models, prepared, EvalConfig(sim_runs=40, seed=1))
    check = scores["switching"].away_by_account
    assert set(check) == {"no account", "account"}
    (without, n_without), (with_account, n_with) = check["no account"], check["account"]
    assert n_without + n_with == scores["switching"].picks
    flagged = sum(not p.picked_by_known for draft, _, _ in prepared for p in draft.picks)
    assert 0.9 * flagged < n_without <= flagged
    assert without > 0.6 > 0.3 > with_account
    assert scores["switching"].to_dict()["away_by_account"] == {
        "no account": [without, n_without],
        "account": [with_account, n_with],
    }
    # Following the managers in and out predicts these drafts' picks better.
    assert scores["switching"].log_loss < scores["fixed"].log_loss
    # A model with one style per draft has nothing to check.
    assert scores["fixed"].away_by_account == {}
    assert "away_by_account" not in scores["fixed"].to_dict()
    report = format_report(scores, [])
    (line,) = [text for text in report.splitlines() if text.startswith("autopick check")]
    assert line.startswith("autopick check switching, chance the manager was away: ")
    assert f"before a pick with no account {without:.0%} (n={n_without})" in line
    assert f"before a pick with account {with_account:.0%} (n={n_with})" in line


def test_scoring_availability_only_leaves_the_account_check_out() -> None:
    model = replace(_trained_styles(), switching=RATES, name="switching")
    scores = evaluate(
        {"switching": model}, _prepared()[:2], EvalConfig(sim_runs=20, seed=1, score_picks=False)
    )
    assert scores["switching"].away_by_account == {}
    assert "autopick check" not in format_report(scores, [])


@pytest.mark.timeout(60)
def test_the_history_check_runs_a_switching_model() -> None:
    """Earlier drafts still give a prior over the *styles*; the belief the check keeps
    per team is the model's own."""
    model = replace(_trained_styles(), switching=RATES)
    drafts = small_drafts(60)
    config = HistoryCheckConfig(dataset=SMALL_DATASET, max_targets=5)
    result = run_history_check(lambda: drafts, model, config)
    fixed = run_history_check(lambda: drafts, _trained_styles(), config)
    assert result.info["picks_scored"] == fixed.info["picks_scored"] > 0
    assert result.variants.keys() == fixed.variants.keys()
    assert result.variants != fixed.variants


# ------------------------------------------------------------------ the pipeline


@pytest.fixture(scope="module", autouse=True)
def no_seal() -> Iterator[None]:
    """The runs here are held against the shared models, which the seal takes no draft
    from (see ``rough_pipeline``)."""
    with nothing_sealed():
        yield


def _config(**changes: Any) -> PipelineConfig:
    """Every run here is judged by what it fitted and which drafts it kept for that, never by
    the scores it reports at the end."""
    return replace(BARELY_SCORED, **changes)


@pytest.fixture(scope="module")
def tried() -> PipelineResult:
    """The pipeline with switching on, left to decide for itself."""
    drafts = _switching_drafts(48)
    return run_pipeline(lambda: drafts, _config(switching=True))


def test_the_shared_test_pipeline_does_not_try_switching() -> None:
    assert rough_pipeline().info["switching"] is None
    assert "archetypes_fixed" not in rough_pipeline().models


@pytest.mark.timeout(90)
def test_the_pipeline_reports_what_it_tried_and_only_adopts_a_clear_gain(
    tried: PipelineResult,
) -> None:
    info = tried.info["switching"]
    fit = Switching.from_dict(info["selection_fit"])
    assert 0 < fit.leave < 1
    assert 0 < fit.back < 1
    assert info["picks_without_account"] > 0
    assert info["flags_used"] is fit.uses_flags
    scores = info["validation_log_lik"]
    assert set(scores) == {"fixed", "switching", "switching_flags_hidden"}
    assert 1 < info["validation_drafts"] <= 48
    assert info["validation_gain"] == pytest.approx(scores["switching"] - scores["fixed"])
    low, high = info["validation_gain_ci95"]
    assert low <= info["validation_gain"] <= high
    assert info["adopted"] is bool(info["validation_gain"] > 0 and low > 0)
    archetypes = tried.models["archetypes"]
    assert isinstance(archetypes, LogitMixture)
    if info["adopted"]:
        assert archetypes.switching == Switching.from_dict(info["final"])
        assert list(tried.models) == ["baseline", "choice", "archetypes", "archetypes_fixed"]
    else:
        assert archetypes.switching is None
        assert "final" not in info
        assert list(tried.models) == ["baseline", "choice", "archetypes"]
    json.dumps(tried.info)  # the report is written as JSON


def _verdict(adopted: bool) -> Any:
    def try_switching(*args: object) -> dict[str, Any]:
        return {"adopted": adopted, "validation_gain": 0.01 if adopted else -0.01}

    return try_switching


@pytest.mark.timeout(90)
def test_an_adopted_switching_model_is_saved_next_to_the_same_styles_without(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Whether the made-up drafts show a clear gain is the adoption rule's business
    (it has its own test); here the verdict is given, and what follows is checked."""
    monkeypatch.setattr(pipeline, "_try_switching", _verdict(True))
    drafts = _switching_drafts(48)
    result = run_pipeline(lambda: drafts, _config(switching=True))
    assert list(result.models) == ["baseline", "choice", "archetypes", "archetypes_fixed"]
    archetypes, fixed = result.models["archetypes"], result.models["archetypes_fixed"]
    assert isinstance(archetypes, LogitMixture)
    assert isinstance(fixed, LogitMixture)
    assert fixed.switching is None
    assert fixed.name == "archetypes_fixed"
    assert archetypes.switching is not None
    assert archetypes.name == "archetypes"
    # The same styles and shares: only the rates differ.
    # (The copy normalises the shares again, which can move the last digit.)
    np.testing.assert_allclose(archetypes.log_prior, fixed.log_prior, rtol=0, atol=1e-12)
    assert archetypes.components == fixed.components
    info = result.info["switching"]
    assert Switching.from_dict(info["final"]) == archetypes.switching
    assert isinstance(info["final_converged"], bool)
    # Compared on the held-out drafts, like for like.
    assert [(c["challenger"], c["incumbent"]) for c in result.comparisons] == [
        ("choice", "baseline"),
        ("archetypes", "choice"),
        ("archetypes", "archetypes_fixed"),
    ]
    assert set(result.scores) == set(result.models)
    assert result.scores["archetypes"].away_by_account
    assert "autopick check archetypes" in result.report()
    # Saved, and what loads back predicts with the rates.
    result.save(tmp_path / "models")
    loaded = load_model(tmp_path / "models" / "archetypes.json")
    assert isinstance(loaded, LogitMixture)
    assert loaded.switching == archetypes.switching
    plain = load_model(tmp_path / "models" / "archetypes_fixed.json")
    assert isinstance(plain, LogitMixture)
    assert plain.switching is None
    report = json.loads((tmp_path / "models" / "report.json").read_text())
    assert report["info"]["switching"]["final"] == archetypes.switching.to_dict()


@pytest.mark.timeout(90)
def test_a_declined_switching_model_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pipeline, "_try_switching", _verdict(False))
    drafts = small_drafts()
    result = run_pipeline(lambda: drafts, _config(switching=True))
    shared = rough_pipeline()
    assert list(result.models) == list(shared.models)
    assert result.info["switching"] == {"adopted": False, "validation_gain": -0.01}
    archetypes, same = result.models["archetypes"], shared.models["archetypes"]
    assert isinstance(archetypes, LogitMixture)
    assert isinstance(same, LogitMixture)
    assert archetypes.switching is None
    np.testing.assert_allclose(archetypes.log_prior, same.log_prior)
    assert len(result.comparisons) == 2


def test_switching_needs_the_autopick_style() -> None:
    drafts = small_drafts()
    result = run_pipeline(lambda: drafts, _config(switching=True, autopick=False))
    assert result.info["switching"] is None
    assert list(result.models) == ["baseline", "choice", "archetypes"]


ONE_ROOM = [0.5, -0.02, -0.02, -0.02, -0.02, -0.02]
"""A gain that comes from a single draft: better on average, and clear of chance if
its eight managers are counted as eight separate proofs, which they are not."""


@pytest.mark.parametrize(
    ("gains", "adopted"),
    [
        ([0.02, 0.03, 0.01, 0.02, 0.04, 0.02], True),  # every draft is predicted better
        ([-0.02, -0.03, -0.01, -0.02, -0.04, -0.02], False),
        (ONE_ROOM, False),
        ([0.0] * 6, False),
    ],
)
def test_switching_is_adopted_only_when_the_gain_is_clear_of_chance(
    monkeypatch: pytest.MonkeyPatch, gains: list[float], adopted: bool
) -> None:
    """The rule on its own: the scores of the validation picks are given (every pick
    of a draft gains the same over one style per draft), the verdict is checked."""
    examples = build_examples(_prepared()[: len(gains)], choice_set=40)
    assert examples.unit_draft is not None
    gain = np.asarray(gains)[examples.unit_draft][examples.unit]
    fitted = SwitchingFit(RATES, log_likelihood=-3.0, flagged=70, converged=True)
    monkeypatch.setattr(pipeline, "_switching_fit", lambda model, ex: fitted)

    def scores(
        log_probs: Any, sequences: Any, prior: Any, switching: Switching, flags: Any = None
    ) -> Forward:
        base = np.full(examples.n, -3.0)
        # Hiding the flags gives up half the gain.
        shift = 0.0 if switching == FIXED else gain if flags is not None else gain / 2
        return Forward(base + shift, 0.0, np.zeros(examples.n))

    monkeypatch.setattr(pipeline, "forward", scores)
    info = pipeline._try_switching(_trained_styles(), examples, examples, 0)
    assert info["adopted"] is adopted
    assert info["selection_fit"] == RATES.to_dict()
    assert info["picks_without_account"] == 70
    assert info["flags_used"] is True
    assert info["validation_drafts"] == len(gains)
    assert info["validation_log_lik"]["fixed"] == pytest.approx(-3.0)
    assert info["validation_gain"] == pytest.approx(float(gain.mean()))
    assert info["validation_log_lik"]["switching_flags_hidden"] == pytest.approx(
        -3.0 + float(gain.mean()) / 2
    )
    low, high = info["validation_gain_ci95"]
    assert low <= info["validation_gain"] <= high
    if gains is ONE_ROOM:
        # Resampling managers one by one would have adopted it.
        assert info["validation_gain"] > 0 > low
        picks = np.bincount(examples.unit).astype(np.float64)
        by_manager = np.bincount(examples.unit, weights=gain)
        assert bootstrap_interval(by_manager, picks, picks, 0)[0] > 0


def test_the_interval_treats_each_manager_as_a_draft_when_drafts_are_not_known(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    examples = replace(build_examples(_prepared()[:2], choice_set=40), unit_draft=None)
    fitted = SwitchingFit(RATES, log_likelihood=-3.0, flagged=70, converged=True)
    monkeypatch.setattr(pipeline, "_switching_fit", lambda model, ex: fitted)
    info = pipeline._try_switching(_trained_styles(), examples, examples, 0)
    assert info["validation_drafts"] == examples.n_units


# --------------------------------------------------------------- the command line

FAST_FLAGS = ["--archetypes", "2", "--em-rounds", "2", "--sim-runs", "10", "--max-eval-drafts", "2"]


@pytest.fixture(scope="module", autouse=True)
def quick_fits() -> Iterator[None]:
    with quick_command_fits():
        yield


@pytest.mark.timeout(120)
def test_the_train_command_tries_switching_unless_told_not_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    corpus = tmp_path / "corpus"
    write_drafts(corpus, _switching_drafts(36))
    seen: list[bool] = []
    real = pipeline.run_pipeline

    def watched(source: Any, config: PipelineConfig | None = None) -> PipelineResult:
        assert config is not None
        seen.append(config.switching)
        return real(source, replace(config, switching=False))

    monkeypatch.setattr("ontheclock.prediction.cli.run_pipeline", watched)
    args = ["predict", "train", "--corpus", str(corpus), *FAST_FLAGS, "--min-adp-drafts", "3"]
    with contextlib.redirect_stdout(io.StringIO()):
        assert cli.main([*args, "--out", str(tmp_path / "a")]) == 0
        assert cli.main([*args, "--out", str(tmp_path / "b"), "--no-switching"]) == 0
    assert seen == [True, False]


# ------------------------------------------------------ picks that carry the flag


def _players() -> dict[str, PlayerRef]:
    return {
        f"p{n}": PlayerRef(
            platform_id=f"p{n}",
            player_key=f"sleeper:p{n}",
            name=f"Player {n}",
            position=h.position(n),
            nfl_team="KC",
        )
        for n in range(1, h.PLAYERS + 1)
    }


def _by_adp() -> Ranking:
    return ranking_from([f"p{n}" for n in range(1, h.PLAYERS + 1)], _players())


class Watches:
    """A drafter that takes the best player left and keeps the board it was shown."""

    def __init__(self) -> None:
        self.seen: list[DraftPick] = []

    def choose(
        self, engine: DraftEngine, manager: str, gone: frozenset[str] = frozenset()
    ) -> PlayerRef:
        self.seen = list(engine.picks)
        taken = {key.removeprefix("sleeper:") for key in engine.taken_player_keys()} | gone
        best = _by_adp().best(taken, allow=lambda _: True)
        assert best is not None
        return _players()[best]


def test_a_replayed_draft_shows_the_drafter_the_account_flags() -> None:
    """The backtest replays corpus drafts through the live predictor, so the picks it
    builds must carry what the corpus knows about who made them."""
    board = h.draft()
    board = board.model_copy(
        update={
            "picks": tuple(
                p.model_copy(update={"picked_by_known": p.team != 2}) for p in board.picks
            )
        }
    )
    drafter = Watches()
    backtest_replay(board, 4, drafter, players=_players(), ranking=_by_adp())
    assert len(drafter.seen) > 2 * h.TEAMS
    for pick in drafter.seen:
        assert pick.account_recorded is (pick.draft_slot != 2)
