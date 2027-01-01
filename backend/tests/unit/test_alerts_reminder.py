"""The one reminder for a change not made, and swaps told after an alert for a starter who
is out (issue #788). Clock-driven: nothing really waits."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from ontheclock.alerts_push.decide import SWAP, alert_for, fix_key
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import League, PushStore, Told
from ontheclock.lineups.advice import Swap, advise
from ontheclock.lineups.league import LineupWeek
from ontheclock.waivers.live import LivePlayer
from tests.unit.test_alerts_loop import (
    SUNDAY,
    World,
    a_out,
    at,
    both_sunday,
    device,
    fine,
    player,
    slate,
    store,  # noqa: F401 - the fixture
    week,
)

OUT = "Player A is out. Start Player B (+8.4)."


def minutes(n: float):  # type: ignore[no-untyped-def]
    return SUNDAY - timedelta(minutes=n)


def world_with(store: PushStore, squad: list[LivePlayer], starters: list[str]) -> World:  # noqa: F811
    world = World(store, both_sunday(), minutes(90))
    world.reminders = None
    world.restart()
    world.watch("1", Read(week(squad, starters)))
    return world


def titles(world: World) -> list[str]:
    return [s["title"] for s in world.sent]


def test_out_alert_at_80_then_one_reminder_at_25_and_none_after(store: PushStore) -> None:  # noqa: F811
    world = world_with(store, a_out(), ["A"])
    world.run_to(minutes(30))
    assert world.bodies == [OUT]
    world.run_to(SUNDAY)
    assert titles(world) == [
        "Fix your lineup by 1:00 PM ET @80",
        "Reminder: lineup by 1:00 PM ET @25",
    ]
    assert world.bodies == [OUT, OUT]
    assert world.sent[1]["tag"] != world.sent[0]["tag"]


def test_a_change_made_after_the_alert_gets_no_reminder(store: PushStore) -> None:  # noqa: F811
    world = world_with(store, a_out(), ["A"])
    world.run_to(minutes(60))
    assert len(world.sent) == 1
    world.reads["1"] = Read(week(a_out(), ["B"]))  # he started B
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


def test_a_change_made_in_part_names_only_what_is_open(store: PushStore) -> None:  # noqa: F811
    squad = [
        player("A", "BUF", 12.0, "Out"),
        player("C", "BUF", 10.0, "Out"),
        player("B", "MIA", 8.0),
        player("D", "MIA", 6.0),
    ]
    world = world_with(store, squad, ["A", "C"])
    world.run_to(minutes(60))
    assert len(world.sent) == 1
    assert "Player A is out" in world.bodies[0]
    assert "Player C is out" in world.bodies[0]
    world.reads["1"] = Read(week(squad, ["B", "C"]))  # replaced A only
    world.run_to(SUNDAY)
    assert titles(world)[1] == "Reminder: lineup by 1:00 PM ET @25"
    assert "Player A" not in world.bodies[1]
    assert world.bodies[1].startswith("Player C is out. Start Player D")


def squad_with_swap(gain: float) -> list[LivePlayer]:
    return [
        player("A", "BUF", 12.0, "Out"),
        player("B", "MIA", 8.4),
        player("C", "BUF", 2.0),
        player("D", "MIA", 2.0 + gain),
    ]


def test_a_swap_is_told_after_an_out_alert_once(store: PushStore) -> None:  # noqa: F811
    world = World(store, both_sunday(), minutes(90))
    world.watch("1", Read(week(squad_with_swap(3.0), ["A", "C"])))
    world.run_to(minutes(50))
    assert len(world.sent) == 1
    assert "is out" in world.bodies[0]
    world.run_to(SUNDAY)
    assert titles(world) == [
        "Fix your lineup by 1:00 PM ET @80",
        "Fix your lineup by 1:00 PM ET @45",
    ]
    assert world.bodies[1] == "Start Player D over Player C (+3.0)."


def test_a_swap_under_a_point_is_not_told_after_an_out_alert(store: PushStore) -> None:  # noqa: F811
    world = World(store, both_sunday(), minutes(90))
    world.watch("1", Read(week(squad_with_swap(0.99), ["A", "C"])))
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


def test_the_reminder_names_what_is_open_from_both_messages(store: PushStore) -> None:  # noqa: F811
    world = world_with(store, squad_with_swap(3.0), ["A", "C"])
    world.run_to(SUNDAY)
    assert titles(world) == [
        "Fix your lineup by 1:00 PM ET @80",
        "Fix your lineup by 1:00 PM ET @45",
        "Reminder: lineup by 1:00 PM ET @25",
    ]
    assert world.bodies[2] == f"{OUT}\nStart Player D over Player C (+3.0)."


def test_swaps_alone_in_a_reminder_must_be_worth_a_point(store: PushStore) -> None:  # noqa: F811
    world = world_with(store, squad_with_swap(3.0), ["A", "C"])
    world.run_to(minutes(40))
    world.reads["1"] = Read(week(squad_with_swap(3.0), ["B", "C"]))  # fixed the hole
    world.reads["1"] = Read(week(squad_with_swap(0.5), ["B", "C"]))  # swap now worth 0.5
    world.run_to(SUNDAY)
    assert len(world.sent) == 2


def test_a_first_alert_at_20_minutes_gets_no_reminder(store: PushStore) -> None:  # noqa: F811
    world = world_with(store, fine(), ["A"])
    world.run_to(minutes(25))
    world.reads["1"] = Read(week(a_out(), ["A"]))
    world.run_to(SUNDAY)
    assert titles(world) == ["Fix your lineup by 1:00 PM ET @20"]


def test_a_reminder_comes_when_the_last_alert_is_15_minutes_old(store: PushStore) -> None:  # noqa: F811
    world = world_with(store, fine(), ["A"])
    world.run_to(minutes(35))
    world.reads["1"] = Read(week(a_out(), ["A"]))
    world.run_to(SUNDAY)
    assert titles(world) == [
        "Fix your lineup by 1:00 PM ET @30",
        "Reminder: lineup by 1:00 PM ET @15",
    ]


def test_no_replacement_on_the_bench_means_no_reminder(store: PushStore) -> None:  # noqa: F811
    world = world_with(store, [player("A", "BUF", 12.0, "Out")], ["A"])
    world.run_to(SUNDAY)
    assert len(world.sent) == 1
    assert "No one on your bench can fill in" in world.bodies[0]


def test_an_espn_read_without_a_time_gets_no_reminder(store: PushStore) -> None:  # noqa: F811
    world = World(store, both_sunday(), minutes(90))
    world.reminders = None
    world.restart()
    world.reads["1"] = Read(week(a_out(), ["A"]))
    store.add(1, device("phone1"))
    store.watch(1, League("espn", "1", "someone"))
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


def espn_world(store: PushStore, first: float) -> World:  # noqa: F811
    """An ESPN league whose starter A is out, first told ``first`` minutes before kickoff."""
    world = World(store, both_sunday(), minutes(first))
    world.reminders = None
    world.restart()
    world.reads["1"] = Read(week(a_out(), ["A"]))
    store.add(1, device("phone1"))
    store.watch(1, League("espn", "1", "someone"))
    world.run_to(minutes(first))
    assert titles(world) == [f"Fix your lineup by 1:00 PM ET @{int(first)}"]
    return world


def espn_read(starters: list[str], read_minutes_before: float) -> Read:
    return Read(week(a_out(), starters), read_at=minutes(read_minutes_before))


def test_an_espn_read_after_the_alert_showing_the_change_not_made_gets_a_reminder(
    store: PushStore,  # noqa: F811
) -> None:
    world = espn_world(store, 80)
    world.reads["1"] = espn_read(["A"], 30)  # read 30 minutes before kickoff, still A
    world.run_to(SUNDAY)
    assert titles(world) == [
        "Fix your lineup by 1:00 PM ET @80",
        "Reminder: lineup by 1:00 PM ET @25",
    ]
    assert world.bodies[1] == OUT


def test_an_espn_read_after_the_alert_showing_the_change_made_gets_none(
    store: PushStore,  # noqa: F811
) -> None:
    world = espn_world(store, 80)
    world.reads["1"] = espn_read(["B"], 30)  # he started B
    world.run_to(SUNDAY)
    assert titles(world) == ["Fix your lineup by 1:00 PM ET @80"]


def test_an_espn_read_from_before_the_alert_gets_no_reminder(store: PushStore) -> None:  # noqa: F811
    world = espn_world(store, 40)
    # 41 minutes before kickoff: 1 minute before the alert and 16 minutes old at the check
    world.reads["1"] = espn_read(["A"], 41)
    world.run_to(SUNDAY)
    assert titles(world) == ["Fix your lineup by 1:00 PM ET @40"]


@pytest.mark.parametrize(("age", "reminded"), [(20.0, True), (21.0, False)])
def test_an_espn_read_at_most_20_minutes_old_counts(
    store: PushStore,  # noqa: F811
    age: float,
    reminded: bool,
) -> None:
    world = espn_world(store, 80)
    world.reads["1"] = espn_read(["A"], 25 + age)  # age at the check 25 minutes before kickoff
    world.run_to(SUNDAY)
    assert (len(world.sent) == 2) is reminded


def test_a_restart_between_the_alert_and_the_reminder_and_after_it(store: PushStore) -> None:  # noqa: F811
    world = world_with(store, a_out(), ["A"])
    world.run_to(minutes(40))
    world.restart()
    world.run_to(minutes(25))
    assert len(world.sent) == 2
    world.restart()
    world.run_to(SUNDAY)
    assert len(world.sent) == 2


def test_sleeper_unreadable_in_the_window_sends_no_reminder_and_no_error(
    store: PushStore,  # noqa: F811
) -> None:
    world = world_with(store, a_out(), ["A"])
    world.run_to(minutes(30))
    world.reads["1"] = Read(failed=True)
    world.run_to(SUNDAY)
    assert len(world.sent) == 1


def test_a_reminder_that_reached_no_phone_is_tried_again(store: PushStore) -> None:  # noqa: F811
    from ontheclock.alerts_push.webpush import Delivery

    world = world_with(store, a_out(), ["A"])
    world.run_to(minutes(30))
    world.outcome = Delivery.FAILED
    world.run_to(minutes(20))
    assert len(world.sent) == 1
    world.outcome = Delivery.SENT
    world.run_to(SUNDAY)
    assert titles(world) == [
        "Fix your lineup by 1:00 PM ET @80",
        "Reminder: lineup by 1:00 PM ET @15",
    ]


def test_two_leagues_share_one_reminder(store: PushStore) -> None:  # noqa: F811
    world = world_with(store, a_out(), ["A"])
    world.watch("2", Read(week(a_out(), ["A"])))
    world.run_to(SUNDAY)
    assert titles(world) == [
        "Fix your lineup by 1:00 PM ET @80",
        "Reminder: lineup by 1:00 PM ET @25",
    ]


def test_a_new_starter_out_and_the_reminder_share_one_message(store: PushStore) -> None:  # noqa: F811
    squad = [
        player("A", "BUF", 12.0, "Out"),
        player("C", "BUF", 10.0),
        player("B", "MIA", 8.0),
        player("D", "MIA", 6.0),
    ]
    world = world_with(store, squad, ["A", "C"])
    world.run_to(minutes(30))
    news = [replace(p, injury="Out") if p.player_id == "C" else p for p in squad]
    world.reads["1"] = Read(week(news, ["A", "C"]))
    world.run_to(SUNDAY)
    assert titles(world) == [
        "Fix your lineup by 1:00 PM ET @80",
        "Fix your lineup by 1:00 PM ET @25",
    ]
    assert "Player C is out" in world.bodies[1]
    assert "Player A is out" in world.bodies[1]


def test_a_swap_over_two_kickoffs_gets_one_alert_and_at_most_one_reminder(
    store: PushStore,  # noqa: F811
) -> None:
    first, second = at("2027-10-03", "16:05"), at("2027-10-03", "16:25")
    world = World(store, slate(BUF=first, MIA=second), first - timedelta(minutes=90))
    world.reminders = None
    world.restart()
    world.watch("1", Read(week([player("A", "BUF", 4.0), player("B", "MIA", 9.0)], ["A"])))
    world.run_to(second)
    assert world.bodies.count("Start Player B over Player A (+5.0).") == 2
    assert titles(world) == [
        "Fix your lineup by 4:05 PM ET @45",
        "Reminder: lineup by 4:05 PM ET @25",
    ]


def test_a_record_from_before_loads_and_gets_no_reminder(store: PushStore) -> None:  # noqa: F811
    league = League("sleeper", "1", "someone")
    store.add(1, device("p"))
    store.watch(1, league)
    tag = store._league_key(league.platform, league.league_id)
    at_ = SUNDAY.timestamp()
    old = json.dumps({"count": 1, "out": ["A"], "checked": True}).encode()
    with store._writing() as db:
        db.execute(
            "INSERT OR REPLACE INTO sent VALUES (?, ?, ?, ?)",
            (1, tag, at_, store._key.seal_bytes(old, store._told_context(1, tag, at_))),
        )
    told = store.told(1, league, at_)
    assert told == Told(1, frozenset({"A"}), True)
    found = week(a_out(), ["A"])
    args = (found, advise(found), both_sunday().kickoffs, SUNDAY, 20.0, told)
    assert alert_for(*args, remind=True) is None  # no time of the last alert: no reminder


def test_the_time_and_the_reminder_survive_the_store(store: PushStore) -> None:  # noqa: F811
    league = League("sleeper", "1", "someone")
    store.add(1, device("p"))
    store.watch(1, league)
    told = Told(2, frozenset({"A", f"{SWAP}B>A"}), True, 1234.5, True)
    store.tell(1, league, SUNDAY.timestamp(), told)
    assert store.told(1, league, SUNDAY.timestamp()) == told


def scene(store: PushStore, a: str, b: str) -> World:  # noqa: F811
    """A starter out whose cover plays at another kickoff (a 4:05 and a 4:25 PM game)."""
    first, second = at("2027-10-03", "16:05"), at("2027-10-03", "16:25")
    kicks = {"BUF": first if a == "first" else second, "MIA": first if b == "first" else second}
    world = World(store, slate(**kicks), first - timedelta(minutes=90))
    world.reminders = None
    world.restart()
    world.watch("1", Read(week([player("A", "BUF", 12.0, "Out"), player("B", "MIA", 9.0)], ["A"])))
    world.run_to(second)
    return world


def test_a_starter_out_at_4_25_with_his_cover_at_4_05_is_not_sent_four_times(
    store: PushStore,  # noqa: F811
) -> None:
    world = scene(store, a="second", b="first")
    assert len(world.sent) <= 3
    # Told once with his hole; the cover isn't sent again as a swap, and the 4:25 reminder
    # names the 4:05 kickoff the change locks at.
    assert titles(world) == [
        "Fix your lineup by 4:25 PM ET @80",
        "Fix your lineup by 4:05 PM ET @45",
        "Reminder: lineup by 4:05 PM ET @25",
    ]
    assert world.bodies == [
        "Player A is out. Start Player B (+9.0).",
        "Start Player B over Player A (+9.0).",
        "Start Player B over Player A (+9.0).",
    ]


def test_a_starter_out_at_4_05_with_his_cover_at_4_25_says_it_once_per_kickoff(
    store: PushStore,  # noqa: F811
) -> None:
    world = scene(store, a="first", b="second")
    assert len(world.sent) <= 3
    assert titles(world) == [
        "Fix your lineup by 4:05 PM ET @80",
        "Reminder: lineup by 4:05 PM ET @25",
    ]
    assert not any("over Player A" in body for body in world.bodies)


def test_the_reminder_ends_at_10_minutes() -> None:
    found = week(a_out(), ["A"])
    told = Told(1, frozenset({"A"}), True, (SUNDAY - timedelta(minutes=80)).timestamp())
    args = (found, advise(found), both_sunday().kickoffs, SUNDAY)
    assert alert_for(*args, 10.0, told, remind=True) is not None
    assert alert_for(*args, 9.0, told, remind=True) is None
    assert alert_for(*args, 26.0, told, remind=True) is None


def test_a_swap_never_told_is_not_mixed_into_a_reminder() -> None:
    found = week(squad_with_swap(3.0), ["A", "C"])
    last = (SUNDAY - timedelta(minutes=80)).timestamp()
    told = Told(2, frozenset({"A", "Z"}), True, last)  # both alerts used up
    alert = alert_for(found, advise(found), both_sunday().kickoffs, SUNDAY, 20.0, told, remind=True)
    assert alert is not None
    assert alert.lines == ("Player A is out. Start Player B (+8.4).",)


def test_a_third_alert_only_for_a_late_out_and_no_reminder_for_one_never_told() -> None:
    squad = [
        player("A", "BUF", 12.0, "Out"),
        player("E", "BUF", 11.0, "Out"),
        player("B", "MIA", 8.4),
        player("F", "MIA", 7.0),
    ]
    found = week(squad, ["A", "E"])
    last = (SUNDAY - timedelta(minutes=80)).timestamp()
    told = Told(2, frozenset({"A", "Z"}), True, last)
    args = (found, advise(found), both_sunday().kickoffs, SUNDAY, 40.0, told)
    third = alert_for(*args, remind=True)  # E was ruled out after both alerts
    assert third is not None
    assert third.lines == ("Player E is out. Start Player F (+7.0).",)
    assert third.told.count == 3
    assert alert_for(*args[:5], third.told, remind=True) is None
    later = replace(told, count=3)  # the third has gone
    reminded = alert_for(*args[:4], 20.0, later, remind=True)
    assert reminded is not None
    assert reminded.lines == ("Player A is out. Start Player B (+8.4).",)


def test_swaps_are_told_once_for_a_kickoff() -> None:
    found = week(squad_with_swap(3.0), ["B", "C"])
    last = (SUNDAY - timedelta(minutes=50)).timestamp()
    told = Told(1, frozenset({f"{SWAP}X>Y"}), True, last)
    assert alert_for(found, advise(found), both_sunday().kickoffs, SUNDAY, 40.0, told) is None


def test_a_later_alert_keeps_the_reminder_used() -> None:
    squad = [
        player("A", "BUF", 12.0, "Out"),
        player("E", "BUF", 11.0, "Out"),
        player("B", "MIA", 8.4),
        player("F", "MIA", 7.0),
    ]
    found = week(squad, ["A", "E"])
    last = (SUNDAY - timedelta(minutes=80)).timestamp()
    told = Told(1, frozenset({"A"}), True, last, reminded=True)
    args = (found, advise(found), both_sunday().kickoffs, SUNDAY, 20.0)
    alert = alert_for(*args, told, remind=True)
    assert alert is not None
    assert alert.told.reminded
    assert alert_for(*args[:4], 15.0, alert.told, remind=True) is None


def test_a_hole_told_with_its_cover_is_remembered_as_a_cover() -> None:
    found = week(a_out(), ["A"])
    advice = advise(found)
    alert = alert_for(found, advice, both_sunday().kickoffs, SUNDAY, 80.0, Told())
    assert alert is not None
    assert fix_key(advice.holes[0].fix) in alert.told.out  # type: ignore[arg-type]


def test_two_leagues_one_reminded_and_one_new_read_as_a_kickoff(store: PushStore) -> None:  # noqa: F811
    world = world_with(store, a_out(), ["A"])
    world.watch("2", Read(week(fine(), ["A"])))
    world.run_to(minutes(30))
    world.reads["2"] = Read(week(a_out(), ["A"]))
    world.run_to(SUNDAY)
    # League 2's new alert and league 1's reminder share the 25-minute message.
    assert titles(world) == [
        "Fix your lineup by 1:00 PM ET @80",
        "Fix your lineup by 1:00 PM ET @25",
        "Reminder: lineup by 1:00 PM ET @10",
    ]


def test_a_hole_nobody_can_fill_gets_no_reminder_and_no_error(
    store: PushStore,  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    world = world_with(store, [player("A", "BUF", 12.0, "Out")], ["A"])
    with caplog.at_level(logging.WARNING):
        world.run_to(SUNDAY)
    assert titles(world) == ["Check your lineup by 1:00 PM ET @80"]
    assert caplog.records == []


@pytest.mark.parametrize(("gain", "reminded"), [(0.99, False), (1.0, True)])
def test_a_swap_told_earlier_is_reminded_only_while_it_is_worth_a_point(
    store: PushStore,  # noqa: F811
    gain: float,
    reminded: bool,
) -> None:
    world = world_with(store, swap_squad(3.0), ["A"])
    world.run_to(minutes(40))
    assert titles(world) == ["Fix your lineup by 1:00 PM ET @45"]
    world.reads["1"] = Read(week(swap_squad(gain), ["A"]))
    world.run_to(SUNDAY)
    assert (len(world.sent) == 2) is reminded
    if reminded:
        assert world.sent[1]["title"] == "Reminder: lineup by 1:00 PM ET @25"
        assert world.bodies[1] == "Start Player B over Player A (+1.0)."


def swap_squad(gain: float) -> list[LivePlayer]:
    return [player("A", "BUF", 10.0), player("B", "MIA", 10.0 + gain)]


def test_a_swap_between_two_kickoffs_is_reminded_once_before_the_earlier_one(
    store: PushStore,  # noqa: F811
) -> None:
    first, second = at("2027-10-03", "16:05"), at("2027-10-03", "16:25")
    world = World(store, slate(BUF=first, MIA=second), first - timedelta(minutes=90))
    world.reminders = None
    world.restart()
    world.watch("1", Read(week([player("A", "BUF", 4.0), player("B", "MIA", 9.0)], ["A"])))
    world.run_to(first - timedelta(minutes=26))
    assert titles(world) == ["Fix your lineup by 4:05 PM ET @45"]
    world.run_to(first - timedelta(minutes=25))
    assert titles(world) == [
        "Fix your lineup by 4:05 PM ET @45",
        "Reminder: lineup by 4:05 PM ET @25",
    ]
    world.run_to(second)
    assert len(world.sent) == 2


def test_a_swap_that_is_a_holes_own_cover_is_not_listed_twice_in_a_reminder() -> None:
    found = week(a_out(), ["A"])
    advice = advise(found)
    cover = advice.holes[0].fix
    assert cover is not None
    both = replace(advice, changes=(cover,))
    last = (SUNDAY - timedelta(minutes=80)).timestamp()
    told = Told(1, frozenset({"A", f"{SWAP}{cover.start}>{cover.sit}"}), True, last)
    alert = alert_for(
        found, both, both_sunday().kickoffs, SUNDAY, 20.0, told, frozenset(), remind=True
    )
    assert alert is not None
    assert alert.lines == ("Player A is out. Start Player B (+8.4).",)


def _two_kickoffs() -> tuple[LineupWeek, Mapping[str, datetime], datetime]:
    late = at("2027-10-03", "16:25")
    squad = [
        player("A", "BUF", 4.0),
        player("B", "BUF", 4.5),
        player("C", "MIA", 3.0),
        player("D", "MIA", 6.0),
    ]
    return week(squad, ["A", "C"]), slate(BUF=SUNDAY, MIA=late).kickoffs, late


@pytest.mark.parametrize(("points", "reminded"), [(0.3, False), (1.0, True)])
def test_a_reminder_for_swaps_alone_needs_a_point_at_that_kickoff(
    points: float, reminded: bool
) -> None:
    found, kickoffs, _ = _two_kickoffs()
    # Another kickoff's 3-point swap keeps the tab's list non-empty; it doesn't count here.
    changes = (Swap("B", "A", points, None, ()), Swap("D", "C", 3.0, None, ()))
    advice = replace(advise(found), holes=(), changes=changes)
    last = (SUNDAY - timedelta(minutes=80)).timestamp()
    told = Told(1, frozenset({f"{SWAP}B>A"}), True, last)
    alert = alert_for(found, advice, kickoffs, SUNDAY, 20.0, told, remind=True)
    assert (alert is not None) is reminded


def test_a_swap_that_locks_at_an_earlier_kickoff_is_not_reminded_at_the_later_one() -> None:
    found, kickoffs, late = _two_kickoffs()
    changes = (Swap("D", "A", 3.0, None, ()),)  # A plays at the first kickoff, D at the later
    advice = replace(advise(found), holes=(), changes=changes)
    last = (late - timedelta(minutes=80)).timestamp()
    told = Told(1, frozenset({f"{SWAP}D>A"}), True, last)
    assert alert_for(found, advice, kickoffs, late, 20.0, told, remind=True) is None


@pytest.mark.parametrize(
    ("injury", "bench", "sent"),
    [
        ("Out", 8.4, True),
        ("IR", 8.4, True),
        ("Out", None, False),  # nobody to start instead
        ("Doubtful", 8.4, False),
    ],
)
def test_after_two_alerts_only_a_replaceable_late_out_is_told(
    injury: str, bench: float | None, sent: bool
) -> None:
    squad = [player("A", "BUF", 12.0, injury)]
    if bench is not None:
        squad.append(player("B", "MIA", bench))
    found = week(squad, ["A"])
    last = (SUNDAY - timedelta(minutes=80)).timestamp()
    told = Told(2, frozenset({"Z"}), True, last)
    alert = alert_for(found, advise(found), both_sunday().kickoffs, SUNDAY, 40.0, told)
    assert (alert is not None) is sent


def test_two_late_outs_share_the_third_message_and_a_late_bye_stays_quiet() -> None:
    squad = [
        player("A", "BUF", 12.0, "Out"),
        player("E", "BUF", 11.0, "IR"),
        player("B", "MIA", 8.4),
        player("F", "MIA", 7.0),
    ]
    last = (SUNDAY - timedelta(minutes=80)).timestamp()
    told = Told(2, frozenset({"Z"}), True, last)
    found = week(squad, ["A", "E"])
    both = alert_for(found, advise(found), both_sunday().kickoffs, SUNDAY, 40.0, told)
    assert both is not None
    assert len(both.lines) == 2
    assert both.told.count == 3
    squad = [replace(player("A", "BUF", 0.0), bye_week=4), player("B", "MIA", 8.4)]
    found = week(squad, ["A"])
    assert alert_for(found, advise(found), both_sunday().kickoffs, SUNDAY, 40.0, told) is None


def test_a_reminder_replaces_the_message_it_repeats(store: PushStore) -> None:  # noqa: F811
    world = world_with(store, a_out(), ["A"])
    world.run_to(SUNDAY)
    first, reminder = world.sent
    assert first["thread"] == reminder["thread"]
    assert first["thread"].startswith(f"kickoff-{int(SUNDAY.timestamp())}-")
    assert first["tag"] != reminder["tag"]
    assert "replaces" not in first
    assert reminder["replaces"] is True
    assert first["until"] == reminder["until"] == int(SUNDAY.timestamp())


def test_other_leagues_never_share_a_thread(store: PushStore) -> None:  # noqa: F811
    one = World(store, both_sunday(), minutes(80))
    one.watch("1", Read(week(a_out(), ["A"])))
    one.run_to(minutes(75))
    one.watch("2", Read(week(a_out(), ["A"])))
    one.run_to(minutes(65))
    alone, other = one.sent[0]["thread"], one.sent[1]["thread"]
    assert alone != other
