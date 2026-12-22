"""The user's word on who is making a team's picks: "that seat is on autopick", "he is
there", over what the model reads from the picks. From the belief, through the live
report and the prediction service, to the two routes that set it.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.adapters.sleeper import PollingConfig
from ontheclock.config import Settings
from ontheclock.domain import Platform, Presence
from ontheclock.domain.events import PickMade
from ontheclock.engine import DraftEngine
from ontheclock.main import create_app
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.live import AvailabilityReport, LivePredictor
from ontheclock.prediction.models import AdpNoiseModel, LogitMixture, save_model
from ontheclock.prediction.switching import Switching, held
from ontheclock.prediction.synthetic import LINEUP
from ontheclock.sessions.predictions import (
    PRESENCE_DRAFTS_KEPT,
    PredictionLimits,
    PredictionService,
    PredictionSupersededError,
)
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import whole_list
from tests.factories import make_context, make_pick, make_player
from tests.prediction_helpers import (
    add_adp_season,
    follower,
    make_table,
    position_of,
    write_sleeper_models,
)
from tests.unit.test_api_espn import FEEDS, espn_api, owner_line, start, until
from tests.unit.test_predictions_service import QUICK, Followed, Workshop, settle

LINEUP_LIST = [slot for slot, count in LINEUP.items() for _ in range(count)]
RATES = Switching(leave=0.1, back=0.3, away_at_start=0.05)


def two_ways(switching: Switching | None = None) -> LogitMixture:
    """A loose style of the managers' own (70%) and a sharp autopick (30%)."""
    return LogitMixture(
        components=[follower(0.5).components[0]],
        log_prior=np.log([0.7, 0.3]),
        autopick=follower(8.0).components[0],
        switching=switching,
        name="two-ways",
    )


# -------------------------------------------------------------------- the belief


def test_holding_a_switching_belief() -> None:
    """Two styles: present 0.3 / 0.1, away 0.2 / 0.1, never there 0.3."""
    belief = np.log([0.3, 0.1, 0.2, 0.1, 0.3])
    present = np.exp(held(belief, present=True))
    # Each style keeps its weight from both cells: 0.5 and 0.2 of 0.7.
    np.testing.assert_allclose(present, [5 / 7, 2 / 7, 0, 0, 0])
    np.testing.assert_allclose(np.exp(held(belief, present=False)), [0, 0, 0, 0, 1])
    # Nothing known about his style: no weight anywhere, for the caller to fill.
    empty = held(np.array([-np.inf, -np.inf, -np.inf, -np.inf, 0.0]), present=True)
    assert not np.isfinite(empty).any()


@pytest.mark.parametrize("switching", [None, RATES])
def test_the_model_holds_a_belief_to_the_users_word(switching: Switching | None) -> None:
    model = two_ways(switching)
    belief = model.start()
    assert model.hold(belief, Presence.AUTO) is belief
    on_autopick = np.exp(model.weights(model.hold(belief, Presence.AUTOPICK)))
    np.testing.assert_allclose(on_autopick, [0.0, 1.0])
    there = np.exp(model.weights(model.hold(belief, Presence.PRESENT)))
    np.testing.assert_allclose(there, [1.0, 0.0])
    # The held belief is a new array: the one the picks built is untouched.
    np.testing.assert_allclose(
        np.exp(model.weights(belief))[-1], 0.3 + 0.7 * (0.05 if switching else 0)
    )


@pytest.mark.parametrize("switching", [None, RATES])
def test_present_falls_back_on_the_shares_when_the_picks_left_no_style(
    switching: Switching | None,
) -> None:
    """Two styles at 60/20 and autopick; a belief that is all autopick."""
    model = LogitMixture(
        components=[follower(0.5).components[0], follower(2.0).components[0]],
        log_prior=np.log([0.6, 0.2, 0.2]),
        autopick=follower(8.0).components[0],
        switching=switching,
    )
    certain = np.full_like(model.start(), -np.inf)
    certain[-1] = 0.0
    there = np.exp(model.weights(model.hold(certain, Presence.PRESENT)))
    np.testing.assert_allclose(there, [0.75, 0.25, 0.0])


def test_a_model_without_the_autopick_style_has_nothing_to_hold() -> None:
    model = follower(2.0)
    belief = model.start()
    assert model.hold(belief, Presence.AUTOPICK) is belief
    assert model.hold(belief, Presence.PRESENT) is belief


# --------------------------------------------------------------- the live report


