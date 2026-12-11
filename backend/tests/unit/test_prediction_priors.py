"""Starting each manager from their past drafts: evidence, the capped blend, matching
by account, and the effect on a live prediction."""

from __future__ import annotations

from dataclasses import replace
from functools import partial

import numpy as np
import pytest

from ontheclock.domain import DraftContext, DraftType, LeagueKind, Manager
from ontheclock.domain.draft_order import position_of_pick
from ontheclock.prediction import priors as priors_module
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import AdpBook, DatasetConfig, is_usable
from ontheclock.prediction.live import LivePredictor
from ontheclock.prediction.models import LogitMixture
from ontheclock.prediction.priors import (
    EvidenceKind,
    ManagerStart,
    PastDraft,
    PriorConfig,
    StyleEvidence,
    blend,
    closeness,
    evidence_weight,
    leaning,
    unusable_reason,
)
from ontheclock.prediction.synthetic import LINEUP
from tests.factories import make_context
from tests.prediction_helpers import (
    best_or_worst,
    follower,
    make_draft,
    make_table,
    position_of,
)

LINEUP_LIST = [slot for slot, count in LINEUP.items() for _ in range(count)]
TEAMS, ROUNDS, POOL = 4, 6, 40
ANY_SIZE = DatasetConfig(min_teams=2)
"""The model is trained on 8 to 16 teams and history is filtered the same way. These
tests use 4-team drafts to stay small, so they widen the range."""
draft_evidence = partial(priors_module.draft_evidence, dataset=ANY_SIZE)
starting_points = partial(priors_module.starting_points, dataset=ANY_SIZE)
BEST, WORST = 0, 1  # the two styles of ``best_or_worst()``
PULL = 0.3 * ROUNDS / 10
"""What one of these 6-pick seasons pulls: the league weight, scaled because a draft
counts in full only from 10 picks."""
LEANS = 0.5 * (1 - PULL) + PULL  # 0.59: probability of the style last season showed


def styled_draft(
    styles: dict[int, str],
    *,
    accounts: dict[int, str | None] | None = None,
    season: str = "2026",
    draft_hash: str = "past",
    **kwargs: object,
) -> CorpusDraft:
    """A finished 4-team draft where the team in each slot takes the ``"best"`` or the
    ``"worst"`` player left of ``p000..p039`` every time (default: best)."""
    left = list(range(POOL))
    players = []
    for n in range(1, TEAMS * ROUNDS + 1):
        slot = position_of_pick(n, teams=TEAMS, draft_type=DraftType.SNAKE).slot
        index = left.pop(0 if styles.get(slot, "best") == "best" else -1)
        players.append((f"p{index:03d}", position_of(f"p{index:03d}")))
    draft = make_draft(
        players,
        teams=TEAMS,
        rounds=ROUNDS,
        season=season,
        draft_hash=draft_hash,
        **kwargs,  # type: ignore[arg-type]
    )
    if accounts is None:
        accounts = {slot: f"user{slot}" for slot in range(1, TEAMS + 1)}
    return draft.model_copy(update={"team_managers": accounts})


def evidence(
    favours: int,
    *,
    season: str = "2026",
    kind: EvidenceKind = EvidenceKind.LEAGUE,
    picks: int = 15,
    strength: float = 50.0,
) -> StyleEvidence:
    """Evidence that points firmly at one of the two styles."""
    log_likelihood = np.full(2, -strength)
    log_likelihood[favours] = 0.0
    return StyleEvidence("user1", season, kind, picks, log_likelihood)


def live_context(users: dict[int, str | None] | None = None, **overrides: object) -> DraftContext:
    """The 2027 draft of the same league: by default ``user<slot>`` sits in each slot."""
    users = users if users is not None else {slot: f"user{slot}" for slot in range(1, TEAMS + 1)}
    managers = tuple(
        Manager(platform_id=f"m{slot}", draft_slot=slot, user_id=users.get(slot))
        for slot in range(1, TEAMS + 1)
    )
    return make_context(
        teams=TEAMS,
        rounds=ROUNDS,
        lineup=LINEUP_LIST,
        managers=managers,
        **overrides,  # type: ignore[arg-type]
    )


def book(*seasons: str) -> AdpBook:
    return AdpBook({f"{s}/ppr": make_table(POOL, key=f"{s}/ppr") for s in seasons or ("2026",)})


