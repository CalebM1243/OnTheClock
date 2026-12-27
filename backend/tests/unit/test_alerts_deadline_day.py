"""The message before a trade deadline (issue #1356), with a moved clock."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ontheclock.adapters.fair import ALERT, current_turn
from ontheclock.alerts_push import deadline_day
from ontheclock.alerts_push.deadline_day import (
    Deadline,
    DeadlineAlerts,
    SleeperDeadlines,
    espn_deadlines,
)
from ontheclock.alerts_push.store import Found, League, PushStore, Setting
from ontheclock.alerts_push.webpush import Delivery, Subscription
from ontheclock.sealing import DataKey
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.matchup import Slate
from tests.unit.push_forms import both_forms
from tests.unit.test_alerts_espn import kept
from tests.unit.test_espn_injury_news import SNAPSHOT

CHICAGO = "America/Chicago"
PHONE = Subscription("https://web.push.apple.com/a", "p", "a")
MONDAY_NIGHT = datetime(2027, 11, 22, 19, 15, tzinfo=ZoneInfo(CHICAGO))
"""The last game of week 11 of 2027."""
SETTINGS = {"trade_deadline": 11, "playoff_week_start": 15, "playoff_teams": 6}


class Fakes:
    """Sleeper, ESPN's kept read, the schedule and the push service."""

    def __init__(self, store: PushStore) -> None:
        self.store = store
        self.slate: Slate | None = Slate(
            2027, 11, {"BUF": MONDAY_NIGHT - timedelta(days=4), "MIA": MONDAY_NIGHT}
        )
        self.leagues: dict[str, Any] = {}
        self.espn: Kept | None = None
        self.sent: list[dict[str, str]] = []
        self.outcome = Delivery.SENT
        self.reads = 0
        self.turns: set[str | None] = set()
        self.down = False

    async def upcoming(self) -> Slate | None:
        return self.slate

    async def get_raw(self, path: str) -> Any:
        self.reads += 1
        self.turns.add(current_turn())
        if self.down:
            raise TimeoutError
        return self.leagues[path.removeprefix("/league/")]

    async def kept(self, account: int, league_id: str) -> Kept | None:
        self.reads += 1
        return self.espn

    async def send(self, device: Subscription, payload: bytes, *, ttl: int) -> Delivery:
        assert ttl >= 3600
        if self.outcome is Delivery.SENT:
            both_forms(payload)
            self.sent.append(json.loads(payload))
        return self.outcome

    def alerts(self) -> DeadlineAlerts:
        readers = {
            "sleeper": SleeperDeadlines(self),  # type: ignore[arg-type]
            "espn": espn_deadlines(self.kept),
        }
        return DeadlineAlerts(self.store, self, self, readers, active=lambda _: True)  # type: ignore[arg-type]

    def sleeper(self, number: str = "1", name: str = "Alpha", **settings: int) -> None:
        self.leagues[number] = {
            "name": name,
            "season": "2027",
            "status": "in_season",
            "total_rosters": 12,
            "settings": SETTINGS | settings,
        }

    def espn_closes(self, when: datetime | None, **more: Any) -> None:
        body = SNAPSHOT | {"season": 2027, "period": 11, "finalScoringPeriod": 17, **more}
        body["tradeDeadline"] = None if when is None else int(when.timestamp() * 1000)
        self.espn = replace(kept(week=11, body=body), season=2027)


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    with contextlib.closing(PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))) as made:
        yield made


@pytest.fixture
def fakes(store: PushStore) -> Fakes:
    return Fakes(store)


def on(
    store: PushStore, number: str = "1", platform: str = "sleeper", zone: str = CHICAGO, **more: Any
) -> League:
    store.add(1, PHONE)
    who = "jo" if platform == "sleeper" else ""
    league = League(platform, number, who, zone=zone, **({"waivers": True} | more))
    store.watch(1, league)
    return league


