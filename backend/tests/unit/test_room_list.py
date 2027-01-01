"""The draft room's own list: the order the platform's autopick drafts in. From the
player universe and the ranks, through the model, the simulation and the live report,
to the service that reads the list and the reader for Sleeper.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper import PollingConfig
from ontheclock.adapters.sleeper.projections import (
    LIST_FIELDS,
    NOT_LISTED,
    SleeperStatRow,
    listed_places,
)
from ontheclock.backtest.adp_check import payload_adp
from ontheclock.config import Settings
from ontheclock.domain import DraftContext, Platform, Presence, RosterSlot
from ontheclock.domain.events import PickMade
from ontheclock.engine import DraftEngine
from ontheclock.main import create_app
from ontheclock.prediction.corpus import scoring_bucket
from ontheclock.prediction.live import AvailabilityReport, LivePredictor
from ontheclock.prediction.models import LogitMixture
from ontheclock.prediction.state import BatchState, ranks_among
from ontheclock.prediction.synthetic import LINEUP
from ontheclock.prediction.universe import MIN_LIST_COVER, Universe
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions.advice import AdviceLimits, ProjectionStore
from ontheclock.sessions.predictions import PredictionLimits, PredictionService
from ontheclock.sessions.room_list import MIN_LISTED, RoomLists, SleeperRoomList
from ontheclock.sessions.sheet import SHEET_DRAFT_PREFIX
from tests.conftest import FakeSleeperAPI
from tests.factories import make_context, make_pick, make_player
from tests.prediction_helpers import follower, make_spec, make_table, position_of
from tests.unit.test_api import serve_projections
from tests.unit.test_predictions_service import Followed, Workshop, settle
from tests.unit.test_presence import DRAFT, LIVE_ID, two_ways
from tests.unit.test_presence import models_dir as models_dir

LINEUP_LIST = [slot for slot, count in LINEUP.items() for _ in range(count)]
PLAYERS = 40
BACKWARDS = {f"p{i:03d}": float(PLAYERS - i) for i in range(PLAYERS)}
"""A room whose list is the ADP table's upside down: p039 first, p000 last."""
SAME = {f"p{i:03d}": float(i + 1) for i in range(PLAYERS)}
"""A room whose list is the ADP table's own order."""


def ids(universe: Universe) -> list[str]:
    assert universe.list_order is not None
    return [universe.player_ids[j] for j in universe.list_order]


# ----------------------------------------------------------------- the universe


def test_the_list_orders_the_players_and_those_it_leaves_out_come_last() -> None:
    universe = Universe.from_adp(make_table(6))
    assert universe.list_order is None
    listed = universe.with_list({"p003": 1.0, "p001": 2.5, "p005": 2.5, "p000": 9.0, "x": 0.5})
    # Ties (p001, p005) and the players not placed (p002, p004) keep their ADP order.
    assert ids(listed) == ["p003", "p001", "p005", "p000", "p002", "p004"]
    assert listed.player_ids == universe.player_ids  # everything else is as it was
    np.testing.assert_array_equal(listed.adp, universe.adp)
    assert universe.list_order is None  # and the universe it came from is untouched


@pytest.mark.parametrize("bad", [0.0, -3.0, math.inf, math.nan])
def test_a_place_that_is_no_place_counts_as_left_out(bad: float) -> None:
    universe = Universe.from_adp(make_table(4))
    listed = universe.with_list({"p000": bad, "p001": 3.0, "p002": 2.0, "p003": 1.0})
    assert ids(listed) == ["p003", "p002", "p001", "p000"]


def test_a_list_that_places_too_few_of_the_players_is_not_taken() -> None:
    universe = Universe.from_adp(make_table(10))
    few = {f"p{i:03d}": float(i + 1) for i in range(int(10 * MIN_LIST_COVER) - 1)}
    assert universe.with_list(few) is universe
    assert universe.with_list({}) is universe
    assert universe.with_list({"someone": 1.0, "else": 2.0}) is universe
    enough = few | {"p009": 0.5}
    assert ids(universe.with_list(enough))[0] == "p009"


