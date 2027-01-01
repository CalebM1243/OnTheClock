"""The reminders before a draft (issue #1347), with a moved clock."""

from __future__ import annotations

import asyncio
import contextlib
import json
import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ontheclock.adapters.fair import ALERT, current_turn
from ontheclock.alerts_push import draft_day
from ontheclock.alerts_push.draft_day import (
    MAX_DRAFTS,
    AppDraftFinder,
    DraftReminders,
    Upcoming,
    day_before,
    merged,
    message,
)
from ontheclock.alerts_push.store import DraftNote, League, PushStore, Setting
from ontheclock.alerts_push.webpush import Delivery, Subscription
from ontheclock.practice.espn import KeptLeague
from ontheclock.sealing import DataKey
from tests.unit.push_forms import both_forms

ZONES = [f"Etc/GMT{offset:+d}" for offset in range(-10, 11)]
"""UTC+10 down to UTC-10 (the names' signs are the other way round)."""
PHONE = Subscription("https://web.push.apple.com/a", "p", "a")


class Fakes:
    def __init__(self, store: PushStore) -> None:
        self.store = store
        self.drafts: list[Upcoming] = []
        self.pages: list[Upcoming] = []
        self.sent: list[dict[str, str]] = []
        self.outcome = Delivery.SENT
        self.rereads = 0
        self.down = False

    async def sleeper(self, username: str) -> list[Upcoming] | None:
        return None if self.down else list(self.drafts)

    async def sleeper_draft(self, username: str, note: DraftNote) -> Upcoming | None:
        self.rereads += 1
        if self.down:
            return None
        return next((d for d in self.drafts if d.league_id == note.league_id), None)

    async def espn(self, account: int) -> list[Upcoming] | None:
        return list(self.pages)

    async def send(self, device: Subscription, payload: bytes, *, ttl: int) -> Delivery:
        if self.outcome is Delivery.SENT:
            both_forms(payload)
            self.sent.append(json.loads(payload))
        return self.outcome

    def reminders(self) -> DraftReminders:
        return DraftReminders(self.store, self, self, active=lambda _: True)  # type: ignore[arg-type]


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    with contextlib.closing(PushStore(tmp_path / "a.sqlite3", key=DataKey("d" * 44))) as made:
        yield made


def on(store: PushStore, zone: str) -> None:
    store.add(1, PHONE)
    store.update_setting(
        1, lambda s: Setting(chosen=False, drafts=True, username="jo", zone=zone), create=True
    )


def at(zone: str, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2027, 8, day, hour, minute, tzinfo=ZoneInfo(zone))


def draft(start: datetime, league: str = "1", name: str = "Alpha", slot: int = 4) -> Upcoming:
    return Upcoming("sleeper", league, "9" + league, name, start.timestamp(), slot, 0.0)


async def run(fakes: Fakes, start: datetime, end: datetime) -> list[tuple[datetime, str]]:
    """Check every five minutes, as the server does, with a new object each time: what
    was said must come from the file, as after a restart."""
    said = []
    now = start
    while now <= end:
        before = len(fakes.sent)
        await fakes.reminders().tick(now)
        said += [(now, f"{m['title']}\n{m['body']}") for m in fakes.sent[before:]]
        now += timedelta(minutes=5)
    return said


@pytest.mark.parametrize("zone", ZONES)
async def test_both_reminders_go_out_once_in_every_zone(store: PushStore, zone: str) -> None:
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 19))]
    said = await run(fakes, at(zone, 27, 0), at(zone, 28, 23))
    assert said == [
        (at(zone, 27, 19), "Draft Saturday at 7:00 PM\nAlpha. You pick 4th."),
        (at(zone, 28, 18), "Your draft starts at 7:00 PM\nAlpha. You pick 4th."),
    ]
    assert [m["url"] for m in fakes.sent] == ["/app/?draft=91"] * 2