# ------------------------------------------------------------------------ evidence


def test_a_past_draft_shows_each_managers_style() -> None:
    model = best_or_worst()
    past = styled_draft({1: "best", 2: "worst", 3: "best", 4: "worst"})
    found = draft_evidence(model, past, make_table(POOL))
    assert set(found) == {"user1", "user2", "user3", "user4"}
    assert all(item.picks == ROUNDS for item in found.values())
    assert all(
        item.season == "2026" and item.kind is EvidenceKind.LEAGUE for item in found.values()
    )
    for user, style in (("user1", BEST), ("user2", WORST), ("user3", BEST), ("user4", WORST)):
        probabilities = leaning(model, found[user])
        assert probabilities.sum() == pytest.approx(1.0)
        assert probabilities[style] > 0.99


def test_evidence_can_be_limited_to_the_accounts_we_care_about() -> None:
    past = styled_draft({2: "worst"})
    found = draft_evidence(best_or_worst(), past, make_table(POOL), accounts={"user2", "nobody"})
    assert set(found) == {"user2"}
    assert draft_evidence(best_or_worst(), past, make_table(POOL), accounts=set()) == {}


def test_teams_without_an_account_give_no_evidence() -> None:
    past = styled_draft({}, accounts={1: "user1", 2: None, 3: "", 4: "user4"})
    assert set(draft_evidence(best_or_worst(), past, make_table(POOL))) == {"user1", "user4"}


def test_kept_and_unknown_players_are_not_choices() -> None:
    """Slot 1's first pick was a keeper and its second is a player the table doesn't
    know: neither says anything about style."""
    plain = styled_draft({})
    picks = list(plain.picks)
    picks[0] = picks[0].model_copy(update={"is_keeper": True})
    picks[7] = picks[7].model_copy(update={"player_id": "rookie"})  # slot 1's 2nd pick
    past = plain.model_copy(update={"picks": tuple(picks)})
    found = draft_evidence(best_or_worst(), past, make_table(POOL))
    assert found["user1"].picks == ROUNDS - 2
    assert found["user2"].picks == ROUNDS


def test_an_account_with_two_teams_gets_both_teams_picks() -> None:
    past = styled_draft({}, accounts={1: "same", 2: "same", 3: "user3", 4: "user4"})
    assert draft_evidence(best_or_worst(), past, make_table(POOL))["same"].picks == 2 * ROUNDS


def test_drafts_we_cannot_replay_give_no_evidence() -> None:
    auction = styled_draft({}, draft_type=DraftType.AUCTION)
    assert unusable_reason(auction, ANY_SIZE) == "auction drafts are not predicted yet"
    assert draft_evidence(best_or_worst(), auction, make_table(POOL)) == {}
    full = styled_draft({})
    unfinished = full.model_copy(update={"picks": full.picks[:10]})
    assert unusable_reason(unfinished, ANY_SIZE) == "the draft was not finished"
    assert draft_evidence(best_or_worst(), unfinished, make_table(POOL)) == {}
    assert unusable_reason(full, ANY_SIZE) is None


