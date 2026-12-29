"""Phone alerts for a Yahoo league (issue #1394)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.yahoo.season_api import YahooSignedOutError
from ontheclock.adapters.yahoo.season_client import LIVE_SECONDS, Kept
from ontheclock.alerts_push import loop as alert_loop
from ontheclock.alerts_push.loop import ENDED, YAHOO_ENDED, AlertLoop, Read
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.yahoo import YahooReader
from ontheclock.api import waivers
from ontheclock.lineups.league import LineupWeek
from ontheclock.main import _yahoo_alert_reader
from ontheclock.waivers.matchup import Slate
from tests.sleeper_live import fake_leagues as twin
from tests.unit.test_alerts_loop import (
    SUNDAY,
    World,
    a_out,
    device,
    fine,
    slate,
    store,  # noqa: F401  (a fixture)
    week,
)
from tests.yahoo_season.app import YAHOO, bearer, connect, made_up_world, make_account, settings
from tests.yahoo_season.fake_yahoo import LEAGUE_IDS, FakeYahoo

LEAGUE = League("yahoo", LEAGUE_IDS[0])
ALERTS = "/api/v1/alerts"


class Yahoo:
    """Stands in for the account's Yahoo connection and lineup service."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.week: LineupWeek = week(a_out(), ["A"])
        self.connected: datetime | None = datetime.now(UTC)
        self.on = True
        self.ended = False
        self.reads = 0
        """Calls that reached Yahoo."""
        self.kept = Kept(
            self,  # type: ignore[arg-type]
            _token,
            _index,
            lambda guid: guid,
            monotonic=lambda: world.now.timestamp(),
        )
        self.reader = YahooReader(
            lambda: self,  # type: ignore[arg-type, return-value]
            SimpleNamespace(week_rows=self._rows),  # type: ignore[arg-type]
            lambda _person: SimpleNamespace(week=self.lineup),  # type: ignore[arg-type, return-value]
            allowed=lambda _: self.on,
            clock=lambda: world.now,
        )

    async def _rows(self, *_: Any, **__: Any) -> tuple[list[Any], datetime]:
        return [], self.world.now

    def connected_at(self, _: int) -> datetime | None:
        return self.connected

    def person(self, _: int) -> Any:
        return SimpleNamespace(client=SimpleNamespace(name_of=lambda _: "Only Yahoo"))

    async def lineup(self, *_: Any) -> LineupWeek:
        if self.ended:
            self.connected = None  # as YahooAccounts forgets a sign-in Yahoo refuses
            raise YahooSignedOutError("no")
        found = await self.kept.read("/roster", LIVE_SECONDS)
        mine = replace(self.week.mine, starters=tuple(found["starters"]))
        return replace(self.week, mine=mine)

    async def get(self, path: str, token: Any, attempts: int) -> dict[str, Any]:
        """Yahoo's answer: who starts. Injuries and numbers are Sleeper's."""
        self.reads += 1
        return {"starters": list(self.week.mine.starters or ())}


async def _token(_: bool) -> str:
    return "made up"


async def _index() -> None:
    return None


def made(push: PushStore, start: timedelta = timedelta(minutes=90)) -> tuple[World, Yahoo]:
    world = World(push, slate(BUF=SUNDAY, MIA=SUNDAY), SUNDAY - start)
    yahoo = Yahoo(world)
    world.loop = AlertLoop(
        push,
        world.loop.sender,
        world.loop.lines,
        {"yahoo": yahoo.reader},
        active=lambda _: True,
        clock=lambda: world.now,
        yahoo_saturday=yahoo.reader.saturday,
    )
    push.add(1, device("phone1"))
    push.watch(1, LEAGUE)
    return world, yahoo


def test_a_starter_ruled_out_gets_one_alert_from_one_read(store: PushStore) -> None:  # noqa: F811
    world, yahoo = made(store)
    world.run_to(SUNDAY)
    assert len(world.sent) == 1
    assert "Player A is out" in world.bodies[0]
    assert world.sent[0]["url"] == f"/app/league/#lineup/yahoo/{LEAGUE_IDS[0]}"
    assert yahoo.reads == 1  # once for the kickoff, however many checks there were
    # Nothing Yahoo said is written down.
    kept = store.leagues(1)[0]
    assert (kept.title, kept.teams, kept.week) == ("", (), 0)