def _engine(players: list[str]) -> DraftEngine:
    context = make_context(teams=4, rounds=6, lineup=LINEUP_LIST)
    engine = DraftEngine(context)
    for n, pid in enumerate(players, start=1):
        engine.apply(PickMade(pick=make_pick(context, n, make_player(pid, position_of(pid)))))
    return engine


def _report(
    model: LogitMixture | AdpNoiseModel,
    presence: dict[str, Presence] | None,
    players: list[str] | None = None,
) -> AvailabilityReport:
    engine = _engine(["p030"] if players is None else players)
    live = LivePredictor(model, make_table(), runs=600, team_range=None)
    return live.predict(engine, "m1", rng=np.random.default_rng(4), presence=presence)


@pytest.mark.parametrize("switching", [None, RATES])
def test_the_report_follows_the_word_and_shows_it(switching: Switching | None) -> None:
    """m1 took a player far down the list; m2, m3, m4 pick (twice each) before m1's
    next turn. The best player left goes at once to a seat on autopick, and may last
    with managers who pick loosely."""
    model = two_ways(switching)
    plain = _report(model, None)
    seats = {m: Presence.AUTOPICK for m in ("m2", "m3", "m4")}
    on_autopick = _report(model, seats)
    there = _report(model, dict.fromkeys(seats, Presence.PRESENT))
    for opponent in on_autopick.opponents:
        assert opponent.presence is Presence.AUTOPICK
        assert opponent.autopick_probability == 1.0
    for opponent in there.opponents:
        assert opponent.presence is Presence.PRESENT
        assert opponent.autopick_probability == 0.0
    for opponent in plain.opponents:
        assert opponent.presence is Presence.AUTO
        assert opponent.autopick_probability is not None
        assert 0.0 < opponent.autopick_probability < 1.0

    def lasts(report: AvailabilityReport, player_id: str) -> float:
        (player,) = [p for p in report.players if p.player_id == player_id]
        return player.p_next

    # Six picks off the top of the list: the sixth best is gone, the seventh is not.
    assert lasts(on_autopick, "p005") < 0.02
    assert lasts(on_autopick, "p007") > 0.9
    assert lasts(on_autopick, "p005") < lasts(plain, "p005")
    # (These loose managers leave him there about as often as the plain reading says.)
    assert lasts(there, "p005") > lasts(plain, "p005") - 0.05


def test_the_word_is_about_one_manager_and_unknown_names_are_ignored() -> None:
    report = _report(two_ways(), {"m3": Presence.AUTOPICK, "nobody": Presence.PRESENT})
    said = {o.manager_id: o.presence for o in report.opponents}
    assert said == {"m2": Presence.AUTO, "m3": Presence.AUTOPICK, "m4": Presence.AUTO}
    assert _report(two_ways(), {"nobody": Presence.PRESENT}) == _report(two_ways(), None)
    assert _report(two_ways(), {}) == _report(two_ways(), None)


def test_taking_the_word_back_gives_the_models_reading_again() -> None:
    model = two_ways(RATES)
    plain = _report(model, None)
    assert _report(model, {"m2": Presence.AUTO}) == plain
    assert _report(model, {"m2": Presence.AUTOPICK}) != plain


def test_models_without_styles_show_the_word_and_predict_as_before() -> None:
    baseline = AdpNoiseModel()
    plain = _report(baseline, None)
    said = _report(baseline, {"m2": Presence.AUTOPICK})
    assert next(o.presence for o in said.opponents) is Presence.AUTOPICK
    assert said.players == plain.players
    no_autopick = _report(follower(2.0), {"m2": Presence.AUTOPICK})
    assert no_autopick.players == _report(follower(2.0), None).players
    assert no_autopick.opponents[0].autopick_probability is None


# ------------------------------------------------------------------ the service


def _autopick_of(report: AvailabilityReport, manager_id: str) -> float | None:
    (opponent,) = [o for o in report.opponents if o.manager_id == manager_id]
    return opponent.autopick_probability