def test_history_keeps_to_the_kinds_of_draft_the_model_was_trained_on() -> None:
    """The same filters as the training corpus: 8 to 16 teams, redraft or keeper, no
    mocks (unless training included them)."""
    four_teams = styled_draft({})
    reason = "it had 4 teams (the model was trained on 8 to 16)"
    assert unusable_reason(four_teams) == reason
    assert priors_module.draft_evidence(best_or_worst(), four_teams, make_table(POOL)) == {}
    dynasty = styled_draft({}, league_kind=LeagueKind.DYNASTY)
    assert unusable_reason(dynasty, ANY_SIZE) == "the model was not trained on dynasty leagues"
    keeper = styled_draft({}, league_kind=LeagueKind.KEEPER)
    assert unusable_reason(keeper, ANY_SIZE) is None
    mock = styled_draft({}, league_kind=LeagueKind.MOCK)
    assert unusable_reason(mock, ANY_SIZE) == "mock drafts are not used"
    assert unusable_reason(mock, replace(ANY_SIZE, include_mocks=True)) is None
    # A dynasty or IDP draft in a league that calls itself something else.
    startup = keeper.model_copy(update={"scoring_type": "dynasty_2qb"})
    assert unusable_reason(startup, ANY_SIZE) == "it was drafted from dynasty rankings"
    idp = styled_draft({}).model_copy(update={"scoring_type": "idp"})
    assert unusable_reason(idp, ANY_SIZE) == "it was an IDP draft"
    odd = styled_draft({}).model_copy(update={"platform_league_type": 3})
    reason_odd = "its league is of a type the model was not trained on"
    assert unusable_reason(odd, ANY_SIZE) == reason_odd
    assert draft_evidence(best_or_worst(), startup, make_table(POOL)) == {}
    joke = styled_draft({}).model_copy(update={"te_premium": 99999.0})
    reason_joke = "its scoring is outside anything the model was trained on"
    assert unusable_reason(joke, ANY_SIZE) == reason_joke
    # A board deeper than training used (here the limit is lowered to make one).
    shallow_only = replace(ANY_SIZE, max_rounds=ROUNDS - 1)
    reason_deep = f"it had {ROUNDS} rounds (the model was trained on boards of up to {ROUNDS - 1})"
    assert unusable_reason(keeper, shallow_only) == reason_deep
    assert (
        priors_module.draft_evidence(
            best_or_worst(), keeper, make_table(POOL), dataset=shallow_only
        )
        == {}
    )
    assert unusable_reason(keeper, replace(ANY_SIZE, max_rounds=None)) is None
    for draft in (four_teams, dynasty, keeper, mock, startup, idp, odd, joke):
        assert (unusable_reason(draft) is None) == is_usable(draft, DatasetConfig())
        assert (unusable_reason(draft, ANY_SIZE) is None) == is_usable(draft, ANY_SIZE)
        assert (unusable_reason(draft, shallow_only) is None) == is_usable(draft, shallow_only)

    _, report = priors_module.starting_points(
        best_or_worst(), live_context(), [PastDraft(four_teams)], book("2026")
    )
    assert report.drafts_used == 0
    assert report.notes == (f"2026 draft left out: {reason}",)


def test_a_pick_no_style_expects_cannot_break_the_evidence() -> None:
    """A sharp model calls slot 2's "worst player" picks nearly impossible. The
    evidence stays finite (each pick is capped), so the blend never turns into NaN."""
    sharp = LogitMixture(
        components=[follower(60.0).components[0], follower(50.0).components[0]],
        log_prior=np.log([0.5, 0.5]),
    )
    found = draft_evidence(sharp, styled_draft({2: "worst"}), make_table(POOL))
    assert np.all(np.isfinite(found["user2"].log_likelihood))
    start, _, _ = blend(sharp, [found["user2"]], "2027")
    assert np.all(np.isfinite(start))


# --------------------------------------------------------------------------- blend


def test_no_history_means_the_population_shares() -> None:
    model = best_or_worst()
    start, pull, used = blend(model, [], "2027")
    assert np.allclose(start, model.log_prior)
    assert (pull, used) == (0.0, 0)


def test_one_season_of_league_history_is_a_light_nudge() -> None:
    """Weight 0.3: start = 0.7 x population (0.5) + 0.3 x leaning (about 1) = 0.65."""
    start, pull, used = blend(best_or_worst(), [evidence(BEST)], "2027")
    assert pull == pytest.approx(0.3)
    assert used == 1
    assert np.exp(start) == pytest.approx([0.65, 0.35], abs=1e-6)


def test_more_seasons_add_weight_and_older_ones_count_less() -> None:
    model = best_or_worst()
    two = [evidence(BEST, season="2026"), evidence(BEST, season="2025")]
    assert blend(model, two, "2027")[1] == pytest.approx(0.3 + 0.15)
    three = [*two, evidence(BEST, season="2024")]
    assert blend(model, three, "2027")[1] == pytest.approx(0.3 + 0.15 + 0.075)
    # Seasons that disagree pull by their weights: 0.3 towards "best", 0.15 "worst".
    mixed = [evidence(BEST, season="2026"), evidence(WORST, season="2025")]
    start, pull, _ = blend(model, mixed, "2027")
    assert pull == pytest.approx(0.45)
    assert np.exp(start)[BEST] == pytest.approx(0.55 * 0.5 + 0.3, abs=1e-6)


