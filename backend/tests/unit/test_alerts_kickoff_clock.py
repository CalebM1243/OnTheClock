"""The kickoff alert names the time, not the minutes left (issue #1005): a message held by
the push service for a phone with no signal arrives late, and "in 65 min" would be wrong."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

from ontheclock.alerts_push.loop import Read, kickoff_clock
from ontheclock.alerts_push.store import League, PushStore
from tests.unit.test_alerts_loop import (
    SUNDAY,
    World,
    a_out,
    at,
    both_sunday,
    player,
    slate,
    store,  # noqa: F401 - the fixture
    week,
)


def test_eastern_and_central() -> None:
    noon_ct = datetime(2027, 10, 3, 17, 0, tzinfo=UTC)  # 12:00 PM CDT
    assert kickoff_clock(noon_ct, "America/Chicago") == "12:00 PM"
    assert kickoff_clock(noon_ct, "America/New_York") == "1:00 PM"


def test_no_zone_or_an_unknown_zone_is_eastern_with_a_label() -> None:
    k = datetime(2027, 10, 3, 17, 0, tzinfo=UTC)
    assert kickoff_clock(k, "") == "1:00 PM ET"
    assert kickoff_clock(k, "Not/AZone") == "1:00 PM ET"


def test_a_late_window_kickoff_and_midnight_and_noon() -> None:
    assert kickoff_clock(at("2027-10-03", "15:05"), "America/New_York") == "3:05 PM"
    assert kickoff_clock(at("2027-10-03", "00:05"), "America/New_York") == "12:05 AM"
    assert kickoff_clock(at("2027-10-03", "12:00"), "America/New_York") == "12:00 PM"


def test_the_day_the_clocks_change_uses_the_zone_rules_of_that_day() -> None:
    # 2027-11-07, 1:00 PM Eastern is 18:00 UTC (EST); 1:00 PM on 10-03 is 17:00 UTC (EDT).
    assert kickoff_clock(datetime(2027, 11, 7, 18, 0, tzinfo=UTC), "America/New_York") == "1:00 PM"
    assert kickoff_clock(datetime(2027, 11, 7, 18, 0, tzinfo=UTC), "America/Chicago") == "12:00 PM"
    # The hour that happens twice: 1:30 AM EST, after the clocks went back.
    assert kickoff_clock(datetime(2027, 11, 7, 6, 30, tzinfo=UTC), "America/New_York") == "1:30 AM"


def test_the_title_and_body_hold_no_count_of_minutes(store: PushStore) -> None:  # noqa: F811
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=90))
    world.watch("1", Read(week(a_out(), ["A"])))
    world.run_to(SUNDAY)
    assert world.raw
    for payload in world.raw:  # the real messages, not the test-recorded titles
        message = json.loads(payload)
        assert not re.search(r"\d+ ?min", message["title"] + message["body"])
    assert json.loads(world.raw[0])["title"] == "Fix your lineup by 1:00 PM ET"


def test_a_league_zone_is_used(store: PushStore) -> None:  # noqa: F811
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=90))
    world.watch("1", Read(week(a_out(), ["A"])))
    store.watch(1, League("sleeper", "1", "someone", zone="America/Chicago"))
    world.run_to(SUNDAY)
    assert json.loads(world.raw[0])["title"] == "Fix your lineup by 12:00 PM"


def test_two_leagues_due_together_use_the_first_leagues_zone(store: PushStore) -> None:  # noqa: F811
    """One message for two leagues kept with other zones: the first league's (Central)."""
    world = World(store, slate(BUF=SUNDAY, MIA=SUNDAY), SUNDAY - timedelta(minutes=90))
    for league_id, zone in (("1", "America/Chicago"), ("2", "America/Los_Angeles")):
        squad = [player("A", "BUF", 12.0, "Out"), player("B", "BUF", 9.0)]
        world.watch(league_id, Read(week(squad, ["A"])))
        store.watch(1, League("sleeper", league_id, "someone", zone=zone))
    world.run_to(SUNDAY)
    assert len(world.raw) == 1
    assert json.loads(world.raw[0])["title"] == "Fix your lineup by 12:00 PM"
