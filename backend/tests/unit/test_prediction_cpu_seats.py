"""The computer's seats in a Sleeper or ESPN mock: which rooms have them, the style they get
and where their belief starts, on its own and through the live predictor. Made-up
players and drafts throughout."""

from __future__ import annotations

import numpy as np
import pytest

from ontheclock.domain import DraftContext, Manager, Platform
from ontheclock.prediction.cpu_seats import (
    SLEEPER_CPU_SHARE,
    SLEEPER_CPU_STYLE,
    cpu_style,
    has_cpu_seats,
    model_for_room,
)
from ontheclock.prediction.features import FEATURE_NAMES
from ontheclock.prediction.live import LivePredictor
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, autopick_free_mask
from tests.prediction_helpers import follower, make_table
from tests.unit.test_prediction_live import context_for, engine_with, rng

TEAMS = 4
PERSON = "m2"
"""The one seat a person holds in the mock; the computer has the other three."""


def room(*, league_id: str | None = None, platform: Platform = Platform.SLEEPER) -> DraftContext:
    """A four-team room where only :data:`PERSON` has an account: a mock unless
    ``league_id`` is given."""
    managers = tuple(
        Manager(platform_id=f"m{i}", draft_slot=i, has_account=f"m{i}" == PERSON)
        for i in range(1, TEAMS + 1)
    )
    return context_for(teams=TEAMS, league_id=league_id, platform=platform, managers=managers)


def with_autopick(share: float = 0.1) -> LogitMixture:
    """One loose style and an autopick style that follows the list, at ``share``."""
    return LogitMixture(
        components=[follower(0.5).components[0]],
        log_prior=np.log([1.0 - share, share]),
        autopick=follower(8.0).components[0],
        name="with-autopick",
    )


# ------------------------------------------------------------------- the style


def test_the_computers_style_is_an_autopick_style() -> None:
    """Every weight it names exists, and all of them are weights the autopick style
    may learn: nothing about value against the pick, stage curves, streaks or runs."""
    assert set(SLEEPER_CPU_STYLE) <= set(FEATURE_NAMES)
    vector = cpu_style().vector()
    named = dict(zip(FEATURE_NAMES, vector, strict=True))
    assert {name: w for name, w in named.items() if w != 0.0} == SLEEPER_CPU_STYLE
    assert not vector[~autopick_free_mask()].any()


def test_the_computer_goes_down_the_list_and_leaves_kickers_for_the_end() -> None:
    weights = SLEEPER_CPU_STYLE
    assert weights["log_rank"] < -1.0  # the further down the list, the less likely
    assert weights["log_rank_past10"] < -1.0  # and far less past the tenth left
    assert weights["no_slot"] < -5.0  # hardly ever a player it has no room for
    # Kickers and defenses (the last two groups) come in the final two rounds.
    assert weights["final_two_rounds_g4"] > 1.0
    assert weights["final_two_rounds_g5"] > 1.0
    assert 0.9 <= SLEEPER_CPU_SHARE < 1.0


# ------------------------------------------------------------ which rooms


def test_a_mock_with_a_seat_nobody_holds_has_computer_seats() -> None:
    assert has_cpu_seats(room())
    # An empty team in a real league is often drafted by hand: the model's own start.
    assert not has_cpu_seats(room(league_id="l1"))
    # An ESPN room always has a league id, and says which seats nobody holds only
    # when it comes from the mock lobby: there the seats alone decide.
    assert has_cpu_seats(room(platform=Platform.ESPN, league_id="l1"))
    assert has_cpu_seats(room(platform=Platform.ESPN))


@pytest.mark.parametrize("platform", list(Platform))
def test_a_room_where_every_seat_is_held_or_unknown_has_none(platform: Platform) -> None:
    for known in ((True, True), (True, None), (None, None)):
        managers = tuple(
            Manager(platform_id=f"m{i}", draft_slot=i, has_account=known[i % 2])
            for i in range(1, TEAMS + 1)
        )
        context = context_for(teams=TEAMS, league_id=None, platform=platform, managers=managers)
        assert not has_cpu_seats(context)


# -------------------------------------------------------------- the room's model


def test_in_a_mock_the_autopick_style_is_the_computers_and_empty_seats_start_on_it() -> None:
    model = with_autopick()
    mock = model_for_room(model, room())
    assert isinstance(mock, LogitMixture)
    assert mock is not model
    assert mock.autopick is not None
    np.testing.assert_array_equal(mock.autopick.vector(), cpu_style().vector())
    assert mock.empty_seat_autopick == SLEEPER_CPU_SHARE
    np.testing.assert_allclose(
        np.exp(mock.start(empty_seat=True)), [1 - SLEEPER_CPU_SHARE, SLEEPER_CPU_SHARE]
    )
    # A seat a person holds starts where it always did, and the styles are the same.
    np.testing.assert_allclose(np.exp(mock.start()), [0.9, 0.1])
    assert mock.components is model.components
    # The model it was made from is untouched.
    assert model.empty_seat_autopick is None
    np.testing.assert_array_equal(
        model.autopick.vector(),  # type: ignore[union-attr]
        follower(8.0).components[0].vector(),
    )