def test_ranks_in_another_order_count_the_marked_players_in_that_order() -> None:
    rng = np.random.default_rng(4)
    mask = rng.random((7, 12)) < 0.6
    np.testing.assert_array_equal(ranks_among(mask), np.cumsum(mask, axis=1))
    np.testing.assert_array_equal(ranks_among(mask, np.arange(12)), ranks_among(mask))
    order = rng.permutation(12)
    ranks = ranks_among(mask, order)
    for run in range(7):
        marked = [int(j) for j in order if mask[run, j]]
        assert [int(ranks[run, j]) for j in marked] == list(range(1, len(marked) + 1))
    state = BatchState(make_spec(), 12, runs=7)
    state.available[:] = mask
    np.testing.assert_array_equal(state.ranks(order=order), ranks)
    among = mask & (rng.random((7, 12)) < 0.5)
    np.testing.assert_array_equal(state.ranks(among, order), ranks_among(among, order))


# --------------------------------------------------------------------- the model


def _first_pick(universe: Universe, model: LogitMixture) -> Any:
    spec = make_spec()
    return model.component_log_probs(universe, BatchState(spec, universe.size), 0, 1)


def test_only_the_autopick_style_goes_by_the_rooms_list() -> None:
    plain = Universe.from_adp(make_table())
    listed = plain.with_list(BACKWARDS)
    model = two_ways()
    before, after = _first_pick(plain, model), _first_pick(listed, model)
    np.testing.assert_array_equal(after[0], before[0])  # the managers' own style
    assert int(np.argmax(before[1, 0])) == 0  # autopick: the best by ADP ...
    assert int(np.argmax(after[1, 0])) == PLAYERS - 1  # ... or the first on the list
    np.testing.assert_allclose(after[1, 0], before[1, 0][::-1])
    # A list in the ADP order changes nothing, and a model with no autopick style
    # has nobody to draft from the list.
    np.testing.assert_array_equal(_first_pick(plain.with_list(SAME), model), before)
    alone = follower(2.0)
    np.testing.assert_array_equal(_first_pick(listed, alone), _first_pick(plain, alone))


# ------------------------------------------------------------- the live report


def _context() -> DraftContext:
    return make_context(teams=4, rounds=6, lineup=LINEUP_LIST)


def _engine(*taken: str) -> DraftEngine:
    context = _context()
    engine = DraftEngine(context)
    for n, pid in enumerate(taken, start=1):
        engine.apply(PickMade(pick=make_pick(context, n, make_player(pid, position_of(pid)))))
    return engine


def _report(
    engine: DraftEngine,
    room_list: Mapping[str, float] | None,
    *,
    model: LogitMixture | None = None,
    presence: Mapping[str, Presence] | None = None,
) -> AvailabilityReport:
    live = LivePredictor(model or two_ways(), make_table(), runs=300, team_range=None)
    return live.predict(
        engine, "m1", rng=np.random.default_rng(2), presence=presence, room_list=room_list
    )


def _autopick_of(report: AvailabilityReport, manager_id: str) -> float:
    (opponent,) = [o for o in report.opponents if o.manager_id == manager_id]
    assert opponent.autopick_probability is not None
    return opponent.autopick_probability


def test_a_seat_on_autopick_is_simulated_off_the_rooms_list() -> None:
    """m2 is on autopick (the user said so) and picks next. With the room's list it
    takes the first player on the list; without, the best by ADP."""
    engine = _engine("p000")
    said = {"m2": Presence.AUTOPICK}
    without = _report(engine, None, presence=said)
    with_list = _report(engine, BACKWARDS, presence=said)
    assert (without.room_list_used, with_list.room_list_used) == (False, True)
    assert without.upcoming_picks[0].likely[0].player_id == "p001"
    assert with_list.upcoming_picks[0].likely[0].player_id == "p039"
    assert with_list.upcoming_picks[0].likely[0].probability > 0.9

    # So the players at the far end of the ADP table are the ones not to count on.
    def lasts(report: AvailabilityReport, player_id: str) -> float:
        return {player.player_id: player.p_next for player in report.players}[player_id]

    assert lasts(with_list, "p039") < 0.1 < 0.9 < lasts(without, "p039")
    assert lasts(with_list, "p001") > lasts(without, "p001")


def test_a_seat_that_drafts_off_the_rooms_list_is_read_as_autopick() -> None:
    """m2 took the first player on the room's list, far down the ADP table. Read by
    the list that is what autopick does; read by ADP it is what autopick never does."""
    engine = _engine("p000", "p039")
    assert _autopick_of(_report(engine, BACKWARDS), "m2") > 0.9
    assert _autopick_of(_report(engine, None), "m2") < 0.01
    # And the other way round for the pick the ADP order calls for.
    by_adp = _engine("p000", "p001")
    assert _autopick_of(_report(by_adp, None), "m2") > _autopick_of(
        _report(by_adp, BACKWARDS), "m2"
    )


