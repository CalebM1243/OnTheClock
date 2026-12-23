"""``Alert me for all my leagues``: leagues found without a tick, picked up daily, kept
out when turned off, capped at ten, and read fairly (docs/ALERTS.md)."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Iterator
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
    assert sorted(ids(store)) == ["11", "12"]  # ESPN looked up (none), Sleeper's kept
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
        SimpleNamespace(league_id="1", season=2026, upload=b"x"),
        SimpleNamespace(league_id="2", season=2027, upload=b"x"),
        SimpleNamespace(league_id="3", season=2027, upload=b""),
    ]

    async def espn(account: int) -> list[Any]:
        return kept

    finder = AppFinder(SimpleNamespace(client=None), espn)  # type: ignore[arg-type]
    found = asyncio.run(finder.espn(1)) or []
    assert [(x.league_id, x.ready) for x in found] == [("2", True), ("3", False)]


def test_refresh_takes_the_username_from_a_league_ticked_by_hand(store: PushStore) -> None:
    store.add(1, device("phone1"))
    store.save_setting(1, Setting(chosen=True, on=True))
    store.watch(1, League("sleeper", "11", "handname"))
    finder = Finder()
    finder.sleeper_leagues = sleeper("12")
    asyncio.run(refresh(store, finder, 1))
    assert finder.asked[0] == "handname"
    assert store.setting(1).username == "handname"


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
    monkeypatch.setattr(alert_loop, "READ_RUN_SECONDS", 0.12)
    asyncio.run(world.loop.tick())
    assert (2, "200") in seen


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
        {"platform": "sleeper", "leagueId": "12", "waivers": False, "found": True}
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
