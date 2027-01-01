"""The weekly off-season news message (#3046), with a moved clock."""

from __future__ import annotations

import contextlib
import json
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from ontheclock.alerts_push.news_day import NewsAlerts, what_happened
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.alerts_push.webpush import Delivery, Subscription
from ontheclock.api.league_news import LeagueNewsOut, LeagueNewsRow
from ontheclock.sealing import DataKey
from tests.unit.push_forms import both_forms

ZONES = [f"Etc/GMT{offset:+d}" for offset in range(-10, 11)]
PHONE = Subscription("https://web.push.apple.com/a", "p", "a")


def row(name: str = "Al Runner", *, mine: bool = False, team: str = "Team Beta") -> LeagueNewsRow:
    return LeagueNewsRow(
        player_id=name,
        name=name,
        position="RB",
        club="NYJ",
        kind="club",
        before="KC",
        after="NYJ",
        day="2027-03-08",
        team=team,
        mine=mine,
        round=7,
        drafted_by=None,
        beside=None,
    )


class Fakes:
    def __init__(self, store: PushStore) -> None:
        self.store = store
        self.rows: dict[str, list[LeagueNewsRow]] = {"1": [row(mine=True)]}
        self.state = "ok"
        self.sent: list[dict[str, str]] = []
        self.outcome = Delivery.SENT
        self.reads: list[tuple[str, str | None]] = []

    async def read(self, league_id: str, user: str | None) -> LeagueNewsOut:
        self.reads.append((league_id, user))
        return LeagueNewsOut(
            state=self.state,  # type: ignore[arg-type]
            start="2027-03-03",
            end="2027-03-09",
            weeks=40,
            rows=self.rows.get(league_id, []),
        )

    async def send(self, device: Subscription, payload: bytes, *, ttl: int) -> Delivery:
        if self.outcome is Delivery.SENT:
            both_forms(payload)
            self.sent.append(json.loads(payload))
        return self.outcome

    def alerts(self) -> NewsAlerts:
        return NewsAlerts(self.store, self, self.read, active=lambda _: True)  # type: ignore[arg-type]


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    with contextlib.closing(PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))) as made:
        yield made


def on(store: PushStore, zone: str = "America/Chicago", *leagues: str, news: bool = True) -> None:
    store.add(1, PHONE)
    for number in leagues or ("1",):
        store.watch(1, League("sleeper", number, "jo", zone=zone))
    if news:
        store.update_setting(1, lambda x: x.__class__(news=True, zone=zone), create=True)


def at(zone: str, month: int, day: int, hour: int = 0) -> datetime:
    """March 2027: the 9th is a Tuesday."""
    return datetime(2027, month, day, hour, tzinfo=ZoneInfo(zone))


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
async def test_once_a_week_on_tuesday_from_nine_in_every_zone(store: PushStore, zone: str) -> None:
    on(store, zone)
    fakes = Fakes(store)
    said = await run(fakes, at(zone, 3, 8), at(zone, 3, 20))
    assert said == [at(zone, 3, 9, 9), at(zone, 3, 16, 9)]
    assert fakes.sent[0]["title"] == "Al Runner: now with the Jets"
    assert fakes.sent[0]["body"] == "Yours, round 7."
    assert fakes.sent[0]["url"] == "/app/league/#week/sleeper/1/jo"


async def test_off_until_turned_on(store: PushStore) -> None:
    on(store, news=False)
    fakes = Fakes(store)
    assert await run(fakes, at("America/Chicago", 3, 8), at("America/Chicago", 3, 12)) == []
    assert fakes.reads == []


@pytest.mark.parametrize("month", [1, 10])
async def test_nothing_outside_february_to_september(store: PushStore, month: int) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    start = datetime(2027, month, 1, tzinfo=ZoneInfo(zone))
    assert await run(fakes, start, start + timedelta(days=14)) == []