def test_a_list_in_the_adp_order_gives_the_same_report() -> None:
    engine = _engine("p000", "p003", "p001")
    without, with_list = _report(engine, None), _report(engine, SAME)
    assert with_list.room_list_used
    assert with_list.model_copy(update={"room_list_used": False}) == without


def test_the_report_says_when_the_list_was_not_used() -> None:
    engine = _engine("p000")
    assert not _report(engine, {}).room_list_used
    assert not _report(engine, {"p000": 1.0, "p001": 2.0}).room_list_used  # places too few
    assert not _report(engine, BACKWARDS, model=follower(2.0)).room_list_used  # no autopick
    alone = _report(engine, BACKWARDS, model=follower(2.0))
    assert alone.model_copy(update={"room_list_used": False}) == _report(
        engine, None, model=follower(2.0)
    )


# ------------------------------------------------------------------- the service

QUICK = PredictionLimits(runs=200, workers=1, timeout_seconds=5.0, list_wait_seconds=0.05)


class Room:
    """Stands in for the reader of the room's list."""

    def __init__(self, places: Mapping[str, float] | None = BACKWARDS) -> None:
        self.places = places
        self.calls: list[str] = []
        self.gate = asyncio.Event()
        self.gate.set()
        self.error: Exception | None = None

    async def __call__(self, context: DraftContext) -> Mapping[str, float] | None:
        self.calls.append(context.draft_id)
        await self.gate.wait()
        if self.error is not None:
            raise self.error
        return self.places


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _service(
    room: Room | None, limits: PredictionLimits = QUICK, clock: Clock | None = None
) -> PredictionService:
    workshop = Workshop()
    workshop.model = two_ways()
    return PredictionService(workshop.predictor_for, limits, room_list=room, clock=clock or Clock())


async def test_the_first_report_already_has_the_list_and_it_is_read_once_per_draft() -> None:
    room, draft = Room(), Followed()
    draft.pick()
    service = _service(room)
    try:
        report = await service.availability(draft.session, "m1")
        assert report.room_list_used
        assert service.is_current(draft.session, report)
        assert draft.notified == 0  # nothing had been worked out without it
        draft.pick()
        again = await service.availability(draft.session, "m3")
        assert again.room_list_used
        assert room.calls == ["d1"]
        assert service.simulations == 2
    finally:
        await service.close()


async def test_a_list_that_comes_late_has_the_reports_worked_out_again() -> None:
    room, draft = Room(), Followed()
    draft.pick()
    room.gate.clear()
    service = _service(room)
    try:
        first = await service.availability(draft.session, "m1")  # waited 0.05 s, then went on
        assert not first.room_list_used
        room.gate.set()
        await settle()
        assert draft.notified == 1  # whoever watches the draft is told to ask again
        assert not service.is_current(draft.session, first)
        assert service.recent(draft.session, "m1") is first  # still good meanwhile
        second = await service.availability(draft.session, "m1")
        assert second.room_list_used
        assert second.engine_version == first.engine_version
        assert room.calls == ["d1"]
    finally:
        await service.close()


@pytest.mark.parametrize("places", [None, {}])
async def test_a_room_without_a_list_is_predicted_as_before(
    places: Mapping[str, float] | None,
) -> None:
    room, draft = Room(places), Followed()
    draft.pick()
    service = _service(room)
    try:
        report = await service.availability(draft.session, "m1")
        assert not report.room_list_used
        await settle()
        assert draft.notified == 0
        assert await service.availability(draft.session, "m1") is report
    finally:
        await service.close()


async def test_a_list_that_cannot_be_read_never_costs_the_prediction(
    caplog: pytest.LogCaptureFixture,
) -> None:
    room, draft = Room(), Followed()
    room.error = RuntimeError("the platform said: secret words")
    draft.pick()
    service = _service(room)
    try:
        with caplog.at_level(logging.WARNING):
            report = await service.availability(draft.session, "m1")
        assert not report.room_list_used
        assert "could not be read (RuntimeError)" in caplog.text
        assert "secret words" not in caplog.text
        draft.pick()
        await service.availability(draft.session, "m3")
        assert room.calls == ["d1"]  # not tried again right away
    finally:
        await service.close()