@pytest.mark.parametrize(
    ("hour", "due"),
    [(19, (27, 19)), (20, (27, 20)), (21, (27, 19)), (23, (27, 19)), (8, (27, 19)), (9, (27, 9))],
)
def test_a_night_time_reminder_moves_to_seven(hour: int, due: tuple[int, int]) -> None:
    zone = "America/Chicago"
    assert day_before(at(zone, 28, hour).timestamp(), zone) == at(zone, *due).timestamp()


def test_the_clock_change_keeps_the_local_hour() -> None:
    zone = "America/Chicago"
    start = datetime(2027, 11, 7, 23, tzinfo=ZoneInfo(zone))
    assert (
        day_before(start.timestamp(), zone)
        == datetime(2027, 11, 6, 19, tzinfo=ZoneInfo(zone)).timestamp()
    )


async def test_a_moved_draft_says_so_and_reminds_again(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 24, 18))]
    said = await run(fakes, at(zone, 23, 17), at(zone, 23, 19))
    assert len(said) == 1
    fakes.drafts = [draft(at(zone, 28, 18))]
    said = await run(fakes, at(zone, 24, 12), at(zone, 28, 20))
    assert [body for _, body in said] == [
        "Draft moved to Sat 6:00 PM\nAlpha.",
        "Draft Saturday at 6:00 PM\nAlpha. You pick 4th.",
        "Your draft starts at 6:00 PM\nAlpha. You pick 4th.",
    ]


async def test_a_cancelled_draft_says_nothing_more(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 18))]
    assert len(await run(fakes, at(zone, 27, 17), at(zone, 27, 19))) == 1
    fakes.drafts = [replace(fakes.drafts[0], start=0.0)]
    assert await run(fakes, at(zone, 28, 16), at(zone, 28, 20)) == []


async def test_a_draft_days_away_is_not_read_again_between_the_daily_looks(
    store: PushStore,
) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 18))]
    await run(fakes, at(zone, 24, 0), at(zone, 27, 12))
    assert fakes.rereads == 0


async def test_within_a_day_it_is_read_every_quarter_hour(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 18))]
    await run(fakes, at(zone, 28, 9), at(zone, 28, 11, 55))
    assert 12 <= fakes.rereads <= 14  # and the reminders' own


@pytest.mark.parametrize(
    ("to", "said"),
    [
        ((28, 17, 30), "Draft moved to"),
        ((28, 13, 20), "Your draft starts at 1:20 PM"),
        ((29, 19, 0), "Draft moved to"),
    ],
    ids=["90 minutes earlier", "20 minutes from now", "a day later"],
)
async def test_a_draft_moved_on_the_day_is_told_once(
    store: PushStore, to: tuple[int, int, int], said: str
) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 19))]
    await run(fakes, at(zone, 27, 18), at(zone, 28, 12, 55))
    before = len(fakes.sent)
    fakes.drafts = [draft(at(zone, *to))]
    told = await run(fakes, at(zone, 28, 13), at(zone, 28, 13, 15))
    assert len(told) == 1
    assert len(fakes.sent) == before + 1
    assert said in f"{fakes.sent[-1]['title']} {fakes.sent[-1]['body']}"


@pytest.mark.parametrize(
    ("to", "when"), [((35, 19), (29, 9)), ((28, 23, 59), (28, 23, 0))], ids=["next week", "tonight"]
)
async def test_a_draft_moved_at_night_wakes_nobody_without_need(
    store: PushStore, to: tuple[int, ...], when: tuple[int, ...]
) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 23, 30))]
    await run(fakes, at(zone, 27, 23), at(zone, 28, 22, 55))
    day = datetime(2027, 8, 28, tzinfo=ZoneInfo(zone)) + timedelta(days=to[0] - 28)
    fakes.drafts = [draft(day.replace(hour=to[1], minute=to[2] if len(to) > 2 else 0))]
    told = await run(fakes, at(zone, 28, 23), at(zone, 29, 10))
    assert told[0][0] == at(zone, *when)


