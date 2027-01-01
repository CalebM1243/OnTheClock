"""Where the near-pick message finds the drafts in the running app (issue #1492)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.adapters.errors import AdapterError
from ontheclock.alerts_push.draft_day import Upcoming
from ontheclock.alerts_push.pick_rooms import AppRooms
from ontheclock.api.security import Caller

DRAFT = Upcoming("sleeper", "1", "91", "Alpha \u202e League", 0.0, 4, 0.0)


def session(draft_id: str, touched: list[str]) -> Any:
    return SimpleNamespace(draft_id=draft_id, touch=touched.append)


class Hub:
    def __init__(self, fails: bool = False) -> None:
        self.fails = fails
        self.touched: list[str] = []
        self.opened: list[tuple[str, dict[str, Any]]] = []

    async def open(self, draft_id: str, **how: Any) -> Any:
        if self.fails:
            raise AdapterError("no room")
        self.opened.append((draft_id, how))
        return session(draft_id, self.touched)


def rooms(**state: Any) -> AppRooms:
    async def none(username: str) -> list[Upcoming]:
        return []

    return AppRooms(SimpleNamespace(state=SimpleNamespace(**state)), none)  # type: ignore[arg-type]


async def test_a_sleeper_draft_is_followed_and_kept() -> None:
    hub = Hub()
    room = await rooms(draft_hub=hub).sleeper_room("account:1", DRAFT)
    assert room is not None
    assert (room.platform, room.url, room.slot) == ("sleeper", "/app/?draft=91", 4)
    assert "\u202e" not in room.name
    assert hub.opened == [("91", {"owner": "account:1"})]
    assert hub.touched == ["account:1"]
    assert await rooms(draft_hub=Hub(fails=True)).sleeper_room("account:1", DRAFT) is None
    assert await rooms().sleeper_room("account:1", DRAFT) is None


async def test_only_the_persons_own_espn_drafts() -> None:
    context = SimpleNamespace(league_name="Beta", league_id="77")

    def feed(number: str, owner: str) -> Any:
        return SimpleNamespace(
            feed_id=number,
            owner=Caller(owner),
            team_id=3,
            source=SimpleNamespace(context=context),
        )

    feeds = SimpleNamespace(open_feeds=lambda: [feed("f1", "account:1"), feed("f2", "account:2")])
    hub = Hub()
    found = await rooms(espn_feeds=feeds, espn_hub=hub).espn_rooms("account:1")
    assert [(r.name, r.url, r.manager_id) for r in found] == [("Beta", "/app/#draft/espn/77", "3")]
    assert hub.opened == [("f1", {"fed": True})]
    assert await rooms().espn_rooms("account:1") == []


def channels(name: str, asked: list[Any]) -> Any:
    def on_screen(key: str, draft_id: str) -> bool:
        asked.append(name)
        return name == "espn"

    async def advice(found: Any, manager: str, **how: Any) -> str:
        asked.append((found.draft_id, manager, how))
        return "served"

    return SimpleNamespace(
        on_screen=on_screen,
        advice=SimpleNamespace(advice=advice),
        is_owner=lambda caller: caller.account == "me",
    )


def test_on_screen_asks_the_right_channels() -> None:
    asked: list[Any] = []
    found = rooms(live_channels=channels("sleeper", asked), espn_channels=channels("espn", asked))
    sleeper: Any = SimpleNamespace(platform="sleeper", session=session("91", []))
    espn: Any = SimpleNamespace(platform="espn", session=session("f1", []))
    assert not found.on_screen("account:1", sleeper)
    assert found.on_screen("account:1", espn)
    assert asked == ["sleeper", "espn"]
    assert not rooms().on_screen("account:1", sleeper)


@pytest.mark.parametrize(("account", "owner"), [("me", True), ("friend", False), (None, False)])
async def test_the_advice_is_asked_for_as_the_live_page_would(
    account: str | None, owner: bool
) -> None:
    asked: list[Any] = []
    accounts = SimpleNamespace(account_by_id=lambda _: account)
    found = rooms(live_channels=channels("sleeper", asked), accounts=accounts)
    room: Any = SimpleNamespace(platform="espn", session=session("f1", []), once=False)
    assert await found.advice(1, room, "m4") == "served"  # type: ignore[comparison-overlap]
    assert asked == [("f1", "m4", {"client": "account:1", "owner": owner, "plan": True})]
    assert await rooms().advice(1, room, "m4") is None


async def test_server_limits_on_a_team_number() -> None:
    context = SimpleNamespace(league_name="Beta", league_id="77")
    feed = SimpleNamespace(
        feed_id="f1",
        owner=Caller("account:1"),
        team_id=None,
        source=SimpleNamespace(context=context),
    )
    feeds = SimpleNamespace(open_feeds=lambda: [feed])
    (room,) = await rooms(espn_feeds=feeds, espn_hub=Hub()).espn_rooms("account:1")
    assert room.manager_id is None
