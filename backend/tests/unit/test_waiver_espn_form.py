"""Corrected kicker and defense values and the floor of 6 on ESPN league pages (#671)."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.api.turns import TooManyWaiting, turns_of
from ontheclock.api.waivers import restore_waivers
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.domain.models import ScoringSettings
from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.league_copies import Copy, Kind
from ontheclock.main import create_app
from ontheclock.waivers import service as service_module
from ontheclock.waivers.espn import (
    EspnWaiverSnapshot,
    espn_advice,
)
from ontheclock.waivers.espn_form import (
    LOOK_SECONDS,
    MAX_READS,
    EspnForm,
    corrected_values,
    league_scoring_of,
)
from ontheclock.waivers.espn_news import News
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.live import QUESTIONABLE_SHARE
from ontheclock.waivers.live_form import form_stats_of
from ontheclock.waivers.matchup import Game, WeekLines
from ontheclock.waivers.service import (
    BUILDS_AT_ONCE,
    NFL_STATE_SECONDS,
    STATS_KEPT,
    WEEKLY_RETRY_SECONDS,
    WaiverService,
)
from ontheclock.waivers.stats import SeasonStats
from tests.unit.test_waiver_live_later_weeks import SCORING, _Client

AT = datetime(2026, 10, 6, tzinfo=UTC)
KC, DEN = -16012, -16007
OWN_WR, FREE_WR, KICKER = 1, 2, 9
POINT_PER_CATCH = [{"statId": 53, "points": 1.0}]


def _player(pid: int, position: int, value: float, **extra: Any) -> dict[str, Any]:
    return {
        "id": pid, "fullName": f"Player {pid}", "defaultPositionId": position, "proTeamId": 12,
        "injuryStatus": "ACTIVE", "projected": value, "seasonPerGame": value,
        "seasonProjected": value * 13,
    } | extra  # fmt: skip


def _snapshot(mine: list[dict[str, Any]], free: list[dict[str, Any]]) -> EspnWaiverSnapshot:
    """One WR and one DEF seat and no bench: an add must replace the starter."""
    return EspnWaiverSnapshot.model_validate(
        {
            "season": 2026, "period": 5, "teamId": 3, "finalPeriod": 17,
            "lineupSlotCounts": {"4": 1, "16": 1, "20": 0},
            "teams": [{"id": 3, "players": [p["id"] for p in mine]}],
            "players": mine + free,
            "scoringItems": POINT_PER_CATCH,
        }
    )  # fmt: skip


MINE = [_player(OWN_WR, 3, 5.0), _player(KC, 16, 5.0)]
MORE = 2.4
"""A replacement this much better a week is a move of about 7 points to the season's end."""


def _moves(
    free: dict[str, Any], corrected: Mapping[str, float] | None, mine: list[dict[str, Any]] = MINE
) -> list[tuple[str, float]]:
    advice = espn_advice(_snapshot(mine, [free]), AT, corrected=corrected)
    return [(m.add.player_id, round(m.gain, 1)) for m in advice.moves]


BETTER_WR = _player(FREE_WR, 3, 5.0 + MORE)
BETTER_DEF = _player(DEN, 16, 5.0 + MORE)
CORRECTED = {str(KC): 5.0, str(DEN): 5.0 + MORE}


def test_a_7_point_receiver_move_is_shown() -> None:
    assert _moves(BETTER_WR, CORRECTED) == [(str(FREE_WR), 7.2)]


def test_without_the_corrected_values_the_floor_is_still_10() -> None:
    assert _moves(BETTER_WR, None) == []
    assert _moves(BETTER_DEF, None) == []


def test_a_7_point_defense_move_on_espns_own_number_is_not_shown() -> None:
    assert _moves(BETTER_DEF, {}) == []


def test_the_same_defense_move_on_corrected_values_is_shown() -> None:
    assert _moves(BETTER_DEF, CORRECTED) == [(str(DEN), 7.2)]


def test_the_corrected_value_is_used_for_later_weeks_only() -> None:
    advice = espn_advice(_snapshot(MINE, [BETTER_DEF]), AT, corrected=CORRECTED | {str(KC): 4.0})
    own = next(p for p in advice.roster if p.player_id == str(KC))
    assert (own.per_game, own.this_week) == (4.0, 5.0)


