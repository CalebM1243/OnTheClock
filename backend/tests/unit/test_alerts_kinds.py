"""One switch for each kind of alert, leaving a league out, everything off in one tap, and
no free player named twice on Sunday (issue #1436)."""

# ruff: noqa: F811  (pytest fixtures, imported from the other alert tests)
from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.alerts_push.loop import Read, WaiverRead
from ontheclock.alerts_push.store import Found, League, PushStore
from ontheclock.alerts_push.sunday import waiver_lines
from ontheclock.api.waivers import WaiverAdvice
from ontheclock.waivers.addable import Add
from tests.unit.test_alerts_api import ALERTS, _device, accounts_path, api, app, keys, service  # noqa: F401
from tests.unit.test_alerts_cover import LONELY, STUCK
from tests.unit.test_alerts_loop import a_out, slate, week
from tests.unit.test_alerts_sunday import EARLY, LATE, Sunday, both, store, tab  # noqa: F401


def _world(store: PushStore, **league: Any) -> Sunday:
    world = Sunday(store, slate(BUF=EARLY, MIA=LATE), EARLY - timedelta(minutes=80))
    world.watch("1", Read(week(LONELY, ["A"])))
    store.watch(1, League("sleeper", "1", "someone", **league))
    world.waivers["1"] = WaiverRead(tab(Add.NOW))
    return world


def test_a_player_the_lineup_alert_named_is_not_named_again_on_sunday(store: PushStore) -> None:
    world = _world(store, waivers=True)
    world.run_to(EARLY)
    assert world.bodies == [f"{STUCK}. Add free agent Player N."]


def test_without_the_lineup_alert_the_sunday_waiver_alert_names_him(store: PushStore) -> None:
    world = _world(store, waivers=True, kickoff=False)
    world.run_to(EARLY)
    [body] = world.bodies
    assert body.startswith("Add Player N, drop Player B (+")


def test_an_alert_that_never_arrived_leaves_the_sunday_waiver_alert_whole(
    store: PushStore,
) -> None:
    world = _world(store, waivers=True)
    named = [x for x in store.leagues(1)]
    assert store.told(1, named[0], EARLY.timestamp()).added == frozenset()
    world.run_to(EARLY)
    assert store.told(1, named[0], EARLY.timestamp()).added == {"N"}


def _two_moves(after_first: bool) -> WaiverAdvice:
    base = tab()
    first = base.moves[0]
    other = first.add.model_copy(update={"player_id": "M", "name": "Player M"})
    second = first.model_copy(
        update={"add": other, "drop": None, "after": [first.add] if after_first else []}
    )
    return base.model_copy(update={"moves": [first, second], "streams": []})


def test_a_named_player_is_left_out_of_the_waiver_lines() -> None:
    lines = waiver_lines(_two_moves(False), {"N"})
    assert [x.split(" (")[0] for x in lines] == ["Add Player M"]


def test_a_named_player_stays_when_a_later_move_needs_him() -> None:
    lines = waiver_lines(_two_moves(True), {"N"})
    assert [x.split(",")[0].split(" (")[0] for x in lines] == ["Add Player N", "Add Player M"]


def test_kickoff_off_reads_no_lineup_and_says_nothing(store: PushStore) -> None:
    world = Sunday(store, both(), EARLY - timedelta(minutes=80))
    world.watch("1", Read(week(a_out(), ["A"])))
    store.set_kind(1, "kickoff", False)
    world.run_to(EARLY)
    assert world.asked == 0
    assert world.sent == []


def test_a_league_left_out_says_nothing_until_put_back(store: PushStore) -> None:
    world = Sunday(store, both(), EARLY - timedelta(minutes=80))
    world.watch("1", Read(week(a_out(), ["A"])))
    store.set_kind(1, "waivers", True)
    store.mute(1, "sleeper", "1", True)
    world.run_to(EARLY - timedelta(minutes=60))
    assert (world.asked, world.waivers_asked, world.sent) == (0, [], [])
    store.mute(1, "sleeper", "1", False)
    world.run_to(EARLY - timedelta(minutes=50))
    assert world.bodies == ["Player A is out. Start Player B (+8.4)."]


def test_recap_and_deadline_marks_follow_the_switches(store: PushStore) -> None:
    store.watch(1, League("sleeper", "1", "someone", kickoff=False, recap=True, waivers=True))
    [league] = store.leagues(1)
    assert store.mark_recap(1, league, 202704)
    store.mute(1, "sleeper", "1", True)
    assert not store.mark_recap(1, league, 202705)
    assert not store.mark_deadline(1, league, "x")


def test_old_records_keep_what_was_on(store: PushStore) -> None:
    """Rows written before these switches existed: kickoff alerts stay on, nothing is left
    out, and recap and waivers are as they were."""
    store.watch(1, League("sleeper", "1", "someone", waivers=True))
    tag = store.tag_of("sleeper", "1")
    old = {
        "platform": "sleeper",
        "leagueId": "1",
        "username": "someone",
        "teams": [],
        "week": 0,
        "waivers": True,
        "recap": False,
    }
    sealed = store._key.seal_bytes(json.dumps(old).encode(), store._league_context(1, tag))
    store._db.execute("UPDATE leagues SET data = ?", (sealed,))
    [league] = store.leagues(1)
    assert (league.kickoff, league.muted, league.waivers, league.recap) == (
        True,
        False,
        True,
        False,
    )