async def test_messages_for_one_time_never_share_a_tag(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    start = at(zone, 28, 19).timestamp()
    for league in ("1", "2", "3"):
        note = DraftNote("sleeper", league, "9" + league, "Alpha", start)
        reminders = DraftReminders(store, fakes, fakes, active=lambda _: True)  # type: ignore[arg-type]
        await reminders._deliver(1, [("hour", note)], [], start - 3600, zone)
    assert len({m["tag"] for m in fakes.sent}) == 3
    assert not any("sleeper" in m["tag"] for m in fakes.sent)


def test_an_espn_reminder_opens_the_draft_page_on_its_league() -> None:
    start = at("America/Chicago", 28, 19).timestamp()
    for platform, opens in (("espn", "/app/#draft/espn/471000000001"), ("yahoo", "/app/")):
        note = DraftNote(platform, "471000000001", name="Alpha", start=start)
        url = message([("hour", note)], start - 3600, "America/Chicago")["url"]
        assert url == opens


async def test_two_drafts_the_same_evening_share_a_message(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 18)), draft(at(zone, 28, 18), "2", "Beta", 0)]
    said = await run(fakes, at(zone, 27, 17), at(zone, 27, 19))
    assert [body for _, body in said] == [
        "2 drafts coming up\nAlpha: Saturday at 6:00 PM. You pick 4th.\nBeta: Saturday at 6:00 PM."
    ]
    assert fakes.sent[0]["url"] == "/app/"


@pytest.mark.parametrize(
    ("back", "said"),
    [((28, 14), "Draft Saturday at 6:00 PM"), ((28, 17, 55), "Your draft starts at 6:00 PM")],
)
async def test_a_server_that_was_stopped_still_reminds_in_time(
    store: PushStore, back: tuple[int, ...], said: str
) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 18))]
    await fakes.reminders().look(1, at(zone, 26, 12).timestamp())
    await fakes.reminders().tick(at(zone, *back))
    assert fakes.sent[0]["title"] == said


async def test_no_day_before_reminder_in_the_last_three_hours(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 18))]
    assert await run(fakes, at(zone, 28, 15), at(zone, 28, 16, 55)) == []


async def test_a_push_that_fails_is_tried_again_and_off_means_nothing(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 18))]
    fakes.outcome = Delivery.FAILED
    await fakes.reminders().tick(at(zone, 27, 18))
    fakes.outcome = Delivery.SENT
    await fakes.reminders().tick(at(zone, 27, 18, 5))
    assert len(fakes.sent) == 1
    store.update_setting(1, lambda s: replace(s, drafts=False))
    store.drop_drafts(1)
    assert await run(fakes, at(zone, 28, 16), at(zone, 28, 19)) == []


async def test_an_espn_date_from_an_old_visit_says_so(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    seen = at(zone, 10, 12).timestamp()
    fakes.pages = [Upcoming("espn", "5", "", "Gamma", at(zone, 28, 18).timestamp(), 1, seen)]
    said = await run(fakes, at(zone, 27, 17), at(zone, 27, 19))
    assert [body for _, body in said] == [
        "Draft Saturday at 6:00 PM\n"
        "Gamma. You pick 1st.\n"
        "ESPN: use a computer with the Handcuff extension.\n"
        "Open your league on ESPN to check its date."
    ]


async def test_nothing_readable_is_kept_and_deleting_removes_it(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 18), name="Secret League")]
    await fakes.reminders().look(1, at(zone, 20, 12).timestamp())
    assert store.draft_notes(1)[0].name == "Secret League"
    store.delete_account(1)
    with contextlib.closing(sqlite3.connect(store.path)) as db:
        assert db.execute("SELECT COUNT(*) FROM drafts").fetchone()[0] == 0
    assert not store.keep_drafts(1, [DraftNote("sleeper", "1")])


async def test_a_league_name_is_not_in_the_file(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 18), name="Secret League")]
    await run(fakes, at(zone, 27, 17), at(zone, 27, 19))
    store.close()
    assert b"Secret League" not in b"".join(p.read_bytes() for p in store.path.parent.iterdir())