@pytest.mark.parametrize("missing", [str(KC), str(DEN)])
def test_a_defense_move_needs_both_sides_corrected(missing: str) -> None:
    corrected = {pid: value for pid, value in CORRECTED.items() if pid != missing}
    assert _moves(BETTER_DEF, corrected) == []


def test_espns_zero_is_not_brought_back_by_past_games() -> None:
    gone = _player(DEN, 16, 5.0 + MORE, seasonPerGame=0, seasonProjected=0)
    advice = espn_advice(_snapshot(MINE, [gone]), AT, corrected={str(KC): 5.0, str(DEN): 12.0})
    assert advice.moves == ()


def test_a_skill_player_is_never_given_another_number() -> None:
    assert _moves(BETTER_WR, {str(FREE_WR): 0.0, str(OWN_WR): 30.0}) == [(str(FREE_WR), 7.2)]


def _stats(**changes: Any) -> SeasonStats:
    fields: dict[str, Any] = {
        "points": ({"DEN": 12.0, "KC": 2.0, "k": 9.0, "new": 7.0},) * 4,
        "positions": {"KC": Position.DEF, "DEN": Position.DEF, "k": Position.K,
                      "new": Position.K, "idle": Position.K},
        "teams_playing": (frozenset({"KC", "DEN"}),) * 4,
        "teams_seen": {"KC": ((1, "KC"),), "DEN": ((1, "DEN"),), "k": ((1, "KC"),)},
        "preseason": {"KC": 7.0, "DEN": 6.0, "k": 8.0},
    }  # fmt: skip
    return SeasonStats(**(fields | changes))


def _index(*players: tuple[str, int, str]) -> SleeperIndex:
    return SleeperIndex(
        SleeperPlayer(pid, f"Player {espn}", Position[position], "KC", espn)
        for pid, espn, position in players
    )


def _kicking_snapshot() -> EspnWaiverSnapshot:
    players = [
        _player(KICKER, 5, 8.0),
        _player(10, 5, 8.0),  # projected by nobody and yet to play
        _player(11, 5, 8.0),  # no sure match
        _player(OWN_WR, 3, 5.0),
        _player(KC, 16, 5.0),
        _player(DEN, 16, 5.0),
    ]
    return _snapshot(players[3:5], players[:3] + players[5:])


def test_kickers_match_by_player_and_defenses_by_team() -> None:
    stats = _stats()
    index = _index(("k", KICKER, "K"), ("idle", 10, "K"), ("wr", OWN_WR, "WR"))
    values = corrected_values(_kicking_snapshot(), stats, index)
    knowledge = Knowledge(stats)
    assert values == {
        str(KICKER): knowledge.per_game("k", 5),
        str(KC): knowledge.per_game("KC", 5),
        str(DEN): knowledge.per_game("DEN", 5),
    }
    assert values[str(DEN)] != pytest.approx(values[str(KC)])


def test_without_sleepers_player_list_only_defenses_are_corrected() -> None:
    assert set(corrected_values(_kicking_snapshot(), _stats(), None)) == {str(KC), str(DEN)}


def test_the_league_scoring_is_the_snapshots() -> None:
    scoring = league_scoring_of(_snapshot(MINE, []))
    assert scoring is not None
    assert scoring.points_per_reception == 1.0
    assert league_scoring_of(_snapshot(MINE, []).model_copy(update={"scoring_items": []})) is None


class Waivers:
    def __init__(self, stats: SeasonStats | None, *, week: int = 5, season: str = "2026") -> None:
        self.stats, self.state = stats, (season, week)
        self.asked: list[tuple[str, int]] = []
        self.gate: asyncio.Event | None = None

    async def nfl_week(self) -> tuple[str, int] | None:
        return self.state

    async def season_stats(self, season: str, week: int, scoring: Any) -> SeasonStats | None:
        self.asked.append((season, week))
        if self.gate is not None:
            await self.gate.wait()
        if self.stats is None:
            return None
        return self.stats


def _form(waivers: Waivers, **kw: Any) -> EspnForm:
    return EspnForm(waivers, None, **kw)  # type: ignore[arg-type]


