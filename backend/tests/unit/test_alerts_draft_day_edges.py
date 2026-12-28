"""The edges of the draft reminders that nothing else looks at (issue #2384)."""

from __future__ import annotations

import logging
from dataclasses import replace

import pytest

from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.alerts_push.draft_day import (
    AppDraftFinder,
    Upcoming,
    deliver,
    due_now,
    merged,
)
from ontheclock.alerts_push.kept_messages import YAHOO_TITLE
from ontheclock.alerts_push.store import DraftNote, PushStore
from ontheclock.alerts_push.webpush import Delivery, Subscription
from ontheclock.practice.espn import KeptLeague
from tests.unit.test_alerts_draft_day import (
    PHONE,
    Fakes,
    at,
    draft,
    on,
    store,  # noqa: F401 - the fixture
)

ZONE = "America/Chicago"
DAY = 24 * 3600.0


def test_a_move_exactly_three_hours_before_at_night_waits_for_the_morning() -> None:
    start = at(ZONE, 28, 2).timestamp()
    moved = DraftNote("sleeper", "1", "91", "Alpha", start, told=start - DAY)
    assert due_now(moved, at(ZONE, 27, 23).timestamp(), ZONE) is None
    assert due_now(moved, at(ZONE, 27, 23, 1).timestamp(), ZONE) == "moved"


def test_only_a_sleeper_draft_missing_from_sleepers_list_loses_its_date() -> None:
    now = at(ZONE, 20, 12).timestamp()
    later = now + 5 * DAY
    held = [
        DraftNote("sleeper", "gone", start=later, told=later),
        DraftNote("sleeper", "stays", start=later),
        DraftNote("espn", "gone", start=later),
    ]
    listed = [Upcoming("sleeper", "stays", start=later)]
    kept = {(n.platform, n.league_id): n.start for n in merged(held, listed, None, now)}
    assert kept == {("sleeper", "gone"): 0.0, ("sleeper", "stays"): later, ("espn", "gone"): later}


@pytest.mark.parametrize(("ago", "kept"), [(2 * DAY - 60, True), (2 * DAY, False)])
def test_what_was_told_is_remembered_for_two_days(ago: float, kept: bool) -> None:
    now = at(ZONE, 20, 12).timestamp()
    note = DraftNote("sleeper", "1", start=0.0, told=now - ago)
    assert bool(merged([note], None, None, now)) is kept


@pytest.mark.parametrize(
    ("sleeper_down", "espn_down", "username", "soon"),
    [
        (False, False, "jo", False),
        (True, False, "jo", True),
        (False, True, "jo", True),
        (True, False, "", False),  # no username: Sleeper was never asked
    ],
    ids=["both read", "sleeper fails", "espn fails", "no sleeper account"],
)
async def test_a_look_that_half_failed_is_made_again_within_the_hour(
    store: PushStore,  # noqa: F811
    sleeper_down: bool,
    espn_down: bool,
    username: str,
    soon: bool,
) -> None:
    on(store, ZONE)
    store.update_setting(1, lambda s: replace(s, username=username))
    fakes = Fakes(store)
    fakes.down = sleeper_down
    if espn_down:

        async def unread(account: int) -> None:
            return None

        fakes.espn = unread  # type: ignore[method-assign]
    now = at(ZONE, 20, 12).timestamp()
    await fakes.reminders().look(1, now)
    again = store.setting(1).drafts_looked + DAY - now
    assert again == (3600 if soon else DAY)


async def test_a_reminder_switched_off_while_the_draft_is_read_is_not_sent(
    store: PushStore,  # noqa: F811
) -> None:
    on(store, ZONE)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(ZONE, 28, 18))]
    reminders = fakes.reminders()
    await reminders.look(1, at(ZONE, 28, 12).timestamp())
    read = fakes.sleeper_draft

    async def off_meanwhile(username: str, note: DraftNote) -> Upcoming | None:
        store.update_setting(1, lambda s: replace(s, drafts=False))
        return await read(username, note)

    fakes.sleeper_draft = off_meanwhile  # type: ignore[method-assign]
    await reminders.tick(at(ZONE, 28, 17, 30))
    assert fakes.sent == []