@pytest.mark.parametrize("failure", ["error", "nothing", "hangs"])
async def test_a_read_that_gave_no_list_is_made_again_after_a_while(failure: str) -> None:
    room, draft, clock = Room(), Followed(), Clock()
    if failure == "error":
        room.error = RuntimeError("a blip")
    elif failure == "nothing":
        room.places = None
    else:
        room.gate.clear()
    limits = PredictionLimits(
        runs=200, workers=1, timeout_seconds=5.0, list_wait_seconds=0.05, list_timeout_seconds=0.1
    )
    draft.pick()
    service = _service(room, limits, clock)
    try:
        first = await service.availability(draft.session, "m1")
        assert not first.room_list_used
        await asyncio.sleep(0.15)  # (the read that hangs is given up)
        room.error, room.places = None, BACKWARDS
        room.gate.set()
        clock.now += limits.list_retry_seconds - 1
        for _ in range(3):  # inside the wait nothing is read again, however often asked
            draft.pick()
            draft.pick()
            assert not (await service.availability(draft.session, "m1")).room_list_used
        assert room.calls == ["d1"]
        clock.now += 1
        draft.pick()
        draft.pick()
        report = await service.availability(draft.session, "m1")
        assert report.room_list_used
        assert room.calls == ["d1", "d1"]
        clock.now += 10 * limits.list_retry_seconds  # a list once held is not read again
        draft.pick()
        draft.pick()
        assert (await service.availability(draft.session, "m1")).room_list_used
        assert room.calls == ["d1", "d1"]
    finally:
        await service.close()


async def test_only_one_read_of_the_list_is_under_way_at_a_time() -> None:
    room, draft, clock = Room(None), Followed(), Clock()
    draft.pick()
    service = _service(room, clock=clock)
    try:
        await service.availability(draft.session, "m1")
        await settle()
        room.gate.clear()  # the second read hangs
        clock.now += 10 * QUICK.list_retry_seconds
        for _ in range(3):
            draft.pick()
            draft.pick()
            await service.availability(draft.session, "m1")
            clock.now += 10 * QUICK.list_retry_seconds
        assert room.calls == ["d1", "d1"]
    finally:
        await service.close()


async def test_a_read_that_hangs_is_given_up_and_holds_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    room, draft = Room(), Followed()
    room.gate.clear()  # never opened
    draft.pick()
    limits = PredictionLimits(
        runs=200, workers=1, timeout_seconds=5.0, list_wait_seconds=0.02, list_timeout_seconds=0.1
    )
    service = _service(room, limits)
    try:
        with caplog.at_level(logging.WARNING):
            report = await asyncio.wait_for(service.availability(draft.session, "m1"), 2.0)
            assert not report.room_list_used
            await asyncio.sleep(0.2)
        assert "reading the room's list took too long" in caplog.text
        assert draft.notified == 0
    finally:
        await service.close()


async def test_closing_the_service_ends_a_read_under_way() -> None:
    room, draft = Room(), Followed()
    room.gate.clear()
    draft.pick()
    service = _service(room)
    await service.availability(draft.session, "m1")
    await asyncio.wait_for(service.close(), 2.0)
    room.gate.set()
    await settle()
    assert draft.notified == 0


async def test_a_new_session_for_the_draft_reads_the_list_again() -> None:
    room = Room()
    first, again = Followed(), Followed()
    first.pick()
    again.pick()
    service = _service(room)
    try:
        await service.availability(first.session, "m1")
        report = await service.availability(again.session, "m1")
        assert report.room_list_used
        assert room.calls == ["d1", "d1"]
    finally:
        await service.close()


async def test_without_a_reader_no_list_is_used_and_nothing_waits() -> None:
    draft = Followed()
    draft.pick()
    service = _service(None)
    try:
        report = await service.availability(draft.session, "m1")
        assert not report.room_list_used
    finally:
        await service.close()


@pytest.mark.parametrize(
    "bad",
    [
        {"list_timeout_seconds": 0.0},
        {"list_wait_seconds": -1.0},
        {"list_timeout_seconds": -5},
        {"list_retry_seconds": 0.0},
    ],
)
def test_the_lists_limits_cannot_be_configured_away(bad: dict[str, float]) -> None:
    with pytest.raises(ValueError, match=r"list_(timeout|retry)_seconds"):
        PredictionLimits(**bad)  # type: ignore[arg-type]


# ------------------------------------------------------------- Sleeper's own list