def test_the_total_pull_is_capped_so_live_picks_can_always_override() -> None:
    model = best_or_worst()
    many = [evidence(BEST, season="2026") for _ in range(6)]
    start, pull, used = blend(model, many, "2027")
    assert pull == pytest.approx(0.6)  # 6 x 0.3 would be 1.8
    assert used == 6
    # No style ever drops below (1 - cap) of its population share.
    assert np.exp(start)[WORST] == pytest.approx(0.4 * 0.5, abs=1e-6)
    assert np.exp(start).sum() == pytest.approx(1.0)


def test_only_the_most_recent_drafts_are_used() -> None:
    config = PriorConfig(max_drafts=2)
    items = [
        evidence(WORST, season="2023"),
        evidence(BEST, season="2026"),
        evidence(WORST, season="2024"),
        evidence(BEST, season="2025"),
    ]
    start, _, used = blend(best_or_worst(), items, "2027", config)
    assert used == 2
    assert np.exp(start)[BEST] > 0.5  # the two "worst" seasons were the old ones


def test_how_much_one_draft_counts() -> None:
    config = PriorConfig()
    assert evidence_weight(evidence(BEST), config, "2027") == pytest.approx(0.3)
    same = evidence(BEST, kind=EvidenceKind.SAME_FORMAT)
    other = evidence(BEST, kind=EvidenceKind.OTHER_FORMAT)
    assert evidence_weight(same, config, "2027") == pytest.approx(0.15)
    assert evidence_weight(other, config, "2027") == pytest.approx(0.06)
    # A draft earlier in the same season counts like last season's.
    assert evidence_weight(evidence(BEST, season="2027"), config, "2027") == pytest.approx(0.3)
    assert evidence_weight(evidence(BEST, season="2024"), config, "2027") == pytest.approx(0.075)
    # Few picks count in proportion; too few count for nothing.
    assert evidence_weight(evidence(BEST, picks=5), config, "2027") == pytest.approx(0.15)
    assert evidence_weight(evidence(BEST, picks=3), config, "2027") == 0.0
    # A draft from a later season than the one being predicted is not history.
    assert evidence_weight(evidence(BEST, season="2028"), config, "2027") == 0.0
    # Seasons that aren't years (never seen from Sleeper or ESPN) count as recent.
    assert evidence_weight(evidence(BEST, season="spring"), config, "2027") == pytest.approx(0.3)


def test_weights_can_be_scaled_for_tuning() -> None:
    config = PriorConfig()
    assert config.scaled(0).league_weight == 0.0
    assert blend(best_or_worst(), [evidence(BEST)], "2027", config.scaled(0))[1] == 0.0
    double = config.scaled(2)
    assert (double.league_weight, double.same_format_weight) == (0.6, 0.3)
    assert double.max_weight == config.max_weight
    assert config.scaled(10).league_weight == 1.0  # a weight is never above 1
    assert blend(best_or_worst(), [evidence(BEST)], "2027", config.scaled(10))[1] == 0.6
    with pytest.raises(ValueError, match="factor"):
        config.scaled(-1)


@pytest.mark.parametrize(
    "changes",
    [
        {"league_weight": -0.1},
        {"same_format_weight": 1.5},
        {"max_weight": 1.0},  # history alone may never decide
        {"season_decay": 0.0},
        {"season_decay": 1.5},
        {"min_picks": 0},
        {"min_picks": 12, "full_picks": 10},
        {"max_drafts": 0},
    ],
)
def test_prior_config_is_validated(changes: dict[str, float]) -> None:
    with pytest.raises(ValueError, match=r"must|need"):
        replace(PriorConfig(), **changes)  # type: ignore[arg-type]


# ---------------------------------------------------------- matching by account


def test_history_follows_the_person_not_the_slot() -> None:
    """Last year user2 (in slot 2) took the worst player every time. This year user2
    sits in slot 4, user9 is new in slot 2, and last year's user4 has left."""
    model = best_or_worst()
    past = styled_draft({2: "worst"})
    context = live_context({1: "user1", 2: "user9", 3: "user3", 4: "user2"})
    priors, report = starting_points(model, context, [PastDraft(past)], book("2026"))

    assert set(priors) == {"m1", "m3", "m4"}  # the new manager starts from the population
    assert np.exp(priors["m4"])[WORST] == pytest.approx(LEANS, abs=1e-3)
    assert np.exp(priors["m1"])[BEST] == pytest.approx(LEANS, abs=1e-3)
    assert report.managers_total == 4
    assert report.managers_matched == 3
    assert (report.drafts_used, report.seasons) == (1, ("2026",))
    assert report.summary() == "league history: 3 of 4 managers matched in 1 past draft (2026)"
    by_id = {m.manager_id: m for m in report.managers}
    assert [m.manager_id for m in report.managers] == ["m1", "m2", "m3", "m4"]
    assert not by_id["m2"].matched
    assert (by_id["m2"].weight, by_id["m2"].drafts_used) == (0.0, 0)
    assert by_id["m4"].matched
    assert (by_id["m4"].weight, by_id["m4"].drafts_used, by_id["m4"].picks_used) == (PULL, 1, 6)
    assert by_id["m4"].style_probabilities == pytest.approx((1 - LEANS, LEANS), abs=1e-3)