async def test_the_service_reworks_the_report_when_the_word_changes() -> None:
    workshop, draft = Workshop(), Followed()
    workshop.model = two_ways()
    draft.pick()
    service = PredictionService(workshop.predictor_for, QUICK)
    try:
        before = await service.availability(draft.session, "m1")
        assert _autopick_of(before, "m3") not in (0.0, 1.0)
        assert service.presence(draft.session) == {}
        assert service.is_current(draft.session, before)
        said = service.set_presence(draft.session, "m3", Presence.AUTOPICK)
        assert said == {"m3": Presence.AUTOPICK} == service.presence(draft.session)
        assert draft.notified == 1  # whoever watches the draft is told to ask again
        # The old report is still a recent one (advice may use it meanwhile) ...
        assert service.recent(draft.session, "m1") is before
        # ... but it is not the board's any more: whoever advises on it asks for the
        # one that replaces it, which is worked out again, with the word.
        assert not service.is_current(draft.session, before)
        after = await service.availability(draft.session, "m1")
        assert service.is_current(draft.session, after)
        assert not service.is_current(draft.session, before)
        assert service.recent(draft.session, "m1") is after
        assert after.engine_version == before.engine_version
        assert _autopick_of(after, "m3") == 1.0
        assert service.simulations == 2
        # Saying the same again changes nothing and costs nothing.
        service.set_presence(draft.session, "m3", Presence.AUTOPICK)
        assert draft.notified == 1
        assert await service.availability(draft.session, "m1") is after
        # Another team's report has it too; taking it back restores the reading.
        assert _autopick_of(await service.availability(draft.session, "m2"), "m3") == 1.0
        assert service.set_presence(draft.session, "m3", Presence.AUTO) == {}
        assert draft.notified == 2
        back = await service.availability(draft.session, "m1")
        assert back.opponents == before.opponents
    finally:
        await service.close()


async def test_the_word_outlives_a_restart_of_the_drafts_feed() -> None:
    workshop = Workshop()
    workshop.model = two_ways()
    first, again = Followed(), Followed()
    first.pick()
    again.pick()
    service = PredictionService(workshop.predictor_for, QUICK)
    try:
        await service.availability(first.session, "m1")
        service.set_presence(first.session, "m2", Presence.PRESENT)
        report = await service.availability(again.session, "m1")  # a new session, same draft
        assert _autopick_of(report, "m2") == 0.0
        assert service.presence(again.session) == {"m2": Presence.PRESENT}
    finally:
        await service.close()


def _espn(feed_id: str, league_id: str = "424242", season: str = "2027") -> Followed:
    """An ESPN draft as it is followed: under a feed id made up when the room opened."""
    followed = Followed(feed_id)
    followed.context = followed.context.model_copy(
        update={"platform": Platform.ESPN, "league_id": league_id, "season": season}
    )
    followed.engine = DraftEngine(followed.context)
    return followed


async def test_an_espn_drafts_words_go_by_league_and_season_not_by_the_feed() -> None:
    """A reload of the ESPN draft room starts a new feed with a new random id: the
    words said before the reload still hold, and a second feed of the same draft that
    is open is told. Another league, or another season of this one, has its own."""
    workshop = Workshop()
    workshop.model = two_ways()
    first, other = _espn("feed-a"), _espn("feed-b")
    elsewhere, last_year = _espn("feed-c", league_id="7"), _espn("feed-d", season="2026")
    for followed in (first, other, elsewhere, last_year):
        followed.pick()
    service = PredictionService(workshop.predictor_for, QUICK)
    try:
        seen = await service.availability(other.session, "m1")
        there = await service.availability(elsewhere.session, "m1")
        service.set_presence(first.session, "m3", Presence.AUTOPICK)
        assert service.presence(other.session) == {"m3": Presence.AUTOPICK}
        assert service.presence(elsewhere.session) == {} == service.presence(last_year.session)
        # The other feed of the draft is told and its report is worked out again.
        assert (other.notified, elsewhere.notified) == (1, 0)
        assert not service.is_current(other.session, seen)
        assert service.is_current(elsewhere.session, there)
        assert _autopick_of(await service.availability(other.session, "m1"), "m3") == 1.0
        # The room is opened again: a feed that did not exist when the word was said.
        reloaded = _espn("feed-e")
        reloaded.pick()
        assert _autopick_of(await service.availability(reloaded.session, "m1"), "m3") == 1.0
        assert _autopick_of(await service.availability(elsewhere.session, "m1"), "m3") != 1.0
    finally:
        await service.close()


async def test_a_mock_draft_without_a_league_keeps_its_words_by_its_own_id() -> None:
    service = PredictionService(Workshop().predictor_for, QUICK)
    try:
        one, two = _espn("feed-a", league_id=""), _espn("feed-b", league_id="")
        for followed in (one, two):
            followed.context = followed.context.model_copy(update={"league_id": None})
            followed.engine = DraftEngine(followed.context)
        service.set_presence(one.session, "m2", Presence.PRESENT)
        assert service.presence(one.session) == {"m2": Presence.PRESENT}
        assert service.presence(two.session) == {}
    finally:
        await service.close()


