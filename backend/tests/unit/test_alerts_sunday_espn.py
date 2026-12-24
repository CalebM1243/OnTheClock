"""The Sunday waiver alert for an ESPN league (issue #719): the Waivers tab's answer
from the extension's last read, its age in the message, and nobody named when that read
is old."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock import main
from ontheclock.account_data import caller_key
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.alerts_push.espn import OPEN_ESPN, EspnWaiverReader
from ontheclock.alerts_push.loop import WaiverRead
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.sunday import waiver_lines
from ontheclock.api.waivers import WaiverAdvice, espn_tab
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.waivers.espn_news import News
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.matchup import Game, Slate, WeekLines
from tests.unit.test_alerts_loop import at, slate
from tests.unit.test_alerts_sunday import ALERT, EARLY, Sunday, both, one_move, tab

NOW = ALERT
READ = at("2027-10-03", "08:00")
SLATE = both()
ZONE = "America/Chicago"


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def kept(read_at: datetime = READ, *, week: int = SLATE.week, season: int = SLATE.season) -> Kept:
    return Kept("11", season, advice=None, read_at=read_at, at=0.0, period=week)  # type: ignore[arg-type]


def answer(checked: datetime | None = NOW) -> WaiverAdvice:
    return tab().model_copy(update={"injuries_at": checked})


def ask(found: tuple[WaiverAdvice, Kept] | None) -> WaiverRead:
    async def reader(account: int, league_id: str) -> tuple[WaiverAdvice, Kept] | None:
        assert (account, league_id) == (7, "11")
        return found

    espn = EspnWaiverReader(reader, clock=lambda: NOW)
    return asyncio.run(espn(7, League("espn", "11", zone=ZONE), SLATE))


def test_a_recent_read_names_the_tabs_moves_and_its_age() -> None:
    read = ask((answer(), kept()))
    assert waiver_lines(read.advice) == waiver_lines(tab())  # type: ignore[arg-type]
    assert read.note == "As of ESPN at Sun 7:00 AM."
    assert read.say == ""


@pytest.mark.parametrize(("hours", "named"), [(1, True), (23, True), (24, True), (25, False)])
def test_a_read_more_than_a_day_old_names_nobody(hours: int, named: bool) -> None:
    read = ask((answer(), kept(NOW - timedelta(hours=hours))))
    assert (read.advice is not None) is named
    assert (read.say == OPEN_ESPN) is not named


@pytest.mark.parametrize(
    "found",
    [
        None,
        (answer(), kept(week=SLATE.week - 1)),
        (answer(), kept(season=SLATE.season - 1)),
    ],
    ids=["never read", "last week's", "last season's"],
)
def test_without_a_read_of_this_week_nobody_is_named(
    found: tuple[WaiverAdvice, Kept] | None,
) -> None:
    assert ask(found) == WaiverRead(say=OPEN_ESPN)


@pytest.mark.parametrize("checked", [None, NOW - timedelta(hours=1)])
def test_without_current_news_only_a_read_made_just_now_counts(checked: datetime | None) -> None:
    assert ask((answer(checked), kept())) == WaiverRead(failed=True)
    assert ask((answer(checked), kept(NOW - timedelta(minutes=10)))).advice is not None


def test_a_league_that_breaks_is_a_failed_read(caplog: pytest.LogCaptureFixture) -> None:
    async def broken(account: int, league_id: str) -> Any:
        raise RuntimeError("league 11 of someone")

    espn = EspnWaiverReader(broken, clock=lambda: NOW)
    with caplog.at_level(logging.DEBUG):
        read = asyncio.run(espn(7, League("espn", "11"), SLATE))
    assert read == WaiverRead(failed=True)
    assert "someone" not in caplog.text


def test_the_age_ends_the_message_and_open_espn_is_sent_once(store: PushStore) -> None:
    note = "As of ESPN at Sun 7:00 AM."
    world = Sunday(store, both(), ALERT)
    world.want("1", WaiverRead(one_move().advice, note=note))
    world.want("2", WaiverRead(say=OPEN_ESPN))
    world.want("3", WaiverRead(say=OPEN_ESPN))
    world.want("4", WaiverRead(tab().model_copy(update={"moves": []}), note="Old news."))
    world.run_to(EARLY)
    [body] = world.bodies
    first, move, age, second, told, third, told_again = body.split("\n")
    assert (first, second, third) == tuple(f"Sleeper league {n}:" for n in (1, 2, 3))
    assert move.startswith("Add Player N")
    # The age stays in its own league's block; the same line in two leagues is said in each.
    assert (age, told, told_again) == (note, OPEN_ESPN, OPEN_ESPN)


class _Lines:
    def __init__(self, now: datetime, week: WeekLines) -> None:
        self._now, self._week = now, week

    def now(self) -> datetime:
        return self._now

    async def week(self, season: int, week: int) -> WeekLines:
        return self._week

    async def byes(self, season: int) -> dict[str, int]:
        return {}


def _snapshot() -> dict[str, Any]:
    def player(pid: int, points: float, **more: Any) -> dict[str, Any]:
        return {"id": pid, "fullName": f"P{pid}", "defaultPositionId": 2, "proTeamId": 2,
                "projected": points, "seasonProjected": points * 10, **more}  # fmt: skip

    return {
        "season": 2027,
        "period": 4,
        "teamId": 1,
        "lineupSlotCounts": {"2": 1, "20": 1},
        "teams": [{"id": 1, "players": [1, 2]}],
        "players": [player(1, 5), player(2, 4), player(4, 15, status="FREEAGENT")],
    }


def test_the_alert_and_the_espn_tab_name_the_same_moves() -> None:
    games = WeekLines({"BUF": Game(3, 44, True, EARLY)}, ALERT)
    app = create_app(Settings(espn_injury_news=False, espn_projection_average=False))
    app.state.game_lines = _Lines(ALERT, games)
    route = "/api/v1/espn/leagues/11/waivers"
    with TestClient(app) as api:
        assert api.post(route, json=_snapshot()).status_code == 200
        shown = WaiverAdvice.model_validate(api.get(route).json())

        async def reader(account: int, league_id: str) -> tuple[WaiverAdvice, Kept] | None:
            [caller] = app.state.espn_waivers._by_caller  # this test's own
            return await espn_tab(app, caller, league_id)

        found = asyncio.run(reader(1, "11"))
        assert found is not None
        advice, read = found
        assert asyncio.run(reader(1, "999")) is None
    assert waiver_lines(advice) == waiver_lines(shown) != []
    assert (read.season, read.period) == (2027, 4)
    # A read made just now needs no newer news to name them, and says its age.
    week = Slate(2027, 4, {"BUF": EARLY})

    async def held(account: int, league_id: str) -> tuple[WaiverAdvice, Kept] | None:
        return advice, read

    espn = EspnWaiverReader(held, clock=lambda: read.read_at + timedelta(minutes=1))
    got = asyncio.run(espn(1, League("espn", "11"), week))
    assert got.note.startswith("As of ESPN at")


def test_the_server_reads_espn_leagues_for_the_sunday_alert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app(Settings())
    restored: list[tuple[int, str]] = []

    class Restorer:
        @contextlib.asynccontextmanager
        async def reading(
            self, app_: object, account: int, league_id: str, kinds: object, **_: object
        ) -> AsyncIterator[None]:
            restored.append((account, league_id))
            yield

    app.state.league_restorer = Restorer()
    reader = main._espn_waiver_reader(app)
    asked: list[tuple[str, str]] = []

    async def fake(app_: object, caller: str, league_id: str) -> None:
        asked.append((caller, league_id))

    monkeypatch.setattr("ontheclock.api.waivers.espn_tab", fake)
    read = asyncio.run(reader(7, League("espn", "11"), slate(BUF=EARLY)))
    assert read == WaiverRead(say=OPEN_ESPN)
    assert [league_id for _, league_id in asked] == ["11"]
    assert asked[0][0] == caller_key(7)
    assert restored == [(7, "11")]


@pytest.mark.parametrize("moved_on", [False, True])
def test_the_read_is_given_the_newer_news_even_from_a_week_that_has_passed(moved_on: bool) -> None:
    app = create_app(Settings(espn_injury_news=True, espn_projection_average=False))
    app.state.game_lines = _Lines(ALERT, WeekLines({"BUF": Game(3, 44, True, EARLY)}, ALERT))
    route = "/api/v1/espn/leagues/11/waivers"

    class Stub:
        news: News | None = None

        async def read(self, *args: Any) -> News | None:
            return self.news

    stub = Stub()
    app.state.espn_news = stub
    with TestClient(app) as api:
        assert api.post(route, json=_snapshot()).status_code == 200
        stub.news = News(moved_on, {}, ALERT, SleeperIndex([]))
        [caller] = app.state.espn_waivers._by_caller  # this test's own
        found = asyncio.run(espn_tab(app, caller, "11"))
    assert found is not None
    advice, _ = found
    assert (advice.injuries_at is None) is moved_on


def test_the_moves_follow_once_the_league_has_been_opened(store: PushStore) -> None:
    """ "Open your league on ESPN" doesn't use up the alert: after the fresh read the moves
    are sent once, and the open-it line is not repeated while the read stays old."""
    note = "As of ESPN at Sun 7:00 AM."
    world = Sunday(store, both(), ALERT)
    world.want("1", WaiverRead(say=OPEN_ESPN))
    world.run_to(ALERT + timedelta(minutes=10))
    assert world.bodies == [OPEN_ESPN]
    world.run_to(ALERT + timedelta(minutes=15))  # still not opened: nothing more
    assert world.bodies == [OPEN_ESPN]
    world.waivers["1"] = WaiverRead(one_move().advice, note=note)
    world.run_to(ALERT + timedelta(minutes=30))
    assert len(world.bodies) == 2
    assert world.bodies[1].startswith("Add Player N")
    assert world.bodies[1].endswith(note)
    # Same kickoff, so a shared tag would swap the second in over the first, silently.
    assert world.sent[0]["tag"] != world.sent[1]["tag"]
    world.run_to(EARLY)  # and never a third
    assert len(world.bodies) == 2


def test_a_restart_after_open_espn_still_owes_the_moves(store: PushStore) -> None:
    world = Sunday(store, both(), ALERT)
    world.want("1", WaiverRead(say=OPEN_ESPN))
    world.run_to(ALERT + timedelta(minutes=5))
    world.restart()
    world.run_to(ALERT + timedelta(minutes=10))
    assert world.bodies == [OPEN_ESPN]
    world.waivers["1"] = one_move()
    world.run_to(ALERT + timedelta(minutes=20))
    assert len(world.bodies) == 2


def test_open_espn_then_nothing_to_do_ends_quietly(store: PushStore) -> None:
    world = Sunday(store, both(), ALERT)
    world.want("1", WaiverRead(say=OPEN_ESPN))
    world.run_to(ALERT + timedelta(minutes=5))
    world.waivers["1"] = WaiverRead(tab().model_copy(update={"moves": []}))
    asked = len(world.waivers_asked)
    world.run_to(ALERT + timedelta(minutes=15))
    assert world.bodies == [OPEN_ESPN]
    world.run_to(EARLY)
    assert len(world.waivers_asked) == asked + 1  # looked once more, then marked done


def test_a_second_message_does_not_take_the_place_of_another_leagues_moves(
    store: PushStore,
) -> None:
    """A Sleeper league's moves and an unopened ESPN league go out together; the ESPN
    league's moves later are a message of their own, not a replacement of the first."""
    world = Sunday(store, both(), ALERT)
    world.want("1", one_move())
    world.want("2", WaiverRead(say=OPEN_ESPN))
    world.run_to(ALERT + timedelta(minutes=10))
    assert len(world.sent) == 1
    assert OPEN_ESPN in world.bodies[0]
    assert world.bodies[0].startswith("Sleeper league 1:\nAdd Player N")
    world.waivers["2"] = one_move()
    world.run_to(ALERT + timedelta(minutes=30))
    assert len(world.sent) == 2
    assert world.sent[0]["tag"] != world.sent[1]["tag"]