def _rows(count: int = 80, **fields: float) -> list[SleeperStatRow]:
    """Made-up rows: player ``n`` at place ``n + 1`` on every list in ``fields``
    (times the field's number, so the lists can be told apart)."""
    return [
        SleeperStatRow(
            player_id=f"p{n:03d}", stats={key: (n + 1) * scale for key, scale in fields.items()}
        )
        for n in range(count)
    ]


class FakePlatform:
    def __init__(self, **by_season: list[SleeperStatRow] | Exception) -> None:
        self.by_season = by_season
        self.calls: list[str] = []

    async def fetch(self, season: str) -> list[SleeperStatRow]:
        self.calls.append(season)
        answer = self.by_season.get(f"s{season}", [])
        if isinstance(answer, Exception):
            raise answer
        return answer


def _reader(platform: FakePlatform) -> SleeperRoomList:
    store = ProjectionStore(platform.fetch, AdviceLimits(timeout_seconds=5.0))
    return SleeperRoomList(store, today=lambda: date(2026, 12, 1))


def _sleeper(season: str = "2027", **overrides: Any) -> DraftContext:
    fields = {"lineup": LINEUP_LIST, "season": season} | overrides
    return make_context(teams=4, rounds=6, **fields)


def test_the_places_on_a_list_leave_out_the_players_nobody_drafts() -> None:
    rows = [
        SleeperStatRow(player_id="a", stats={"adp_std": 3.5, "adp_ppr": 1.0}),
        SleeperStatRow(player_id="b", stats={"adp_std": NOT_LISTED}),
        SleeperStatRow(player_id="c", stats={"adp_std": 0.0}),
        SleeperStatRow(player_id="d", stats={"pts_std": 100.0}),
        SleeperStatRow(player_id="e", stats={"adp_std": 1.2}),
    ]
    assert listed_places(rows, "adp_std") == {"a": 3.5, "e": 1.2}
    assert payload_adp(rows, "adp_std") == listed_places(rows, "adp_std")  # one reading of it
    assert listed_places(rows, "adp_2qb") == {}


def test_every_scoring_format_has_a_list() -> None:
    buckets = {scoring_bucket(ppr, sf) for ppr in (0.0, 0.5, 1.0) for sf in (False, True)}
    assert set(LIST_FIELDS) == buckets
    assert {LIST_FIELDS[b] for b in buckets if b.endswith("-sf")} == {"adp_2qb"}


async def test_a_sleeper_drafts_list_is_the_one_for_its_scoring() -> None:
    platform = FakePlatform(s2027=_rows(adp_std=1.0, adp_ppr=2.0, adp_half_ppr=3.0, adp_2qb=4.0))
    reader = _reader(platform)
    context = _sleeper()
    bucket = scoring_bucket(context.scoring.points_per_reception, context.roster.is_superflex)
    scale = {"adp_std": 1.0, "adp_ppr": 2.0, "adp_half_ppr": 3.0, "adp_2qb": 4.0}[
        LIST_FIELDS[bucket]
    ]
    places = await reader(context)
    assert places is not None
    assert (len(places), places["p000"], places["p009"]) == (80, scale, 10 * scale)
    superflex = _sleeper(lineup=[RosterSlot.QB, RosterSlot.SUPER_FLEX, RosterSlot.BENCH])
    two_qb = await reader(superflex)
    assert two_qb is not None
    assert two_qb["p009"] == 40.0
    assert platform.calls == ["2027"]  # one read, kept


async def test_next_seasons_draft_falls_back_on_the_payload_of_the_season_being_played() -> None:
    """A mock held in December for next season: its own payload has no list yet (or
    can't be read); the one for the season being played carries the same list."""
    for own in ([], _rows(MIN_LISTED - 1, adp_ppr=1.0, adp_std=1.0), RuntimeError("down")):
        platform = FakePlatform(s2027=own, s2026=_rows(adp_ppr=1.0, adp_std=1.0))
        places = await _reader(platform)(_sleeper("2027"))
        assert places is not None
        assert len(places) == 80
        assert platform.calls == ["2027", "2026"]
    # A draft of the season being played reads that season only.
    platform = FakePlatform(s2026=_rows(MIN_LISTED - 1, adp_ppr=1.0, adp_std=1.0), s2027=_rows())
    assert await _reader(platform)(_sleeper("2026")) is None
    assert platform.calls == ["2026"]


