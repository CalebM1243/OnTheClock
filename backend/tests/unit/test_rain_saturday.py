"""The Saturday evening message follows the same rain rule as the Lineup tab and Sunday's
alerts (issue #908): the two messages can't tell a person opposite things."""

from __future__ import annotations

import re
from datetime import UTC, timedelta

from ontheclock.adapters.hrrr import Hrrr
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import PushStore
from ontheclock.domain.enums import RosterSlot
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.rain import PLACES
from ontheclock.waivers.matchup import Slate, Venue
from ontheclock.waivers.replay import lineup_seats
from tests.hrrr_helpers import Archive
from tests.unit.test_alerts_loop import (
    SUNDAY,
    World,
    at,
    player,
    store,  # noqa: F401 - the fixture
    week,
)

CHICAGO = Venue("CHI98", "Soldier Field", "outdoors", "Home")
SATURDAY = at("2027-10-02", "20:00")
NIGHT = at("2027-10-03", "20:20")


def receivers(a: float, a_team: str, b: float, b_team: str, *, number: int = 4) -> LineupWeek:
    """A is set, B on the bench, both wide receivers."""
    base = week(
        [player("A", a_team, a, position="WR"), player("B", b_team, b, position="WR")], ["A"]
    )
    seats = lineup_seats([RosterSlot.WR])
    assert base.week == number
    return LineupWeek(**{**base.__dict__, "seats": seats})


def archive(mm: float = 0.25) -> Archive:
    found = Archive({"CHI98": mm}, {"CHI98": 40.0})
    start = (SATURDAY - timedelta(hours=14)).astimezone(UTC).replace(minute=0)
    for hour in range(40):
        found.has(start + timedelta(hours=hour), 48)
    return found


def raining(world: World, found: Archive | None = None) -> Archive:
    found = found or archive()
    world.rain = Hrrr(
        PLACES,
        found.get,
        clock=lambda: world.now.astimezone(UTC),
        monotonic=lambda: world.now.timestamp(),
    )
    world.loop = world.restart()
    return found


def play(store: PushStore, read: LineupWeek, **setup: object) -> World:  # noqa: F811
    slate = Slate(2027, 4, {"CHI": SUNDAY, "MIA": SUNDAY, "DEN": NIGHT}, {"CHI": CHICAGO})
    world = World(store, slate, SATURDAY - timedelta(minutes=30))
    if setup.get("rain", True):
        raining(world)
    world.watch("1", Read(read))
    world.run_to(SUNDAY)
    return world


def test_a_swap_the_rain_takes_away_is_not_sent_saturday_or_sunday(store: PushStore) -> None:  # noqa: F811
    world = play(store, receivers(22.9, "MIA", 24.0, "CHI"))
    assert world.bodies == []


def test_a_swap_the_rain_makes_goes_out_on_saturday_already(store: PushStore) -> None:  # noqa: F811
    world = play(store, receivers(20.0, "CHI", 19.9, "MIA"))
    assert world.sent[0]["title"] == "Fix your Sunday lineup"
    assert world.bodies[0] == "Start Player B over Player A (+1.9). Rain forecast in Chicago."
    assert set(world.bodies) == {world.bodies[0]}  # Sunday's alert says the same thing


def test_with_the_rule_off_the_message_is_what_it_was(store: PushStore) -> None:  # noqa: F811
    world = play(store, receivers(22.9, "MIA", 24.0, "CHI"), rain=False)
    assert world.bodies[0] == "Start Player B over Player A (+1.1)."


def test_a_forecast_that_is_down_leaves_the_message_as_it_was(store: PushStore) -> None:  # noqa: F811
    slate = Slate(2027, 4, {"CHI": SUNDAY, "MIA": SUNDAY}, {"CHI": CHICAGO})
    world = World(store, slate, SATURDAY - timedelta(minutes=30))
    down = archive()
    down.fail = True
    raining(world, down)
    world.watch("1", Read(receivers(22.9, "MIA", 24.0, "CHI")))
    world.run_to(SATURDAY + timedelta(hours=2))
    assert world.bodies == ["Start Player B over Player A (+1.1)."]


def test_a_game_more_than_a_day_away_is_not_touched(store: PushStore) -> None:  # noqa: F811
    far = at("2027-10-04", "20:15")  # Monday night: beyond 24 hours of Saturday 8 PM
    slate = Slate(2027, 4, {"CHI": far, "MIA": SUNDAY}, {"CHI": CHICAGO})
    world = World(store, slate, SATURDAY - timedelta(minutes=30))
    raining(world)
    world.watch("1", Read(receivers(22.9, "MIA", 24.0, "CHI")))
    world.run_to(SATURDAY + timedelta(hours=2))
    assert world.bodies == ["Start Player B over Player A (+1.1)."]


def test_several_leagues_in_one_check_make_one_forecast_read(store: PushStore) -> None:  # noqa: F811
    slate = Slate(2027, 4, {"CHI": SUNDAY, "MIA": SUNDAY}, {"CHI": CHICAGO})
    world = World(store, slate, SATURDAY - timedelta(minutes=30))
    found = raining(world)
    for league in ("1", "2", "3"):
        world.watch(league, Read(receivers(20.0, "CHI", 19.9, "MIA")))
    world.run_to(SATURDAY + timedelta(minutes=10))
    fields = {u for u, span in found.calls if span is not None and "wrfsfcf" in u}
    assert world.rain.reads == 1
    assert fields


def test_the_saturday_message_and_the_kickoff_alert_give_the_same_number(
    store: PushStore,  # noqa: F811
) -> None:
    world = play(store, receivers(20.0, "CHI", 19.9, "MIA"))
    saturday = [s for s in world.sent if s["title"] == "Fix your Sunday lineup"]
    kickoff = [s for s in world.sent if s["title"] != "Fix your Sunday lineup"]
    assert saturday
    assert kickoff
    number = re.compile(r"\(\+\d+\.\d\)")
    assert number.findall(saturday[0]["body"]) == number.findall(kickoff[0]["body"]) == ["(+1.9)"]
