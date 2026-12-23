"""Which league each line is about when two or more have alerts on (issue #818)."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import timedelta

import pytest

from ontheclock.alerts_push.loop import TITLE_CHARS, Read, clean_title
from ontheclock.alerts_push.store import League, PushStore
from tests.unit.test_alerts_loop import (
    SUNDAY,
    World,
    a_out,
    both_sunday,
    device,
    fine,
    player,
    store,  # noqa: F401 - the fixture
    week,
)

OUT = "Player A is out. Start Player B (+8.4)."


def named(name: str, squad=None, starters=None):  # type: ignore[no-untyped-def]
    return Read(replace(week(squad or a_out(), starters or ["A"]), league_name=name))


def world_of(store: PushStore, *, minutes: int = 40) -> World:  # noqa: F811
    return World(store, both_sunday(), SUNDAY - timedelta(minutes=minutes))


def test_two_leagues_due_at_once_each_under_its_own_name(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    world.watch("1", named("Alpha"))
    world.watch("2", named("Beta"))
    world.run_to(SUNDAY)
    assert world.bodies == [f"Alpha:\n{OUT}\nBeta:\n{OUT}"]


def test_two_leagues_on_and_one_due_still_names_it(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    world.watch("1", named("Alpha"))
    world.watch("2", named("Beta", fine()))
    world.run_to(SUNDAY)
    assert world.bodies == [f"Alpha:\n{OUT}"]


def test_one_league_on_is_unchanged_byte_for_byte(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    world.watch("1", named("Alpha"))
    world.run_to(SUNDAY)
    assert world.bodies == [OUT]


def test_two_unreadable_leagues_give_two_blocks_with_their_last_names(
    store: PushStore,  # noqa: F811
) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    store.add(1, device("p"))
    for lid, title in (("1", "Alpha"), ("2", "Beta")):
        world.reads[lid] = Read(failed=True)
        store.watch(1, League("sleeper", lid, "someone", title=title))
    world.run_to(SUNDAY)
    line = "Couldn't check your Sleeper lineup. Look before kickoff."
    assert world.bodies == [f"Alpha:\n{line}\nBeta:\n{line}"]


def test_the_name_is_kept_from_the_last_good_read(store: PushStore) -> None:  # noqa: F811
    world = world_of(store, minutes=90)
    world.watch("1", named("Alpha", fine()))
    world.watch("2", named("Beta", fine()))
    world.run_to(SUNDAY - timedelta(minutes=35))
    assert {lg.title for lg in store.leagues(1)} == {"Alpha", "Beta"}
    # A later read that fails keeps what was saved.
    world.reads["1"] = Read(failed=True)
    world.run_to(SUNDAY)
    assert {lg.title for lg in store.leagues(1)} == {"Alpha", "Beta"}


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("x" * 200, "x" * TITLE_CHARS),
        ("Line one\nLine two\r\n\tthree", "Line one Line two three"),
        ("Bad\x00\x1b[31mname\u202e", "Bad [31mname"),
        ("Gridiron \U0001f3c8 Gang", "Gridiron \U0001f3c8 Gang"),
        ("   ", ""),
        ("", ""),
    ],
)
def test_a_name_is_made_safe(raw: str, clean: str) -> None:
    assert clean_title(raw) == clean


def test_an_empty_name_falls_back_and_equal_names_get_their_place(
    store: PushStore,  # noqa: F811
) -> None:
    world = world_of(store)
    world.watch("1", named(""))
    world.watch("2", named("Same"))
    world.watch("3", named("Same"))
    world.run_to(SUNDAY)
    assert world.bodies == [f"Sleeper league:\n{OUT}\nSame 1:\n{OUT}\nSame 2:\n{OUT}"]


def test_two_leagues_on_the_same_platform_with_no_name_are_numbered(
    store: PushStore,  # noqa: F811
) -> None:
    world = world_of(store)
    world.watch("1", named(""))
    world.watch("2", named(""))
    world.run_to(SUNDAY)
    assert world.bodies == [f"Sleeper league 1:\n{OUT}\nSleeper league 2:\n{OUT}"]


def test_the_limit_counts_the_names_and_never_ends_on_one(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    for lid, name in (("1", "Alpha"), ("2", "Beta")):
        squad = [player(f"{name}{i}", "BUF", 1.0, "Out") for i in range(6)]
        world.watch(lid, named(name, squad, [p.player_id for p in squad]))
    world.run_to(SUNDAY)
    lines = world.bodies[0].split("\n")
    assert len(lines) <= 12
    assert lines[-1] == "More in your lineup."
    assert not lines[-2].endswith(":")


def test_a_name_that_would_end_the_list_is_dropped(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    # 11 lines for league one fill the list up to the name of league two.
    squad = [player(f"H{i}", "BUF", 1.0, "Out") for i in range(10)]
    world.watch("1", named("Alpha", squad, [p.player_id for p in squad]))
    world.watch("2", named("Beta"))
    world.run_to(SUNDAY)
    lines = world.bodies[0].split("\n")
    assert lines[-1] == "More in your lineup."
    assert "Beta:" not in lines
    assert not lines[-2].endswith(":")


def test_no_league_name_reaches_a_log_line(
    store: PushStore,  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    world = world_of(store)
    world.watch("1", named("SecretAlpha"))
    world.watch("2", Read(failed=True))
    with caplog.at_level(logging.DEBUG):
        world.run_to(SUNDAY)
    assert "SecretAlpha" not in caplog.text


def test_a_saved_league_without_a_name_still_loads(store: PushStore) -> None:  # noqa: F811
    league = League("sleeper", "1", "someone")
    store.add(1, device("p"))
    store.watch(1, league)
    tag = store._league_key("sleeper", "1")
    old = json.dumps(
        {
            "platform": "sleeper",
            "leagueId": "1",
            "username": "someone",
            "teams": [],
            "week": 0,
            "waivers": False,
            "zone": "",
            "warned": 0,
        }
    ).encode()
    with store._writing() as db:
        db.execute(
            "UPDATE leagues SET data = ? WHERE account = 1",
            (store._key.seal_bytes(old, store._league_context(1, tag)),),
        )
    assert store.leagues(1) == [league]
    store.watch(1, replace(league, title="Alpha"))
    assert store.leagues(1)[0].title == "Alpha"


def test_an_espn_league_is_called_by_the_persons_team(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    store.add(1, device("p"))
    found = week(a_out(), ["A"])
    mine = replace(found.mine, label="  Team Rocket\n")
    world.reads["e1"] = Read(replace(found, mine=mine), note="As of your ESPN visit Sun 9:00 AM.")
    world.reads["s1"] = named("Alpha")
    store.watch(1, League("espn", "e1", ""))
    store.watch(1, League("sleeper", "s1", "someone"))
    world.run_to(SUNDAY)
    note = "As of your ESPN visit Sun 9:00 AM."
    assert world.bodies == [f"Team Rocket:\n{OUT}\n{note}\nAlpha:\n{OUT}"]