def test_several_seasons_are_combined_per_manager() -> None:
    model = best_or_worst()
    history = [
        PastDraft(styled_draft({2: "worst"}, season="2026", draft_hash="a")),
        PastDraft(styled_draft({2: "worst"}, season="2025", draft_hash="b")),
    ]
    priors, report = starting_points(model, live_context(), history, book("2025", "2026"))
    both = PULL + PULL / 2  # the older season counts half
    assert np.exp(priors["m2"])[WORST] == pytest.approx((1 - both) * 0.5 + both, abs=1e-3)
    assert report.seasons == ("2026", "2025")
    assert report.summary().endswith("matched in 2 past drafts (2026, 2025)")
    assert {m.drafts_used for m in report.managers} == {2}


def test_history_we_cannot_use_is_left_out_and_explained() -> None:
    model = best_or_worst()
    history = [
        PastDraft(styled_draft({}, season="2026", draft_hash="ok")),
        PastDraft(styled_draft({}, season="2025", draft_hash="no-adp")),
        PastDraft(
            styled_draft({}, season="2026", draft_hash="auction", draft_type=DraftType.AUCTION)
        ),
        PastDraft(styled_draft({}, season="2028", draft_hash="future")),
        PastDraft(
            styled_draft({}, draft_hash="strangers", accounts={s: f"x{s}" for s in range(1, 5)})
        ),
    ]
    priors, report = starting_points(model, live_context(), history, book("2026", "2028"))
    assert report.drafts_used == 1
    assert len(priors) == 4
    assert report.notes == (
        "2025 draft left out: no ADP for that season (scoring ppr)",
        "2026 draft left out: auction drafts are not predicted yet",
        "2028 draft left out: it is from a later season than this draft",
        "2026 draft: none of this draft's managers were in it",
    )


