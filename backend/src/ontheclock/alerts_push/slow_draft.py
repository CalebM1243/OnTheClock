"""Whose turn it is in a slow Sleeper draft (issue #1355, docs/ALERTS.md).

A draft with over ten minutes a pick runs for days, so it is not followed: its board is
read once when Sleeper says a pick was made since the last look, and every
:data:`AGAIN_SECONDS` in case one was taken back or traded. In the person's night nothing
is read. The first look of the morning sees the board as it is then, so a pick made
overnight, by them or for them, is never told of.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from ontheclock.alerts_push.status_alerts import asleep
from ontheclock.domain.enums import DraftStatus

if TYPE_CHECKING:
    from ontheclock.alerts_push.draft_day import Upcoming
    from ontheclock.alerts_push.pick_near import Room, Rooms
    from ontheclock.alerts_push.store import PushStore, Setting

log = logging.getLogger(__name__)

SLOW_CLOCK = 600
"""Longer picks than this are a slow draft."""
AGAIN_SECONDS = 900.0
LEFT_SECONDS = 14 * 86_400.0
"""A slow draft nobody has picked in for this long was left."""
MOST_SLOW = 3
"""Slow drafts looked at for one account."""
HELD_SECONDS = 4 * 3600
"""The longest a push service may hold the message for a phone that is off."""


@dataclass(frozen=True)
class Turn:
    draft: Upcoming
    room: Room
    manager: str
    pick: int
    mark: str
    """What is saved, so the turn is told once."""


def is_slow(draft: Upcoming) -> bool:
    return draft.moved > 0 and draft.timer > SLOW_CLOCK


def up_now(room: Room) -> tuple[str, int, int] | None:
    """``(manager, pick, first pick of the turn)`` when it is the person's turn on this
    board. Two picks in a row are one turn, whichever of them is up."""
    engine = room.session.engine
    context = engine.context
    if engine.status is not DraftStatus.DRAFTING or not engine.has_pick_order:
        return None
    manager = context.slot_to_manager_id.get(room.slot)
    clock = engine.on_the_clock()
    if manager is None or clock is None or clock.manager_id != manager:
        return None
    first = clock.pick_no
    while first > 1 and context.owner_of_pick(first - 1) == manager:
        first -= 1
    return manager, clock.pick_no, first


def words(name: str, names: list[str]) -> str:
    first = f"You're on the clock in {name}."
    if not names:
        return f"{first} Open the draft to see who to take."
    return f"{first} First on your list: {', then '.join(names)}."


class SlowDrafts:
    def __init__(self, store: PushStore, rooms: Rooms, clock: Callable[[], float]) -> None:
        self.store = store
        self.rooms = rooms
        self.clock = clock
        self._looked: dict[tuple[int, str], float] = {}
        """The lookup (:attr:`Upcoming.seen`) each draft was last judged by."""
        self._nothing: dict[tuple[int, str], tuple[float, float]] = {}
        """Boards with nothing to tell: their last pick, and when they were read."""

    async def turns(
        self, account: int, key: str, setting: Setting, drafts: list[Upcoming]
    ) -> list[Turn]:
        """The turns to tell this account of now. The caller lets go of their rooms."""
        now = self.clock()
        if not drafts or asleep(datetime.fromtimestamp(now, UTC), setting.zone):
            return []
        out = []
        mine = [d for d in drafts if d.slot and d.draft_id and now - d.moved <= LEFT_SECONDS]
        for draft in mine[:MOST_SLOW]:
            at = (account, draft.draft_id)
            if self._looked.get(at) == draft.seen:
                continue
            self._looked[at] = draft.seen
            moved, read = self._nothing.get(at, (0.0, 0.0))
            if moved == draft.moved and now - read < AGAIN_SECONDS:
                continue
            turn = await self._turn(at, key, setting, draft)
            if turn is not None:
                out.append(turn)
        return out

    async def _turn(
        self, at: tuple[int, str], key: str, setting: Setting, draft: Upcoming
    ) -> Turn | None:
        room = await self.rooms.slow_room(draft)
        if room is None:
            return None  # not readable now: the next lookup tries again
        up = up_now(room)
        if up is not None:
            manager, pick, first = up
            mark = f"{self.store.tag_of('sleeper', draft.draft_id)}:up{first}"
            if mark not in setting.near_told:
                if not self.rooms.on_screen(key, room):
                    return Turn(draft, room, manager, pick, mark)
                await self.rooms.let_go(room)
                return None  # they are looking at it: judged again at the next lookup
        await self.rooms.let_go(room)
        self._nothing[at] = (draft.moved, self.clock())
        return None

    async def still_up(self, key: str, turn: Turn) -> bool:
        """Whether it is still that turn, on a board read again. When it can't be read
        the first one stands: the message matters for hours."""
        room = await self.rooms.slow_room(turn.draft)
        if room is None:
            return True
        try:
            up = up_now(room)
            return up is not None and up[1] == turn.pick and not self.rooms.on_screen(key, room)
        finally:
            await self.rooms.let_go(room)

    def keep_only(self, accounts: list[int]) -> None:
        """Drop when each draft was looked at for everyone who isn't in ``accounts`` (the
        switch is off, or the account was deleted)."""
        self._looked = {k: v for k, v in self._looked.items() if k[0] in accounts}
        self._nothing = {k: v for k, v in self._nothing.items() if k[0] in accounts}