async def test_a_draft_found_cancelled_at_the_last_moment_is_quietly_not_told(
    store: PushStore,  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    on(store, ZONE)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(ZONE, 28, 18))]
    reminders = fakes.reminders()
    await reminders.look(1, at(ZONE, 28, 12).timestamp())
    fakes.drafts = [replace(fakes.drafts[0], start=0.0)]
    with caplog.at_level(logging.WARNING):
        await reminders.tick(at(ZONE, 28, 17, 30))
    assert fakes.sent == []
    assert caplog.records == []


async def test_a_read_that_failed_is_tried_again_a_quarter_hour_later(
    store: PushStore,  # noqa: F811
) -> None:
    on(store, ZONE)
    fakes = Fakes(store)
    fakes.drafts = [draft(at(ZONE, 28, 8))]
    reminders = fakes.reminders()
    first = at(ZONE, 27, 10)
    await reminders.look(1, first.timestamp())
    fakes.down = True
    reads = []
    for seconds in (0, 899, 900):
        await reminders.tick(first.fromtimestamp(first.timestamp() + seconds, first.tzinfo))
        reads.append(fakes.rereads)
    assert reads == [1, 1, 2]


@pytest.mark.parametrize(("platform", "hidden"), [("yahoo", True), ("sleeper", False)])
async def test_yahoos_words_are_not_kept(
    store: PushStore,  # noqa: F811
    platform: str,
    hidden: bool,
) -> None:
    on(store, ZONE)
    now = at(ZONE, 28, 17).timestamp()
    other = DraftNote("sleeper", "2", name="Beta", start=now + 3600)
    note = DraftNote(platform, "1", name="Alpha", start=now + 1800)
    await deliver(store, Fakes(store), 1, [("hour", note), ("hour", other)], now, ZONE)  # type: ignore[arg-type]
    [kept] = store.messages(1)
    assert (kept.title == YAHOO_TITLE) is hidden
    assert ("Alpha" in kept.body) is not hidden


async def test_a_reminder_that_reached_one_of_two_phones_is_not_sent_again(
    store: PushStore,  # noqa: F811
) -> None:
    on(store, ZONE)
    store.add(1, Subscription("https://web.push.apple.com/b", "p", "a"))
    fakes = Fakes(store)
    fakes.drafts = [draft(at(ZONE, 28, 18))]
    tried: list[str] = []

    async def one_fails(device: Subscription, payload: bytes, *, ttl: int) -> Delivery:
        tried.append(device.endpoint)
        return Delivery.SENT if device.endpoint == PHONE.endpoint else Delivery.FAILED

    fakes.send = one_fails  # type: ignore[method-assign]
    await fakes.reminders().tick(at(ZONE, 28, 17, 30))
    await fakes.reminders().tick(at(ZONE, 28, 17, 35))
    assert len(tried) == 2


async def test_an_espn_league_with_no_draft_type_still_tells_your_pick() -> None:
    date = at(ZONE, 28, 18).timestamp()
    league = EspnLeague.model_validate(
        {
            "settings": {
                "name": "Gamma",
                "draftSettings": {"date": int(date * 1000), "pickOrder": [4, 9, 2]},
            }
        }
    )

    async def pages(account: int) -> list[tuple[KeptLeague, float]]:
        return [(KeptLeague("5", 2027, 9, league, 0.0), 0.0)]

    finder = AppDraftFinder(None, pages, lambda: 0.0)  # type: ignore[arg-type]
    found = await finder.espn(1)
    assert found == [Upcoming("espn", "5", name="Gamma", start=date, slot=2, seen=0.0)]