async def test_the_season_before_the_snapshots_week_is_read() -> None:
    waivers = Waivers(_stats())
    assert set(await _form(waivers).read("a", _snapshot(MINE, [BETTER_DEF])) or {}) == set(
        CORRECTED
    )
    assert waivers.asked == [("2026", 5)]


@pytest.mark.parametrize(
    "waivers",
    [
        Waivers(_stats(), season="2027"),  # a league from another season
        Waivers(_stats(), week=4),  # a week ahead of the NFL's
    ],
)
async def test_stats_that_cannot_exist_are_not_asked_for(waivers: Waivers) -> None:
    assert await _form(waivers).read("a", _snapshot(MINE, [])) is None
    assert waivers.asked == []


async def test_missing_or_broken_stats_leave_espns_numbers() -> None:
    assert await _form(Waivers(None)).read("a", _snapshot(MINE, [])) is None

    class Broken(Waivers):
        async def season_stats(self, *args: Any) -> SeasonStats | None:
            raise RuntimeError("down")

    assert await _form(Broken(None)).read("a", _snapshot(MINE, [])) is None


@pytest.mark.usefixtures("hand_clock")
async def test_a_slow_read_does_not_hold_the_page() -> None:
    waivers = Waivers(_stats())
    waivers.gate = asyncio.Event()
    form = _form(waivers, read_seconds=0.01)
    assert await form.read("a", _snapshot(MINE, [])) is None
    waivers.gate.set()
    assert await form.read("a", _snapshot(MINE, [])) is not None


async def test_one_accounts_reads_take_turns_and_leave_room_for_others() -> None:
    waivers = Waivers(_stats())
    waivers.gate = asyncio.Event()
    form = _form(waivers, read_seconds=5.0)
    snapshot = _snapshot(MINE, [])
    mine = [asyncio.create_task(form.read("a", snapshot)) for _ in range(MAX_READS)]
    await asyncio.sleep(0.01)
    assert len(waivers.asked) == 1, "one at a time"
    # One too many: ESPN's numbers at once. Another account isn't held up.
    assert await asyncio.wait_for(form.read("a", snapshot), 1) is None
    other = asyncio.create_task(form.read("b", snapshot))
    await asyncio.sleep(0.01)
    assert len(waivers.asked) == 2
    waivers.gate.set()
    assert None not in await asyncio.gather(*mine, other)
    assert await form.read("a", snapshot) is not None


async def test_a_read_given_up_on_still_counts() -> None:
    waivers = Waivers(_stats())
    waivers.gate = asyncio.Event()
    form = _form(waivers, read_seconds=0.01)
    for _ in range(MAX_READS + 3):
        assert await form.read("a", _snapshot(MINE, [])) is None
    waivers.gate.set()
    await asyncio.sleep(0.05)
    assert len(waivers.asked) == MAX_READS


async def test_season_stats_are_built_once_for_all_and_two_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    go, running, built = threading.Event(), [0, 0], []
    lock = threading.Lock()

    def slow(week: int, held: Any, rows: Any, scoring: ScoringSettings) -> SeasonStats:
        with lock:
            built.append(scoring.points_per_reception)
            running[0] += 1
            running[1] = max(running)
        assert go.wait(10)
        with lock:
            running[0] -= 1
        return form_stats_of(week, held, rows, scoring)

    monkeypatch.setattr(service_module, "form_stats_of", slow)
    service = WaiverService(_Client())  # type: ignore[arg-type]
    rules = [SCORING.model_copy(update={"points_per_reception": n / 100}) for n in range(4)]
    asks = [
        asyncio.create_task(service.season_stats("2026", 4, r)) for r in rules for _ in range(3)
    ]
    await asyncio.sleep(0.1)
    assert len(built) == BUILDS_AT_ONCE
    go.set()
    made = await asyncio.gather(*asks)
    assert None not in made
    assert running[1] == BUILDS_AT_ONCE
    assert sorted(built) == [r.points_per_reception for r in rules]
    assert made[0] is made[1] is made[2]


