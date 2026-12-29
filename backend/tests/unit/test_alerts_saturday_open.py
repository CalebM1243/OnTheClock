"""The Saturday message asks to open an ESPN league not read this week (issue #1453)."""

# ruff: noqa: F811

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from ontheclock.alerts_push.loop import MAX_LINES, OPEN_TITLE, Read
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.words import OPEN_SATURDAY
from tests.unit.test_alerts_espn import NOW, kept, news, read
from tests.unit.test_alerts_loop import World, both_sunday, device, fine, player, store, week  # noqa: F401
from tests.unit.test_alerts_saturday import SATURDAY, TITLE, swap_squad
from tests.unit.test_espn_injury_news import SNAPSHOT, WEEK

UNOPENED = Read(missing=True, unopened=True)
SWAP = "Start Player B over Player A (+3.0)."


def espn(store: PushStore, **reads: Read) -> World:
    world = World(store, both_sunday(), SATURDAY - timedelta(minutes=30))
    store.add(1, device("p"))
    for name, found in reads.items():
        world.reads[name] = found
        store.watch(1, League("espn", name, "someone"))
    return world


def saturday(world: World) -> list[dict[str, str]]:
    return [s for s in world.sent if s["tag"].startswith("saturday-")]


def test_a_league_not_read_this_week_is_asked_for_once(store: PushStore) -> None:
    world = espn(store, a=UNOPENED)
    world.run_to(SATURDAY - timedelta(minutes=5))
    assert saturday(world) == []
    world.run_to(SATURDAY + timedelta(hours=2))
    assert [(s["title"], s["body"]) for s in saturday(world)] == [(OPEN_TITLE, OPEN_SATURDAY)]


def test_the_line_is_the_one_sunday_never_says(store: PushStore) -> None:
    assert OPEN_SATURDAY == "Open your league on ESPN before Sunday, so your lineup can be checked."


def test_read_this_week_with_nothing_to_fix_says_nothing(store: PushStore) -> None:
    world = espn(store, a=Read(week(fine(), ["A"])))
    world.run_to(SATURDAY + timedelta(hours=2))
    assert saturday(world) == []


def test_a_failed_look_sends_nothing(store: PushStore) -> None:
    world = espn(store, a=Read(failed=True))
    world.run_to(SATURDAY + timedelta(hours=2))
    assert saturday(world) == []


def test_a_league_over_or_without_a_set_lineup_is_not_asked_for(store: PushStore) -> None:
    world = espn(store, a=Read(), b=Read(missing=True, outdated=True))
    world.run_to(SATURDAY + timedelta(hours=2))
    assert saturday(world) == []


def test_two_leagues_one_old_share_a_message_with_the_fix_first(store: PushStore) -> None:
    world = espn(store, old=UNOPENED, new=Read(week(swap_squad(3.0), ["A"])))
    world.run_to(SATURDAY + timedelta(hours=2))
    (sent,) = saturday(world)
    assert sent["title"] == TITLE
    assert sent["body"].splitlines()[1::2] == [SWAP, OPEN_SATURDAY]
    assert sent["url"] == "/app/league/#leagues"  # two leagues: both are listed there


def squads(count: int) -> Read:
    squad = [
        player(n, t, p)
        for i in range(count)
        for n, t, p in ((f"A{i}", "BUF", 2.0), (f"B{i}", "MIA", 6.0))
    ]
    return Read(week(squad, [f"A{i}" for i in range(count)]))


@pytest.mark.parametrize("each", [5, 4])
def test_asking_never_takes_the_place_of_a_change(store: PushStore, each: int) -> None:
    old = {f"o{i}": UNOPENED for i in range(4)}
    world = espn(store, new=squads(each), other=squads(each), **old)
    world.run_to(SATURDAY + timedelta(hours=2))
    body = saturday(world)[0]["body"].splitlines()
    assert len(body) <= MAX_LINES
    assert sum(x.startswith("Start") for x in body) == 2 * each
    # With room left, the leagues to open are still named.
    assert body[-1].startswith("Also check:") is (each == 4)


def test_a_restart_in_the_window_does_not_ask_again(store: PushStore) -> None:
    world = espn(store, a=UNOPENED)
    world.run_to(SATURDAY + timedelta(minutes=5))
    again = World(store, both_sunday(), world.now)
    again.reads["a"] = UNOPENED
    again.run_to(SATURDAY + timedelta(hours=2))
    assert len(saturday(world)) == 1
    assert saturday(again) == []


def test_opened_after_the_line_the_changes_still_follow(store: PushStore) -> None:
    world = espn(store, a=UNOPENED)
    world.run_to(SATURDAY + timedelta(minutes=5))
    world.reads["a"] = Read(week(swap_squad(3.0), ["A"]))
    world.run_to(SATURDAY + timedelta(hours=2))
    assert [(s["title"], s["body"]) for s in saturday(world)] == [
        (OPEN_TITLE, OPEN_SATURDAY),
        (TITLE, SWAP),
    ]


def test_the_espn_reader_says_which_leagues_opening_would_help() -> None:
    old = kept(week=WEEK - 1)
    assert read(None, news()).unopened
    assert read(old, news()).unopened
    before_draft = {**SNAPSHOT, "draftDetail": None, "drafted": False}
    assert not read(replace(kept(body=before_draft), period=WEEK - 1), news()).unopened
    assert not read(kept(NOW - timedelta(minutes=10)), news()).unopened
