"""The hub's limit on drafts fed by an extension: what gives way to it, how small it
may be, and that a source without a say about starting is not looked at often."""

from __future__ import annotations

from typing import Any

from ontheclock.sessions.hub import SessionLimits
from tests.unit.test_hub_places import FedFake, Places, read


async def test_a_full_fed_limit_gives_up_a_fed_draft_never_a_read_one() -> None:
    world = Places(max_sessions=20, max_fed=2)
    feeds = {"f0", "f1", "f2"}
    original = world._source_for

    def source_for(draft_id: str) -> Any:
        if draft_id not in feeds:
            return original(draft_id)
        source = FedFake(draft_id)
        source.catch_up(0)
        world.sources.setdefault(draft_id, []).append(source)
        return source

    world.hub._source_for = source_for
    try:
        for n in range(3):  # the oldest drafts are ones the server reads
            await read(world, f"r{n}", "big")
        for n in range(2):
            await (await world.hub.open(f"f{n}", fed=True, owner="big")).ready(1.0)
        await (await world.hub.open("f2", fed=True, owner="newcomer")).ready(1.0)

        assert world.hub.fed == 2
        assert world.hub.get("f0") is None
        assert all(world.hub.get(f"r{n}") is not None for n in range(3))
    finally:
        await world.hub.close()


def test_a_limit_of_one_fed_draft_is_allowed() -> None:
    assert SessionLimits(max_fed=1).max_fed == 1


async def test_a_source_that_does_not_say_is_not_near_its_start() -> None:
    world = Places()
    try:
        await read(world, "d1", "a")

        session = world.hub.get("d1")

        assert session is not None
        assert not session.near_start
    finally:
        await world.hub.close()