async def test_a_build_outlives_one_who_left_and_a_failed_one_is_tried_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    go, tries, now = threading.Event(), [], 0.0

    def build(week: int, held: Any, rows: Any, scoring: ScoringSettings) -> SeasonStats:
        tries.append(1)
        assert go.wait(10)
        if len(tries) == 1:
            raise RuntimeError("no")
        return form_stats_of(week, held, rows, scoring)

    monkeypatch.setattr(service_module, "form_stats_of", build)
    service = WaiverService(_Client(), monotonic=lambda: now)  # type: ignore[arg-type]
    go.set()
    assert await service.season_stats("2026", 4, SCORING) is None  # the season's average
    now += WEEKLY_RETRY_SECONDS
    go.clear()
    gone, stays = (asyncio.create_task(service.season_stats("2026", 4, SCORING)) for _ in "ab")
    await asyncio.sleep(0.1)
    gone.cancel()
    await asyncio.sleep(0)
    go.set()
    assert await stays is not None
    assert len(tries) == 2


async def test_only_a_few_built_stats_are_kept() -> None:
    service = WaiverService(_Client())  # type: ignore[arg-type]
    for n in range(STATS_KEPT + 2):
        rules = SCORING.model_copy(update={"points_per_reception": n / 100})
        assert await service.season_stats("2026", 4, rules) is not None
    assert len(service._stats) == STATS_KEPT


async def test_weeks_already_held_are_not_read_again() -> None:
    client = _Client()
    service = WaiverService(client)  # type: ignore[arg-type]
    first = await service.season_stats("2026", 4, SCORING)
    assert first is not None
    assert await service.season_stats("2026", 4, SCORING) is first
    assert sorted(client.weeks) == [1, 2, 3]


async def test_no_stats_when_switched_off_or_unreadable() -> None:
    client = _Client()
    off = WaiverService(client, in_season_form=False)  # type: ignore[arg-type]
    assert await off.season_stats("2026", 4, SCORING) is None
    assert client.weeks == []
    client.fail.add(2)
    broken = WaiverService(client)  # type: ignore[arg-type]
    assert await broken.season_stats("2026", 4, SCORING) is None


@pytest.mark.parametrize(
    ("season_type", "expected"), [("regular", ("2026", 7)), ("post", None), ("pre", None)]
)
async def test_the_nfl_week_is_the_regular_seasons_and_kept(
    season_type: str, expected: tuple[str, int] | None
) -> None:
    asked: list[int] = []

    class State:
        async def get_raw_nfl_state(self) -> Any:
            asked.append(1)
            return {"season": "2026", "week": 7, "season_type": season_type}

    now = [0.0]
    service = WaiverService(State(), monotonic=lambda: now[0])  # type: ignore[arg-type]
    assert await service.nfl_week() == expected
    now[0] = NFL_STATE_SECONDS - 1
    assert await service.nfl_week() == expected
    assert len(asked) == 1
    now[0] = NFL_STATE_SECONDS
    await service.nfl_week()
    assert len(asked) == 2


@pytest.mark.parametrize("on", [True, False])
def test_the_pages_answer_with_and_without_the_switch(on: bool) -> None:
    app = create_app(
        Settings(environment="test", api_requests_per_minute=100_000, espn_waiver_form=on)
    )
    route = "/api/v1/espn/leagues/1234567/waivers"
    with TestClient(app) as client:
        app.state.espn_form = _form(Waivers(_stats()))
        body = _snapshot(MINE, [BETTER_WR]).model_dump(by_alias=True, mode="json")
        sent = client.post(route, content=json.dumps(body))
        assert sent.status_code == 200, sent.text
        expected = [str(FREE_WR)] if on else []
        assert [m["add"]["playerId"] for m in sent.json()["moves"]] == expected
        kept = client.get(route).json()
        assert [m["add"]["playerId"] for m in kept["moves"]] == expected