@pytest.mark.parametrize(
    ("rows", "state"),
    [([], "ok"), ([row()], "ok"), ([row(mine=True)], "in_season")],
    ids=["a quiet week", "one leaguemate's row", "the season is on"],
)
async def test_a_week_with_too_little_says_nothing(
    store: PushStore, rows: list[LeagueNewsRow], state: str
) -> None:
    on(store)
    fakes = Fakes(store)
    fakes.rows, fakes.state = {"1": rows}, state
    assert await run(fakes, at("America/Chicago", 3, 9), at("America/Chicago", 3, 9, 22)) == []


async def test_two_leaguemates_rows_are_enough(store: PushStore) -> None:
    on(store)
    fakes = Fakes(store)
    fakes.rows = {"1": [row(), row("Bo Catcher", team="Gamma")]}
    await fakes.alerts().tick(at("America/Chicago", 3, 9, 9))
    assert fakes.sent[0]["body"] == "Team Beta, round 7. 1 more in your league in the last 7 days."


async def test_one_message_from_the_league_with_the_most_of_yours(store: PushStore) -> None:
    on(store, "America/Chicago", "1", "2")
    fakes = Fakes(store)
    fakes.rows = {"1": [row(), row("B")], "2": [row("Mine Man", mine=True)]}
    await fakes.alerts().tick(at("America/Chicago", 3, 9, 9))
    assert [x["title"] for x in fakes.sent] == ["Mine Man: now with the Jets"]
    assert fakes.reads == [("1", "jo"), ("2", "jo")]


async def test_a_muted_league_is_not_read(store: PushStore) -> None:
    on(store, "America/Chicago", "1", "2")
    store.mute(1, "sleeper", "1", True)
    fakes = Fakes(store)
    fakes.rows["2"] = [row("Mine Man", mine=True)]
    await fakes.alerts().tick(at("America/Chicago", 3, 9, 9))
    assert [x["title"] for x in fakes.sent] == ["Mine Man: now with the Jets"]
    assert fakes.reads == [("2", "jo")]


async def test_a_failed_push_is_tried_again(store: PushStore) -> None:
    on(store)
    fakes = Fakes(store)
    fakes.outcome = Delivery.FAILED
    await fakes.alerts().tick(at("America/Chicago", 3, 9, 9))
    assert store.setting(1).news_told == 0
    fakes.outcome = Delivery.SENT
    await fakes.alerts().tick(at("America/Chicago", 3, 9, 10))
    assert len(fakes.sent) == 1


@pytest.mark.parametrize(
    ("kind", "before", "after", "said"),
    [
        ("gone", "KC", None, "is without a club"),
        ("starter", "2", "1st", "now 1st on the depth chart"),
        ("not_starter", "1", None, "is off the depth chart"),
        ("hurt", None, "IR", "now listed as IR"),
        ("back", "IR", None, "no longer listed as IR"),
        ("rose", None, None, "picked a round or more earlier than a week before"),
        ("rookie", None, "Jets", "rookie RB where Al Runner plays"),
    ],
)
def test_the_title_words(kind: str, before: str | None, after: str | None, said: str) -> None:
    made = row().model_copy(
        update={"kind": kind, "before": before, "after": after, "beside": "Al Runner"}
    )
    assert what_happened(made) == said


async def test_an_espn_league_is_read_from_the_accounts_copy(store: PushStore) -> None:
    on(store, "America/Chicago")
    store.unwatch(1, "sleeper", "1")
    store.watch(1, League("espn", "77", "", zone="America/Chicago"))
    fakes = Fakes(store)
    asked: list[tuple[int, str]] = []

    async def espn(account: int, league_id: str) -> LeagueNewsOut:
        asked.append((account, league_id))
        return LeagueNewsOut(
            state="ok", start="2027-03-03", end="2027-03-09", weeks=40, rows=[row(mine=True)]
        )

    alerts = NewsAlerts(store, fakes, fakes.read, active=lambda _: True, espn=espn)  # type: ignore[arg-type]
    await alerts.tick(at("America/Chicago", 3, 9, 9))
    assert asked == [(1, "77")]
    assert fakes.reads == []
    assert fakes.sent[0]["url"] == "/app/league/#week/espn/77"
