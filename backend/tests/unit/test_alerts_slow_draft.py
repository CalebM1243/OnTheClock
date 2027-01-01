"""The phone message when the person is up in a slow draft (issue #1355), with a moved
clock, a stand-in draft and a fake sender."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.alerts_push.draft_day import Upcoming
from ontheclock.alerts_push.pick_near import PickNear, Room
from ontheclock.alerts_push.pick_rooms import AppRooms
from ontheclock.alerts_push.slow_draft import MOST_SLOW, is_slow
from ontheclock.alerts_push.store import PushStore, Setting
from ontheclock.alerts_push.webpush import Subscription
from ontheclock.domain.enums import DraftStatus
from ontheclock.sealing import DataKey
from tests.unit.test_alerts_pick_near import PHONE, TEAMS, Engine, Fakes, option

HOURS = 3600.0
CHICAGO = "America/Chicago"


def at(day: int, hour: int, minute: int = 0, zone: str = CHICAGO) -> float:
    return datetime(2027, 8, day, hour, minute, tzinfo=ZoneInfo(zone)).timestamp()


class SlowEngine(Engine):
    """Eight hours a pick. ``traded``: picks another team owns now."""

    def __init__(self) -> None:
        super().__init__()
        self.timer = 28_800
        self.traded: dict[int, str] = {}

    def owner(self, pick: int) -> str:
        return self.traded.get(pick) or super().owner(pick)

    @property
    def context(self) -> Any:
        return SimpleNamespace(**vars(super().context), owner_of_pick=self.owner)

    def on_the_clock(self) -> Any:
        pick = self.made + 1
        return SimpleNamespace(pick_no=pick, manager_id=self.owner(pick))


class Slow(Fakes):
    """A slow draft; each lookup says when its last pick was made."""

    reads = 0
    gone: bool = False
    held = 0
    """Boards read and not let go of."""
    ids: tuple[str, ...] = ("91",)
    one: PickNear | None = None

    async def sleeper_drafts(self, username: str) -> list[Upcoming]:
        self.looked += 1
        moved = self.moved or self.now
        return [
            Upcoming("sleeper", i, i, "Alpha", 0.0, self.slot, self.now, moved, 28_800)
            for i in self.ids
        ]

    async def sleeper_room(self, key: str, draft: Upcoming) -> Room:
        raise AssertionError("a slow draft is not followed")

    async def slow_room(self, draft: Upcoming) -> Room | None:
        self.reads += 1
        if self.gone:
            return None
        self.held += 1
        session: Any = SimpleNamespace(is_ready=True, engine=self.engine, draft_id=draft.draft_id)
        return Room("sleeper", session, "Alpha", "/app/?draft=91", slot=draft.slot, once=True)

    async def let_go(self, room: Room) -> None:
        self.held -= 1

    async def look(self, when: float) -> list[str]:
        """One look at ``when`` by the same server; what it sent."""
        self.now, before = when, len(self.sent)
        self.one = self.one or self.watcher()
        await self.one.tick()
        assert self.held == 0
        return [m["body"] for m in self.sent[before:]]

    async def through(self, start: float, end: float) -> list[tuple[str, str]]:
        """Every five minutes from ``start`` to ``end``: local time and message."""
        said, now = [], start
        while now <= end:
            local = datetime.fromtimestamp(now, ZoneInfo(CHICAGO))
            said += [(f"{local:%d %H:%M}", body) for body in await self.look(now)]
            now += 300
        return said

    def restart(self) -> None:
        self.one = None

    def pick(self, made: int, when: float) -> None:
        self.engine.made, self.moved = made, when


@pytest.fixture
def slow(tmp_path: Path) -> Iterator[Slow]:
    with contextlib.closing(PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))) as store:
        store.add(1, PHONE)
        setting = Setting(near=True, username="jo", zone=CHICAGO)
        store.update_setting(1, lambda s: setting, create=True)
        yield Slow(store, engine=SlowEngine())


UP = "You're on the clock in Alpha. Open the draft to see who to take."


async def test_one_message_when_the_turn_comes_and_none_before_or_after(slow: Slow) -> None:
    slow.pick(2, at(20, 9))
    assert await slow.through(at(20, 9), at(20, 12)) == []  # one pick away
    slow.pick(3, at(20, 12))
    assert await slow.through(at(20, 12, 3), at(20, 19)) == [("20 12:03", UP)]
    slow.pick(4, at(20, 19, 5))
    assert await slow.through(at(20, 19, 6), at(20, 21)) == []
    assert slow.sent[0]["title"] == "Your pick"
    assert slow.sent[0]["url"] == "/app/?draft=91"


async def test_a_turn_that_was_told_is_not_worked_out_again(slow: Slow) -> None:
    slow.pick(3, at(20, 12))
    assert len(await slow.through(at(20, 12), at(20, 18))) == 1
    assert slow.asked == 1
    assert slow.reads <= 2 + 25  # the turn and the check before sending, then by 15 minutes


async def test_it_names_the_first_two_of_the_list(slow: Slow) -> None:
    slow.options = (option("Ann", 1.0), option("Bo", 1.0), option("Cy", 1.0))
    slow.pick(3, at(20, 12))
    assert await slow.look(at(20, 12, 1)) == [
        "You're on the clock in Alpha. First on your list: Ann, then Bo."
    ]


async def test_a_turn_that_comes_at_night_waits_for_eight(slow: Slow) -> None:
    slow.pick(3, at(20, 22, 30))
    assert await slow.through(at(20, 22, 30), at(21, 12)) == [("21 08:00", UP)]


async def test_the_night_is_the_persons_own(slow: Slow) -> None:
    slow.store.update_setting(1, lambda s: replace(s, zone="Europe/London"))
    slow.pick(3, at(20, 17))  # 11 PM in London; 8 AM there is 2 AM in Chicago
    assert await slow.through(at(20, 17), at(21, 12)) == [("21 02:00", UP)]


async def test_nothing_in_the_morning_when_they_picked_overnight(slow: Slow) -> None:
    slow.pick(3, at(20, 22, 30))
    assert await slow.through(at(20, 22, 30), at(21, 2)) == []
    slow.pick(4, at(21, 2))
    assert await slow.through(at(21, 2, 5), at(21, 12)) == []
    assert slow.reads == 5 + 12  # nothing was read in the night: 8 AM to noon, by 15 minutes


async def test_a_pick_made_while_the_names_are_worked_out(slow: Slow) -> None:
    slow.moves = 1
    slow.pick(3, at(20, 12))
    assert await slow.look(at(20, 12, 1)) == []
    slow.moves = 0
    slow.pick(16, at(20, 15))  # their next turn, pick 17
    assert await slow.look(at(20, 15, 1)) == [UP]


async def test_an_undone_pick_does_not_tell_again(slow: Slow) -> None:
    slow.pick(3, at(20, 12))
    assert await slow.look(at(20, 12, 1)) == [UP]
    for made, minute in ((4, 10), (3, 20), (2, 30), (3, 40)):
        slow.pick(made, at(20, 12, minute))
        assert await slow.look(at(20, 12, minute + 1)) == []


async def test_a_pick_taken_back_is_seen_though_sleeper_gives_no_new_time(slow: Slow) -> None:
    slow.pick(4, at(20, 12))  # another team is up
    assert await slow.look(at(20, 12, 1)) == []
    slow.engine.made = 3  # pick 4 taken back: theirs again, and never told of
    assert await slow.through(at(20, 12, 5), at(20, 13)) == [("20 12:20", UP)]


async def test_a_restart_does_not_tell_again_and_loses_no_turn(slow: Slow) -> None:
    slow.pick(3, at(20, 12))
    assert await slow.look(at(20, 12, 1)) == [UP]
    slow.restart()
    assert await slow.look(at(20, 12, 5)) == []
    slow.pick(16, at(20, 23))
    assert await slow.look(at(20, 23, 5)) == []
    slow.restart()  # in the night, while a turn is held
    assert await slow.through(at(21, 7), at(21, 9)) == [("21 08:00", UP)]


async def test_two_picks_in_a_row_get_one_message(slow: Slow) -> None:
    slow.slot = TEAMS  # picks 10 and 11
    slow.pick(9, at(20, 12))
    assert await slow.look(at(20, 12, 1)) == [UP]
    slow.pick(10, at(20, 13))
    assert await slow.look(at(20, 13, 1)) == []


async def test_a_traded_pick_tells_who_owns_it_now(slow: Slow) -> None:
    engine: Any = slow.engine
    engine.traded = {4: "m9", 6: "m4"}
    slow.pick(3, at(20, 12))
    assert await slow.look(at(20, 12, 1)) == []
    slow.pick(5, at(20, 13))
    assert await slow.look(at(20, 13, 1)) == [UP]


async def test_a_paused_draft_says_nothing_until_it_goes_on(slow: Slow) -> None:
    slow.pick(3, at(20, 12))
    slow.engine.status = DraftStatus.PAUSED
    assert await slow.look(at(20, 12, 1)) == []
    slow.engine.status = DraftStatus.DRAFTING
    assert await slow.through(at(20, 12, 5), at(20, 13)) == [("20 12:20", UP)]


async def test_nothing_while_a_page_shows_the_draft(slow: Slow) -> None:
    slow.visible = True
    slow.pick(3, at(20, 12))
    assert await slow.through(at(20, 12, 1), at(20, 13)) == []
    slow.visible = False
    assert await slow.look(at(20, 13, 5)) == [UP]


async def test_a_board_that_cant_be_read_is_tried_again(slow: Slow) -> None:
    slow.pick(3, at(20, 12))
    slow.gone = True
    assert await slow.look(at(20, 12, 1)) == []
    slow.gone = False
    assert await slow.look(at(20, 12, 5)) == [UP]


async def test_the_switch_off_says_nothing_and_reads_nothing(slow: Slow) -> None:
    slow.store.update_setting(1, lambda s: replace(s, near=False))
    slow.pick(3, at(20, 12))
    assert await slow.look(at(20, 12, 1)) == []
    assert (slow.looked, slow.reads) == (0, 0)


async def test_nothing_is_remembered_of_an_account_that_is_gone(slow: Slow) -> None:
    slow.pick(2, at(20, 9))
    await slow.look(at(20, 9))
    assert slow.one is not None
    assert slow.one.slow._looked
    slow.store.delete_account(1)
    await slow.look(at(20, 9, 5))
    assert not slow.one.slow._looked
    assert not slow.one.slow._nothing


async def test_a_quiet_board_is_read_every_quarter_of_an_hour(slow: Slow) -> None:
    slow.pick(5, at(20, 12))
    assert await slow.through(at(20, 12), at(20, 18)) == []
    assert slow.reads == 25


async def test_at_most_three_slow_drafts_and_none_that_was_left(slow: Slow) -> None:
    slow.ids = ("91", "92", "93", "94", "95")
    slow.pick(3, at(20, 12))
    assert len(await slow.look(at(20, 12, 1))) == MOST_SLOW
    assert len({m["tag"] for m in slow.sent}) == MOST_SLOW  # none replaces another
    slow.ids = ("96",)
    assert await slow.look(slow.moved + 15 * 24 * HOURS) == []


async def test_the_message_is_held_no_longer_than_the_pick_lasts(
    slow: Slow, monkeypatch: pytest.MonkeyPatch
) -> None:
    ttls = []
    send = slow.send

    async def noted(device: Subscription, payload: bytes, *, ttl: int) -> Any:
        ttls.append(ttl)
        return await send(device, payload, ttl=ttl)

    monkeypatch.setattr(slow, "send", noted)
    slow.pick(3, at(20, 12))
    await slow.look(at(20, 12, 1))
    assert ttls == [4 * 3600]


def test_what_is_slow() -> None:
    draft = Upcoming("sleeper", "1", "91", moved=1.0, timer=601)
    assert is_slow(draft)
    assert not is_slow(replace(draft, timer=600))
    assert not is_slow(replace(draft, timer=0))  # no clock: everyone is in one room
    assert not is_slow(replace(draft, moved=0.0))  # not started


# ------------------------------------------------------------------ in the running app


class NoDrafts:
    async def __call__(self, username: str) -> list[Upcoming]:
        return []


def app(**state: Any) -> Any:
    return SimpleNamespace(state=SimpleNamespace(**state))


async def test_the_board_is_read_once_and_takes_no_place(
    sleeper_client: SleeperClient, fake_sleeper: Any
) -> None:
    hub = SimpleNamespace(get=lambda _: None)  # no ``open``: it may not be followed
    asked: list[Any] = []

    async def advice(session: Any, manager: str, **how: Any) -> str:
        asked.append(how)
        return "served"

    channels = SimpleNamespace(advice=SimpleNamespace(advice=advice), is_owner=lambda _: False)
    rooms = AppRooms(
        app(draft_hub=hub, sleeper_client=sleeper_client, live_channels=channels), NoDrafts()
    )
    fake_sleeper.load_scenario("league_snake_3rr")
    draft_id = "1180000000000000101"
    room = await rooms.slow_room(Upcoming("sleeper", "1", draft_id, "Alpha", slot=3))
    assert room is not None
    assert room.once
    engine = room.session.engine
    assert len(engine.snapshot().picks) == len(fake_sleeper.responses[f"/draft/{draft_id}/picks"])
    assert await rooms.advice(1, room, "m1") == "served"  # type: ignore[comparison-overlap]
    assert asked[0]["plan"] is False
    await rooms.let_go(room)
    assert room.session.ended
    assert fake_sleeper.calls.count(f"/draft/{draft_id}/picks") == 1


async def test_a_draft_somebody_has_open_is_not_read_again() -> None:
    session = SimpleNamespace(is_ready=True, ended=False, draft_id="91")
    rooms = AppRooms(app(draft_hub=SimpleNamespace(get=lambda _: session)), NoDrafts())
    room = await rooms.slow_room(Upcoming("sleeper", "1", "91", "Alpha", slot=3))
    assert room is not None
    assert room.session is session  # type: ignore[comparison-overlap]
    await rooms.let_go(room)  # has no ``stop``: it is not ours to end
    assert await AppRooms(app(), NoDrafts()).slow_room(Upcoming("sleeper", "1", "91")) is None


async def test_a_draft_sleeper_doesnt_know_is_none(sleeper_client: SleeperClient) -> None:
    rooms = AppRooms(app(sleeper_client=sleeper_client), NoDrafts())
    assert await rooms.slow_room(Upcoming("sleeper", "1", "404", slot=3)) is None
