"""League calculations take turns (:mod:`ontheclock.api.turns`)."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from ontheclock.api import waivers as waivers_api
from ontheclock.api.turns import Turns, turns_of
from ontheclock.waivers.espn import EspnWaiverSnapshot
from tests.unit.test_espn_numbers import BEFORE, snapshot

WAIT = 10.0


class Work:
    """Blocks on its thread until let go, and records who runs."""

    def __init__(self) -> None:
        self.go = threading.Event()
        self.running: list[str] = []
        self.most = 0
        self.started: list[str] = []

    def __call__(self, name: str) -> str:
        self.started.append(name)
        self.running.append(name)
        self.most = max(self.most, len(self.running))
        assert self.go.wait(WAIT)
        self.running.remove(name)
        return name


async def until(true: Callable[[], bool]) -> None:
    async with asyncio.timeout(WAIT):
        while not true():  # noqa: ASYNC110 (the flag is set on a thread)
            await asyncio.sleep(0.005)


async def test_one_account_runs_one_at_a_time_and_leaves_room_for_others() -> None:
    turns, work = Turns(at_once=2), Work()
    mine = [asyncio.create_task(turns.run("a", work, f"a{i}")) for i in range(4)]
    await until(lambda: work.started == ["a0"])
    other = asyncio.create_task(turns.run("b", work, "b0"))
    await until(lambda: work.started == ["a0", "b0"])
    third = asyncio.create_task(turns.run("c", work, "c0"))
    await asyncio.sleep(0.05)
    assert work.started == ["a0", "b0"]  # the server's two are taken
    work.go.set()
    assert await asyncio.gather(*mine, other, third) == ["a0", "a1", "a2", "a3", "b0", "c0"]
    assert work.most <= 2


async def test_an_account_with_too_many_waiting_is_told_to_come_back() -> None:
    turns, work = Turns(per_account=2), Work()
    held = [asyncio.create_task(turns.run("a", work, str(i))) for i in range(2)]
    await until(lambda: work.started == ["0"])
    with pytest.raises(HTTPException) as refused:
        await turns.run("a", work, "2")
    assert refused.value.status_code == 429
    assert refused.value.headers == {"Retry-After": "30"}
    work.go.set()
    await asyncio.gather(*held)
    assert await turns.run("a", work, "3") == "3"


async def test_a_request_given_up_on_keeps_its_turn_until_its_thread_ends() -> None:
    turns, work = Turns(at_once=1), Work()
    gone = asyncio.create_task(turns.run("a", work, "gone"))
    await until(lambda: work.started == ["gone"])
    gone.cancel()
    with pytest.raises(asyncio.CancelledError):
        await gone
    following = asyncio.create_task(turns.run("b", work, "next"))
    await asyncio.sleep(0.05)
    assert work.started == ["gone"]
    work.go.set()
    assert await following == "next"
    assert work.most == 1


async def test_a_failure_reaches_the_caller_and_frees_the_turn() -> None:
    turns = Turns(at_once=1, per_account=1)

    def fail() -> None:
        raise ValueError("no")

    for _ in range(3):
        with pytest.raises(ValueError, match="no"):
            await turns.run("a", fail)


async def test_a_restored_league_waits_for_its_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    """A read worked out again after a restart goes through the same turns."""
    ran: list[str] = []

    async def run(self: Turns, caller: str, work: Any, *args: Any, **kwargs: Any) -> Any:
        ran.append(caller)
        return work(*args, **kwargs)

    async def no_byes(season: int) -> None:
        return None

    monkeypatch.setattr(Turns, "run", run)
    app: Any = SimpleNamespace(state=SimpleNamespace(game_lines=SimpleNamespace(byes=no_byes)))
    payload = EspnWaiverSnapshot.model_validate(snapshot()).model_dump_json(by_alias=True).encode()
    copy: Any = SimpleNamespace(payload=payload, read_at=BEFORE, league_id="1")
    await waivers_api.restore_waivers(app, "account:1", copy, 0.0)
    assert ran == ["account:1"]
    assert turns_of(app) is turns_of(app)