@pytest.mark.parametrize("before", [35, 10])
def test_ruled_out_after_the_read_is_told_from_the_same_read(
    store: PushStore,  # noqa: F811
    before: int,
) -> None:
    world, yahoo = made(store)
    yahoo.week = week(fine(), ["A"])
    world.run_to(SUNDAY - timedelta(minutes=before + 5))
    assert (world.sent, yahoo.reads) == ([], 1)
    yahoo.week = week(a_out(), ["A"])
    world.run_to(SUNDAY)
    out = [body for body in world.bodies if "Player A is out" in body]
    assert len(out) == 1
    assert "Player B" in out[0]
    assert "From Yahoo, Sun " in out[0]  # the roster is the earlier read's
    assert yahoo.reads == 1


def test_a_starter_cleared_after_the_alert_is_not_told_again(store: PushStore) -> None:  # noqa: F811
    world, yahoo = made(store, timedelta(minutes=40))
    world.run_to(SUNDAY - timedelta(minutes=30))
    yahoo.week = week(fine(), ["A"])
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


def test_two_yahoo_leagues_go_by_their_own_names(store: PushStore) -> None:  # noqa: F811
    world, yahoo = made(store)
    two = League("yahoo", LEAGUE_IDS[1])
    store.watch(1, two)
    lineups = yahoo.lineup

    async def lineup(league_id: str, *_: Any) -> LineupWeek:
        name = "Alpha" if league_id == LEAGUE.league_id else "Beta\nLeague"
        return replace(await lineups(), league_name=name)

    yahoo.lineup = lineup  # type: ignore[method-assign]
    world.run_to(SUNDAY)
    text = "\n".join(world.bodies)
    assert "Alpha" in text
    assert "Beta League" in text
    assert "Yahoo league" not in text
    assert store.leagues(1)[0].title == ""  # the name is not written down


def test_messages_of_one_check_never_replace_each_other(store: PushStore) -> None:  # noqa: F811
    world, _ = made(store)
    store.watch(1, League("yahoo", LEAGUE_IDS[1]))
    store.watch(1, League("sleeper", "100", "u", title="Office"))

    async def sleeper(*_: Any) -> Read:
        return Read(week(a_out(), ["A"]))

    world.loop.readers["sleeper"] = sleeper
    world.run_to(SUNDAY)
    tags = [sent["tag"] for sent in world.sent]
    assert len(tags) >= 3  # each Yahoo league is sent on its own, beside the Sleeper one
    assert len(set(tags)) == len(tags)


def _saturday(push: PushStore) -> tuple[World, Yahoo, list[int]]:
    """A Sleeper and a Yahoo league at 7:55 PM the evening before."""
    world, yahoo = made(push)
    world.now = SUNDAY.replace(day=SUNDAY.day - 1, hour=0) + timedelta(hours=19, minutes=55)
    asked: list[int] = []

    async def sleeper(account: int, *_: Any) -> Read:
        asked.append(account)
        return Read(week(a_out(), ["A"]))

    world.loop.readers["sleeper"] = sleeper
    push.watch(1, League("sleeper", "100", "u", title="Office"))
    return world, yahoo, asked


def test_saturday_sends_those_without_yahoo_before_waiting_for_yahoo(
    store: PushStore,  # noqa: F811
) -> None:
    world, yahoo, _ = _saturday(store)
    store.add(2, device("p2"))
    store.watch(2, League("sleeper", "200", "u", title="Late"))
    sent_when_read: list[int] = []

    async def lineup(*_: Any) -> LineupWeek:
        sent_when_read.append(len(world.sent))
        return replace(yahoo.week, league_name="Alpha")

    yahoo.lineup = lineup  # type: ignore[method-assign]
    world.run_to(world.now + timedelta(minutes=40))
    assert sent_when_read == [1]  # the second account was told first
    assert len(world.sent) == 2


def test_saturdays_message_has_the_yahoo_league_too(store: PushStore) -> None:  # noqa: F811
    world, yahoo, _ = _saturday(store)

    async def lineup(*_: Any) -> LineupWeek:
        yahoo.reads += 1
        return replace(yahoo.week, league_name="Alpha")

    yahoo.lineup = lineup  # type: ignore[method-assign]
    world.run_to(world.now + timedelta(minutes=40))
    assert len(world.sent) == 1
    assert "Office" in world.bodies[0]
    assert "Alpha" in world.bodies[0]
    assert yahoo.reads == 1


def test_saturday_without_an_answer_from_yahoo_still_sends_the_rest(
    store: PushStore,  # noqa: F811
) -> None:
    world, yahoo, _ = _saturday(store)

    async def lineup(*_: Any) -> LineupWeek:
        yahoo.reads += 1
        raise TimeoutError

    yahoo.lineup = lineup  # type: ignore[method-assign]
    world.run_to(world.now + timedelta(minutes=40))
    assert len(world.sent) == 1
    assert "Player A is out" in world.bodies[0]
    assert yahoo.reads == 1  # not asked again this week