def test_several_kinds_have_one_title() -> None:
    now = at("America/Chicago", 27, 12).timestamp()
    note = DraftNote("sleeper", "1", "9", "Alpha", now + 3000)
    other = DraftNote("sleeper", "2", "8", "Beta", now + 90000)
    assert message([("hour", note), ("day", other)], now, "")["title"] == "2 draft reminders"


class Sleeper:
    """The four Sleeper reads the finder makes."""

    def __init__(self) -> None:
        self.drafts = {"91": ("pre_draft", "snake"), "92": ("complete", "snake")}

    async def get_raw_nfl_state(self) -> dict[str, Any]:
        return {"league_season": "2027"}

    async def get_user(self, name: str) -> SimpleNamespace:
        return SimpleNamespace(user_id="7")

    async def get_user_leagues(self, user_id: str, season: str) -> list[SimpleNamespace]:
        return [
            SimpleNamespace(
                league_id=i, name=f"League {i}", sport="nfl", status=status, draft_id=f"9{i}"
            )
            for i, status in (("1", "pre_draft"), ("2", "in_season"))
        ]

    async def get_draft(self, draft_id: str, *, fresh: bool = False) -> SimpleNamespace:
        status, kind = self.drafts[draft_id]
        return SimpleNamespace(
            status=status, type=kind, start_time=1_800_000_000_000, draft_order={"7": 3}
        )


async def test_the_finder_reads_only_leagues_still_to_draft() -> None:
    async def pages(account: int) -> list[tuple[KeptLeague, float]]:
        return []

    finder = AppDraftFinder(SimpleNamespace(client=Sleeper()), pages, lambda: 5.0)  # type: ignore[arg-type]
    found = await finder.sleeper("jo")
    assert found == [Upcoming("sleeper", "1", "91", "League 1", 1_800_000_000.0, 3, 5.0)]
    again = await finder.sleeper_draft("jo", DraftNote("sleeper", "1", "91", "League 1"))
    assert again == found[0]
    assert await finder.espn(1) == []


async def test_an_account_with_very_many_leagues_is_held_to_a_limit(store: PushStore) -> None:
    now = datetime(2027, 8, 20, 12, tzinfo=ZoneInfo("America/Chicago"))
    asked: list[str | None] = []

    class Sleeper:
        async def get_raw_nfl_state(self) -> dict[str, str]:
            return {"league_season": "2027"}

        async def get_user(self, username: str) -> Any:
            return SimpleNamespace(user_id="1")

        async def get_user_leagues(self, user: str, season: str) -> list[Any]:
            return [
                SimpleNamespace(
                    sport="nfl",
                    status="pre_draft",
                    draft_id=str(n),
                    league_id=str(n),
                    name="\U0001f3c8" * 60,
                )
                for n in range(600)
            ]

        async def get_draft(self, draft_id: str, *, fresh: bool = False) -> Any:
            asked.append(current_turn())
            start = (now.timestamp() + 3000) * 1000
            return SimpleNamespace(
                status="pre_draft", start_time=start, type="snake", draft_order={}
            )

    async def pages(account: int) -> list[Any]:
        return []

    fakes = Fakes(store)
    service: Any = SimpleNamespace(client=Sleeper())
    finder = AppDraftFinder(service, pages, now.timestamp)
    store.add(1, PHONE)
    store.save_setting(1, Setting(True, drafts=True, username="x"))
    reminders = DraftReminders(store, fakes, finder, active=lambda _: True)  # type: ignore[arg-type]
    await reminders.tick(now)
    assert len(asked) == 2 * MAX_DRAFTS  # the look, and each once more before it is said
    assert set(asked) == {f"{ALERT}1"}
    assert len(store.draft_notes(1)) == MAX_DRAFTS
    [sent] = fakes.sent
    assert len(json.dumps(sent, ensure_ascii=False).encode()) < 3000
    assert sent["body"].endswith("And 9 more drafts.")
    await reminders.tick(now + timedelta(minutes=5))
    assert len(asked) == 2 * MAX_DRAFTS
    assert len(fakes.sent) == 1


