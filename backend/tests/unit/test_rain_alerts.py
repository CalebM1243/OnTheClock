"""A rain swap goes out on the phone with its reason, the same as the tab shows it."""

from __future__ import annotations

from datetime import UTC, timedelta

from ontheclock.adapters.hrrr import Hrrr
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import PushStore
from ontheclock.lineups.rain import PLACES
from ontheclock.waivers.matchup import Slate, Venue
from tests.hrrr_helpers import Archive
from tests.unit.test_alerts_loop import (
    SUNDAY,
    World,
    player,
    store,  # noqa: F401 - the fixture
    week,
)

CHICAGO = Venue("CHI98", "Soldier Field", "outdoors", "Home")


def day() -> Slate:
    return Slate(2027, 4, {"CHI": SUNDAY, "MIA": SUNDAY}, {"CHI": CHICAGO})


def archive(mm: float) -> Archive:
    found = Archive({"CHI98": mm}, {"CHI98": 40.0})
    start = SUNDAY.astimezone(UTC) - timedelta(hours=12)
    for hour in range(14):
        found.has(start + timedelta(hours=hour), 18)
    return found


def play(store: PushStore, mm: float, on: bool = True) -> list[str]:  # noqa: F811
    world = World(store, day(), SUNDAY - timedelta(minutes=80))
    if on:
        found = archive(mm)
        world.rain = Hrrr(PLACES, found.get, clock=lambda: world.now.astimezone(UTC))
    world.loop = world.restart()
    squad = [player("A", "CHI", 12.0), player("B", "MIA", 12.5)]
    world.watch("1", Read(week(squad, ["A"])))
    world.run_to(SUNDAY)
    return world.bodies


def test_a_swap_that_only_the_rain_makes_names_the_city(store: PushStore) -> None:  # noqa: F811
    assert play(store, 0.25) == ["Start Player B over Player A (+1.1). Rain forecast in Chicago."]


def test_without_enough_rain_there_is_no_swap_to_send(store: PushStore) -> None:  # noqa: F811
    assert play(store, 0.225) == []


def test_with_the_rule_off_there_is_no_swap_to_send(store: PushStore) -> None:  # noqa: F811
    assert play(store, 0.25, on=False) == []


def test_a_forecast_that_is_down_sends_what_it_always_did(store: PushStore) -> None:  # noqa: F811
    world = World(store, day(), SUNDAY - timedelta(minutes=80))
    down = archive(0.25)
    down.fail = True
    world.rain = Hrrr(PLACES, down.get, clock=lambda: world.now.astimezone(UTC))
    world.loop = world.restart()
    world.watch("1", Read(week([player("A", "CHI", 12.0), player("B", "MIA", 12.5)], ["A"])))
    world.run_to(SUNDAY)
    assert world.bodies == []


def test_the_reason_names_the_city_once_when_both_men_play_there_and_for_the_man_to_start(
    store: PushStore,  # noqa: F811
) -> None:
    from ontheclock.alerts_push.decide import _Week
    from ontheclock.lineups.advice import Swap
    from ontheclock.lineups.rain import with_rain

    squad = [player("A", "CHI", 12.0), player("B", "CHI", 12.0), player("C", "MIA", 9.0)]
    base = with_rain(week(squad, ["A"]), {"CHI": "Chicago"})
    look = _Week(base, {})
    both = Swap("B", "A", 0.0, None, ())
    assert look.swap(both).endswith("Rain forecast in Chicago.")
    assert look.swap(both).count("Chicago") == 1
    start_only = Swap("B", "C", 3.0, None, ())
    assert look.swap(start_only).endswith("Rain forecast in Chicago.")
    dry = Swap("C", None, 3.0, None, ())
    assert "Rain" not in look.swap(dry)


def test_a_kicker_in_the_rain_gets_no_reason(store: PushStore) -> None:  # noqa: F811
    from ontheclock.alerts_push.decide import _Week
    from ontheclock.lineups.advice import Swap
    from ontheclock.lineups.rain import with_rain

    squad = [player("K", "CHI", 8.0, position="K"), player("L", "MIA", 6.0, position="K")]
    base = with_rain(week(squad, ["K"]), {"CHI": "Chicago"})
    assert base.rain_in == {}
    swap = Swap("L", "K", 1.5, None, ())
    assert "Rain" not in _Week(base, {}).swap(swap)


def test_the_alert_waits_longer_for_the_forecast_than_the_tab(store: PushStore) -> None:  # noqa: F811
    from ontheclock.adapters.hrrr import WAIT_SECONDS
    from ontheclock.alerts_push.loop import RAIN_WAIT_SECONDS

    assert RAIN_WAIT_SECONDS == 15.0
    assert WAIT_SECONDS < RAIN_WAIT_SECONDS
    world = World(store, day(), SUNDAY - timedelta(minutes=80))
    slow = archive(0.25)
    slow.delay = 0.1
    # The tab's wait would miss it; the alert's does not.
    world.rain = Hrrr(PLACES, slow.get, clock=lambda: world.now.astimezone(UTC), wait_seconds=0.001)
    world.loop = world.restart()
    world.watch("1", Read(week([player("A", "CHI", 12.0), player("B", "MIA", 12.5)], ["A"])))
    world.run_to(SUNDAY)
    assert world.bodies == ["Start Player B over Player A (+1.1). Rain forecast in Chicago."]