def test_a_yahoo_league_left_out_is_not_read_on_saturday(store: PushStore) -> None:  # noqa: F811
    world, yahoo, _ = _saturday(store)
    store.unwatch(1, "yahoo", LEAGUE.league_id)
    world.run_to(world.now + timedelta(minutes=40))
    assert yahoo.reads == 0
    assert len(world.sent) == 1


def test_a_lineup_fixed_before_the_read_gets_nothing(store: PushStore) -> None:  # noqa: F811
    world, yahoo = made(store)
    yahoo.week = week(fine(), ["A"])
    world.run_to(SUNDAY)
    assert world.sent == []


def test_a_connection_yahoo_ended_is_said_once(store: PushStore) -> None:  # noqa: F811
    world, yahoo = made(store)
    yahoo.ended = True
    world.run_to(SUNDAY)
    assert world.bodies == [YAHOO_ENDED]
    assert store.leagues(1)[0].warned == ENDED
    # The next Sunday: nothing more.
    later = SUNDAY + timedelta(days=7)
    world.schedule = slate(BUF=later, MIA=later)
    world.now = later - timedelta(minutes=90)
    world.run_to(later)
    assert len(world.sent) == 1
    # Connected again: alerts carry on, and a second ending is said again.
    yahoo.ended, yahoo.connected = False, datetime.now(UTC)
    third = later + timedelta(days=7)
    world.schedule = Slate(2027, 4, {"BUF": third, "MIA": third})
    world.now = third - timedelta(minutes=90)
    world.run_to(third)
    assert store.leagues(1)[0].warned == 0


def test_the_switch_off_stops_the_alerts(store: PushStore) -> None:  # noqa: F811
    world, yahoo = made(store)
    yahoo.on = False
    world.run_to(SUNDAY)
    assert world.sent == []
    assert yahoo.reads == 0


@pytest.mark.usefixtures("hand_clock")
@pytest.mark.parametrize("answer", [TimeoutError(), NotFoundError("gone")])
def test_a_slow_or_missing_yahoo_league_never_holds_up_sleeper(
    store: PushStore,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    answer: Exception,
) -> None:
    monkeypatch.setattr(alert_loop, "READ_RUN_SECONDS", 0.2)
    world, yahoo = made(store, timedelta(minutes=40))

    async def lineup(*_: Any) -> LineupWeek:
        yahoo.reads += 1
        await asyncio.sleep(0.05)
        raise answer

    yahoo.lineup = lineup  # type: ignore[method-assign]
    done: list[int] = []

    async def sleeper(account: int, *_: Any) -> Read:
        done.append(account)
        return Read(week(fine(), ["A"]))

    world.loop.readers["sleeper"] = sleeper
    for n in range(2, 12):
        store.add(n, device(f"p{n}"))
        store.watch(n, League("yahoo", f"41{n:011d}"))
        store.add(n + 20, device(f"p{n + 20}"))
        store.watch(n + 20, League("sleeper", f"{n}00", "u"))
    asyncio.run(world.loop._alerts(world.now))
    assert len(done) == 10
    assert yahoo.reads < 11  # Yahoo's own time ran out; the rest wait for the next check


def test_a_league_yahoo_cant_find_is_asked_for_once(store: PushStore) -> None:  # noqa: F811
    world, yahoo = made(store, timedelta(minutes=40))

    async def lineup(*_: Any) -> LineupWeek:
        yahoo.reads += 1
        raise NotFoundError("gone")

    yahoo.lineup = lineup  # type: ignore[method-assign]
    world.run_to(SUNDAY)
    assert yahoo.reads == 1


def test_disconnected_while_it_was_read_says_and_keeps_nothing(store: PushStore) -> None:  # noqa: F811
    world, yahoo = made(store, timedelta(minutes=40))
    lineups = yahoo.lineup

    async def lineup(*asked: Any) -> LineupWeek:
        found = await lineups(*asked)
        yahoo.connected = None
        store.unwatch_platform(1, "yahoo")
        return found

    yahoo.lineup = lineup  # type: ignore[method-assign]
    world.run_to(SUNDAY - timedelta(minutes=35))
    assert yahoo.reads == 1
    assert world.sent == []
    assert yahoo.reader._read == {}