async def test_the_soonest_drafts_are_kept_over_the_limit(store: PushStore) -> None:
    held = [DraftNote("espn", str(n), start=1000.0 + n) for n in range(MAX_DRAFTS + 5)]
    kept = merged(held[::-1], None, None, 0.0)
    assert [n.league_id for n in kept] == [str(n) for n in range(MAX_DRAFTS)]


async def test_a_look_from_the_card_and_the_round_do_not_overwrite_each_other(
    store: PushStore,
) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 19))]
    reminders = fakes.reminders()
    await reminders.tick(at(zone, 27, 0))  # the first draft is known
    started, carry_on = asyncio.Event(), asyncio.Event()
    read_again = fakes.sleeper_draft

    async def slow(username: str, note: DraftNote) -> Upcoming | None:
        started.set()
        await carry_on.wait()
        return await read_again(username, note)

    fakes.sleeper_draft = slow  # type: ignore[method-assign]
    round_ = asyncio.create_task(reminders.tick(at(zone, 27, 19)))
    await started.wait()
    fakes.drafts.append(draft(at(zone, 30, 19), league="2", name="Beta"))
    card = asyncio.create_task(reminders.look(1, at(zone, 27, 19).timestamp()))
    await asyncio.sleep(0.05)
    carry_on.set()
    await asyncio.gather(round_, card)
    notes = {n.league_id: n for n in store.draft_notes(1)}
    assert set(notes) == {"1", "2"}  # the card's new league is not lost
    await reminders.tick(at(zone, 27, 19, 5))
    assert len(fakes.sent) == 1  # and the reminder just told is not told again


@pytest.mark.usefixtures("hand_clock")
async def test_a_reminder_still_being_sent_at_the_time_limit_is_delivered(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    zone = "America/Chicago"
    monkeypatch.setattr(draft_day, "RUN_SECONDS", 0.5)
    on(store, zone)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(zone, 28, 19))]
    send = fakes.send

    async def slow(subscription: Subscription, payload: bytes, *, ttl: int) -> Delivery:
        await asyncio.sleep(0.8)
        return await send(subscription, payload, ttl=ttl)

    fakes.send = slow  # type: ignore[assignment,method-assign]
    await fakes.reminders().tick(at(zone, 28, 18))
    assert len(fakes.sent) == 1


