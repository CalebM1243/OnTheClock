"""``Alert me for all my leagues``: leagues found without a tick, picked up daily, kept
out when turned off, capped at ten, and read fairly (docs/ALERTS.md)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.alerts_push import loop as alert_loop
from ontheclock.alerts_push.all_leagues import AppFinder, refresh
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import (
    LOOK_EVERY_SECONDS,
    MAX_LEAGUES,
    Found,
    League,
    PushStore,
    Setting,
)
from ontheclock.sealing import DataKey
from tests.unit.test_alerts_api import ALERTS, _app, _device, accounts_path, keys  # noqa: F401
from tests.unit.test_alerts_loop import (
    SUNDAY,
    World,
    at,
    both_sunday,
    device,
    fine,
    week,
)
from tests.unit.test_alerts_loop import store as store


class Finder:
    """Stands in for Sleeper and for what the extension sent."""

    def __init__(self) -> None:
        self.sleeper_leagues: list[Found] | None = []
        self.espn_leagues: list[Found] | None = []
        self.asked: list[str] = []

    async def sleeper(self, username: str) -> list[Found] | None:
        self.asked.append(username)
        return self.sleeper_leagues

    async def espn(self, account: int) -> list[Found] | None:
        self.asked.append(f"espn {account}")
        return self.espn_leagues


def on(store: PushStore, account: int = 1, *, waivers: bool = False, username: str = "jo") -> None:
    store.add(account, device(f"phone{account}"))
    store.save_setting(account, Setting(chosen=True, on=True, waivers=waivers, username=username))


def ids(store: PushStore, account: int = 1) -> list[str]:
    return [league.league_id for league in store.leagues(account)]


def sync(
    store: PushStore, sleeper: list[Found] | None, espn: list[Found] | None, **more: Any
) -> None:
    store.sync_found(1, sleeper=sleeper, espn=espn, **more)


def sleeper(*numbers: str) -> list[Found]:
    return [Found("sleeper", n, f"League {n}") for n in numbers]


# ------------------------------------------------------------------ the store


def test_turning_it_on_once_watches_two_sleeper_and_one_espn_league(store: PushStore) -> None:
    on(store)
    sync(store, sleeper("11", "12"), [Found("espn", "99")])
    assert sorted(ids(store)) == ["11", "12", "99"]
    assert all(x.auto for x in store.leagues(1))
    assert {x.username for x in store.leagues(1) if x.platform == "sleeper"} == {"jo"}


def test_a_league_turned_off_stays_off_after_the_next_look(store: PushStore) -> None:
    on(store)
    sync(store, sleeper("11", "12"), [])
    store.unwatch(1, "sleeper", "11")
    store.update_setting(
        1, lambda s: replace(s, excluded=s.excluded | {store.tag_of("sleeper", "11")})
    )
    sync(store, sleeper("11", "12"), [])
    assert ids(store) == ["12"]
    store.update_setting(1, lambda s: replace(s, excluded=frozenset()))
    sync(store, sleeper("11", "12"), [])
    assert sorted(ids(store)) == ["11", "12"]


def test_a_new_seasons_league_numbers_replace_the_old(store: PushStore) -> None:
    on(store)
    sync(store, sleeper("11", "12"), [])
    sync(store, sleeper("21", "22"), [])
    assert sorted(ids(store)) == ["21", "22"]


def test_a_league_ticked_by_hand_is_never_replaced_or_dropped(store: PushStore) -> None:
    on(store)
    store.watch(1, League("sleeper", "11", "jo", waivers=True))
    sync(store, sleeper("11", "12"), [])
    mine = next(x for x in store.leagues(1) if x.league_id == "11")
    assert mine.auto is False
    assert mine.waivers is True
    sync(store, [], [])
    assert ids(store) == ["11"]


def test_sleeper_down_keeps_the_last_list_and_looks_again_in_an_hour(store: PushStore) -> None:
    on(store)
    now = 1_000_000.0
    sync(store, sleeper("11", "12"), [Found("espn", "99")], now=now)
    sync(store, None, [], failed=True, now=now + LOOK_EVERY_SECONDS)
    # Sleeper's kept; so is ESPN's found league (its read expires, it isn't gone)
    assert sorted(ids(store)) == ["11", "12", "99"]
    due_at = store.setting(1).looked + LOOK_EVERY_SECONDS
    assert due_at - (now + LOOK_EVERY_SECONDS) == pytest.approx(3600.0)
    assert store.due_for_look(now + LOOK_EVERY_SECONDS + 1800, LOOK_EVERY_SECONDS) == []
    assert store.due_for_look(now + LOOK_EVERY_SECONDS + 3601, LOOK_EVERY_SECONDS) == [1]


def test_twelve_leagues_watch_ten_and_name_the_other_two(store: PushStore) -> None:
    on(store)
    found = [Found("sleeper", str(n), f"League {n}") for n in range(101, 113)]
    sync(store, found, [])
    assert len(store.leagues(1)) == MAX_LEAGUES
    assert [x[1] for x in store.setting(1).left_out] == ["111", "112"]
    assert [x[2] for x in store.setting(1).left_out] == ["League 111", "League 112"]


def test_with_many_leagues_those_with_a_set_lineup_come_first(store: PushStore) -> None:
    on(store)
    espn = [Found("espn", "5", ready=False), Found("espn", "9", ready=True)]
    found = [Found("sleeper", str(n)) for n in range(100, 109)]
    sync(store, found, espn)
    kept = set(ids(store))
    assert "9" in kept
    assert "5" not in kept
    assert store.setting(1).left_out[0][:2] == ("espn", "5")


def test_leagues_ticked_by_hand_count_toward_the_ten(store: PushStore) -> None:
    on(store)
    for n in range(201, 206):
        store.watch(1, League("sleeper", str(n), "jo"))
    sync(store, [Found("sleeper", str(n)) for n in range(1, 9)], [])
    assert len(store.leagues(1)) == MAX_LEAGUES
    assert sum(1 for x in store.leagues(1) if not x.auto) == 5


def test_a_tick_by_hand_takes_the_place_of_a_found_league_at_ten(store: PushStore) -> None:
    on(store)
    sync(store, [Found("sleeper", str(n)) for n in range(1, 11)], [])
    assert store.watch(1, League("sleeper", "500", "jo")) is True
    assert len(store.leagues(1)) == MAX_LEAGUES
    assert "500" in ids(store)


def test_ten_ticked_by_hand_still_refuse_an_eleventh(store: PushStore) -> None:
    for n in range(1, 11):
        assert store.watch(1, League("sleeper", str(n), "jo"))
    assert store.watch(1, League("sleeper", "11", "jo")) is False


def test_the_switch_waivers_flag_goes_to_found_leagues_only(store: PushStore) -> None:
    on(store, waivers=True)
    store.watch(1, League("sleeper", "11", "jo", waivers=False))
    sync(store, sleeper("11", "12"), [])
    flags = {x.league_id: x.waivers for x in store.leagues(1)}
    assert flags == {"11": False, "12": True}


def test_an_account_from_before_keeps_only_its_ticks(store: PushStore) -> None:
    store.add(1, device("phone1"))
    store.watch(1, League("sleeper", "11", "jo"))
    assert store.setting(1) == Setting()
    assert store.due_for_look(time.time(), LOOK_EVERY_SECONDS) == []
    assert store.sync_found(1, sleeper=sleeper("12"), espn=[]) == []  # the switch is not on
    assert ids(store) == ["11"]


def test_a_row_saved_by_the_earlier_version_still_loads(store: PushStore) -> None:
    tag = store.tag_of("sleeper", "11")
    old = json.dumps(
        {"platform": "sleeper", "leagueId": "11", "username": "jo", "teams": [], "week": 0}
    ).encode()
    sealed = store._key.seal_bytes(old, f"phone-alerts-league\n1\n{tag}")
    with store._writing() as db:
        db.execute("INSERT INTO leagues VALUES (1, ?, ?)", (tag, sealed))
    (league,) = store.leagues(1)
    assert (league.league_id, league.auto, league.waivers) == ("11", False, False)


def test_deleting_the_account_deletes_the_username_and_the_switch(
    store: PushStore, tmp_path: Path
) -> None:
    on(store, username="secretname")
    sync(store, sleeper("11"), [])
    assert store.delete_account(1) >= 3
    assert store.setting(1) == Setting()
    assert store.leagues(1) == []
    for path in tmp_path.glob("a.sqlite3*"):
        assert b"secretname" not in path.read_bytes()


def test_the_username_and_leagues_are_sealed(store: PushStore, tmp_path: Path) -> None:
    on(store, username="secretname")
    sync(store, sleeper("987654321"), [])
    for path in tmp_path.glob("a.sqlite3*"):
        data = path.read_bytes()
        assert b"secretname" not in data
        assert b"987654321" not in data


def test_a_setting_that_cannot_be_opened_is_the_old_behaviour(tmp_path: Path) -> None:
    made = PushStore(tmp_path / "b.sqlite3", key=DataKey("e" * 44))
    made.save_setting(1, Setting(chosen=True, on=True, username="jo"))
    made.close()
    other = PushStore(tmp_path / "b.sqlite3", key=DataKey("f" * 44))
    assert other.setting(1) == Setting()
    other.close()


# ------------------------------------------------------------------ the daily look and the loop


def with_finder(world: World, finder: Finder) -> None:
    world.loop.finder = finder


def test_two_sleeper_and_one_espn_league_are_alerted_after_one_switch(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(hours=3))
    finder = Finder()
    finder.sleeper_leagues = sleeper("11", "12")
    finder.espn_leagues = [Found("espn", "99")]
    with_finder(world, finder)
    on(store)
    for league_id in ("11", "12", "99"):
        world.reads[league_id] = Read(week([*fine()[:1], *fine()[1:]], ["A"]))
    # one of them has its starter out
    from tests.unit.test_alerts_loop import a_out

    world.reads["12"] = Read(week(a_out(), ["A"]))
    world.run_to(SUNDAY)
    assert sorted(ids(store)) == ["11", "12", "99"]
    assert len(world.sent) == 1
    assert "Player A is out" in world.sent[0]["body"]


def test_a_league_added_on_tuesday_is_alerted_on_sunday(store: PushStore) -> None:
    tuesday = at("2027-09-28", "09:00")
    world = World(store, both_sunday(), tuesday)
    finder = Finder()
    finder.sleeper_leagues = sleeper("11")
    with_finder(world, finder)
    on(store)
    world.run_to(tuesday + timedelta(minutes=10))
    assert ids(store) == ["11"]
    finder.sleeper_leagues = sleeper("11", "12")  # joined Tuesday afternoon
    from tests.unit.test_alerts_loop import a_out

    world.reads["11"] = Read(week(fine(), ["A"]))
    world.reads["12"] = Read(week(a_out(), ["A"]))
    world.run_to(SUNDAY)
    assert sorted(ids(store)) == ["11", "12"]
    assert any("Player A is out" in body for body in world.bodies)


def test_the_daily_look_happens_once_a_day(store: PushStore) -> None:
    start = at("2027-09-28", "09:00")
    world = World(store, both_sunday(), start)
    finder = Finder()
    finder.sleeper_leagues = sleeper("11")
    with_finder(world, finder)
    on(store)
    world.run_to(start + timedelta(hours=23))
    assert finder.asked.count("jo") == 1
    world.run_to(start + timedelta(hours=26))
    assert finder.asked.count("jo") == 2


def test_an_account_that_never_chose_is_never_looked_up(store: PushStore) -> None:
    start = at("2027-09-28", "09:00")
    world = World(store, both_sunday(), start)
    finder = Finder()
    with_finder(world, finder)
    world.watch("11", Read(week(fine(), ["A"])))
    world.run_to(start + timedelta(hours=30))
    assert finder.asked == []
    assert ids(store) == ["11"]


def test_a_league_before_its_draft_is_skipped_quietly(store: PushStore) -> None:
    class Client:
        async def get_raw_nfl_state(self) -> dict[str, str]:
            return {"league_season": "2027"}

        async def get_user(self, name: str) -> Any:
            return SimpleNamespace(user_id="u")

        async def get_user_leagues(self, user: str, season: str) -> list[Any]:
            states = {
                "1": "pre_draft",
                "2": "drafting",
                "3": "in_season",
                "4": "complete",
                "5": None,
            }
            return [
                SimpleNamespace(league_id=i, name=f"L{i}", sport="nfl", status=s)
                for i, s in states.items()
            ]

    finder = AppFinder(SimpleNamespace(client=Client()), lambda a: asyncio.sleep(0, []))  # type: ignore[arg-type]
    found = asyncio.run(finder.sleeper("jo")) or []
    assert [x.league_id for x in found] == ["3", "5"]


def test_sleeper_failing_is_not_an_error(store: PushStore) -> None:
    class Down:
        async def get_raw_nfl_state(self) -> Any:
            raise OSError("down")

    finder = AppFinder(SimpleNamespace(client=Down()), lambda a: asyncio.sleep(0, []))  # type: ignore[arg-type]
    assert asyncio.run(finder.sleeper("jo")) is None


def test_espn_lists_only_this_seasons_leagues(store: PushStore) -> None:
    kept = [
        SimpleNamespace(league_id="1", season=2026, upload=b"x", shape=None),
        SimpleNamespace(league_id="2", season=2027, upload=b"x", shape=None),
        SimpleNamespace(
            league_id="3", season=2027, upload=b"", shape=SimpleNamespace(name="Home\nLeague")
        ),
    ]

    async def espn(account: int) -> list[Any]:
        return kept

    finder = AppFinder(SimpleNamespace(client=None), espn)  # type: ignore[arg-type]
    found = asyncio.run(finder.espn(1)) or []
    assert [(x.league_id, x.ready) for x in found] == [("2", True), ("3", False)]
    assert [x.title for x in found] == ["", "Home League"]


def test_refresh_takes_the_username_from_a_league_ticked_by_hand(store: PushStore) -> None:
    store.add(1, device("phone1"))
    store.save_setting(1, Setting(chosen=True, on=True))
    store.watch(1, League("sleeper", "11", "handname"))
    finder = Finder()
    finder.sleeper_leagues = sleeper("12")
    asyncio.run(refresh(store, finder, 1))
    assert finder.asked[0] == "handname"
    assert store.setting(1).username == "handname"


@pytest.mark.usefixtures("hand_clock")
def test_five_accounts_with_ten_slow_leagues_each_get_their_first_read(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    seen: list[tuple[int, str]] = []

    async def slow(account: int, league: League, _: Any) -> Read:
        seen.append((account, league.league_id))
        await asyncio.sleep(0.05)
        return Read()

    world.loop.readers = {"sleeper": slow, "espn": slow}
    for account in range(1, 6):
        store.add(account, device(f"p{account}"))
        for n in range(10):
            store.watch(account, League("sleeper", f"{account}{n:02d}", "jo"))
    monkeypatch.setattr(alert_loop, "READ_RUN_SECONDS", 0.3)
    asyncio.run(world.loop.tick())
    per_account = {a: [lid for acc, lid in seen if acc == a] for a in range(1, 6)}
    assert all(len(v) >= 1 for v in per_account.values()), per_account
    assert max(map(len, per_account.values())) - min(map(len, per_account.values())) <= 1
    assert all(v[0].endswith("00") for v in per_account.values())


@pytest.mark.usefixtures("hand_clock")
def test_a_big_account_cannot_starve_a_small_one(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    seen: list[tuple[int, str]] = []

    async def slow(account: int, league: League, _: Any) -> Read:
        seen.append((account, league.league_id))
        await asyncio.sleep(0.05)
        return Read()

    world.loop.readers = {"sleeper": slow, "espn": slow}
    store.add(1, device("p1"))
    for n in range(10):
        store.watch(1, League("sleeper", f"1{n:02d}", "jo"))
    store.add(2, device("p2"))
    store.watch(2, League("sleeper", "200", "jo"))
    monkeypatch.setattr(alert_loop, "READ_RUN_SECONDS", 0.08)  # two turns of four reads
    asyncio.run(world.loop.tick())
    assert (2, "200") in seen


@pytest.mark.usefixtures("hand_clock")
def test_what_was_read_before_the_time_ran_out_is_still_sent(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.unit.test_alerts_loop import a_out

    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    calls = 0

    async def reader(account: int, league: League, _: Any) -> Read:
        nonlocal calls
        calls += 1
        if league.league_id == "slow":
            await asyncio.sleep(5)
        return Read(week(a_out(), ["A"]))

    world.loop.readers = {"sleeper": reader, "espn": reader}
    store.add(1, device("p1"))
    store.watch(1, League("sleeper", "quick", "jo"))
    store.watch(1, League("sleeper", "slow", "jo"))
    monkeypatch.setattr(alert_loop, "READ_RUN_SECONDS", 0.3)
    asyncio.run(world.loop.tick())
    assert any("Player A is out" in b for b in world.bodies)


def test_a_league_not_ready_says_nothing(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    world.watch("11", Read())  # before its draft, or its season over: nothing to alert about
    world.run_to(SUNDAY)
    assert world.sent == []


# ------------------------------------------------------------------ the page's calls


@pytest.fixture
def api(accounts_path: Path, keys: dict[str, Any]) -> Iterator[tuple[TestClient, Finder]]:  # noqa: F811
    finder = Finder()
    with TestClient(_app(accounts_path)) as client:
        object.__setattr__(client.app.state.alerts, "finder", finder)  # type: ignore[attr-defined]
        yield client, finder


def test_the_switch_over_the_api(api: tuple[TestClient, Finder], keys: dict[str, Any]) -> None:  # noqa: F811
    client, finder = api
    jake = keys["jake"]
    finder.sleeper_leagues = sleeper("11", "12")
    finder.espn_leagues = [Found("espn", "99")]
    assert client.post(f"{ALERTS}/devices", json=_device(), headers=jake).status_code == 200
    first = client.get(ALERTS, headers=jake).json()
    assert first["allLeagues"] is None
    assert first["leagues"] == []
    body = {"on": True, "waivers": False, "username": "jo_s", "timeZone": "America/Chicago"}
    done = client.post(f"{ALERTS}/all", json=body, headers=jake).json()
    assert done["allLeagues"] is True
    assert sorted(x["leagueId"] for x in done["leagues"]) == ["11", "12", "99"]
    assert all(x["found"] for x in done["leagues"])
    assert finder.asked[0] == "jo_s"
    status = client.get(ALERTS, headers=jake).json()
    assert status["allLeagues"] is True
    assert len(status["leagues"]) == 3
    # Another account has nothing.
    other = client.get(ALERTS, headers=keys["sam"]).json()
    assert other["allLeagues"] is None
    assert other["leagues"] == []


def test_a_league_turned_off_on_the_tab_stays_off_and_back_on(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
) -> None:
    client, finder = api
    jake = keys["jake"]
    finder.sleeper_leagues = sleeper("11", "12")
    client.post(f"{ALERTS}/devices", json=_device(), headers=jake)
    client.post(f"{ALERTS}/all", json={"on": True, "username": "jo_s"}, headers=jake)
    league = {"platform": "sleeper", "leagueId": "11", "username": "jo_s", "on": False}
    assert client.post(f"{ALERTS}/leagues", json=league, headers=jake).json()["leagues"] == [
        {
            "platform": "sleeper",
            "leagueId": "12",
            "waivers": False,
            "found": True,
            "recap": False,
            "status": True,  # a new account
            "kickoff": True,
            "muted": False,
            "name": "League 12",
        }
    ]
    # Opening the card later (and the daily look) don't bring it back.
    store = client.app.state.alerts.store  # type: ignore[attr-defined]
    store.update_setting(1, lambda s: replace(s, looked=0.0))
    after = client.get(ALERTS, headers=jake).json()
    assert [x["leagueId"] for x in after["leagues"]] == ["12"]
    back = client.post(f"{ALERTS}/leagues", json={**league, "on": True}, headers=jake).json()
    assert sorted(x["leagueId"] for x in back["leagues"]) == ["11", "12"]
    store.update_setting(1, lambda s: replace(s, looked=0.0))
    assert len(client.get(ALERTS, headers=jake).json()["leagues"]) == 2


def test_twelve_leagues_name_the_two_left_out_on_the_card(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
) -> None:
    client, finder = api
    jake = keys["jake"]
    finder.sleeper_leagues = [Found("sleeper", str(n), f"Name {n}") for n in range(101, 113)]
    client.post(f"{ALERTS}/devices", json=_device(), headers=jake)
    done = client.post(f"{ALERTS}/all", json={"on": True, "username": "jo_s"}, headers=jake).json()
    assert len(done["leagues"]) == 10
    assert done["leftOut"] == [
        {"platform": "sleeper", "leagueId": "111", "name": "Name 111"},
        {"platform": "sleeper", "leagueId": "112", "name": "Name 112"},
    ]


def test_turning_the_switch_off_drops_found_leagues_but_keeps_ticks(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
) -> None:
    client, finder = api
    jake = keys["jake"]
    finder.sleeper_leagues = sleeper("11", "12")
    client.post(f"{ALERTS}/devices", json=_device(), headers=jake)
    client.post(f"{ALERTS}/all", json={"on": True, "username": "jo_s"}, headers=jake)
    tick = {"platform": "sleeper", "leagueId": "11", "username": "jo_s", "on": True}
    client.post(f"{ALERTS}/leagues", json=tick, headers=jake)
    off = client.post(f"{ALERTS}/all", json={"on": False}, headers=jake).json()
    assert off["allLeagues"] is False
    assert [x["leagueId"] for x in off["leagues"]] == ["11"]


def test_sleeper_down_when_the_card_opens_shows_the_last_list(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
) -> None:
    client, finder = api
    jake = keys["jake"]
    finder.sleeper_leagues = sleeper("11", "12")
    client.post(f"{ALERTS}/devices", json=_device(), headers=jake)
    client.post(f"{ALERTS}/all", json={"on": True, "username": "jo_s"}, headers=jake)
    finder.sleeper_leagues = None
    client.app.state.alerts.store.update_setting(1, lambda s: replace(s, looked=0.0))  # type: ignore[attr-defined]
    assert len(client.get(ALERTS, headers=jake).json()["leagues"]) == 2


def test_a_username_is_needed_to_look_up_sleeper_but_espn_works_without(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
) -> None:
    client, finder = api
    jake = keys["jake"]
    finder.espn_leagues = [Found("espn", "99")]
    client.post(f"{ALERTS}/devices", json=_device(), headers=jake)
    done = client.post(f"{ALERTS}/all", json={"on": True}, headers=jake).json()
    assert [x["leagueId"] for x in done["leagues"]] == ["99"]
    assert not any(a == "" for a in finder.asked)


def test_the_alert_loop_default_has_no_finder(store: PushStore) -> None:
    assert World(store, both_sunday(), SUNDAY).loop.finder is None
    _ = alert_loop


# ------------------------------------------------------------------ review of PR 874


def espn_at(*numbers: str, season: int = 2027) -> list[Found]:
    return [Found("espn", n, "", season=season) for n in numbers]


def test_an_espn_league_stays_when_its_read_expires_until_a_newer_season(
    store: PushStore,
) -> None:
    on(store)
    sync(store, [], espn_at("99"))
    sync(store, [], [])  # the extension's read expired (7 days) or was not restored
    assert ids(store) == ["99"]
    sync(store, [], espn_at("77"))  # another league of the same season: 99 stays
    assert sorted(ids(store)) == ["77", "99"]
    sync(store, [], espn_at("55", season=2028))  # a newer season's leagues replace them
    assert ids(store) == ["55"]


def test_an_espn_league_the_person_left_out_goes_when_its_read_expires(
    store: PushStore,
) -> None:
    on(store)
    sync(store, [], espn_at("99"))
    store.update_setting(
        1, lambda s: replace(s, excluded=s.excluded | {store.tag_of("espn", "99")})
    )
    sync(store, [], [])
    assert ids(store) == []


def test_a_kept_espn_league_still_says_it_could_not_check(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(hours=3))
    finder = Finder()
    finder.espn_leagues = espn_at("99")
    with_finder(world, finder)
    on(store)
    world.run_to(SUNDAY - timedelta(hours=2))
    finder.espn_leagues = []
    store.update_setting(1, lambda s: replace(s, looked=0.0))
    world.run_to(SUNDAY - timedelta(hours=1))
    assert ids(store) == ["99"]
    assert store.leagues(1)[0].season == 2027


def test_a_deleted_accounts_setting_is_not_made_again(store: PushStore) -> None:
    store.add(1, device("p"))
    store.watch(1, League("sleeper", "11", "jo"))
    store.save_setting(1, Setting(chosen=True, on=True))
    real = store.leagues

    def leagues(account: int) -> list[League]:
        out = real(account)
        store.delete_account(1)  # the account is deleted between the two reads
        return out

    store.leagues = leagues  # type: ignore[method-assign]
    asyncio.run(refresh(store, Finder(), 1))
    assert store._db.execute("SELECT COUNT(*) FROM account_alerts").fetchone()[0] == 0
    assert store.setting(1) == Setting()


def test_update_setting_changes_only_a_row_that_exists_unless_asked(store: PushStore) -> None:
    store.update_setting(5, lambda s: replace(s, username="secret"))
    assert store._db.execute("SELECT COUNT(*) FROM account_alerts").fetchone()[0] == 0
    store.update_setting(5, lambda s: replace(s, on=True, username="x"), create=True)
    assert store.setting(5).username == "x"


def test_a_tick_after_the_account_was_deleted_leaves_no_username(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
) -> None:
    client, _ = api
    store = client.app.state.alerts.store  # type: ignore[attr-defined]
    client.post(f"{ALERTS}/devices", json=_device(), headers=keys["jake"])
    client.post(f"{ALERTS}/all", json={"on": True, "username": "jo_s"}, headers=keys["jake"])
    store.delete_account(1)
    tick = {"platform": "sleeper", "leagueId": "11", "username": "jo_s", "on": True}
    client.post(f"{ALERTS}/leagues", json=tick, headers=keys["jake"])
    assert store._db.execute("SELECT COUNT(*) FROM account_alerts").fetchone()[0] == 0


class Slow(Finder):
    async def sleeper(self, username: str) -> list[Found] | None:
        await asyncio.sleep(5)
        return await super().sleeper(username)


def test_a_slow_sleeper_does_not_hold_the_card_and_the_look_counts_as_failed(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = api
    monkeypatch.setattr("ontheclock.api.alerts.LOOK_BUDGET", 0.1)
    object.__setattr__(client.app.state.alerts, "finder", Slow())  # type: ignore[attr-defined]
    jake = keys["jake"]
    client.post(f"{ALERTS}/devices", json=_device(), headers=jake)
    began = time.monotonic()
    done = client.post(f"{ALERTS}/all", json={"on": True, "username": "jo_s"}, headers=jake)
    assert done.status_code == 200
    assert time.monotonic() - began < 3
    store = client.app.state.alerts.store  # type: ignore[attr-defined]
    assert store.due_for_look(time.time() + 1800, LOOK_EVERY_SECONDS) == []
    assert store.due_for_look(time.time() + 3700, LOOK_EVERY_SECONDS) == [1]
    began = time.monotonic()  # opening the card does not wait again
    assert client.get(ALERTS, headers=jake).status_code == 200
    assert time.monotonic() - began < 3


def test_the_look_runs_after_the_alerts(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(hours=3))
    order: list[str] = []

    async def alerts(now: Any) -> None:
        order.append("alerts")

    async def look(now: Any) -> None:
        order.append("look")

    world.loop._alerts = alerts  # type: ignore[method-assign]
    world.loop._look = look  # type: ignore[method-assign]
    asyncio.run(world.loop.tick())
    assert order == ["alerts", "look"]


def test_the_look_still_runs_when_the_alerts_fail(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(hours=3))
    ran: list[str] = []

    async def alerts(now: Any) -> None:
        raise RuntimeError("boom")

    async def look(now: Any) -> None:
        ran.append("look")

    world.loop._alerts = alerts  # type: ignore[method-assign]
    world.loop._look = look  # type: ignore[method-assign]
    asyncio.run(world.loop.tick())
    assert ran == ["look"]


def test_stopping_the_server_does_not_start_a_look(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(hours=3))
    ran: list[str] = []

    async def alerts(now: Any) -> None:
        await asyncio.sleep(30)

    async def look(now: Any) -> None:
        ran.append("look")

    world.loop._alerts = alerts  # type: ignore[method-assign]
    world.loop._look = look  # type: ignore[method-assign]

    async def stop() -> None:
        task = asyncio.ensure_future(world.loop.tick())
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(stop())
    assert ran == []


def test_two_openings_after_a_failed_look_look_only_once(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
) -> None:
    client, finder = api
    jake = keys["jake"]
    finder.sleeper_leagues = sleeper("11")
    client.post(f"{ALERTS}/devices", json=_device(), headers=jake)
    client.post(f"{ALERTS}/all", json={"on": True, "username": "jo_s"}, headers=jake)
    finder.sleeper_leagues = None  # Sleeper fails
    store = client.app.state.alerts.store  # type: ignore[attr-defined]
    store.update_setting(1, lambda s: replace(s, looked=0.0, tried=0.0))
    client.get(ALERTS, headers=jake)
    asked = len(finder.asked)
    client.get(ALERTS, headers=jake)
    client.get(ALERTS, headers=jake)
    assert len(finder.asked) == asked  # tried a moment ago: not again for ten minutes


# ------------------------------------------------------------------ what a change must not break


def test_the_signing_key_reset_clears_the_settings_too(store: PushStore) -> None:
    on(store, username="jo")
    sync(store, sleeper("11"), [])
    store.signing_key()
    with store._writing() as db:
        db.execute("UPDATE server SET data = ? WHERE name = 'vapid'", (b"not sealed at all",))
    store.drop_unreadable()  # a new key, and what was kept under the old one is dropped
    assert store._db.execute("SELECT COUNT(*) FROM account_alerts").fetchone()[0] == 0


def test_a_look_that_finishes_after_the_switch_went_off_saves_nothing(store: PushStore) -> None:
    on(store)
    store.update_setting(1, lambda s: replace(s, on=False))
    assert store.sync_found(1, sleeper=sleeper("11"), espn=[]) == []
    assert ids(store) == []


def test_a_look_keeps_what_was_read_of_a_found_league(store: PushStore) -> None:
    on(store)
    sync(store, sleeper("11"), [])
    (first,) = store.leagues(1)
    store.remember(1, replace(first, teams=("KC", "BUF"), week=4, warned=202704, title="Mine"))
    sync(store, sleeper("11"), [])
    (again,) = store.leagues(1)
    assert (again.teams, again.week, again.warned, again.title) == (
        ("KC", "BUF"),
        4,
        202704,
        "Mine",
    )
    assert again.auto is True


def test_remember_keeps_whether_a_league_was_found_or_ticked(store: PushStore) -> None:
    on(store)
    sync(store, sleeper("11"), [])
    store.watch(1, League("sleeper", "12", "jo"))
    for league in store.leagues(1):
        store.remember(1, replace(league, auto=not league.auto))
    assert {x.league_id: x.auto for x in store.leagues(1)} == {"11": True, "12": False}


def test_a_tick_from_an_account_that_never_chose_makes_no_setting(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
) -> None:
    client, _ = api
    jake = keys["jake"]
    client.post(f"{ALERTS}/devices", json=_device(), headers=jake)
    tick = {"platform": "sleeper", "leagueId": "11", "username": "jo_s", "on": True}
    assert client.post(f"{ALERTS}/leagues", json=tick, headers=jake).status_code == 200
    store = client.app.state.alerts.store  # type: ignore[attr-defined]
    assert store.setting(1) == Setting()
    assert store._db.execute("SELECT COUNT(*) FROM account_alerts").fetchone()[0] == 0


def test_an_empty_name_keeps_the_saved_one_and_off_keeps_the_waiver_choice(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
) -> None:
    client, _ = api
    jake = keys["jake"]
    client.post(f"{ALERTS}/devices", json=_device(), headers=jake)
    client.post(
        f"{ALERTS}/all", json={"on": True, "waivers": True, "username": "jo_s"}, headers=jake
    )
    client.post(f"{ALERTS}/all", json={"on": True, "waivers": True, "username": ""}, headers=jake)
    store = client.app.state.alerts.store  # type: ignore[attr-defined]
    assert store.setting(1).username == "jo_s"
    client.post(f"{ALERTS}/all", json={"on": False, "waivers": False}, headers=jake)
    assert store.setting(1).waivers is True


def test_the_card_looks_up_only_when_the_last_look_is_old(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
) -> None:
    client, finder = api
    jake = keys["jake"]
    finder.sleeper_leagues = sleeper("11")
    client.post(f"{ALERTS}/devices", json=_device(), headers=jake)
    client.post(f"{ALERTS}/all", json={"on": True, "username": "jo_s"}, headers=jake)
    asked = len(finder.asked)
    client.get(ALERTS, headers=jake)
    assert len(finder.asked) == asked  # just looked
    store = client.app.state.alerts.store  # type: ignore[attr-defined]
    store.update_setting(
        1, lambda s: replace(s, looked=time.time() - 3600, tried=time.time() - 3600)
    )
    client.get(ALERTS, headers=jake)
    assert len(finder.asked) > asked


def test_at_ten_the_lowest_numbers_are_watched(store: PushStore) -> None:
    on(store)
    found = [Found("sleeper", str(n), "") for n in range(120, 108, -1)]  # 12 of them
    sync(store, found, [])
    assert sorted(ids(store)) == [str(n) for n in range(109, 119)]
    assert [x[1] for x in store.setting(1).left_out] == ["119", "120"]


def test_a_title_with_a_line_break_is_cleaned_before_it_is_kept() -> None:
    from ontheclock.alerts_push.names import clean_title

    assert "\n" not in clean_title("Good\nLeague\u202e")


def test_accounts_with_no_phone_are_not_due_for_a_look(store: PushStore) -> None:
    store.save_setting(1, Setting(chosen=True, on=True, username="jo"))
    assert store.due_for_look(time.time(), LOOK_EVERY_SECONDS) == []


def test_a_disabled_account_is_not_looked_up(store: PushStore) -> None:
    start = at("2027-09-28", "09:00")
    world = World(store, both_sunday(), start)
    finder = Finder()
    with_finder(world, finder)
    world.loop.active = lambda account: False
    on(store)
    world.run_to(start + timedelta(minutes=10))
    assert finder.asked == []


def test_the_real_server_wires_the_finder_and_restores_before_reading_espn(
    accounts_path: Path,  # noqa: F811
    keys: dict[str, Any],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made: list[Any] = []
    real = alert_loop.running

    def running(loop: Any) -> Any:
        made.append(loop)
        return real(None)

    monkeypatch.setattr(alert_loop, "running", running)
    with TestClient(_app(accounts_path)) as client:
        app = client.app
        assert isinstance(app.state.alerts.finder, AppFinder)  # type: ignore[attr-defined]
        assert made[0].finder is app.state.alerts.finder  # type: ignore[attr-defined]
        assert set(made[0].evening_readers) == {"sleeper", "espn"}
        asked: list[tuple[Any, ...]] = []

        class Restorer:
            @contextlib.asynccontextmanager
            async def reading(
                self, app: Any, account: int, league: Any, kinds: Any, **_: Any
            ) -> AsyncIterator[None]:
                asked.append((account, league))
                yield

        app.state.league_restorer = Restorer()  # type: ignore[attr-defined]
        assert asyncio.run(app.state.alerts.finder.espn(7)) == []  # type: ignore[attr-defined]
        assert asked == [(7, None)]


# ------------------------------------------------------------------ taking a place


def test_a_look_for_the_page_waits_its_turn_like_the_league_pages(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
) -> None:
    from ontheclock.api.turns import Places

    client, finder = api
    jake = keys["jake"]
    finder.sleeper_leagues = sleeper("11")
    assert client.post(f"{ALERTS}/devices", json=_device(), headers=jake).status_code == 200
    body = {"on": True, "waivers": False, "username": "jo_s", "timeZone": "America/Chicago"}
    first = client.post(f"{ALERTS}/all", json=body, headers=jake).json()
    assert [x["leagueId"] for x in first["leagues"]] == ["11"]
    finder.asked.clear()
    # No place is free for this account: it gets what was found before, with no call out.
    client.app.state.league_places = Places(most=0)  # type: ignore[attr-defined]
    again = client.post(f"{ALERTS}/all", json=body, headers=jake)
    assert again.status_code == 200
    assert [x["leagueId"] for x in again.json()["leagues"]] == ["11"]
    assert finder.asked == []
    store = client.app.state.alerts.store  # type: ignore[attr-defined]
    assert store.setting(1).tried > 0  # the look counts as failed, so it tries again later
    # Opening the card takes a place too.
    store.update_setting(1, lambda s: replace(s, looked=0.0, tried=0.0))
    card = client.get(ALERTS, headers=jake)
    assert card.status_code == 200
    assert [x["leagueId"] for x in card.json()["leagues"]] == ["11"]
    assert finder.asked == []


def test_a_place_is_held_during_the_look_and_freed_after_a_timeout(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ontheclock.account_data import caller_key
    from ontheclock.api import alerts as alerts_api
    from ontheclock.api.turns import places_of

    client, finder = api
    jake = keys["jake"]
    assert client.post(f"{ALERTS}/devices", json=_device(), headers=jake).status_code == 200
    held_during: list[int] = []

    async def slow_sleeper(username: str) -> list[Found] | None:
        held_during.append(places_of(client.app)._held[caller_key(1)])  # type: ignore[arg-type]
        await asyncio.sleep(30)
        return []

    finder.sleeper = slow_sleeper  # type: ignore[method-assign]
    monkeypatch.setattr(alerts_api, "LOOK_BUDGET", 0.2)
    body = {"on": True, "waivers": False, "username": "jo_s", "timeZone": "America/Chicago"}
    started = time.monotonic()
    done = client.post(f"{ALERTS}/all", json=body, headers=jake)
    assert done.status_code == 200
    assert time.monotonic() - started < 10
    assert held_during == [1]
    assert places_of(client.app)._held[caller_key(1)] == 0  # type: ignore[arg-type]


def test_the_leagues_left_out_stop_at_two_hundred(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
) -> None:
    from ontheclock.api.alerts import MAX_EXCLUDED

    client, _ = api
    jake = keys["jake"]
    assert client.post(f"{ALERTS}/devices", json=_device(), headers=jake).status_code == 200
    client.post(f"{ALERTS}/all", json={"on": True, "username": "jo"}, headers=jake)
    store = client.app.state.alerts.store  # type: ignore[attr-defined]

    def turn(n: int, on: bool) -> None:
        body = {"platform": "sleeper", "leagueId": str(n), "username": "jo", "on": on}
        assert client.post(f"{ALERTS}/leagues", json=body, headers=jake).status_code == 200

    for n in range(MAX_EXCLUDED + 1):
        turn(n, False)
    assert len(store.setting(1).excluded) == MAX_EXCLUDED
    turn(MAX_EXCLUDED + 5, False)
    assert len(store.setting(1).excluded) == MAX_EXCLUDED
    # Turning one that is noted back on still removes its note at the limit.
    noted = next(
        n
        for n in range(MAX_EXCLUDED)
        if store.tag_of("sleeper", str(n)) in store.setting(1).excluded
    )
    turn(noted, True)
    assert len(store.setting(1).excluded) == MAX_EXCLUDED - 1
    assert store.tag_of("sleeper", str(noted)) not in store.setting(1).excluded


def test_reminders_turned_off_stay_off_when_only_the_waivers_box_changes(
    api: tuple[TestClient, Finder],
    keys: dict[str, Any],  # noqa: F811
) -> None:
    client, _ = api
    jake = keys["jake"]
    client.post(f"{ALERTS}/devices", json=_device(), headers=jake)
    body = {"on": True, "waivers": False, "username": "jo_s"}
    assert client.post(f"{ALERTS}/all", json=body, headers=jake).json()["draftReminders"]
    client.post(f"{ALERTS}/drafts", json={"on": False}, headers=jake)
    waivers = client.post(f"{ALERTS}/all", json={**body, "waivers": True}, headers=jake).json()
    assert waivers["allWaivers"] is True
    assert waivers["draftReminders"] is False
    # Switching all leagues off and on again is a change of the switch itself.
    client.post(f"{ALERTS}/all", json={**body, "on": False}, headers=jake)
    assert client.post(f"{ALERTS}/all", json=body, headers=jake).json()["draftReminders"]