def test_a_leagues_name_goes_with_the_connection(store: PushStore) -> None:  # noqa: F811
    world, yahoo = made(store, timedelta(minutes=40))
    yahoo.week = replace(yahoo.week, league_name="Alpha")
    world.run_to(SUNDAY - timedelta(minutes=35))
    assert world.loop._yahoo_names == {(1, LEAGUE.league_id): "Alpha"}
    yahoo.connected = None
    store.unwatch_platform(1, "yahoo")
    world.run_to(SUNDAY - timedelta(minutes=25))
    assert world.loop._yahoo_names == {}


def test_what_was_read_goes_with_the_connection(store: PushStore) -> None:  # noqa: F811
    world, yahoo = made(store, timedelta(minutes=40))

    assert world.schedule is not None
    slate = world.schedule

    def read() -> Read:
        return asyncio.run(yahoo.reader(1, LEAGUE, slate))

    read()
    world.now += timedelta(minutes=1)
    yahoo.connected = datetime.now(UTC) + timedelta(seconds=5)  # another Yahoo account
    read()
    assert yahoo.reads == 2
    yahoo.connected = None
    assert read().ended
    assert yahoo.reader._read == {}


@pytest.fixture
def server(tmp_path: Path) -> Iterator[tuple[FastAPI, TestClient, str, int]]:
    account, key = make_account(tmp_path, "jake")
    with made_up_world(FakeYahoo(), settings(tmp_path)) as (app, api):
        yield app, api, key, account


def _watch(api: TestClient, key: str) -> Any:
    body = {"platform": "yahoo", "leagueId": LEAGUE_IDS[0], "on": True}
    body |= {"waivers": True, "recap": True}
    return api.post(f"{ALERTS}/leagues", json=body, headers=bearer(key))


def test_watching_needs_yahoo_and_goes_with_the_connection(
    server: tuple[FastAPI, TestClient, str, int],
) -> None:
    app, api, key, account = server
    assert _watch(api, key).status_code == 424
    connect(api, key)
    answer = _watch(api, key)
    assert answer.status_code == 200, answer.text
    assert answer.json()["leagues"] == [
        {
            "platform": "yahoo",
            "leagueId": LEAGUE_IDS[0],
            "waivers": True,
            "found": False,
            "recap": True,
            "kickoff": True,
            "muted": False,
            "name": "",
        }
    ]
    assert api.delete(f"{YAHOO}/account", headers=bearer(key)).status_code == 200
    assert app.state.alerts_store.leagues(account) == []


def test_disconnecting_while_a_league_is_being_watched_leaves_nothing(
    server: tuple[FastAPI, TestClient, str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    app, api, key, account = server
    connect(api, key)
    phones: PushStore = app.state.alerts_store
    watch = phones.watch

    def disconnected_first(account_id: int, league: League) -> bool:
        assert api.delete(f"{YAHOO}/account", headers=bearer(key)).status_code == 200
        return watch(account_id, league)

    monkeypatch.setattr(phones, "watch", disconnected_first)
    assert _watch(api, key).status_code == 424
    assert phones.leagues(account) == []


def test_the_servers_reader_reads_the_persons_league(
    server: tuple[FastAPI, TestClient, str, int],
) -> None:
    app, api, key, account = server
    connect(api, key)
    reader = _yahoo_alert_reader(app, waivers.get_waivers_of(app), waivers.game_lines_of(app))
    season, now_week = int(twin.SEASON), twin.WEEK
    kickoff = datetime.now(UTC) + timedelta(minutes=40)
    read: Read = asyncio.run(reader(account, LEAGUE, Slate(season, now_week, {"KC": kickoff})))
    assert read.week is not None
    assert read.week.mine.starters


@pytest.mark.usefixtures("hand_clock")
def test_yahoo_leagues_that_hang_do_not_keep_the_others_from_their_alert(
    store: PushStore,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(alert_loop, "READ_RUN_SECONDS", 0.2)
    world, yahoo = made(store, timedelta(minutes=40))
    fine_one = f"41{12:011d}"

    async def lineup(league_id: str, *_: Any) -> LineupWeek:
        if league_id == fine_one:
            return yahoo.week
        await asyncio.sleep(0.05)
        raise TimeoutError

    yahoo.lineup = lineup  # type: ignore[method-assign]
    for n in range(2, 13):
        store.add(n, device(f"p{n}"))
        store.watch(n, League("yahoo", f"41{n:011d}"))
    world.run_to(SUNDAY - timedelta(minutes=20))
    assert [body for body in world.bodies if "Player A is out" in body]
