"""The kickoff message of a league with too many players (issue #1634)."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import PushStore
from ontheclock.waivers.roster_size import OverRoster
from tests.unit.test_alerts_loop import SUNDAY, World, a_out, both_sunday, fine, store, week

__all__ = ["store"]  # the fixture, used by name

LOCKED = "Drop a player first: your lineup is locked."


@pytest.mark.parametrize(
    ("over", "first"),
    [(OverRoster(1), [LOCKED]), (OverRoster(1, pickups_only=True), []), (None, [])],
    ids=["locked", "pickups-only", "within"],
)
def test_the_message_begins_with_the_drop(
    store: PushStore, over: OverRoster | None, first: list[str]
) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=60))
    world.watch("1", Read(replace(week(a_out(), ["A"]), over=over)))
    world.run_to(SUNDAY)
    assert [body.split("\n") for body in world.bodies] == [
        [*first, "Player A is out. Start Player B (+8.4)."]
    ]


def test_nothing_else_to_say_sends_nothing(store: PushStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=60))
    world.watch("1", Read(replace(week(fine(), ["A"]), over=OverRoster(1))))
    world.run_to(SUNDAY)
    assert world.sent == []
