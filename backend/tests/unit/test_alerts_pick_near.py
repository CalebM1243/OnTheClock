"""The phone message two picks before yours (issue #1492), with a moved clock, stand-in
drafts and a fake sender."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.alerts_push.draft_day import Upcoming
from ontheclock.alerts_push.pick_near import PickNear, Room, lead_of, planned_names
from ontheclock.alerts_push.store import PushStore, Setting
from ontheclock.alerts_push.webpush import Delivery, Subscription
from ontheclock.domain.enums import DraftStatus
from ontheclock.sealing import DataKey
from tests.unit.push_forms import both_forms

PHONE = Subscription("https://web.push.apple.com/a", "p", "a")
TEAMS = 10


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    with contextlib.closing(PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))) as made:
        yield made


class Engine:
    """A ten-team snake draft as far as ``made`` picks."""

    def __init__(self) -> None:
        self.made = 0
        self.status = DraftStatus.DRAFTING
        self.has_pick_order = True
        self.timer: int | None = 90

    @property
    def version(self) -> int:
        return self.made

    @property
    def context(self) -> Any:
        return SimpleNamespace(
            settings=SimpleNamespace(pick_timer_seconds=self.timer),
            slot_to_manager_id={slot: f"m{slot}" for slot in range(1, TEAMS + 1)},
        )

    def owner(self, pick: int) -> str:
        round_, place = divmod(pick - 1, TEAMS)
        return f"m{TEAMS - place if round_ % 2 else place + 1}"

    def picks_until_next_turn(self, manager_id: str) -> Any:
        ahead: list[int] = []
        for pick in range(self.made + 1, 16 * TEAMS + 1):
            if self.owner(pick) == manager_id:
                return SimpleNamespace(next_pick_no=pick, picks=tuple(ahead))
            ahead.append(pick)
        return SimpleNamespace(next_pick_no=None, picks=tuple(ahead))


def option(name: str, p_here: float) -> Any:
    return SimpleNamespace(name=name, p_here=p_here)


@dataclass
class Fakes:
    store: PushStore
    engine: Engine = field(default_factory=Engine)
    slot: int = 4
    visible: bool = False
    options: tuple[Any, ...] | None = None
    sent: list[dict[str, Any]] = field(default_factory=list)
    outcome: Delivery = Delivery.SENT
    looked: int = 0
    asked: int = 0
    slow: bool = False
    fails: bool = False
    moves: int = 0
    now: float = 1_000_000.0
    start: float = 1_000_000.0
    moved: float = 0.0

    async def sleeper_drafts(self, username: str) -> list[Upcoming]:
        self.looked += 1
        return [Upcoming("sleeper", "1", "91", "Alpha", self.start, self.slot, 0.0, self.moved)]

    async def sleeper_room(self, key: str, draft: Upcoming) -> Room:
        session: Any = SimpleNamespace(is_ready=True, engine=self.engine, draft_id=draft.draft_id)
        return Room("sleeper", session, "Alpha", "/app/?draft=91", slot=draft.slot)

    async def slow_room(self, draft: Upcoming) -> Room | None:
        raise AssertionError("not a slow draft")

    async def let_go(self, room: Room) -> None:
        raise AssertionError("not a slow draft")

    async def espn_rooms(self, key: str) -> list[Room]:
        return []

    def on_screen(self, key: str, room: Room) -> bool:
        return self.visible

    async def advice(self, account: int, room: Room, manager_id: str) -> Any:
        self.asked += 1
        if self.slow:
            await asyncio.sleep(3600)
        self.engine.made += self.moves
        if self.fails:
            raise RuntimeError("busy")
        if self.options is None:
            return None
        return SimpleNamespace(advice=SimpleNamespace(advice=SimpleNamespace(options=self.options)))

    async def send(self, device: Subscription, payload: bytes, *, ttl: int) -> Delivery:
        if self.outcome is Delivery.SENT:
            both_forms(payload)
            self.sent.append(json.loads(payload))
        return self.outcome

    def watcher(self) -> PickNear:
        """A new one each time: what was said comes from the file, as after a restart."""
        return PickNear(
            self.store,
            self,  # type: ignore[arg-type]
            self,
            active=lambda _: True,
            clock=lambda: self.now,
        )

    async def tick(self) -> None:
        self.now += 3
        await self.watcher().tick()

    async def picks(self, up_to: int) -> list[tuple[int, str]]:
        """Make picks one by one up to ``up_to``, looking after each."""
        said = []
        while self.engine.made <= up_to:
            before = len(self.sent)
            await self.tick()
            said += [(self.engine.made, m["body"]) for m in self.sent[before:]]
            self.engine.made += 1
        self.engine.made = up_to
        return said


@pytest.fixture
def fakes(store: PushStore) -> Fakes:
    store.add(1, PHONE)
    store.update_setting(1, lambda s: Setting(chosen=False, near=True, username="jo"), create=True)
    return Fakes(store)


async def test_one_message_a_turn_two_picks_away(fakes: Fakes) -> None:
    said = await fakes.picks(45)
    # Slot 4 picks 4th, 17th, 24th, 37th and 44th.
    assert [made for made, _ in said] == [1, 14, 21, 34, 41]
    assert said[0][1] == "Two picks away in Alpha. Open the draft to see who to take."


async def test_two_picks_in_a_row_get_one_message(fakes: Fakes) -> None:
    fakes.slot = 10  # picks 10 and 11, then 30 and 31
    said = await fakes.picks(32)
    assert [made for made, _ in said] == [7, 27]


async def test_nothing_while_a_page_shows_the_draft_and_one_when_it_is_hidden(
    fakes: Fakes,
) -> None:
    fakes.visible = True
    assert await fakes.picks(1) == []
    fakes.visible = False
    await fakes.tick()
    assert len(fakes.sent) == 1


async def test_an_autopick_run_is_judged_as_the_board_stands(fakes: Fakes) -> None:
    fakes.engine.made = 16  # ten picks at once: now on the clock for pick 17
    await fakes.tick()
    fakes.engine.made = 18
    await fakes.tick()
    assert fakes.sent == []


async def test_an_undone_pick_does_not_send_again(fakes: Fakes) -> None:
    fakes.engine.made = 1
    await fakes.tick()
    for made in (2, 1, 0, 1, 2):
        fakes.engine.made = made
        await fakes.tick()
    assert len(fakes.sent) == 1


async def test_a_paused_draft_says_nothing_until_it_goes_on(fakes: Fakes) -> None:
    fakes.engine.made, fakes.engine.status = 1, DraftStatus.PAUSED
    await fakes.tick()
    assert fakes.sent == []
    fakes.engine.status = DraftStatus.DRAFTING
    await fakes.tick()
    assert len(fakes.sent) == 1


@pytest.mark.parametrize(("timer", "made"), [(30, 0), (31, 1), (None, 1), (600, 1)])
async def test_a_fast_clock_is_told_three_picks_ahead(
    fakes: Fakes, timer: int | None, made: int
) -> None:
    fakes.engine.timer = timer
    said = await fakes.picks(3)
    assert [at for at, _ in said] == [made]
    assert said[0][1].startswith("Three picks" if made == 0 else "Two picks")


async def test_a_slow_draft_is_left_alone(fakes: Fakes) -> None:
    fakes.engine.timer = 3600
    assert await fakes.picks(3) == []


async def test_the_names_are_the_live_plans_first_two_and_say_nothing_more(fakes: Fakes) -> None:
    fakes.options = (option("Ann", 0.9), option("Bo", 0.02), option("Cy", 0.5), option("Di", 1.0))
    fakes.engine.made = 1
    await fakes.tick()
    assert fakes.sent[0]["body"] == "Two picks away in Alpha. First on your list: Ann, then Cy."
    assert fakes.sent[0]["url"] == "/app/?draft=91"


async def test_the_names_are_asked_for_once_a_turn(fakes: Fakes) -> None:
    said = await fakes.picks(45)
    assert fakes.asked == len(said) == 5


async def test_a_slow_calculation_sends_without_names(fakes: Fakes) -> None:
    fakes.slow, fakes.engine.made = True, 1
    watcher = fakes.watcher()
    watcher.names_seconds = 0.01
    await watcher.tick()
    await watcher.tick()
    assert fakes.asked == 1
    assert [m["body"] for m in fakes.sent] == [
        "Two picks away in Alpha. Open the draft to see who to take."
    ]


async def test_a_calculation_that_fails_sends_without_names(fakes: Fakes) -> None:
    fakes.fails, fakes.engine.made = True, 1
    await fakes.tick()
    assert fakes.sent[0]["body"].endswith("Open the draft to see who to take.")


async def test_a_pick_made_while_working_it_out_drops_the_old_names(fakes: Fakes) -> None:
    fakes.options, fakes.moves, fakes.engine.made = (option("Ann", 0.9),), 1, 1
    await fakes.tick()
    assert fakes.sent[0]["body"] == "One pick away in Alpha. Open the draft to see who to take."


async def test_a_turn_that_comes_while_working_it_out_sends_nothing(fakes: Fakes) -> None:
    fakes.moves, fakes.engine.made = 2, 1
    await fakes.tick()
    assert fakes.sent == []


def test_the_plan_is_the_first_three_unless_one_is_all_but_gone() -> None:
    here = (option("A", 0.05), option("B", 0.06), option("C", 0.9), option("D", 0.9))
    assert planned_names(here) == ["A", "B"]
    assert planned_names((option("A", 0.0), *here[1:])) == ["B", "C"]
    assert planned_names(()) == []
    assert (lead_of(None), lead_of(0), lead_of(30), lead_of(31)) == (2, 2, 3, 2)


@pytest.mark.parametrize(
    ("start", "followed"),
    [(0.0, False), (1_000_500.0, True), (1_000_700.0, False), (900_000.0, False)],
    ids=["no time set", "about to start", "hours off", "never run, a day ago"],
)
async def test_only_a_draft_at_its_time_is_followed(
    fakes: Fakes, start: float, followed: bool
) -> None:
    fakes.start, fakes.engine.made = start, 1
    await fakes.tick()
    assert bool(fakes.sent) is followed


@pytest.mark.parametrize(
    ("moved", "followed"),
    [(1_000_000.0, True), (900_000.0, False)],
    ids=["a pick just now", "left a day ago"],
)
async def test_a_draft_that_has_started_is_still_followed(
    fakes: Fakes, moved: float, followed: bool
) -> None:
    # Sleeper's drafts are looked up every two minutes; once one runs it has no start.
    fakes.start, fakes.moved, fakes.engine.made = 0.0, moved, 1
    await fakes.tick()
    assert bool(fakes.sent) is followed


async def test_switched_off_says_nothing_and_looks_nothing_up(
    fakes: Fakes, store: PushStore
) -> None:
    store.update_setting(1, lambda s: replace(s, near=False))
    assert await fakes.picks(5) == []
    assert fakes.looked == 0


async def test_the_drafts_are_looked_up_every_two_minutes_not_every_look(fakes: Fakes) -> None:
    watcher = fakes.watcher()
    for _ in range(100):
        fakes.now += 3
        await watcher.tick()
    assert fakes.looked == 3


async def test_a_phone_that_is_gone_is_forgotten(fakes: Fakes, store: PushStore) -> None:
    fakes.engine.made, fakes.outcome = 1, Delivery.GONE
    await fakes.tick()
    assert store.devices(1) == []


async def test_server_limits_on_the_sleeper_drafts_followed(fakes: Fakes) -> None:
    opened: list[str] = []

    async def many(username: str) -> list[Upcoming]:
        return [
            Upcoming("sleeper", str(n), str(90 + n), "Alpha", fakes.start, fakes.slot, 0.0)
            for n in range(8)
        ]

    async def room(key: str, draft: Upcoming) -> Room:
        opened.append(draft.draft_id)
        return await Fakes.sleeper_room(fakes, key, draft)

    fakes.sleeper_drafts = many  # type: ignore[method-assign]
    fakes.sleeper_room = room  # type: ignore[method-assign]
    await fakes.tick()
    assert opened == ["90", "91", "92"]