def at(day: int, hour: int, minute: int = 0, zone: str = CHICAGO, month: int = 11) -> datetime:
    """November 2027: the 20th is a Saturday, two days before Monday the 22nd."""
    return datetime(2027, month, day, hour, minute, tzinfo=ZoneInfo(zone))


async def run(fakes: Fakes, start: datetime, end: datetime, *, restart: bool = True) -> list[Any]:
    """Check every half hour (a new object each time, as after a restart); when it spoke."""
    said, now, alerts = [], start, fakes.alerts()
    while now <= end:
        before = len(fakes.sent)
        await (fakes.alerts() if restart else alerts).tick(now)
        said += [now] * (len(fakes.sent) - before)
        now = (now.astimezone(UTC) + timedelta(minutes=30)).astimezone(start.tzinfo)
    return said


@pytest.mark.parametrize("restart", [True, False])
@pytest.mark.parametrize("zone", [CHICAGO, "America/Los_Angeles", "America/New_York"])
async def test_sleeper_once_at_noon_two_days_before(
    store: PushStore, fakes: Fakes, zone: str, restart: bool
) -> None:
    on(store, zone=zone)
    fakes.sleeper()
    said = await run(fakes, at(15, 0, zone=zone), at(23, 0, zone=zone), restart=restart)
    assert said == [at(20, 12, zone=zone)]
    assert fakes.sent == [
        {
            "title": "Trades close Monday",
            "body": "Alpha: Monday, after the last game of week 11.",
            "url": "/app/league/#trade/sleeper/1/jo",
            "tag": f"deadline-{int(at(20, 12, zone=zone).timestamp())}",
            "until": int(MONDAY_NIGHT.timestamp()),
        }
    ]


async def test_espn_once_at_noon_two_days_before(store: PushStore, fakes: Fakes) -> None:
    on(store, "77", "espn", title="My Team")
    fakes.espn_closes(at(27, 11))
    assert await run(fakes, at(22, 0), at(28, 0)) == [at(25, 12)]
    assert fakes.sent[0]["body"] == "My Team: Saturday, November 27 at 11:00 AM."
    assert fakes.sent[0]["url"] == "/app/league/#trade/espn/77"


async def test_without_a_time_zone_the_time_is_eastern(store: PushStore, fakes: Fakes) -> None:
    on(store, "77", "espn", zone="")
    fakes.espn_closes(at(27, 11))
    await run(fakes, at(25, 12), at(25, 13))
    assert fakes.sent[0]["body"] == "ESPN league: Saturday, November 27 at 12:00 PM ET."


async def test_a_moved_espn_deadline_is_told_again(store: PushStore, fakes: Fakes) -> None:
    on(store, "77", "espn")
    fakes.espn_closes(at(27, 11))
    assert await run(fakes, at(24, 0), at(26, 0)) == [at(25, 12)]
    fakes.espn_closes(at(1, 11, month=12))
    assert await run(fakes, at(26, 0), at(2, 0, month=12)) == [at(29, 12)]
    assert "Wednesday, December 1" in fakes.sent[1]["body"]


async def test_a_moved_sleeper_week_is_told_again_and_a_moved_game_is_not(
    store: PushStore, fakes: Fakes
) -> None:
    on(store)
    fakes.sleeper()
    assert await run(fakes, at(20, 9), at(21, 0)) == [at(20, 12)]
    fakes.slate = Slate(2027, 11, {"BUF": MONDAY_NIGHT + timedelta(days=1)})
    assert await run(fakes, at(21, 0), at(23, 0)) == []
    fakes.sleeper(trade_deadline=12)
    fakes.slate = Slate(2027, 12, {"BUF": MONDAY_NIGHT + timedelta(days=7)})
    assert await run(fakes, at(23, 0), at(30, 0)) == [at(27, 12)]


