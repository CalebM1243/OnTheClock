"""The Tuesday week recap alert (issue #1107), with a moved clock."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock import main
from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.fair import current_turn
from ontheclock.alerts_push import loop as alert_loop
from ontheclock.alerts_push import recap_day
from ontheclock.alerts_push.deadline_day import DeadlineAlerts
from ontheclock.alerts_push.draft_day import DraftReminders
from ontheclock.alerts_push.loop import AlertLoop
from ontheclock.alerts_push.recap_day import RecapAlerts, Weekly
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.webpush import Delivery, Subscription
from ontheclock.api import transactions
from ontheclock.api.alerts import Alerts
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.transactions.report import Card
from ontheclock.transactions.service import TransactionsNotReadyError
from ontheclock.waivers.matchup import Slate
from tests.unit.push_forms import both_forms

ZONES = [f"Etc/GMT{offset:+d}" for offset in range(-10, 11)]
"""UTC+10 down to UTC-10 (the names' signs are the other way round)."""
PHONE = Subscription("https://web.push.apple.com/a", "p", "a")


class Fakes:
    def __init__(self, store: PushStore) -> None:
        self.store = store
        self.slate: int | None = 6
        self.done: int | None = None
        self.facts: Weekly | None = Weekly(2027, 5, "Alpha escapes Beta")
        self.sent: list[dict[str, str]] = []
        self.outcome = Delivery.SENT
        self.reads: list[tuple[int, str | None]] = []
        self.hangs: set[int] = set()

    async def upcoming(self) -> Slate | None:
        return None if self.slate is None else Slate(2027, self.slate, {})

    async def ended(self) -> Slate | None:
        return None if self.done is None else Slate(2027, self.done, {})

    async def read(self, account: int, league: League) -> Weekly | None:
        self.reads.append((account, current_turn()))
        if account in self.hangs:
            await asyncio.sleep(60)
        return self.facts

    async def send(self, device: Subscription, payload: bytes, *, ttl: int) -> Delivery:
        if self.outcome is Delivery.SENT:
            both_forms(payload)
            self.sent.append(json.loads(payload))
        return self.outcome

    def alerts(self) -> RecapAlerts:
        readers = {"sleeper": self.read}
        return RecapAlerts(self.store, self, self, readers, active=lambda _: True)  # type: ignore[arg-type]


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    with contextlib.closing(PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))) as made:
        yield made


def on(store: PushStore, zone: str, number: str = "1", *, recap: bool = True) -> League:
    store.add(1, PHONE)
    league = League("sleeper", number, "jo", zone=zone, title=f"Secret {number}", recap=recap)
    store.watch(1, league)
    return league


def at(zone: str, day: int, hour: int, minute: int = 0) -> datetime:
    """September 2027: the 14th is a Tuesday."""
    return datetime(2027, 9, day, hour, minute, tzinfo=ZoneInfo(zone))


async def run(fakes: Fakes, start: datetime, end: datetime) -> list[datetime]:
    """Check every half hour with a new object each time, as after a restart."""
    said = []
    now = start
    while now <= end:
        before = len(fakes.sent)
        await fakes.alerts().tick(now)
        said += [now] * (len(fakes.sent) - before)
        now += timedelta(minutes=30)
    return said


@pytest.mark.parametrize("zone", ZONES)
async def test_once_on_tuesday_from_nine_in_every_zone(store: PushStore, zone: str) -> None:
    on(store, zone)
    fakes = Fakes(store)
    assert await run(fakes, at(zone, 13, 0), at(zone, 19, 0)) == [at(zone, 14, 9)]
    assert fakes.sent[0]["title"] == "Alpha escapes Beta"
    assert fakes.sent[0]["body"] == "Week 5 recap is ready."
    assert fakes.sent[0]["url"] == "/app/league/#week-recap/sleeper/1/jo"


