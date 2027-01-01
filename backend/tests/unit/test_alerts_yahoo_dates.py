"""Draft day, trade deadline and week recap alerts for a Yahoo league (issue #1467)."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.adapters.yahoo.season_api import YahooSignedOutError, YahooUnavailableError
from ontheclock.alerts_push import yahoo_drafts
from ontheclock.alerts_push.deadline_day import DeadlineAlerts
from ontheclock.alerts_push.recap_day import RecapAlerts
from ontheclock.alerts_push.store import League, PushStore, Setting
from ontheclock.alerts_push.webpush import Delivery, Sender, Subscription
from ontheclock.alerts_push.yahoo import (
    READS_PER_CHECK,
    YahooDeadlines,
    YahooReader,
    YahooRecaps,
)
from ontheclock.alerts_push.yahoo_drafts import YahooDraftReminders
from ontheclock.api import waivers
from ontheclock.main import _yahoo_alert_reader
from ontheclock.waivers.matchup import Slate
from tests.unit.test_alerts_loop import device, store  # noqa: F401  (a fixture)
from tests.yahoo_season.app import YAHOO, bearer, connect, made_up_world, make_account, settings
from tests.yahoo_season.fake_yahoo import LEAGUE_IDS, FakeYahoo

ZONE = "America/Chicago"
SEASON = 2027
LID = "471000000001"
DRAFT = datetime(2027, 8, 28, 0, 0, tzinfo=UTC)  # Friday 7 PM in Chicago
CLOSES = date(2027, 11, 20)  # a Saturday
TUESDAY = datetime(2027, 9, 28, 14, 0, tzinfo=UTC)  # 9 AM in Chicago
FIVE = timedelta(minutes=5)


class Yahoo:
    """Stands in for the accounts and their Yahoo clients; counts the calls."""

    def __init__(self) -> None:
        self.now = DRAFT - timedelta(days=3)
        self.connected: datetime | None = self.now - timedelta(days=30)
        self.on = True
        self.calls: Counter[str] = Counter()
        self.name = "Zzsecret League"
        self.status = "predraft"
        self.draft_time: datetime | None = DRAFT
        self.deadline: str | None = CLOSES.isoformat()
        self.current_week = 1
        self.finished = 0
        self.spot = 3
        self.failing = False
        self.leagues: dict[int, list[str]] = {}
        self.reader = YahooReader(
            lambda: self,  # type: ignore[arg-type, return-value]
            SimpleNamespace(),  # type: ignore[arg-type]
            lambda _person: SimpleNamespace(),  # type: ignore[arg-type, return-value]
            allowed=lambda _: self.on,
            clock=lambda: self.now,
        )

    def connected_at(self, _: int) -> datetime | None:
        return self.connected

    def person(self, account: int) -> Any:
        ids = self.leagues.get(account, [LID])

        async def settings_of(league_id: str) -> dict[str, Any]:
            self.calls["settings"] += 1
            if self.failing:
                raise YahooUnavailableError("down")
            return self._league(league_id)

        async def my_leagues() -> list[dict[str, Any]]:
            self.calls["leagues"] += 1
            return [self._league(i) for i in ids]

        async def setup_facts(_: str) -> tuple[dict[str, Any], dict[str, Any]]:
            self.calls["setup"] += 2
            return {}, {"type": "snake", "draft_order": {"me": self.spot}}

        client = SimpleNamespace(
            settings_of=settings_of, my_leagues=my_leagues, setup_facts=setup_facts
        )
        return SimpleNamespace(client=client)

    def _league(self, league_id: str) -> dict[str, Any]:
        start = None if self.draft_time is None else str(int(self.draft_time.timestamp()))
        return {
            "league_key": f"{league_id[:3]}.l.{int(league_id[3:])}",
            "name": self.name,
            "season": str(SEASON),
            "draft_status": self.status,
            "start_week": "1",
            "end_week": "17",
            "current_week": self.current_week,
            "is_finished": self.finished,
            "settings": {"draft_time": start, "trade_end_date": self.deadline},
        }


class Phone(Sender):
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.outcome = Delivery.SENT

    async def send(self, subscription: Subscription, payload: bytes, *, ttl: int) -> Delivery:
        assert ttl > 0
        if self.outcome is Delivery.SENT:
            self.sent.append(json.loads(payload))
        return self.outcome


class Weeks:
    def __init__(self, yahoo: Yahoo, week: int = 1) -> None:
        self.yahoo, self.week = yahoo, week

    async def upcoming(self) -> Slate:
        return Slate(SEASON, self.week, {"KC": self.yahoo.now + timedelta(days=3)})

    async def ended(self) -> None:
        return None


def drafting(push: PushStore) -> tuple[Yahoo, Phone, YahooDraftReminders]:
    yahoo, phone = Yahoo(), Phone()
    push.add(1, device("phone1"))
    push.save_setting(1, Setting(drafts=True, zone=ZONE))
    return yahoo, phone, again(push, yahoo, phone)


def again(push: PushStore, yahoo: Yahoo, phone: Phone) -> YahooDraftReminders:
    return YahooDraftReminders(push, phone, yahoo.reader, active=lambda _: True)


def run(tick: Any, yahoo: Yahoo, until: datetime, step: timedelta = FIVE) -> None:
    async def go() -> None:
        while yahoo.now <= until:
            await tick.tick(yahoo.now)
            yahoo.now += step

    asyncio.run(go())


def test_a_draft_is_announced_the_evening_before_and_an_hour_before(
    store: PushStore,  # noqa: F811
) -> None:
    yahoo, phone, reminders = drafting(store)
    run(reminders, yahoo, DRAFT - timedelta(hours=20))
    assert [(m["title"], m["body"], m["url"]) for m in phone.sent] == [
        ("Draft Friday at 7:00 PM", "Zzsecret League. You pick 3rd.", "/app/")
    ]
    run(reminders, yahoo, DRAFT + timedelta(hours=1))
    assert [m["title"] for m in phone.sent[1:]] == ["Your draft starts at 7:00 PM"]
    # Nothing Yahoo said is written down: only what was sent, when, under a hashed tag.
    assert store.draft_notes(1) == []
    told = store.setting(1).yahoo_told
    assert [(what, tag == store.tag_of("yahoo", LID)) for tag, what, _ in told] == [
        ("day", True),
        ("hour", True),
    ]
    assert all(at != DRAFT.timestamp() for _, _, at in told)


@pytest.mark.parametrize("before", [timedelta(hours=20), timedelta(minutes=30)])
def test_a_restart_sends_nothing_twice(
    store: PushStore,  # noqa: F811
    before: timedelta,
) -> None:
    yahoo, phone, reminders = drafting(store)
    yahoo.now = DRAFT - max(before, timedelta(minutes=50))
    run(reminders, yahoo, yahoo.now + FIVE)
    assert len(phone.sent) == 1
    run(again(store, yahoo, phone), yahoo, yahoo.now + timedelta(minutes=15))
    assert len(phone.sent) == 1


def test_a_moved_draft_is_said(store: PushStore) -> None:  # noqa: F811
    yahoo, phone, reminders = drafting(store)
    run(reminders, yahoo, DRAFT - timedelta(hours=22))
    yahoo.draft_time = DRAFT + timedelta(days=2)
    run(reminders, yahoo, yahoo.now + timedelta(hours=25), timedelta(minutes=20))
    assert phone.sent[1]["title"].startswith("Draft moved to Sun 7:00 PM")


@pytest.mark.parametrize("moved", [timedelta(minutes=-90), timedelta(days=1)])
def test_a_draft_moved_on_the_day_is_read_again_within_the_hour(
    store: PushStore,  # noqa: F811
    moved: timedelta,
) -> None:
    yahoo, phone, reminders = drafting(store)
    run(reminders, yahoo, DRAFT - timedelta(hours=7))
    said = len(phone.sent)
    yahoo.draft_time = DRAFT + moved
    run(reminders, yahoo, yahoo.now + timedelta(minutes=65))
    assert [m["title"][:11] for m in phone.sent[said:]] == ["Draft moved"]


def test_a_draft_days_away_is_read_once_a_day(store: PushStore) -> None:  # noqa: F811
    yahoo, _, reminders = drafting(store)
    run(reminders, yahoo, yahoo.now + timedelta(hours=20))
    assert yahoo.calls["settings"] == 1


@pytest.mark.parametrize("end", ["disconnected", "switched off", "drafts off"])
def test_no_reminder_after_it_ends(
    store: PushStore,  # noqa: F811
    end: str,
) -> None:
    yahoo, phone, reminders = drafting(store)
    run(reminders, yahoo, DRAFT - timedelta(days=2))  # the date is read and held
    if end == "disconnected":
        yahoo.connected = None
    elif end == "switched off":
        yahoo.on = False
    else:
        store.save_setting(1, Setting(zone=ZONE))
    run(reminders, yahoo, DRAFT)
    assert phone.sent == []


def test_a_reminder_that_didnt_get_out_is_tried_again(store: PushStore) -> None:  # noqa: F811
    yahoo, phone, reminders = drafting(store)
    yahoo.now = DRAFT - timedelta(hours=20)
    phone.outcome = Delivery.FAILED
    run(reminders, yahoo, yahoo.now)
    assert store.setting(1).yahoo_told == ()
    phone.outcome = Delivery.SENT
    run(reminders, yahoo, yahoo.now + FIVE)
    assert len(phone.sent) == 1


def test_a_phone_that_is_down_costs_no_more_calls(store: PushStore) -> None:  # noqa: F811
    yahoo, phone, reminders = drafting(store)
    phone.outcome = Delivery.FAILED
    yahoo.now = DRAFT - timedelta(minutes=59)
    run(reminders, yahoo, yahoo.now)
    first = sum(yahoo.calls.values())
    run(reminders, yahoo, DRAFT - timedelta(minutes=5))
    assert sum(yahoo.calls.values()) == first
    phone.outcome = Delivery.SENT
    yahoo.now = DRAFT - timedelta(minutes=4)
    run(reminders, yahoo, yahoo.now)
    assert [m["body"] for m in phone.sent] == ["Zzsecret League. You pick 3rd."]


def test_disconnecting_forgets_what_was_read(store: PushStore) -> None:  # noqa: F811
    yahoo, _, reminders = drafting(store)
    yahoo.now = DRAFT - timedelta(minutes=59)
    run(reminders, yahoo, yahoo.now)
    assert reminders._checked
    yahoo.connected = None
    run(reminders, yahoo, yahoo.now)
    assert (reminders._notes, reminders._checked) == ({}, {})


def test_disconnecting_forgets_what_was_told(store: PushStore) -> None:  # noqa: F811
    store.save_setting(1, Setting(drafts=True, yahoo_told=(("tag", "day", 1.0),)))
    store.unwatch_platform(1, "yahoo")
    assert store.setting(1).yahoo_told == ()
    assert store.setting(1).drafts


def watching(push: PushStore, **wants: Any) -> tuple[Yahoo, Phone]:
    yahoo, phone = Yahoo(), Phone()
    yahoo.status = "postdraft"
    push.add(1, device("phone1"))
    push.watch(1, League("yahoo", LID, zone=ZONE, **wants))
    return yahoo, phone


def deadlines(push: PushStore, yahoo: Yahoo, phone: Phone) -> DeadlineAlerts:
    return DeadlineAlerts(
        push,
        phone,
        Weeks(yahoo, 11),
        {"yahoo": YahooDeadlines(yahoo.reader, push)},
        active=lambda _: True,
    )


def test_the_trade_deadline_is_told_once_two_days_before(store: PushStore) -> None:  # noqa: F811
    yahoo, phone = watching(store, waivers=True)
    alerts = deadlines(store, yahoo, phone)
    yahoo.now = datetime(2027, 11, 17, 12, 0, tzinfo=UTC)
    run(alerts, yahoo, datetime(2027, 11, 18, 17, 55, tzinfo=UTC), timedelta(minutes=15))
    assert phone.sent == []  # noon in Chicago is 18:00 UTC
    run(alerts, yahoo, datetime(2027, 11, 21, 0, 0, tzinfo=UTC), timedelta(minutes=15))
    assert [(m["title"], m["body"], m["url"]) for m in phone.sent] == [
        (
            "Trades close Saturday",
            "Zzsecret League: Saturday, November 20.",
            f"/app/league/#trade/yahoo/{LID}",
        )
    ]
    kept = store.leagues(1)[0]
    assert kept.title == ""
    assert "2027-11-20" not in kept.deadline


def test_a_moved_deadline_is_told_again_and_a_restart_isnt(
    store: PushStore,  # noqa: F811
) -> None:
    yahoo, phone = watching(store, waivers=True)
    yahoo.now = datetime(2027, 11, 18, 18, 0, tzinfo=UTC)
    run(deadlines(store, yahoo, phone), yahoo, yahoo.now)
    run(deadlines(store, yahoo, phone), yahoo, yahoo.now)
    assert len(phone.sent) == 1
    yahoo.deadline = "2027-11-21"
    yahoo.now += timedelta(days=1, hours=1)
    run(deadlines(store, yahoo, phone), yahoo, yahoo.now)
    assert len(phone.sent) == 2


@pytest.mark.parametrize("zone", ["America/Los_Angeles", "Europe/London"])
def test_the_deadlines_day_is_yahoos_wherever_the_phone_is(
    store: PushStore,  # noqa: F811
    zone: str,
) -> None:
    yahoo, phone = watching(store, waivers=True)
    store.watch(1, League("yahoo", LID, zone=zone, waivers=True))
    yahoo.now = datetime(2027, 11, 18, 20, 30, tzinfo=UTC)
    run(deadlines(store, yahoo, phone), yahoo, yahoo.now)
    assert [m["body"] for m in phone.sent] == ["Zzsecret League: Saturday, November 20."]


def recaps(push: PushStore, yahoo: Yahoo, phone: Phone, week: int) -> RecapAlerts:
    return RecapAlerts(
        push, phone, Weeks(yahoo, week), {"yahoo": YahooRecaps(yahoo.reader)}, active=lambda _: True
    )


def test_the_recap_waits_for_the_week_to_be_final_and_is_told_once(
    store: PushStore,  # noqa: F811
) -> None:
    yahoo, phone = watching(store, recap=True)
    yahoo.now, yahoo.current_week = TUESDAY, 3
    alerts = recaps(store, yahoo, phone, 4)
    run(alerts, yahoo, TUESDAY + timedelta(minutes=30))
    assert phone.sent == []
    yahoo.current_week = 4
    run(alerts, yahoo, TUESDAY + timedelta(hours=8))
    run(recaps(store, yahoo, phone, 4), yahoo, TUESDAY + timedelta(hours=9))
    assert [(m["title"], m["body"], m["url"]) for m in phone.sent] == [
        (
            "Your week 3 recap is ready",
            "Zzsecret League: see how it went.",
            f"/app/league/#week-recap/yahoo/{LID}",
        )
    ]


@pytest.mark.parametrize("end", ["disconnected", "switched off"])
def test_no_recap_or_deadline_after_it_ends(
    store: PushStore,  # noqa: F811
    end: str,
) -> None:
    yahoo, phone = watching(store, recap=True, waivers=True)
    if end == "disconnected":
        yahoo.connected = None
    else:
        yahoo.on = False
    yahoo.current_week = 4
    yahoo.now = TUESDAY
    run(recaps(store, yahoo, phone, 4), yahoo, TUESDAY)
    yahoo.now = datetime(2027, 11, 18, 18, 0, tzinfo=UTC)
    run(deadlines(store, yahoo, phone), yahoo, yahoo.now)
    assert (phone.sent, sum(yahoo.calls.values())) == ([], 0)


def test_a_sign_in_yahoo_refuses_sends_nothing(store: PushStore) -> None:  # noqa: F811
    yahoo, phone = watching(store, waivers=True)
    person = yahoo.person

    def refused(account: int) -> Any:
        async def settings_of(_: str) -> dict[str, Any]:
            raise YahooSignedOutError("no")

        found = person(account)
        found.client.settings_of = settings_of
        return found

    yahoo.person = refused  # type: ignore[method-assign]
    yahoo.now = datetime(2027, 11, 18, 18, 0, tzinfo=UTC)
    run(deadlines(store, yahoo, phone), yahoo, yahoo.now)
    assert phone.sent == []


def test_a_failing_league_is_asked_for_once_an_hour(store: PushStore) -> None:  # noqa: F811
    yahoo, phone = watching(store, waivers=True)
    yahoo.failing = True
    yahoo.now = datetime(2027, 11, 10, 15, 0, tzinfo=UTC)
    run(deadlines(store, yahoo, phone), yahoo, yahoo.now + timedelta(minutes=170))
    assert yahoo.calls["settings"] == 3


def test_a_hundred_watched_leagues_take_few_calls_a_day(store: PushStore) -> None:  # noqa: F811
    yahoo, phone = Yahoo(), Phone()
    yahoo.status = "postdraft"
    yahoo.current_week = 4
    for account in range(1, 11):
        ids = [f"471{account * 100 + n:09d}" for n in range(10)]
        yahoo.leagues[account] = ids
        store.add(account, device(f"p{account}"))
        store.save_setting(account, Setting(drafts=True, zone=ZONE))
        for league_id in ids:
            store.watch(account, League("yahoo", league_id, zone=ZONE, waivers=True, recap=True))
    extras: list[YahooDraftReminders | RecapAlerts | DeadlineAlerts] = [
        YahooDraftReminders(store, phone, yahoo.reader, active=lambda _: True),
        recaps(store, yahoo, phone, 4),
        deadlines(store, yahoo, phone),
    ]
    per_check: list[int] = []

    async def day(start: datetime) -> int:
        before = sum(yahoo.calls.values())
        yahoo.now = start
        while yahoo.now < start + timedelta(days=1):
            was = sum(yahoo.calls.values())
            for extra in extras:
                await extra.tick(yahoo.now)
            per_check.append(sum(yahoo.calls.values()) - was)
            yahoo.now += FIVE
        return sum(yahoo.calls.values()) - before

    tuesday = asyncio.run(day(TUESDAY.replace(hour=5)))
    wednesday = asyncio.run(day(TUESDAY.replace(hour=5) + timedelta(days=1)))
    assert max(per_check) <= READS_PER_CHECK
    # A day: each league's settings once, and each account's list of leagues once. On
    # Tuesday the recap reads a league again if the answer held is over an hour old.
    assert tuesday <= 210, tuesday
    assert wednesday <= 110, wednesday
    recap_bodies = [m for m in phone.sent if "recap" in m["title"]]
    assert len(recap_bodies) == 10  # every account told once, all ten leagues in it


def test_big_accounts_dont_keep_the_others_waiting(
    store: PushStore,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    yahoo, phone = Yahoo(), Phone()
    yahoo.now, yahoo.current_week = TUESDAY, 4
    for account in range(1, 16):
        ids = [f"471{account:04d}{n:05d}" for n in range(10 if account < 15 else 1)]
        store.add(account, device(f"p{account}"))
        for league_id in ids:
            store.watch(account, League("yahoo", league_id, zone=ZONE, recap=True))
    everyone = yahoo._league
    yahoo.status = "postdraft"
    # Fourteen accounts whose leagues never drafted, ahead of one whose league did.

    def league(league_id: str) -> dict[str, Any]:
        drafted = league_id[3:7] == "0015"
        return {**everyone(league_id), "draft_status": "postdraft" if drafted else "predraft"}

    monkeypatch.setattr(yahoo, "_league", league)
    run(recaps(store, yahoo, phone, 4), yahoo, TUESDAY + timedelta(minutes=30))
    assert [m["title"] for m in phone.sent] == ["Your week 3 recap is ready"]
    run(recaps(store, yahoo, phone, 4), yahoo, TUESDAY + timedelta(hours=11))
    # Each undrafted league is looked at once, not every hour (twice over: a new reader
    # of the recaps shares what the first held).
    assert yahoo.calls["settings"] <= 141


# ------------------------------------------------------------------- the real routes


@pytest.fixture
def server(tmp_path: Path) -> Iterator[tuple[FastAPI, TestClient, str, int]]:
    account, key = make_account(tmp_path, "jake")
    with made_up_world(FakeYahoo(), settings(tmp_path)) as (app, api):
        yield app, api, key, account


def test_yahoos_own_answers_are_read(server: tuple[FastAPI, TestClient, str, int]) -> None:
    app, api, key, account = server
    connect(api, key)
    reader = _yahoo_alert_reader(app, waivers.get_waivers_of(app), waivers.game_lines_of(app))

    async def read() -> Any:
        return await reader.leagues(account), await reader.facts(account, LEAGUE_IDS[0])

    listed, facts = asyncio.run(read())
    assert LEAGUE_IDS[0] in [x.league_id for x in listed]
    assert facts is not None
    assert facts.name == "Zzsecret League"
    assert facts.status == "in_season"
    assert facts.draft_time == 1756600000
    assert api.delete(f"{YAHOO}/account", headers=bearer(key)).status_code == 200
    assert asyncio.run(read()) == (None, None)


def test_the_switches_work_for_a_yahoo_league(
    server: tuple[FastAPI, TestClient, str, int],
) -> None:
    app, api, key, account = server
    connect(api, key)
    body = {"platform": "yahoo", "leagueId": LEAGUE_IDS[0], "on": True}
    api.post("/api/v1/alerts/leagues", json=body | {"recap": True}, headers=bearer(key))
    for path, sent in [
        ("kinds", {"kind": "waivers", "on": True}),
        ("leagues/leave", {"platform": "yahoo", "leagueId": LEAGUE_IDS[0], "out": True}),
    ]:
        answer = api.post(f"/api/v1/alerts/{path}", json=sent, headers=bearer(key))
        assert answer.status_code == 200, answer.text
    kept: League = app.state.alerts_store.leagues(account)[0]
    assert (kept.waivers, kept.recap, kept.muted) == (True, True, True)
    assert not replace(kept, muted=False).title


@pytest.mark.usefixtures("hand_clock")
def test_a_yahoo_reminder_still_being_sent_at_the_time_limit_is_delivered(
    store: PushStore,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yahoo_drafts, "RUN_SECONDS", 0.5)
    yahoo, phone, reminders = drafting(store)
    send = phone.send

    async def slow(subscription: Subscription, payload: bytes, *, ttl: int) -> Delivery:
        await asyncio.sleep(0.8)
        return await send(subscription, payload, ttl=ttl)

    phone.send = slow  # type: ignore[method-assign]
    run(reminders, yahoo, DRAFT - timedelta(hours=20))
    assert len(phone.sent) == 1