@pytest.mark.parametrize("news", [False, True])
def test_values_too_slow_for_the_upload_are_there_at_the_next_look(news: bool) -> None:
    app = create_app(
        Settings(
            environment="test",
            api_requests_per_minute=100_000,
            espn_waiver_form=True,
            espn_injury_news=news,
        )
    )

    class NoNews:
        async def read(self, *args: Any) -> None:
            return None

    route = "/api/v1/espn/leagues/1234567/waivers"
    waivers = Waivers(None)
    with TestClient(app) as client:
        app.state.espn_form = _form(waivers)
        if news:
            app.state.espn_news = NoNews()
        body = _snapshot(MINE, [BETTER_WR]).model_dump(by_alias=True, mode="json")
        assert client.post(route, content=json.dumps(body)).json()["moves"] == []
        assert client.get(route).json()["moves"] == []
        waivers.stats = _stats()
        for _ in range(2):
            moves = client.get(route).json()["moves"]
            assert [m["add"]["playerId"] for m in moves] == [str(FREE_WR)]
        assert len(waivers.asked) == 3  # the upload and two looks; then they are held


def test_a_kickers_move_follows_the_same_rule() -> None:
    mine = [_player(OWN_WR, 3, 5.0), _player(KICKER, 5, 5.0)]
    free = [_player(10, 5, 5.0 + MORE)]
    snapshot = _snapshot(mine, free).model_copy(update={"lineup_slot_counts": {4: 1, 17: 1}})
    values = {str(KICKER): 5.0, "10": 5.0 + MORE}

    def adds(corrected: Mapping[str, float]) -> list[str]:
        return [m.add.player_id for m in espn_advice(snapshot, AT, corrected=corrected).moves]

    assert adds(values) == ["10"]
    assert adds({}) == []


def test_the_higher_floor_shrinks_near_the_seasons_end_too() -> None:
    helper = Helper(strict=frozenset({"k"}))
    view: Any = SimpleNamespace(remaining=(17,), positions={"k": Position.K, "w": Position.WR})
    one_of_four = 1 / sum(helper.discount**i for i in range(helper.horizon))
    assert helper.floor(view, "k") == pytest.approx(10.0 * one_of_four)
    assert helper.floor(view, "w") == pytest.approx(6.0 * one_of_four)


@pytest.mark.parametrize(
    ("key", "preseason", "played", "kept"),
    [
        ("projected", True, False, True),
        ("played", False, True, True),
        ("neither", False, False, False),
    ],
)
def test_a_projection_or_a_game_is_enough(
    key: str, preseason: bool, played: bool, kept: bool
) -> None:
    stats = _stats(
        positions={key: Position.K},
        preseason={key: 8.0} if preseason else {},
        points=({key: 7.0},) * 4 if played else ({},) * 4,
        teams_seen={},
    )
    values = corrected_values(_kicking_snapshot(), stats, _index((key, KICKER, "K")))
    assert (str(KICKER) in values) is kept


def test_a_match_at_another_position_is_not_used() -> None:
    stats = _stats(positions={"wr": Position.WR}, preseason={"wr": 8.0})
    assert corrected_values(_kicking_snapshot(), stats, _index(("wr", KICKER, "K"))) == {}


ROUTE = "/api/v1/espn/leagues/1234567/waivers"


class Values:
    """An :class:`EspnForm` that gives its answers in turn, then the last one."""

    def __init__(self, *answers: dict[str, float] | None) -> None:
        self.answers = list(answers)
        self.waits: list[float | None] = []
        self.callers: set[str] = set()

    async def read(
        self, caller: str, snapshot: EspnWaiverSnapshot, seconds: float | None = None
    ) -> dict[str, float] | None:
        self.callers.add(caller)
        self.waits.append(seconds)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


def _app(news: bool = False) -> Any:
    return create_app(
        Settings(
            environment="test",
            api_requests_per_minute=100_000,
            espn_waiver_form=True,
            espn_injury_news=news,
        )
    )


def _adds(body: Mapping[str, Any]) -> list[str]:
    return [m["add"]["playerId"] for m in body["moves"]]


def test_a_look_waits_far_less_than_the_upload() -> None:
    app = _app()
    form = Values(None)
    with TestClient(app) as client:
        app.state.espn_form = form
        body = _snapshot(MINE, [BETTER_WR]).model_dump(by_alias=True, mode="json")
        client.post(ROUTE, content=json.dumps(body))
        client.get(ROUTE)
    [caller] = form.callers
    assert app.state.espn_waivers.leagues(caller), "counted against whose league it is"
    assert form.waits == [None, LOOK_SECONDS]
    assert LOOK_SECONDS < 1