@pytest.mark.parametrize(
    "settings",
    [
        {"trade_deadline": 0},
        {"trade_deadline": 99},
        {"trade_deadline": 12},
        {"trade_deadline": 10},
        {"playoff_week_start": 9, "playoff_teams": 2},
        {"type": 3},
        {"best_ball": 1},
        {"disable_trades": 1},
    ],
    ids=[
        "none",
        "99",
        "next week",
        "passed",
        "after its last week",
        "guillotine",
        "best ball",
        "off",
    ],
)
async def test_sleeper_leagues_with_nothing_to_say(
    store: PushStore, fakes: Fakes, settings: dict[str, Any]
) -> None:
    on(store)
    fakes.sleeper(**settings)
    assert await run(fakes, at(19, 0), at(23, 0)) == []


@pytest.mark.parametrize(
    "settings", [{"type": 1}, {"type": 2}, {"type": 2, "best_ball": 1}, {"playoff_week_start": 0}]
)
async def test_keeper_dynasty_and_no_playoff_leagues_are_told(
    store: PushStore, fakes: Fakes, settings: dict[str, Any]
) -> None:
    on(store)
    fakes.sleeper(**settings)
    assert await run(fakes, at(19, 0), at(23, 0)) == [at(20, 12)]


@pytest.mark.parametrize("change", [{"season": "2026"}, {"status": "complete"}, None])
async def test_an_old_finished_or_missing_sleeper_league_says_nothing(
    store: PushStore, fakes: Fakes, change: dict[str, str] | None
) -> None:
    on(store)
    fakes.sleeper()
    fakes.leagues["1"] = None if change is None else fakes.leagues["1"] | change
    assert await run(fakes, at(19, 0), at(23, 0)) == []


@pytest.mark.parametrize(
    "more",
    [
        {"finalScoringPeriod": 10},
        {"finalScoringPeriod": 11},
        {"leagueType": 6},
    ],
    ids=["over", "after its last week", "guillotine"],
)
async def test_espn_leagues_with_nothing_to_say(
    store: PushStore, fakes: Fakes, more: dict[str, Any]
) -> None:
    on(store, "77", "espn")
    fakes.espn_closes(at(24, 11), **more)  # a day and more after week 11's last game
    assert await run(fakes, at(21, 0), at(25, 0)) == []


async def test_espn_without_a_deadline_a_read_or_this_season_says_nothing(
    store: PushStore, fakes: Fakes
) -> None:
    on(store, "77", "espn")
    assert await run(fakes, at(24, 0), at(28, 0)) == []
    fakes.espn_closes(None)
    assert await run(fakes, at(24, 0), at(28, 0)) == []
    fakes.espn_closes(at(27, 11))
    assert fakes.espn is not None
    fakes.espn = replace(fakes.espn, season=2026)
    assert await run(fakes, at(24, 0), at(28, 0)) == []


async def test_leagues_due_together_share_a_message(store: PushStore, fakes: Fakes) -> None:
    on(store)
    on(store, "2")
    on(store, "77", "espn", title="My Team")
    fakes.sleeper()
    fakes.sleeper("2", "Be\nta")
    fakes.espn_closes(at(22, 17))
    assert await run(fakes, at(19, 0), at(23, 0)) == [at(20, 12)]
    assert fakes.sent[0]["body"].split("\n") == [
        "My Team: Monday, November 22 at 5:00 PM.",
        "Alpha: Monday, after the last game of week 11.",
        "Be ta: Monday, after the last game of week 11.",
    ]
    assert fakes.sent[0]["title"] == "Trades close Monday"
    # The league that closes first is named first; several open "Your leagues".
    assert fakes.sent[0]["url"] == "/app/league/#leagues"


async def test_leagues_that_close_on_different_days(store: PushStore, fakes: Fakes) -> None:
    on(store)
    on(store, "77", "espn", title="My Team")
    fakes.sleeper()
    fakes.espn_closes(at(21, 17))
    # The switch goes on once both are inside their two days.
    assert await run(fakes, at(20, 13), at(23, 0)) == [at(20, 13)]
    assert fakes.sent[0]["title"] == "Trades close soon"
    first, second = fakes.sent[0]["body"].split("\n")
    assert first == "My Team: Sunday, November 21 at 5:00 PM."
    assert second.startswith("Alpha: Monday")


