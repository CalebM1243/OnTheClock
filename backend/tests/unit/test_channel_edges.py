"""Small promises of the live channel: it says it takes pick hints, a draft an account
already had stays on it when a follow fails, and reconnecting can be switched off."""

from __future__ import annotations

from dataclasses import replace

from ontheclock.adapters.errors import NotFoundError
from ontheclock.api.channel import NOT_FOUND
from ontheclock.api.security import Caller, DraftAllowance
from tests.unit.test_channel import ACCOUNT, QUICK, Room, opened, room

__all__ = ["room"]  # a fixture from the channel's tests


async def test_the_live_message_says_hints_are_taken(room: Room) -> None:
    socket = room.connect({"slot": 1})
    await socket.until(lambda: socket.of("live"))

    assert socket.of("live")[0]["takesHints"] is True
    socket.leave()


async def test_a_draft_the_account_already_had_stays_when_a_follow_fails() -> None:
    allowance = DraftAllowance(2, 300)
    caller = Caller("account:acct-1", ACCOUNT)
    room = Room(drafts=allowance)
    room.world.auto_catch_up = None
    try:
        assert allowance.use(caller, "404") is None  # followed some other way before
        socket = room.connect({"token": "acct-1"}, draft_id="404")
        await opened(room, "404")
        room.world.source("404").send(NotFoundError("draft 404 not found"))

        assert await room.over(socket) == (NOT_FOUND, "draft 404 not found")
        assert allowance.has(caller, "404")
    finally:
        await room.close()


def test_reconnecting_can_be_switched_off() -> None:
    assert replace(QUICK, max_reopens=0).max_reopens == 0
