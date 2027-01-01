"""Every sender keeps what it sends, to be read again (issue #1981)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import Message, PushStore
from ontheclock.alerts_push.webpush import Delivery
from ontheclock.sealing import DataKey
from tests.unit import test_alerts_deadline_day as deadline
from tests.unit import test_alerts_draft_day as drafts
from tests.unit import test_alerts_loop as kickoff
from tests.unit import test_alerts_recap_day as recap
from tests.unit import test_alerts_saturday as saturday
from tests.unit import test_alerts_sunday as sunday


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))
    yield made
    made.close()


def rows(store: PushStore) -> list[Message]:
    """The store's clock is today's and the made-up weeks are in 2027: all are kept."""
    return store.messages(1)


def check(store: PushStore, sent: list[dict[str, str]], kind: str) -> None:
    [row] = rows(store)
    [message] = sent
    assert row.tag == message["tag"]
    assert row.tag.startswith(kind)
    assert (row.body, row.url, row.sent) == (message["body"], message["url"], True)


def test_the_kickoff_alert(store: PushStore) -> None:
    world = kickoff.World(store, kickoff.both_sunday(), kickoff.SUNDAY - timedelta(minutes=40))
    world.watch("1", Read(kickoff.week(kickoff.a_out(), ["A"])))
    world.run_to(kickoff.SUNDAY)
    check(store, world.sent, "kickoff-")
    assert rows(store)[0].until == int(kickoff.SUNDAY.timestamp())


@pytest.mark.parametrize("outcome", [Delivery.FAILED, Delivery.GONE])
def test_one_no_phone_took_is_kept_and_a_later_try_is_one_row(
    store: PushStore, outcome: Delivery
) -> None:
    world = kickoff.World(store, kickoff.both_sunday(), kickoff.SUNDAY - timedelta(minutes=40))
    world.watch("1", Read(kickoff.week(kickoff.a_out(), ["A"])))
    world.outcome = outcome
    world.run_to(kickoff.SUNDAY - timedelta(minutes=30))
    [row] = rows(store)
    assert not row.sent
    assert "Player A is out" in row.body
    if outcome is Delivery.FAILED:  # left due, so tried again
        world.outcome = Delivery.SENT
        world.run_to(kickoff.SUNDAY)
        check(store, world.sent, "kickoff-")


def test_a_write_that_fails_leaves_the_message_sent(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> None:
        raise OSError

    monkeypatch.setattr(store, "keep_message", broken)
    world = kickoff.World(store, kickoff.both_sunday(), kickoff.SUNDAY - timedelta(minutes=40))
    world.watch("1", Read(kickoff.week(kickoff.a_out(), ["A"])))
    world.run_to(kickoff.SUNDAY)
    assert len(world.sent) == 1


def test_the_saturday_message(store: PushStore) -> None:
    squad = [*kickoff.a_out(), kickoff.player("C", "BUF", 2.0)]
    world = saturday.world_at(store, Read(kickoff.week(squad, ["A", "C"])))
    world.run_to(saturday.SATURDAY + timedelta(hours=3))
    check(store, world.sent, "saturday-")


def test_the_waiver_message(store: PushStore) -> None:
    world = sunday.Sunday(store, sunday.both(), sunday.EARLY - timedelta(hours=3))
    world.want("1", sunday.one_move())
    world.run_to(sunday.LATE)
    check(store, world.sent, "waivers-")


async def test_the_week_recap(store: PushStore) -> None:
    recap.on(store, "America/Chicago")
    fakes = recap.Fakes(store)
    await recap.run(fakes, recap.at("America/Chicago", 14, 9), recap.at("America/Chicago", 14, 10))
    check(store, fakes.sent, "recap-")


async def test_the_draft_reminder(store: PushStore) -> None:
    zone = "America/Chicago"
    drafts.on(store, zone)
    fakes = drafts.Fakes(store)
    fakes.drafts = [drafts.draft(drafts.at(zone, 28, 19))]
    await drafts.run(fakes, drafts.at(zone, 27, 19), drafts.at(zone, 27, 20))
    check(store, fakes.sent, "draft-")


async def test_the_trade_deadline(store: PushStore) -> None:
    deadline.on(store)
    fakes = deadline.Fakes(store)
    fakes.sleeper()
    await deadline.run(fakes, deadline.at(19, 0), deadline.at(22, 0))
    check(store, fakes.sent, "deadline-")