def test_a_league_room_and_a_model_without_autopick_keep_the_model_itself() -> None:
    model = with_autopick()
    assert model_for_room(model, room(league_id="l1")) is model
    plain = follower(2.0)  # no autopick style: nothing to give the computer
    assert model_for_room(plain, room()) is plain
    assert model_for_room(plain, room(platform=Platform.ESPN)) is plain
    noise = AdpNoiseModel()
    assert model_for_room(noise, room()) is noise
    assert model_for_room(noise, room(platform=Platform.ESPN)) is noise


def espn_league_room() -> DraftContext:
    """An ESPN league, or a mock read by an older extension: no seat says whether
    anybody holds it."""
    managers = tuple(Manager(platform_id=f"m{i}", draft_slot=i) for i in range(1, TEAMS + 1))
    return context_for(teams=TEAMS, league_id="l1", platform=Platform.ESPN, managers=managers)


def espn_mock() -> DraftContext:
    """A room of ESPN's mock lobby: it has a league id like any ESPN room, and only
    :data:`PERSON`'s team has an owner."""
    return room(platform=Platform.ESPN, league_id="l1")


def test_an_espn_league_gets_the_computers_style_and_the_usual_start() -> None:
    """A league does not say which seats nobody holds: every seat starts where the
    model starts anybody, and only the autopick style changes."""
    model = with_autopick()
    espn = model_for_room(model, espn_league_room())
    assert isinstance(espn, LogitMixture)
    assert espn is not model
    assert espn.autopick is not None
    np.testing.assert_array_equal(espn.autopick.vector(), cpu_style().vector())
    assert espn.empty_seat_autopick is None
    np.testing.assert_allclose(np.exp(espn.start(empty_seat=True)), [0.9, 0.1])
    assert espn.components is model.components
    np.testing.assert_array_equal(espn.log_prior, model.log_prior)


def test_an_espn_mock_starts_its_computer_seats_on_the_computers_style() -> None:
    model = with_autopick()
    mock = model_for_room(model, espn_mock())
    assert isinstance(mock, LogitMixture)
    assert mock.autopick is not None
    np.testing.assert_array_equal(mock.autopick.vector(), cpu_style().vector())
    assert mock.empty_seat_autopick == SLEEPER_CPU_SHARE
    np.testing.assert_allclose(np.exp(mock.start()), [0.9, 0.1])
    assert model.empty_seat_autopick is None


def test_an_espn_rooms_picks_are_read_with_the_computers_style() -> None:
    """Seats that take the top of the list round after round come to be read as on
    autopick in an ESPN room, from the usual small start; the fitted style of
    ``contrary`` would have ruled autopick out for good."""
    live = predictor(contrary())
    picks = [f"p{i:03d}" for i in range(16)]
    espn = live.rebuild(engine_with(espn_league_room(), picks))
    league = live.rebuild(engine_with(room(league_id="l1"), picks))
    assert np.exp(espn.log_posteriors[0][-1]) > 0.5
    assert np.exp(league.log_posteriors[0][-1]) < 0.01
    # Before any pick an ESPN seat is no nearer autopick than a league's.
    start = live.rebuild(engine_with(espn_league_room(), []))
    assert np.exp(start.log_posteriors[0][-1]) == pytest.approx(0.1)


# ------------------------------------------------------------ through the predictor


def predictor(model: LogitMixture) -> LivePredictor:
    return LivePredictor(model, make_table(), runs=200, team_range=None)


def autopick_shares(live: LivePredictor, context: DraftContext) -> dict[str, float]:
    state = live.rebuild(engine_with(context, []))
    return {
        manager: float(np.exp(state.log_posteriors[team][-1]))
        for manager, team in state.teams.items()
    }


def test_before_the_first_pick_a_mocks_computer_seats_are_on_autopick() -> None:
    live = predictor(with_autopick())
    shares = autopick_shares(live, room())
    assert shares[PERSON] == pytest.approx(0.1)
    for manager in ("m1", "m3", "m4"):
        assert shares[manager] == pytest.approx(SLEEPER_CPU_SHARE)
    # The same seats in a league start like everybody else.
    assert autopick_shares(live, room(league_id="l1")) == pytest.approx(
        dict.fromkeys(("m1", "m2", "m3", "m4"), 0.1)
    )
    # An ESPN mock's computer seats start there too; an ESPN league's seats do not.
    assert autopick_shares(live, espn_mock()) == pytest.approx(
        {"m1": SLEEPER_CPU_SHARE, PERSON: 0.1, "m3": SLEEPER_CPU_SHARE, "m4": SLEEPER_CPU_SHARE}
    )
    assert autopick_shares(live, espn_league_room()) == pytest.approx(
        dict.fromkeys(("m1", "m2", "m3", "m4"), 0.1)
    )
    # The predictor's own model is the fitted one still.
    assert live.model.empty_seat_autopick is None  # type: ignore[union-attr]