@pytest.mark.usefixtures("hand_clock")
async def test_the_reads_stop_at_the_time_limit(
    store: PushStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    zone = "America/Chicago"
    monkeypatch.setattr(draft_day, "RUN_SECONDS", 1.2)
    monkeypatch.setattr(draft_day, "READ_SECONDS", 0.25)
    on(store, zone)
    fakes = Fakes(store)
    start = at(zone, 28, 19)
    fakes.drafts = [draft(start, league=str(i)) for i in range(MAX_DRAFTS)]

    async def slow(username: str, note: DraftNote) -> Upcoming | None:
        await asyncio.sleep(9)
        return None

    fakes.sleeper_draft = slow  # type: ignore[method-assign]
    clock = asyncio.get_running_loop()
    began = clock.time()
    await fakes.reminders().tick(at(zone, 28, 18))
    assert clock.time() - began < 2.5  # one read limit for each draft would be 5
    assert len(fakes.sent) == 1  # said from what was last read


async def test_the_pick_is_still_told_when_only_a_league_has_the_username(
    store: PushStore,
) -> None:
    """The daily look falls back on a watched league's username; so must the read just
    before the message, or "You pick 4th" is lost."""
    zone = "America/Chicago"
    store.add(1, PHONE)
    store.watch(1, League("sleeper", "1", "jo", zone=zone))
    store.update_setting(
        1, lambda s: Setting(chosen=False, drafts=True, username="", zone=zone), create=True
    )
    start = at(zone, 28, 19)

    class Client:
        async def get_raw_nfl_state(self) -> dict[str, str]:
            return {"season": "2027"}

        async def get_user(self, username: str) -> Any:
            assert username == "jo"
            return SimpleNamespace(user_id="7")

        async def get_user_leagues(self, user_id: str, season: str) -> list[Any]:
            return [
                SimpleNamespace(
                    sport="nfl", status="pre_draft", draft_id="91", league_id="1", name="Alpha"
                )
            ]

        async def get_draft(self, draft_id: str, *, fresh: bool) -> Any:
            return SimpleNamespace(
                status="pre_draft",
                start_time=int(start.timestamp() * 1000),
                type="snake",
                draft_order={"7": 4},
            )

    async def no_espn(account: int) -> list[tuple[KeptLeague, float]]:
        return []

    finder = AppDraftFinder(SimpleNamespace(client=Client()), no_espn, lambda: 0.0)  # type: ignore[arg-type]
    fakes = Fakes(store)
    reminders = DraftReminders(store, fakes, finder, active=lambda _: True)  # type: ignore[arg-type]
    await reminders.tick(at(zone, 28, 18))
    assert [m["body"] for m in fakes.sent] == ["Alpha. You pick 4th."]


@pytest.mark.parametrize(
    ("status", "last_picked", "start", "moved"),
    [
        ("drafting", 1_800_000_900_000, 1_800_000_000_000, 1_800_000_900.0),
        ("paused", 1_800_000_900_000, 1_800_000_000_000, 1_800_000_900.0),
        ("drafting", None, 1_800_000_000_000, 1_800_000_000.0),  # nobody has picked yet
        ("drafting", None, None, 5.0),  # started by hand, never given a time
        ("complete", 1_800_000_900_000, 1_800_000_000_000, 0.0),
    ],
)
async def test_the_finder_says_when_a_draft_under_way_last_moved(
    status: str, last_picked: int | None, start: int | None, moved: float
) -> None:
    class Running(Sleeper):
        async def get_draft(self, draft_id: str, *, fresh: bool = False) -> SimpleNamespace:
            return SimpleNamespace(
                status=status,
                type="snake",
                start_time=start,
                last_picked=last_picked,
                draft_order={"7": 3},
                settings=SimpleNamespace(pick_timer=28_800),
            )

    async def pages(account: int) -> list[tuple[KeptLeague, float]]:
        return []

    finder = AppDraftFinder(SimpleNamespace(client=Running()), pages, lambda: 5.0)  # type: ignore[arg-type]
    found = await finder.sleeper("jo")
    assert found is not None
    # No start: the reminders before a draft have nothing left to say.
    timer = 28_800 if moved else 0
    assert [(d.start, d.moved, d.slot, d.timer) for d in found] == [(0.0, moved, 3, timer)]


async def test_a_reminder_that_arrives_is_noted_as_use(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes, told = Fakes(store), list[int]()
    fakes.drafts = [draft(at(zone, 28, 19))]
    reminders = fakes.reminders()
    reminders.delivered = told.append
    fakes.outcome = Delivery.FAILED
    await reminders.tick(at(zone, 28, 18))
    assert told == []
    fakes.outcome = Delivery.SENT
    await reminders.tick(at(zone, 28, 18, 5))
    assert told == [1]


async def test_a_draft_reminder_clears_once_the_last_draft_has_started(store: PushStore) -> None:
    zone = "America/Chicago"
    on(store, zone)
    fakes = Fakes(store)
    first, second = at(zone, 28, 18), at(zone, 28, 19)
    fakes.drafts = [draft(first), draft(second, "2", "Beta")]
    await run(fakes, at(zone, 27, 19), at(zone, 27, 19))
    sent: list[dict[str, object]] = [dict(m) for m in fakes.sent]
    assert [m["until"] for m in sent] == [int(second.timestamp())]