def test_a_news_refresh_keeps_the_values() -> None:
    app = _app(news=True)
    reads = iter([None, News(False, {}, datetime.now(UTC), SleeperIndex([]))])

    class Stub:
        async def read(self, *args: Any) -> News | None:
            return next(reads)

    with TestClient(app) as client:
        app.state.espn_form = Values(CORRECTED)
        app.state.espn_news = Stub()
        body = _snapshot(MINE, [BETTER_WR]).model_dump(by_alias=True, mode="json")
        assert _adds(client.post(ROUTE, content=json.dumps(body)).json()) == [str(FREE_WR)]
        looked = client.get(ROUTE).json()
    assert looked["injuriesAt"] is not None, "worked out again"
    assert _adds(looked) == [str(FREE_WR)]


class Schedule:
    """One team, on nobody in the move, has kicked off once ``at`` is past ``AT``."""

    at = AT

    def now(self) -> datetime:
        return self.at

    async def byes(self, season: int) -> None:
        return None

    async def week(self, season: int, week: int) -> WeekLines:
        later, earlier = AT + timedelta(days=30), AT + timedelta(days=1)
        games = {t: Game(None, None, True, earlier if t == "BUF" else later) for t in NFL_TEAMS}
        return WeekLines(games, AT)


def test_an_answer_worked_out_again_after_a_kickoff_keeps_the_values() -> None:
    app = _app()
    lines = Schedule()
    early = _player(20, 3, 0.0, proTeamId=2)  # BUF
    with TestClient(app) as client:
        app.state.espn_form = Values(CORRECTED)
        app.state.game_lines = lines
        body = _snapshot(MINE, [BETTER_WR, early]).model_dump(by_alias=True, mode="json")
        assert _adds(client.post(ROUTE, content=json.dumps(body)).json()) == [str(FREE_WR)]
        lines.at = AT + timedelta(days=2)
        before = [k for k in app.state.espn_waivers._by_caller.values() for k in k.values()]
        assert before[0].started == frozenset()
        assert _adds(client.get(ROUTE).json()) == [str(FREE_WR)]
        after = [k for k in app.state.espn_waivers._by_caller.values() for k in k.values()]
        assert after[0].started == frozenset({"20"}), "worked out again"


async def test_a_restored_read_is_worked_out_with_the_values() -> None:
    app = _app()
    form = app.state.espn_form = Values(CORRECTED)
    app.state.game_lines = Schedule()
    payload = _snapshot(MINE, [BETTER_WR]).model_dump_json(by_alias=True).encode()
    (await restore_waivers(app, "me", Copy(Kind.WAIVERS, "1234567", AT, payload), 0.0))()
    kept = app.state.espn_waivers.get("me", "1234567")
    assert kept is not None
    assert form.callers == {"me"}
    assert [m.add.player_id for m in kept.advice.moves] == [str(FREE_WR)]


def test_a_full_queue_leaves_the_kept_answer_for_the_next_look(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    with TestClient(app) as client:
        app.state.espn_form = Values(None, CORRECTED)
        body = _snapshot(MINE, [BETTER_WR]).model_dump(by_alias=True, mode="json")
        client.post(ROUTE, content=json.dumps(body))

        async def full(*args: Any, **kwargs: Any) -> Any:
            raise TooManyWaiting

        with monkeypatch.context() as patched:
            patched.setattr(turns_of(app), "run", full)
            looked = client.get(ROUTE)
        assert looked.status_code == 200
        assert looked.json()["moves"] == []
        assert _adds(client.get(ROUTE).json()) == [str(FREE_WR)]


def test_a_questionable_kicker_is_marked_down_once_and_corrected_once() -> None:
    """This week is ESPN's number at the Questionable share; later weeks are the
    corrected value, not marked down again."""
    mine = [_player(OWN_WR, 3, 5.0), _player(KICKER, 5, 8.0, injuryStatus="QUESTIONABLE")]
    advice = espn_advice(_snapshot(mine, []), AT, corrected={str(KICKER): 6.5})
    kicker = next(p for p in advice.roster if p.player_id == str(KICKER))
    assert kicker.this_week == 8.0
    assert kicker.counted == pytest.approx(8.0 * QUESTIONABLE_SHARE)
    assert kicker.per_game == 6.5
