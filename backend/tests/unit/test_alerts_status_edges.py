"""The edges of the "your player's status changed" message (issue #2431): the first minute
of the night, a new season, a league that couldn't be read for one check, the end of a
game and the length of the list."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.status_alerts import Hooks, StatusAlerts
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.sealing import DataKey
from ontheclock.waivers.live import LivePlayer
from tests.unit.test_alerts_loop import SUNDAY, World, at, player, slate
from tests.unit.test_alerts_status import WED, check, news, read, team, watch, world

FRIDAY_NOON = at("2027-10-01", "12:00")
"""A game on a day the check looks, over at 4:00 PM."""


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def look_at(made: World, when: datetime) -> None:
    made.now = when
    check(made)


def in_zone(store: PushStore, zone: str, start: datetime) -> World:
    """A person in ``zone``, their team looked at once at ``start``."""
    made = world(store, start)
    store.watch(1, League("sleeper", "1", "someone", kickoff=False, status=True, zone=zone))
    check(made)
    made.reads["1"] = read(team("Out"))
    return made


def test_ten_at_night_is_night_and_eight_is_morning(store: PushStore) -> None:
    made = world(store)
    check(made)
    made.reads["1"] = read(team("Out"))
    look_at(made, at("2027-09-29", "22:00"))
    look_at(made, at("2027-09-30", "07:55"))
    assert made.sent == []
    look_at(made, at("2027-09-30", "08:00"))
    assert len(made.sent) == 1


def test_the_night_is_the_persons_own_in_hawaii(store: PushStore) -> None:
    made = in_zone(store, "Pacific/Honolulu", at("2027-09-29", "15:00"))  # 9 AM there
    look_at(made, at("2027-09-30", "10:00"))  # 4 AM there
    assert made.sent == []
    look_at(made, at("2027-09-30", "14:00"))  # 8 AM there
    assert len(made.sent) == 1


def test_the_morning_after_the_clocks_change_is_still_at_eight(store: PushStore) -> None:
    """Auckland's clocks go forward early on Sunday 26 September 2027, Saturday here."""
    made = in_zone(store, "Pacific/Auckland", at("2027-09-24", "16:00"))  # 8 AM there
    look_at(made, at("2027-09-25", "14:55"))  # 7:55 AM there
    assert made.sent == []
    look_at(made, at("2027-09-25", "15:00"))  # 8:00 AM there
    assert len(made.sent) == 1


def test_a_new_season_starts_from_what_it_first_sees(store: PushStore) -> None:
    made = world(store)
    check(made)
    year = timedelta(weeks=52)
    made.schedule = replace(slate(BUF=SUNDAY + year, MIA=SUNDAY + year), season=2028)
    made.reads["1"] = read(team("Out"))
    look_at(made, WED + year)
    assert made.sent == []  # last season's "healthy" is not news this season
    made.reads["1"] = read(team("IR"))
    check(made)
    assert len(made.sent) == 1


def test_a_league_unread_for_one_check_keeps_its_players(store: PushStore) -> None:
    made = world(store)
    watch(made, "2")
    other = [player("C", "BUF", 9.0)]
    made.reads["2"] = read(other)
    check(made)
    made.reads["2"] = Read(failed=True)
    check(made)
    made.reads["2"] = read([player("C", "BUF", 9.0, "IR")])
    check(made)
    assert len(made.sent) == 1
    assert "Player C is on IR." in made.bodies[0]


def friday_game(store: PushStore) -> World:
    made = world(store, at("2027-10-01", "09:00"))
    made.schedule = slate(BUF=FRIDAY_NOON, MIA=SUNDAY)
    check(made)
    return made


def test_out_at_the_end_of_the_game_is_about_that_game(store: PushStore) -> None:
    made = friday_game(store)
    made.reads["1"] = read(team("Out"))
    look_at(made, at("2027-10-01", "16:00"))
    look_at(made, at("2027-10-01", "17:00"))
    assert made.sent == []


@pytest.mark.parametrize(("clock", "told"), [("15:55", 0), ("16:00", 1)])
def test_news_waits_four_hours_from_kickoff(store: PushStore, clock: str, told: int) -> None:
    made = friday_game(store)
    made.reads["1"] = read(team("IR"))
    look_at(made, at("2027-10-01", clock))
    assert len(made.sent) == told


def test_a_game_that_began_while_the_message_was_made_is_not_named(store: PushStore) -> None:
    """The day is only said of a game still to come. Here the league's read ends after the
    kickoff, so the game has begun by the time the message is put together."""
    now = [WED]
    sent: list[dict[str, object]] = []
    players = [team()]

    async def league_read(*_: Any) -> Read:
        if players[0][0].injury:
            now[0] = SUNDAY + timedelta(minutes=1)
        return read(players[0])

    async def worked(week: Any, _: Any) -> Any:
        return week

    async def names(_: int) -> dict[tuple[str, str], str]:
        return {}

    async def send(_: int, message: dict[str, object], __: datetime) -> bool:
        sent.append(message)
        return True

    hooks = Hooks(league_read, worked, names, send, lambda *_: "/app/")
    alerts = StatusAlerts(store, hooks, lambda: now[0])
    league = League("sleeper", "1", "someone", kickoff=False, status=True)

    async def go() -> None:
        await alerts.check(1, slate(BUF=SUNDAY, MIA=SUNDAY), [league], {})
        now[0] = WED + timedelta(hours=1)
        players[0] = team("Out")
        await alerts.check(1, slate(BUF=SUNDAY, MIA=SUNDAY), [league], {})

    asyncio.run(go())
    assert [str(m["body"]).split(".")[0] for m in sent] == ["Player A is out"]


def bench(count: int, injury: str | None = None) -> list[LivePlayer]:
    return [player(str(n), "BUF", 10.0 - n, injury) for n in range(count)]


@pytest.mark.parametrize(("count", "counted"), [(5, []), (6, ["and 1 more."])])
def test_five_players_are_named_and_the_rest_counted(
    store: PushStore, count: int, counted: list[str]
) -> None:
    made = world(store)
    made.reads["1"] = read(bench(count))
    check(made)
    news(made, bench(count, "IR"))
    lines = made.bodies[0].splitlines()
    assert sum(" is on IR." in line for line in lines) == 5
    assert [line for line in lines if " is on IR." not in line] == counted