async def test_a_word_can_be_given_before_the_first_report() -> None:
    workshop, draft = Workshop(), Followed()
    workshop.model = two_ways()
    service = PredictionService(workshop.predictor_for, QUICK)
    try:
        service.set_presence(draft.session, "m4", Presence.AUTOPICK)
        assert draft.notified == 0  # nothing was worked out yet, nobody to tell
        report = await service.availability(draft.session, "m1")
        assert _autopick_of(report, "m4") == 1.0
    finally:
        await service.close()


async def test_a_simulation_under_way_is_stopped_when_the_word_changes() -> None:
    workshop, draft = Workshop(), Followed()
    workshop.model = two_ways()
    draft.pick()
    service = PredictionService(workshop.predictor_for, QUICK)
    try:
        workshop.hold()
        asking = asyncio.create_task(service.availability(draft.session, "m1"))
        await workshop.wait_started()
        service.set_presence(draft.session, "m2", Presence.AUTOPICK)
        workshop.gate.set()
        with pytest.raises(PredictionSupersededError):
            await asking
        await settle()
        report = await service.availability(draft.session, "m1")
        assert _autopick_of(report, "m2") == 1.0
    finally:
        await service.close()


async def test_a_manager_who_is_not_in_the_draft_cannot_be_spoken_for() -> None:
    draft = Followed()
    service = PredictionService(Workshop().predictor_for, QUICK)
    try:
        with pytest.raises(KeyError, match="no manager 'm9'"):
            service.set_presence(draft.session, "m9", Presence.AUTOPICK)
        assert service.presence(draft.session) == {}
    finally:
        await service.close()


async def test_words_are_kept_for_only_so_many_drafts() -> None:
    limits = PredictionLimits(runs=200, workers=1, timeout_seconds=5.0, max_drafts=1)
    service = PredictionService(Workshop().predictor_for, limits)
    try:
        kept = limits.max_drafts * PRESENCE_DRAFTS_KEPT
        for n in range(kept + 2):
            service.set_presence(Followed(f"d{n}").session, "m2", Presence.AUTOPICK)

        def said(n: int) -> Mapping[str, Presence]:
            return service.presence(Followed(f"d{n}").session)

        assert said(0) == {} == said(1)
        assert said(2) == {"m2": Presence.AUTOPICK}
        assert said(kept + 1) == {"m2": Presence.AUTOPICK}
    finally:
        await service.close()


# ------------------------------------------------------------------- the routes

LIVE_ID = "1180000000000000101"
DRAFT = f"/api/v1/sleeper/drafts/{LIVE_ID}"
FAST = PollingConfig(picks_seconds=0.01, draft_seconds=0.05, idle_seconds=0.01)


def _sleeper_api(models_dir: Path) -> TestClient:
    settings = Settings(
        environment="test",
        api_requests_per_minute=100_000,
        sleeper_retry_backoff_seconds=0,
        models_dir=models_dir,
        prediction_runs=200,
    )
    return TestClient(create_app(settings, polling=FAST))


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "models"
    folder.mkdir()
    save_model(two_ways(), folder / "archetypes.json")
    book = AdpBook({"2027": make_table(260, key="2027")})
    (folder / "adp.json").write_text(json.dumps(book.to_dict(history=False)))
    (folder / "report.json").write_text(json.dumps({"info": {"max_rounds": 22}}))
    return folder


def _said(report: dict[str, object], context: object) -> dict[str, str]:
    opponents = report["opponents"]
    assert isinstance(opponents, list)
    return {o["managerId"]: o["presence"] for o in opponents}