async def test_the_switch_belongs_to_the_waiver_messages(store: PushStore, fakes: Fakes) -> None:
    fakes.sleeper()
    league = on(store, waivers=False)
    assert await run(fakes, at(20, 12), at(20, 14)) == []
    assert not store.mark_deadline(1, league, "x")
    on(store)  # turned on a day late: told by day
    assert await run(fakes, at(20, 22), at(22, 12)) == [at(21, 9)]


async def test_nothing_in_the_last_hour(store: PushStore, fakes: Fakes) -> None:
    on(store)
    fakes.sleeper()
    assert await run(fakes, at(22, 18, 30), at(22, 20)) == []


async def test_a_failed_push_or_read_is_tried_again(store: PushStore, fakes: Fakes) -> None:
    on(store)
    fakes.sleeper()
    alerts = fakes.alerts()
    fakes.down = True
    await alerts.tick(at(20, 12))
    fakes.down, fakes.outcome = False, Delivery.FAILED
    await alerts.tick(at(20, 12, 5))
    fakes.outcome = Delivery.SENT
    await alerts.tick(at(20, 12, 10))
    await alerts.tick(at(20, 12, 15))
    assert len(fakes.sent) == 1


async def test_sleeper_is_read_a_few_times_a_day_and_only_near_the_date(
    store: PushStore, fakes: Fakes
) -> None:
    on(store)
    fakes.sleeper(trade_deadline=12)
    await run(fakes, at(16, 0), at(20, 11, 30), restart=False)
    assert fakes.reads == 0
    await run(fakes, at(20, 12), at(20, 23), restart=False)
    assert fakes.reads == 3


async def test_other_writes_keep_what_was_told(store: PushStore, fakes: Fakes) -> None:
    league = on(store)
    fakes.sleeper()
    await fakes.alerts().tick(at(20, 12))
    store.watch(1, replace(league, waivers=True))
    store.remember(1, replace(league, week=11))
    store.save_setting(1, Setting(True, True, True, "jo", CHICAGO))
    store.unwatch(1, "sleeper", "9")
    assert store.leagues(1)[0].deadline == "2027-week-11"
    found = [Found("sleeper", "2", "Beta")]
    store.sync_found(1, sleeper=found, espn=[], failed=False, now=0.0)
    beta = store.leagues(1)[1]
    assert beta.auto
    assert store.mark_deadline(1, beta, "2027-week-11")
    store.sync_found(1, sleeper=found, espn=[], failed=False, now=0.0)
    assert store.leagues(1)[1].deadline == "2027-week-11"


async def test_no_league_name_or_date_is_in_the_file(store: PushStore, fakes: Fakes) -> None:
    on(store)
    fakes.sleeper()
    await fakes.alerts().tick(at(20, 12))
    store.close()
    raw = b"".join(p.read_bytes() for p in store.path.parent.iterdir())
    assert b"Alpha" not in raw
    assert b"2027-week" not in raw


async def test_an_espn_read_is_opened_once_a_day_and_when_it_is_due(
    store: PushStore, fakes: Fakes
) -> None:
    on(store, "77", "espn")
    fakes.espn_closes(at(27, 11))
    assert await run(fakes, at(22, 0), at(25, 11), restart=False) == []
    assert fakes.reads == 4  # 9 AM each day
    assert await run(fakes, at(24, 0), at(25, 23), restart=False) == [at(25, 12)]
    assert fakes.reads == 4 + 3  # 9 AM twice, and noon


async def test_a_league_with_no_read_is_looked_for_once_a_day(
    store: PushStore, fakes: Fakes
) -> None:
    on(store, "77", "espn")
    assert await run(fakes, at(22, 0), at(24, 0), restart=False) == []
    assert fakes.reads == 2


async def test_the_reads_take_the_accounts_turn(store: PushStore, fakes: Fakes) -> None:
    on(store)
    fakes.sleeper()
    await fakes.alerts().tick(at(20, 12))
    assert fakes.turns == {f"{ALERT}1"}