def test_a_league_found_later_starts_with_what_was_chosen(store: PushStore) -> None:
    store.update_setting(1, lambda s: s.__class__(chosen=True, on=True), create=True)
    store.set_kind(1, "kickoff", False)
    store.set_kind(1, "recap", True)
    [league] = store.sync_found(1, sleeper=[Found("sleeper", "11", "Alpha")], espn=[])
    assert (league.kickoff, league.recap, league.waivers) == (False, True, False)
    store.mute(1, "sleeper", "11", True)
    [league] = store.sync_found(1, sleeper=[Found("sleeper", "11", "Alpha")], espn=[])
    assert league.muted


# ------------------------------------------------------------------ the routes


def test_one_switch_for_each_kind(api: TestClient, keys: dict[str, dict[str, str]]) -> None:
    jake = keys["jake"]
    league = {"platform": "sleeper", "leagueId": "1", "username": "jake_s", "on": True}
    api.post(f"{ALERTS}/leagues", json=league, headers=jake)
    for kind in ("recap", "waivers"):
        api.post(f"{ALERTS}/kinds", json={"kind": kind, "on": True}, headers=jake)
    done = api.post(f"{ALERTS}/kinds", json={"kind": "kickoff", "on": False}, headers=jake)
    [kept] = done.json()["leagues"]
    assert (kept["kickoff"], kept["waivers"], kept["recap"]) == (False, True, True)
    status = api.get(ALERTS, headers=jake).json()
    assert (status["allKickoff"], status["allWaivers"], status["allRecap"]) == (False, True, True)
    assert status["allLeagues"] is None  # the switch for all leagues wasn't touched
    # Ticking the league again on its tab names no kind: it keeps what it had.
    [kept] = api.post(f"{ALERTS}/leagues", json=league, headers=jake).json()["leagues"]
    assert (kept["kickoff"], kept["waivers"], kept["recap"]) == (False, True, True)
    assert api.get(ALERTS, headers=keys["sam"]).json()["leagues"] == []


def test_leaving_a_league_out_keeps_it_listed(
    api: TestClient, keys: dict[str, dict[str, str]]
) -> None:
    jake = keys["jake"]
    league = {"platform": "sleeper", "leagueId": "1", "username": "jake_s", "on": True}
    api.post(f"{ALERTS}/leagues", json=league, headers=jake)
    body = {"platform": "sleeper", "leagueId": "1", "out": True}
    [kept] = api.post(f"{ALERTS}/leagues/leave", json=body, headers=jake).json()["leagues"]
    assert kept["muted"]
    # Another account can't touch it.
    api.post(f"{ALERTS}/leagues/leave", json={**body, "out": False}, headers=keys["sam"])
    assert api.get(ALERTS, headers=jake).json()["leagues"][0]["muted"]
    [kept] = api.post(f"{ALERTS}/leagues", json=league, headers=jake).json()["leagues"]
    assert not kept["muted"]


def test_everything_off_in_one_call_keeps_the_choices(
    api: TestClient, keys: dict[str, dict[str, str]]
) -> None:
    jake = keys["jake"]
    for name in ("one", "two"):
        api.post(f"{ALERTS}/devices", json=_device(name), headers=jake)
    api.post(f"{ALERTS}/devices", json=_device("theirs"), headers=keys["sam"])
    api.post(f"{ALERTS}/kinds", json={"kind": "recap", "on": True}, headers=jake)
    assert api.post(f"{ALERTS}/off", headers=jake).json() == {"devices": 0}
    status = api.get(ALERTS, headers=jake).json()
    assert (status["devices"], status["allRecap"]) == (0, True)
    assert api.get(ALERTS, headers=keys["sam"]).json()["devices"] == 1


@pytest.mark.parametrize(
    ("route", "body"),
    [
        ("kinds", {"kind": "drafts", "on": True}),
        ("leagues/leave", {"platform": "sleeper", "leagueId": "x/../y", "out": True}),
    ],
)
def test_odd_requests_are_refused(
    api: TestClient, keys: dict[str, dict[str, str]], route: str, body: dict[str, Any]
) -> None:
    assert api.post(f"{ALERTS}/{route}", json=body, headers=keys["jake"]).status_code == 422


@pytest.mark.parametrize("route", ["kinds", "leagues/leave", "off"])
def test_the_new_routes_need_a_signed_in_person(api: TestClient, route: str) -> None:
    body = {"kind": "recap", "on": True, "platform": "sleeper", "leagueId": "1", "out": True}
    assert api.post(f"{ALERTS}/{route}", json=body).status_code == 401


def test_checking_a_phone_keeps_nothing_and_off_everywhere_holds(
    api: TestClient, keys: dict[str, dict[str, str]]
) -> None:
    jake = keys["jake"]
    named = [{"endpoint": _device(x)["endpoint"]} for x in ("one", "two")]
    assert api.post(f"{ALERTS}/devices/check", json=named[0], headers=jake).json() == {
        "kept": False
    }
    for name in ("one", "two"):
        api.post(f"{ALERTS}/devices", json=_device(name), headers=jake)
    assert api.post(f"{ALERTS}/devices/check", json=named[1], headers=jake).json() == {"kept": True}
    other = api.post(f"{ALERTS}/devices/check", json=named[1], headers=keys["sam"])
    assert other.json() == {"kept": False}
    api.post(f"{ALERTS}/off", headers=jake)
    for phone in named:
        answer = api.post(f"{ALERTS}/devices/check", json=phone, headers=jake)
        assert answer.json() == {"kept": False}
    assert api.get(ALERTS, headers=jake).json()["devices"] == 0
