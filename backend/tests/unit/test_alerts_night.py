"""The Saturday and waiver messages are timed in Eastern; where that is the middle of the
night they go at 9 PM the evening before (issue #1649)."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from ontheclock.alerts_push.evening import is_due, tonight
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.names import A_PLAYER, player_name
from ontheclock.alerts_push.night import waking
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.sunday import saturday_look
from ontheclock.waivers.addable import Add
from ontheclock.waivers.matchup import EASTERN
from tests.unit.test_alerts_loop import a_out, at, slate, store, week  # noqa: F401 - store is a fixture
from tests.unit.test_alerts_sunday import Sunday, tab

SATURDAY, TUESDAY = "2027-10-02", "2027-10-05"
EARLY = at("2027-10-03", "13:00")
ZONES = ["America/Chicago", "Pacific/Honolulu", "Europe/London", "Europe/Berlin",
         "Australia/Sydney", "Asia/Kolkata", ""]  # fmt: skip
EVERY_QUARTER = [timedelta(minutes=15 * n) for n in range(-4 * 48, 4 * 24)]


def times_open(day: str, check: object, zone: str) -> list[datetime]:
    start = at(day, "20:00")
    return [start + step for step in EVERY_QUARTER if check(start + step, zone)]  # type: ignore[operator]


@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize(("day", "kind"), [(SATURDAY, "saturday"), (TUESDAY, "evening")])
def test_one_half_hour_that_is_never_in_the_night(zone: str, day: str, kind: str) -> None:
    games = slate(BUF=at("2027-10-03", "13:00"))

    def check(now: datetime, z: str) -> bool:
        if kind == "saturday":
            return saturday_look(games, now, z) is not None
        return tonight(now, z) == at(day, "20:30")

    found = times_open(day, check, zone)
    assert len(found) == 3  # 8:00, 8:15 and 8:30, or the same half hour earlier
    here = ZoneInfo(zone) if zone else EASTERN
    assert all(8 <= t.astimezone(here).hour < 22 for t in found)


def test_europe_gets_it_the_evening_before_and_the_run_is_still_tonights() -> None:
    nine = datetime(2027, 10, 5, 21, 0, tzinfo=ZoneInfo("Europe/Berlin"))
    run = at("2027-10-06", "03:00")
    assert tonight(nine, "Europe/Berlin") == at(TUESDAY, "20:30")
    assert is_due(nine, run, "Europe/Berlin")
    assert not is_due(nine, run)


@pytest.mark.parametrize("zone", ["America/Chicago", "Pacific/Honolulu", "Nowhere/At_All", ""])
def test_a_waking_window_stays(zone: str) -> None:
    window = at(SATURDAY, "20:00"), at(SATURDAY, "20:30")
    assert waking(*window, zone) == window


def test_a_defense_is_written_as_the_app_writes_it() -> None:
    move = tab(Add.NOW).moves[0]
    patriots = move.add.model_copy(update={"name": "New England Patriots", "position": "DEF"})
    assert player_name(patriots) == "Patriots D/ST"
    assert player_name(patriots.model_copy(update={"name": "Patriots D/ST"})) == "Patriots D/ST"
    assert player_name(move.add) == move.add.name


def test_a_person_in_berlin_gets_the_saturday_message_once_at_9_pm(store: PushStore) -> None:  # noqa: F811
    world = Sunday(store, slate(BUF=EARLY), at(SATURDAY, "08:00"))
    world.watch("1", Read(week(a_out(), ["A"])))
    store.watch(1, League("sleeper", "1", "someone", zone="Europe/Berlin"))
    sent: list[datetime] = []
    while world.now < at("2027-10-03", "06:00"):
        before = len(world.bodies)
        world.run_to(world.now)
        sent += [world.now] * (len(world.bodies) - before)
    assert len(sent) == 1
    local = sent[0].astimezone(ZoneInfo("Europe/Berlin"))
    assert (local.weekday(), local.hour) == (5, 21)


@pytest.mark.parametrize("sent", ["", " ", "-16005"])
def test_a_defense_nobody_named_is_not_called_by_its_number(sent: str) -> None:
    assert player_name(SimpleNamespace(name=sent, position="DEF")) == A_PLAYER