def test_the_mocks_report_reads_and_simulates_the_computer_with_its_style() -> None:
    """Three computer seats pick before the person's next turn. With the computer's
    style they are known to go down the list, so the players at its top are as good
    as gone and one well down it is safe; read as people of the loose style, the same
    room leaves the top players a real chance."""
    picks = ["p000", "p001", "p002", "p003"]  # round 1: m1, m2 (the person), m3, m4
    mock = predictor(with_autopick()).predict(engine_with(room(), picks), PERSON, rng=rng())
    league = predictor(with_autopick()).predict(
        engine_with(room(league_id="l1"), picks), PERSON, rng=rng()
    )
    assert (mock.next_pick_no, league.next_pick_no) == (7, 7)  # m4 and m3 pick first
    for opponent in mock.opponents:
        assert opponent.autopick_probability is not None
        assert opponent.autopick_probability > 0.9
    for opponent in league.opponents:
        assert opponent.autopick_probability is not None
        assert opponent.autopick_probability < 0.9
    in_mock = {p.player_id: p.p_next for p in mock.players}
    in_league = {p.player_id: p.p_next for p in league.players}
    assert in_mock["p020"] > in_league["p020"]
    assert in_mock["p020"] > 0.97
    # Somebody near the top goes for certain, and more surely than among people.
    top = ("p004", "p005", "p006", "p007")
    assert sum(in_mock[p] for p in top) < sum(in_league[p] for p in top) + 0.5
    assert min(in_mock[p] for p in top) < 0.6


def contrary() -> LogitMixture:
    """A model whose fitted autopick style is nothing like the computer: it takes the
    *last* player on the list. Whatever in a mock still reads or simulates the
    computer with the predictor's own model shows at once."""
    return LogitMixture(
        components=[follower(0.5).components[0]],
        log_prior=np.log([0.9, 0.1]),
        autopick=follower(-8.0).components[0],
        name="contrary",
    )


def test_a_mocks_picks_are_read_with_the_computers_style_not_the_fitted_one() -> None:
    """The computer seats take the top of the list for two rounds. The computer's
    style expects that, so they stay on autopick; the fitted autopick style here
    would have called every one of those picks all but impossible."""
    live = predictor(contrary())
    picks = [f"p{i:03d}" for i in range(8)]
    state = live.rebuild(engine_with(room(), picks))
    for manager, team in state.teams.items():
        if manager != PERSON:
            assert np.exp(state.log_posteriors[team][-1]) > 0.9
    in_league = live.rebuild(engine_with(room(league_id="l1"), picks))
    assert np.exp(in_league.log_posteriors[0][-1]) < 0.01


def test_a_mocks_coming_picks_are_simulated_with_the_computers_style() -> None:
    picks = ["p000", "p001", "p002", "p003"]
    report = predictor(contrary()).predict(engine_with(room(), picks), PERSON, rng=rng())
    odds = {p.player_id: p.p_next for p in report.players}
    # m4 and m3 pick before the person: from the top of the list, not its bottom.
    assert odds["p004"] < 0.7
    assert odds[max(odds)] > 0.97  # the last player listed is in no danger
    # And the seat on the clock is expected to take one of the first players left.
    assert report.current_pick_likely[0].player_id in {"p004", "p005", "p006", "p007"}


def test_picks_added_to_a_live_state_are_read_with_the_rooms_model() -> None:
    """``advance`` gives the same beliefs as a rebuild on the later engine: the
    computer's style, not the predictor's own autopick style, reads the new picks."""
    live = predictor(with_autopick())
    context = room()
    picks = ["p000", "p001", "p002", "p003", "p004", "p005"]
    early = engine_with(context, picks[:2])
    late = engine_with(context, picks)
    advanced = live.advance(live.rebuild(early), late.picks[2:])
    rebuilt = live.rebuild(late)
    assert advanced.model is not live.model
    assert advanced.model.empty_seat_autopick == SLEEPER_CPU_SHARE  # type: ignore[union-attr]
    for team, belief in rebuilt.log_posteriors.items():
        np.testing.assert_allclose(advanced.log_posteriors[team], belief)
    # And they differ from what the fitted autopick style would have made of them.
    as_league = live.rebuild(engine_with(room(league_id="l1"), picks))
    assert not np.allclose(rebuilt.log_posteriors[0], as_league.log_posteriors[0])