async def test_the_seasons_last_week_gets_its_recap(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.slate, fakes.done = None, 19
    fakes.facts = Weekly(2027, 18, "Champions")
    assert await run(fakes, at(zone, 14, 8), at(zone, 14, 12)) == [at(zone, 14, 9)]
    assert fakes.sent[0]["body"] == "Week 18 recap is ready."


async def test_not_before_the_week_is_finished(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.facts = Weekly(2027, 4, "Old news")  # a Tuesday game still to come
    assert await run(fakes, at(zone, 14, 9), at(zone, 14, 22)) == []
    fakes.facts = Weekly(2027, 5, "Alpha escapes Beta")
    assert await run(fakes, at(zone, 15, 8), at(zone, 15, 12)) == [at(zone, 15, 9)]


@pytest.mark.parametrize(
    ("slate", "facts"),
    [(None, Weekly(2027, 17, "x")), (1, None), (6, None), (6, Weekly(2026, 5, "x"))],
    ids=["season over", "week 1 ahead", "nothing kept", "last season"],
)
async def test_nothing_to_tell_sends_nothing(
    store: PushStore, slate: int | None, facts: Weekly | None
) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.slate, fakes.facts = slate, facts
    assert await run(fakes, at(zone, 14, 9), at(zone, 15, 21)) == []


async def test_off_until_turned_on_and_off_means_off(store: PushStore) -> None:
    zone = "America/Chicago"
    league = on(store, zone, recap=False)
    fakes = Fakes(store)
    assert await run(fakes, at(zone, 14, 9), at(zone, 14, 12)) == []
    assert not store.mark_recap(1, league, 202705)


async def test_leagues_ready_together_share_a_message(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    on(store, zone, "2")
    fakes = Fakes(store)
    assert len(await run(fakes, at(zone, 14, 9), at(zone, 14, 12))) == 1
    assert fakes.sent[0]["body"] == "Week 5 recaps are ready: Secret 1, Secret 2."


async def test_a_failed_push_is_tried_again_and_a_told_week_stays_told(store: PushStore) -> None:
    zone = "America/Chicago"
    league = on(store, zone)
    fakes = Fakes(store)
    fakes.outcome = Delivery.FAILED
    await fakes.alerts().tick(at(zone, 14, 9))
    fakes.outcome = Delivery.SENT
    await fakes.alerts().tick(at(zone, 14, 10))
    assert len(fakes.sent) == 1
    # Changing another switch, or a stale write of what was read, doesn't forget it.
    store.watch(1, replace(league, waivers=True))
    store.remember(1, replace(league, week=5))
    await fakes.alerts().tick(at(zone, 14, 11))
    assert len(fakes.sent) == 1


async def test_no_team_name_is_in_the_file(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    await Fakes(store).alerts().tick(at(zone, 14, 9))
    store.close()
    assert b"Secret" not in b"".join(p.read_bytes() for p in store.path.parent.iterdir())


async def test_a_league_with_nothing_to_tell_is_asked_again_only_each_hour(
    store: PushStore,
) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.facts = Weekly(2027, 4, "Old news")
    alerts = fakes.alerts()
    for minute in range(120):
        await alerts.tick(at(zone, 14, 9) + timedelta(minutes=minute))
    assert len(fakes.reads) == 2


async def test_a_check_reads_few_leagues_and_the_next_goes_on(store: PushStore) -> None:
    zone = "America/Chicago"
    for account in range(1, 13):
        store.add(account, replace(PHONE, endpoint=f"{PHONE.endpoint}{account}"))
        league = League("sleeper", str(account), "jo", zone=zone, title="Mine", recap=True)
        store.watch(account, league)
    fakes = Fakes(store)
    alerts = fakes.alerts()
    for minute, reached in ((0, 5), (1, 10), (2, 12)):
        await alerts.tick(at(zone, 14, 9, minute))
        assert len({account for account, _ in fakes.reads}) == reached
    assert len(fakes.sent) == 12


async def test_a_reads_calls_take_the_accounts_own_turn(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    await fakes.alerts().tick(at(zone, 14, 9))
    assert fakes.reads == [(1, "alert:1")]


@pytest.mark.usefixtures("hand_clock")
async def test_reads_that_hang_lose_no_message_and_nobody_behind_them(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(recap_day, "RUN_SECONDS", 0.1)
    zone = "America/Chicago"
    for account in (1, 2):
        store.add(account, replace(PHONE, endpoint=f"{PHONE.endpoint}{account}"))
        store.watch(account, League("sleeper", "1", "jo", zone=zone, recap=True))
    fakes = Fakes(store)
    fakes.hangs = {1}
    alerts = fakes.alerts()
    clock = asyncio.get_running_loop()
    began = clock.time()
    await alerts.tick(at(zone, 14, 9))
    await alerts.tick(at(zone, 14, 9, 1))
    assert clock.time() - began < 1  # the run's end stops the read, not only its own limit
    assert len(fakes.sent) == 1


async def test_a_recap_that_arrives_is_noted_as_use(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes, told = Fakes(store), list[int]()
    alerts = fakes.alerts()
    alerts.delivered = told.append
    fakes.outcome = Delivery.FAILED
    await alerts.tick(at(zone, 14, 9))
    assert told == []
    fakes.outcome = Delivery.SENT
    await alerts.tick(at(zone, 14, 9, 5))
    assert told == [1]


@pytest.mark.parametrize("why", [TransactionsNotReadyError("no"), NotFoundError("gone")])
async def test_a_league_that_cannot_be_told_is_read_once_an_hour(
    store: PushStore, monkeypatch: pytest.MonkeyPatch, why: Exception
) -> None:
    """The report card says "can't be graded" and "no such league" by raising: a whole
    season was read again at every check, all Tuesday and Wednesday."""
    zone, reads = "America/Chicago", list[str]()
    on(store, zone)

    class Cards:
        async def report(self, league_id: str) -> Card:
            reads.append(league_id)
            raise why

    monkeypatch.setattr(transactions, "get_service_of", lambda app: Cards())
    fakes = Fakes(store)
    readers = main._recap_readers(SimpleNamespace())  # type: ignore[arg-type]
    alerts = RecapAlerts(store, fakes, fakes, readers, active=lambda _: True)  # type: ignore[arg-type]
    for minutes in range(0, 180, 5):
        await alerts.tick(at(zone, 14, 9) + timedelta(minutes=minutes))
    assert len(reads) == 3


def test_every_kind_of_message_notes_the_account_as_used(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[AlertLoop] = []

    def spy(loop: AlertLoop | None) -> contextlib.AbstractAsyncContextManager[None]:
        if loop is not None:
            built.append(loop)
        return contextlib.nullcontext()

    monkeypatch.setattr(alert_loop, "running", spy)
    with TestClient(create_app(Settings(environment="test"))) as api:
        app = cast(FastAPI, api.app)
        app.state.alerts = Alerts(store=None, sender=None)  # type: ignore[arg-type]
        main._alert_loop(app)
    loop = built[-1]
    assert loop.delivered is not None
    for part in (loop.drafts, loop.recaps, loop.deadlines):
        assert isinstance(part, (DraftReminders, RecapAlerts, DeadlineAlerts))
        assert part.delivered is loop.delivered


def test_a_recap_never_clears_itself() -> None:
    """It stays until tapped: there is no moment it stops mattering."""
    assert "until" not in inspect.getsource(RecapAlerts._deliver)