@pytest.mark.usefixtures("hand_clock")
async def test_leagues_that_hang_do_not_keep_the_others_from_their_message(
    store: PushStore, fakes: Fakes, monkeypatch: pytest.MonkeyPatch
) -> None:
    stuck = 5
    monkeypatch.setattr(deadline_day, "READ_SECONDS", 0.05)
    monkeypatch.setattr(deadline_day, "RUN_SECONDS", 0.12)
    for account in range(1, stuck + 2):
        store.add(account, replace(PHONE, endpoint=f"{PHONE.endpoint}{account}"))
        store.watch(account, League("sleeper", "1", "jo", zone=CHICAGO, waivers=True))

    async def read(account: int, league: League, slate: Slate) -> Deadline | None:
        if account <= stuck:
            await asyncio.sleep(60)
        return Deadline(MONDAY_NIGHT, "2027-week-11", 11, "Alpha")

    alerts = DeadlineAlerts(store, fakes, fakes, {"sleeper": read}, active=lambda _: True)  # type: ignore[arg-type]
    clock = asyncio.get_running_loop()
    began = clock.time()
    for minutes in range(0, 60, 5):
        await alerts.tick(at(20, 12, minutes))
    assert clock.time() - began < 2  # twelve checks, each over in its 0.12 s
    assert len(fakes.sent) == 1


@pytest.mark.usefixtures("hand_clock")
async def test_a_send_that_outlasts_the_time_limit_is_still_delivered(
    store: PushStore, fakes: Fakes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(deadline_day, "RUN_SECONDS", 0.5)
    on(store)
    fakes.sleeper()
    send = fakes.send

    async def slow(subscription: Subscription, payload: bytes, *, ttl: int) -> Delivery:
        await asyncio.sleep(0.8)
        return await send(subscription, payload, ttl=ttl)

    fakes.send = slow  # type: ignore[assignment,method-assign]
    await fakes.alerts().tick(at(20, 12))
    assert len(fakes.sent) == 1
    assert store.leagues(1)[0].deadline == "2027-week-11"


@pytest.mark.parametrize(("accounts", "each"), [(24, 1), (30, 5), (3, 2)])
async def test_a_restart_does_not_read_every_league_at_once(
    store: PushStore, fakes: Fakes, accounts: int, each: int
) -> None:
    """Every league is read within an hour, however many a person has, and each person is
    still told once of all of theirs."""
    for account in range(1, accounts + 1):
        store.add(account, replace(PHONE, endpoint=f"{PHONE.endpoint}{account}"))
        for n in range(each):
            number = f"{account}{n}"
            store.watch(account, League("sleeper", number, "jo", zone=CHICAGO, waivers=True))
            fakes.sleeper(number, name=f"League {number}")
    leagues = accounts * each
    alerts = fakes.alerts()
    now = at(20, 12)
    reads: list[int] = []
    for _ in range(deadline_day.SPREAD_CHECKS):
        before = fakes.reads
        await alerts.tick(now)
        reads.append(fakes.reads - before)
        now += timedelta(minutes=5)
    # One person's leagues are read together, so a check may go over by those.
    most = max(deadline_day.READS_A_CHECK, leagues / deadline_day.SPREAD_CHECKS)
    assert max(reads) < most + each
    assert sum(reads) == leagues
    assert len({m["body"] for m in fakes.sent}) == len(fakes.sent) == accounts


async def test_a_deadline_message_that_arrives_is_noted_as_use(
    store: PushStore, fakes: Fakes
) -> None:
    on(store)
    fakes.sleeper()
    alerts, told = fakes.alerts(), list[int]()
    alerts.delivered = told.append
    fakes.outcome = Delivery.FAILED
    await alerts.tick(at(20, 12))
    assert told == []
    fakes.outcome = Delivery.SENT
    await alerts.tick(at(20, 12, 5))
    assert told == [1]