def test_the_sleeper_route_sets_the_word_for_a_team(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    picks_path = f"/draft/{LIVE_ID}/picks"
    fake_sleeper.responses[picks_path] = list(fake_sleeper.responses[picks_path])[:10]
    with _sleeper_api(models_dir) as api:
        board = api.get(f"{DRAFT}/live").json()["snapshot"]
        seat = board["context"]["slotToManagerId"]["5"]
        before = api.get(f"{DRAFT}/availability", params={"slot": 3}).json()
        assert _said(before, board)[seat] == "auto"

        answer = api.put(f"{DRAFT}/presence", params={"slot": 5}, json={"presence": "autopick"})
        assert answer.status_code == 200, answer.text
        assert answer.json() == {"teams": [{"slot": 5, "presence": "autopick"}]}
        after = api.get(f"{DRAFT}/availability", params={"slot": 3}).json()
        assert after["engineVersion"] == before["engineVersion"]
        (opponent,) = [o for o in after["opponents"] if o["managerId"] == seat]
        assert (opponent["presence"], opponent["autopickProbability"]) == ("autopick", 1.0)

        two = api.put(f"{DRAFT}/presence", params={"slot": 2}, json={"presence": "present"})
        assert two.json() == {
            "teams": [{"slot": 2, "presence": "present"}, {"slot": 5, "presence": "autopick"}]
        }
        back = api.put(f"{DRAFT}/presence", params={"slot": 5}, json={"presence": "auto"})
        assert back.json() == {"teams": [{"slot": 2, "presence": "present"}]}

        assert (
            api.put(
                f"{DRAFT}/presence", params={"slot": 40}, json={"presence": "autopick"}
            ).status_code
            == 404
        )
        for body in ({"presence": "asleep"}, {}, {"presence": None}):
            refused = api.put(f"{DRAFT}/presence", params={"slot": 5}, json=body)
            assert refused.status_code == 422
        assert api.put(f"{DRAFT}/presence", json={"presence": "auto"}).status_code == 422
        unknown = api.put(
            "/api/v1/sleeper/drafts/42/presence", params={"slot": 1}, json={"presence": "auto"}
        )
        assert unknown.status_code == 404


def test_the_presence_route_needs_the_token(fake_sleeper: FakeSleeperAPI) -> None:
    app = create_app(Settings(environment="test", api_token=SecretStr("s3cret-s3cret-s3cret")))
    with TestClient(app) as api:
        answer = api.put(f"{DRAFT}/presence", params={"slot": 5}, json={"presence": "autopick"})
        assert answer.status_code == 401
        feed = api.put(f"{FEEDS}/nothing/presence", params={"slot": 1}, json={"presence": "auto"})
        assert feed.status_code in (401, 422)


def test_the_espn_route_sets_the_word_and_the_channel_sends_the_new_report(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    models = write_sleeper_models(tmp_path / "models")
    add_adp_season(models, "2027/ppr")
    fake_sleeper.responses["/players/nfl"] = whole_list(
        {
            str(5000 + i): {
                "full_name": f"Player {5000 + i}",
                "position": "WR",
                "team": "DET",
                "espn_id": 7000 + i,
            }
            for i in range(300)
        }
    )
    with espn_api(models_dir=models, prediction_runs=200) as api:
        started = start(api)
        feed_id, key, context = started["feedId"], started["writeKey"], started["context"]
        lines = [owner_line(context, n, 7000 + n) for n in range(1, 4)]
        api.post(f"{FEEDS}/{feed_id}/frames", json={"writeKey": key, "lines": lines})
        seat = context["slotToManagerId"]["2"]
        with api.websocket_connect(f"{FEEDS}/{feed_id}/channel") as socket:
            socket.send_json({"slot": 4, "top": 20})
            first = until(socket.receive_json, lambda m: m["type"] == "availability")
            assert _said(first["report"], context)[seat] == "auto"
            answer = api.put(
                f"{FEEDS}/{feed_id}/presence", params={"slot": 2}, json={"presence": "autopick"}
            )
            assert answer.status_code == 200, answer.text
            assert answer.json() == {"teams": [{"slot": 2, "presence": "autopick"}]}
            # Nobody asked: the channel sends the report again by itself.
            again = until(
                socket.receive_json,
                lambda m: m["type"] == "availability" and m["report"] != first["report"],
            )
            assert _said(again["report"], context)[seat] == "autopick"
        # The page is reloaded: the extension starts a new feed for the same league
        # and season, under a new id. What was said still holds there.
        reloaded = start(api)
        assert reloaded["feedId"] != feed_id
        assert reloaded["context"]["slotToManagerId"]["2"] == seat
        api.post(
            f"{FEEDS}/{reloaded['feedId']}/frames",
            json={"writeKey": reloaded["writeKey"], "lines": lines},
        )
        with api.websocket_connect(f"{FEEDS}/{reloaded['feedId']}/channel") as socket:
            socket.send_json({"slot": 4, "top": 20})
            first = until(socket.receive_json, lambda m: m["type"] == "availability")
            assert _said(first["report"], context)[seat] == "autopick"
        feed_id = reloaded["feedId"]
        gone = api.put(
            f"{FEEDS}/{feed_id}/presence", params={"slot": 99}, json={"presence": "present"}
        )
        assert gone.status_code in (404, 422)