def test_a_past_draft_that_cannot_be_replayed_is_skipped_not_fatal(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Past drafts come straight from the platform. If one breaks the replay, the
    others still count and the prediction goes ahead."""
    real = priors_module.draft_evidence

    def flaky(model: LogitMixture, draft: CorpusDraft, *args: object, **kwargs: object) -> object:
        if draft.draft_hash == "broken":
            raise ValueError("pick 7 is out of order for user 8000000000000001")
        return real(model, draft, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(priors_module, "draft_evidence", flaky)
    history = [
        PastDraft(styled_draft({}, season="2026", draft_hash="broken")),
        PastDraft(styled_draft({}, season="2025", draft_hash="fine")),
    ]
    with caplog.at_level("WARNING"):
        priors, report = starting_points(
            best_or_worst(), live_context(), history, book("2025", "2026")
        )
    assert report.drafts_used == 1
    assert report.seasons == ("2025",)
    assert len(priors) == 4
    assert report.notes == ("2026 draft left out: it could not be replayed",)
    assert "ValueError" in caplog.text
    assert "8000000000000001" not in caplog.text  # the error text can hold ids


def test_no_history_at_all_is_reported_plainly() -> None:
    priors, report = starting_points(best_or_worst(), live_context(), [], book())
    assert priors == {}
    assert (report.managers_matched, report.drafts_used) == (0, 0)
    assert report.summary() == "past drafts: none used"
    assert all(not m.matched for m in report.managers)

    only_unusable = [PastDraft(styled_draft({}, season="2020"))]
    _, report = starting_points(best_or_worst(), live_context(), only_unusable, book())
    assert report.summary() == (
        "past drafts: none used (2020 draft left out: no ADP for that season (scoring ppr))"
    )


def test_managers_without_accounts_cannot_be_matched() -> None:
    context = live_context({1: None, 2: None, 3: None, 4: None})
    priors, report = starting_points(
        best_or_worst(), context, [PastDraft(styled_draft({}))], book()
    )
    assert priors == {}
    assert report.managers_matched == 0
    assert "no manager in this draft has a platform account we can match" in report.notes


def test_one_account_running_two_teams_starts_both_the_same() -> None:
    context = live_context({1: "user2", 2: "user2", 3: "user3", 4: "user4"})
    priors, _ = starting_points(
        best_or_worst(), context, [PastDraft(styled_draft({2: "worst"}))], book()
    )
    assert np.allclose(priors["m1"], priors["m2"])
    assert np.exp(priors["m1"])[WORST] == pytest.approx(LEANS, abs=1e-3)


def test_models_without_styles_have_nothing_to_start_from() -> None:
    priors, report = starting_points(
        follower(8.0), live_context(), [PastDraft(styled_draft({}))], book()
    )
    assert priors == {}
    assert report.notes == ("this model has no draft styles to start from",)
    assert report.managers_total == 4


def test_history_weights_can_be_changed() -> None:
    config = PriorConfig(league_weight=0.1)
    priors, report = starting_points(
        best_or_worst(), live_context(), [PastDraft(styled_draft({2: "worst"}))], book(), config
    )
    assert np.exp(priors["m2"])[WORST] == pytest.approx(0.94 * 0.5 + 0.06, abs=1e-3)
    assert {m.weight for m in report.managers} == {0.06}


# ------------------------------------------------------------- in a live prediction


def test_history_moves_the_start_and_live_picks_override_it() -> None:
    """user2 took the worst player all last year, so before this draft starts the
    predictor leans that way for them. Once they take the best player a few times this
    year, the picks win."""
    from tests.unit.test_prediction_live import engine_with

    model = best_or_worst()
    context = live_context()
    priors, history = starting_points(
        model, context, [PastDraft(styled_draft({2: "worst"}))], book()
    )
    live = LivePredictor(model, make_table(POOL), runs=300, team_range=None)

    fresh = engine_with(context, [])
    plain = live.predict(fresh, "m1", rng=np.random.default_rng(1))
    nudged = live.predict(fresh, "m1", rng=np.random.default_rng(1), priors=priors, history=history)
    before = {o.manager_id: o.style_probabilities for o in plain.opponents}
    after = {o.manager_id: o.style_probabilities for o in nudged.opponents}
    assert before["m2"] == pytest.approx((0.5, 0.5))
    assert after["m2"] == pytest.approx((1 - LEANS, LEANS), abs=1e-3)
    assert after["m3"] == pytest.approx((LEANS, 1 - LEANS), abs=1e-3)
    assert plain.history is None
    assert nudged.history is not None
    assert nudged.history.managers_matched == 4
    # The nudge reaches the simulation: the two reports are not the same numbers.
    assert [p.p_following for p in nudged.players] != [p.p_following for p in plain.players]

    # Two rounds in which everyone, m2 included, takes the best player left.
    engine = engine_with(context, [f"p{i:03d}" for i in range(8)])
    now = live.predict(engine, "m1", rng=np.random.default_rng(1), priors=priors)
    m2 = next(o for o in now.opponents if o.manager_id == "m2")
    assert m2.style_probabilities[BEST] > 0.95


def test_a_prior_of_the_wrong_shape_is_refused_by_the_predictor() -> None:
    from tests.unit.test_prediction_live import engine_with

    live = LivePredictor(best_or_worst(), make_table(POOL), runs=50, team_range=None)
    with pytest.raises(ValueError, match="wrong number of styles"):
        live.predict(engine_with(live_context(), []), "m1", priors={"m2": np.zeros(3)})


# ------------------------------------------------- other leagues and exclusions


def test_how_close_a_past_draft_is() -> None:
    league = ["a", "b", "c", "d", None]
    # Half of this draft's managers (and at least two) were there: the same league,
    # whatever its format says.
    assert closeness(league, ["a", "b", "x", "y"], same_format=False) is EvidenceKind.LEAGUE
    assert closeness(league, ["a", "x", "y", None], same_format=True) is EvidenceKind.SAME_FORMAT
    assert closeness(league, ["a", "x", "y"], same_format=False) is EvidenceKind.OTHER_FORMAT
    # Teams without an account never count as shared.
    assert closeness([None, None], [None, None], same_format=True) is EvidenceKind.SAME_FORMAT
    # Two managers are too few to call anything a league by one shared person...
    assert closeness(["a", "b"], ["a", "x"], same_format=True) is EvidenceKind.SAME_FORMAT
    # ...and an account with two teams is still one person.
    assert closeness(["a", "a", "b", "c"], ["a", "a"], same_format=True) is (
        EvidenceKind.SAME_FORMAT
    )
    assert closeness(["a", "b", "c"], ["a", "b"], same_format=True) is EvidenceKind.LEAGUE


def test_drafts_from_other_leagues_count_for_less_and_are_reported_apart() -> None:
    model = best_or_worst()
    everyone: dict[int, str | None] = {slot: f"user{slot}" for slot in range(1, TEAMS + 1)}
    elsewhere = {1: "user1", 2: "stranger", 3: None, 4: None}
    history = [
        PastDraft(styled_draft({1: "worst"}, accounts=everyone, draft_hash="league")),
        PastDraft(
            styled_draft({1: "worst"}, accounts=elsewhere, draft_hash="other-1"),
            EvidenceKind.SAME_FORMAT,
        ),
        PastDraft(
            styled_draft({1: "worst"}, accounts=elsewhere, draft_hash="other-2"),
            EvidenceKind.OTHER_FORMAT,
        ),
    ]
    _, report = starting_points(model, live_context(), history, book("2026"))
    assert (report.drafts_used, report.other_league_drafts) == (3, 2)
    assert report.summary() == (
        "past drafts: 4 of 4 managers matched in 1 league draft and "
        "2 drafts from their other leagues (2026)"
    )
    by_id = {m.manager_id: m for m in report.managers}
    full = ROUNDS / 10
    assert by_id["m1"].weight == pytest.approx((0.3 + 0.15 + 0.06) * full)
    assert by_id["m1"].drafts_used == 3
    assert by_id["m2"].weight == pytest.approx(0.3 * full)
    assert "stranger" not in report.model_dump_json()

    _, alone = starting_points(model, live_context(), history[1:2], book("2026"))
    assert alone.summary() == (
        "past drafts: 1 of 4 managers matched in 1 draft from their other leagues (2026)"
    )
    _, league_only = starting_points(model, live_context(), history[:1], book("2026"))
    assert league_only.other_league_drafts == 0
    assert league_only.summary() == (
        "league history: 4 of 4 managers matched in 1 past draft (2026)"
    )


def test_a_reason_shared_by_many_drafts_is_said_once() -> None:
    history = [
        PastDraft(styled_draft({}, season="2025", draft_hash=f"d{n}"), EvidenceKind.SAME_FORMAT)
        for n in range(3)
    ]
    history.append(PastDraft(styled_draft({}, season="2024", draft_hash="older")))
    _, report = starting_points(best_or_worst(), live_context(), history, book("2026"))
    assert report.notes == (
        "2025 draft left out: no ADP for that season (scoring ppr) (3 drafts)",
        "2024 draft left out: no ADP for that season (scoring ppr)",
    )


def test_an_excluded_account_starts_from_the_population() -> None:
    """Someone who asked not to be profiled: their past drafts are in the history (it is
    the league's own), but nothing is taken from them, and the report reads as it does
    for a manager with no history."""
    model = best_or_worst()
    history = [PastDraft(styled_draft({1: "worst", 2: "worst"}))]
    priors, report = starting_points(
        model, live_context(), history, book("2026"), exclude={"user2"}
    )
    assert set(priors) == {"m1", "m3", "m4"}
    by_id = {m.manager_id: m for m in report.managers}
    assert by_id["m2"] == ManagerStart(
        manager_id="m2", matched=False, style_probabilities=(0.5, 0.5)
    )
    assert by_id["m1"].matched
    assert (report.managers_matched, report.managers_total) == (3, 4)
    newcomer = live_context({1: "user1", 2: "new", 3: "user3", 4: "user4"})
    _, same = starting_points(model, newcomer, history, book("2026"))
    as_excluded = by_id["m2"].model_dump()
    as_new = next(m for m in same.managers if m.manager_id == "m2").model_dump()
    assert as_excluded == as_new
    assert report.notes == same.notes == ()