async def test_no_list_for_other_platforms_other_seasons_or_when_nothing_can_be_read() -> None:
    platform = FakePlatform(s2027=_rows(adp_ppr=1.0, adp_std=1.0))
    reader = _reader(platform)
    assert await reader(_sleeper(platform=Platform.ESPN)) is None
    assert await reader(_sleeper("2031")) is None
    assert await reader(_sleeper("2019")) is None
    assert platform.calls == []  # which seasons are read is not the caller's choice
    down = FakePlatform(s2027=RuntimeError("down"), s2026=RuntimeError("down"))
    assert await _reader(down)(_sleeper()) is None


def _espn_sheet(**overrides: Any) -> DraftContext:
    return _sleeper(platform=Platform.ESPN, draft_id=f"{SHEET_DRAFT_PREFIX}abc", **overrides)


async def test_an_espn_sheet_gets_sleepers_list_but_a_live_espn_draft_does_not() -> None:
    platform = FakePlatform(s2027=_rows(adp_ppr=1.0, adp_std=1.0))
    reader = _reader(platform)
    places = await reader(_espn_sheet())
    assert places is not None
    assert len(places) == 80
    live = _sleeper(platform=Platform.ESPN, draft_id="espn-" + "a" * 32)
    assert await reader(live) is None  # exactly today's answer


async def test_a_cheat_sheet_without_a_readable_list_gets_none_and_does_not_fail() -> None:
    down = FakePlatform(s2027=RuntimeError("down"), s2026=RuntimeError("down"))
    assert await _reader(down)(_espn_sheet()) is None
    assert await RoomLists(_reader(down))(_espn_sheet()) is None


async def test_espns_own_ranking_comes_before_sleepers_list_for_a_sheet() -> None:
    espn = {"x": 1.0}

    async def ranking(_context: Any) -> dict[str, float]:
        return espn

    platform = FakePlatform(s2027=_rows(adp_ppr=1.0, adp_std=1.0))
    lists = RoomLists(ranking, _reader(platform))
    assert await lists(_espn_sheet()) == espn
    assert platform.calls == []  # ESPN's answered; Sleeper's was not even read


# ----------------------------------------------------------------- the server


def _api(models_dir: Path, **settings: Any) -> TestClient:
    values = {
        "environment": "test",
        "api_requests_per_minute": 100_000,
        "sleeper_retry_backoff_seconds": 0,
        "models_dir": models_dir,
        "prediction_runs": 200,
        "advice_projections": "sleeper",
        **settings,
    }
    fast = PollingConfig(picks_seconds=0.01, draft_seconds=0.05, idle_seconds=0.01)
    return TestClient(create_app(Settings(**values), polling=fast))


def test_a_followed_sleeper_draft_is_predicted_with_the_rooms_list(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The server reads the room's list with the projections (one call for both) and
    the report says it was used; the setting turns it off."""
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 8, 20))
    fake_sleeper.load_scenario("league_snake_3rr")
    picks_path = f"/draft/{LIVE_ID}/picks"
    fake_sleeper.responses[picks_path] = list(fake_sleeper.responses[picks_path])[:10]
    rows = [
        {
            "player_id": f"p{n:03d}",
            "stats": {field: float(260 - n) for field in set(LIST_FIELDS.values())},
            "season": "2027",
        }
        for n in range(260)
    ]
    asked = serve_projections(fake_sleeper, rows)
    with _api(models_dir) as api:
        # A report waits a second for the list and is then worked out without it, to be
        # worked out again when the list is in: a busy test machine can be that slow.
        give_up = time.monotonic() + 20
        while True:
            answer = api.get(f"{DRAFT}/availability", params={"slot": 3})
            assert answer.status_code == 200, answer.text
            if answer.json()["roomListUsed"] or time.monotonic() > give_up:
                break
            time.sleep(0.05)
        assert answer.json()["roomListUsed"] is True
        api.get(f"{DRAFT}/availability", params={"slot": 5})
    assert len(asked) == 1
    with _api(models_dir, prediction_room_list=False) as api:
        answer = api.get(f"{DRAFT}/availability", params={"slot": 3})
        assert answer.json()["roomListUsed"] is False
    assert len(asked) == 1  # nothing was read for it
    with _api(models_dir, advice_projections="off") as api:
        answer = api.get(f"{DRAFT}/availability", params={"slot": 3})
        assert answer.json()["roomListUsed"] is False
