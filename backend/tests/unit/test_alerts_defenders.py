"""Sleeper and Yahoo alerts for a defender who can't play, and an empty defender spot
(issue #1688). Clock-driven: nothing really waits."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import timedelta

import pytest

from ontheclock.alerts_push.decide import alert_for, saturday_lines
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import League, PushStore, Told
from ontheclock.domain.enums import RosterSlot
from ontheclock.lineups.advice import advise
from ontheclock.lineups.league import EMPTY, LineupWeek
from ontheclock.waivers.defenders import Defender
from ontheclock.waivers.replay import lineup_seats
from tests.unit.test_alerts_loop import (
    SUNDAY,
    THURSDAY,
    World,
    device,
    player,
    slate,
    store,  # noqa: F401 - the fixture
    week,
)

SATURDAY = SUNDAY - timedelta(hours=17)
KICKOFFS = {"BUF": SUNDAY, "PIT": SUNDAY, "CLE": SUNDAY}
WATT = Defender("T.J. Watt", "LB", "PIT", "Out")
SINGLETON = Defender("Alex Singleton", "ILB", "CLE", None)


def idp(
    set_to: str = "d1",
    bench: Mapping[str, Defender] | None = None,
    who: Defender = WATT,
) -> LineupWeek:
    """One rated starter and one LB seat holding ``set_to``."""
    bench = {"d2": SINGLETON} if bench is None else bench
    made = week([player("A", "BUF", 12.0)], ["A"])
    defenders = {"d1": who, **bench}
    return replace(
        made,
        seats=lineup_seats([RosterSlot.RB, RosterSlot.LB]),
        mine=replace(made.mine, active=("A", *defenders), starters=("A", set_to)),
        defenders=defenders,
    )


def told_at(found: LineupWeek, minutes: float = 40, told: Told | None = None) -> list[str]:
    alert = alert_for(found, advise(found), KICKOFFS, SUNDAY, minutes, told or Told(), site="Yahoo")
    return [] if alert is None else list(alert.lines)


@pytest.mark.parametrize(
    ("who", "line"),
    [
        (WATT, "T.J. Watt is out."),
        (replace(WATT, injury="IR"), "T.J. Watt is on IR."),
        (replace(WATT, injury=None, bye_week=4), "T.J. Watt is on a bye."),
    ],
)
def test_a_defender_who_cant_play_is_told_with_who_could(who: Defender, line: str) -> None:
    said = f"{line} On your bench: Alex Singleton (ILB)."
    assert told_at(idp(who=who)) == [said]
    assert saturday_lines(idp(who=who), advise(idp(who=who)), KICKOFFS) == [said]


@pytest.mark.parametrize(
    "bench",
    [
        {},
        {"d2": replace(SINGLETON, injury="Out")},
        {"d2": replace(SINGLETON, position="CB")},  # doesn't fit a LB spot
        {"d2": replace(SINGLETON, team="SEA")},  # no game still ahead
    ],
)
def test_with_nobody_to_put_in_it_says_where_to_get_one(bench: dict[str, Defender]) -> None:
    assert told_at(idp(EMPTY, bench)) == ["Your LB spot is empty. Pick up a defender on Yahoo."]


def test_two_bench_defenders_at_most_and_each_player_once() -> None:
    bench = {f"d{n}": replace(SINGLETON, name=f"Backer {n}") for n in (2, 3, 4)}
    lines = told_at(idp(bench=bench))
    assert lines == ["T.J. Watt is out. On your bench: Backer 2 (ILB), Backer 3 (ILB)."]
    assert told_at(idp(bench=bench), 20, Told(1, frozenset({"d1"}), True)) == []


@pytest.mark.parametrize("injury", [None, "Questionable"])
def test_a_defender_who_may_play_is_not_told(injury: str | None) -> None:
    assert told_at(idp(who=replace(WATT, injury=injury))) == []


def test_without_the_defenders_read_only_an_empty_spot_is_said() -> None:
    unread = replace(idp(), defenders={})
    assert told_at(unread) == []
    empty = replace(idp(EMPTY), defenders={})
    assert told_at(empty) == ["Your LB spot is empty."]


def test_a_defender_playing_thursday_is_told_at_his_own_kickoff() -> None:
    found = idp(who=replace(WATT, team="NYG"))
    kickoffs = {**KICKOFFS, "NYG": THURSDAY}
    own = alert_for(found, advise(found), kickoffs, THURSDAY, 40, Told())
    assert own is not None
    assert own.lines[0].startswith("T.J. Watt is out.")
    assert alert_for(found, advise(found), kickoffs, SUNDAY, 40, Told()) is None


@pytest.mark.parametrize("platform", ["sleeper", "yahoo"])
def test_one_round_of_alerts_says_it_saturday_and_once_at_kickoff(
    store: PushStore,  # noqa: F811
    platform: str,
) -> None:
    world = World(store, slate(**KICKOFFS), SATURDAY - timedelta(minutes=30))

    async def read(*_: object) -> Read:
        return Read(idp(EMPTY, {}))

    world.loop.readers = {platform: read}
    world.loop.saturday_readers = {"yahoo": read}
    store.add(1, device("phone1"))
    store.watch(1, League(platform, "1", "u"))
    world.run_to(SATURDAY + timedelta(hours=1))
    site = platform.capitalize()
    line = f"Your LB spot is empty. Pick up a defender on {site}."
    assert world.bodies == [line]
    world.run_to(SUNDAY)
    assert world.bodies == [line, line]
