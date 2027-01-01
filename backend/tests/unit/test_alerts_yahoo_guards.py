"""When a Yahoo alert must say nothing, wait, or carry on for the next person.

A phone alert that is wrong is worse than none: these are the reads that came back for
another week or another season, the draft that moved or began meanwhile, and the switch
turned off just before sending.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.adapters.yahoo.players import KEY_PREFIX
from ontheclock.adapters.yahoo.season import LAST_WEEK
from ontheclock.adapters.yahoo.season_api import YahooSignedOutError, YahooUnavailableError
from ontheclock.alerts_push.loop import STALE, NotYetError
from ontheclock.alerts_push.store import League, PushStore, Setting
from ontheclock.alerts_push.webpush import Delivery
from ontheclock.alerts_push.yahoo import (
    CHECK_SECONDS,
    READS_PER_ACCOUNT,
    READS_PER_CHECK,
    WAITING_CHECKS,
    YahooReader,
    facts_of,
)
from ontheclock.lineups.league import LineupWeek
from tests.unit.test_alerts_loop import (
    SUNDAY,
    a_out,
    device,
    player,
    store,  # noqa: F401  (a fixture)
    week,
)
from tests.unit.test_alerts_yahoo import made
from tests.unit.test_alerts_yahoo_dates import (
    DRAFT,
    FIVE,
    LID,
    SEASON,
    TUESDAY,
    ZONE,
    Yahoo,
    again,
    deadlines,
    drafting,
    recaps,
    run,
    watching,
)

DEADLINE_DAY = datetime(2027, 11, 18, 18, 0, tzinfo=UTC)  # noon in Chicago


# ------------------------------------------------------------------ before kickoff


@pytest.mark.parametrize("other", [{"number": 3}, {"season": 2026}])
def test_another_weeks_lineup_is_never_told_and_is_read_again(
    store: PushStore,  # noqa: F811
    other: dict[str, int],
) -> None:
    world, yahoo = made(store, timedelta(minutes=30))
    right = yahoo.week
    yahoo.week = (
        week(a_out(), ["A"], number=3) if "number" in other else replace(right, season=2026)
    )
    world.run_to(SUNDAY - timedelta(minutes=24))
    assert world.sent == []
    yahoo.week = right  # Yahoo has turned the page
    world.run_to(SUNDAY)
    assert ["Player A is out" in body for body in world.bodies] == [True]


def test_old_injury_news_is_never_told_and_is_read_again(store: PushStore) -> None:  # noqa: F811
    world, yahoo = made(store, timedelta(minutes=30))
    age = STALE + timedelta(minutes=1)

    async def rows(*_: Any, **__: Any) -> tuple[list[Any], datetime]:
        return [], world.now - age

    yahoo.reader._waivers = SimpleNamespace(week_rows=rows)  # type: ignore[assignment]
    world.run_to(SUNDAY - timedelta(minutes=24))
    assert world.sent == []
    age = timedelta()
    world.run_to(SUNDAY)
    assert ["Player A is out" in body for body in world.bodies] == [True]


def test_a_read_that_failed_once_is_read_again_in_time(store: PushStore) -> None:  # noqa: F811
    world, yahoo = made(store, timedelta(minutes=30))
    down = {"now": True}
    lineup = yahoo.lineup

    async def flaky(*asked: Any) -> LineupWeek:
        if down["now"]:
            raise YahooUnavailableError("down")
        return await lineup(*asked)

    yahoo.lineup = flaky  # type: ignore[method-assign]
    world.run_to(SUNDAY - timedelta(minutes=24))
    assert world.sent == []
    down["now"] = False
    world.run_to(SUNDAY)
    assert ["Player A is out" in body for body in world.bodies] == [True]


def test_a_player_only_yahoo_knows_is_told_by_yahoos_name(store: PushStore) -> None:  # noqa: F811
    world, yahoo = made(store)
    only = f"{KEY_PREFIX}77"
    spare = player("B", "MIA", 9.0)
    yahoo.week = week([player(only, "BUF", 12.0, "Out"), spare], [only])
    world.run_to(SUNDAY)
    assert len(world.bodies) == 1
    assert "Only Yahoo is out" in world.bodies[0]
    assert "Player B" in world.bodies[0]


# ----------------------------------------------------------- trade deadline and recap


@pytest.mark.parametrize("why", ["last season's", "not drafted", "over", "no deadline"])
def test_no_deadline_is_told_for_a_league_not_being_played(
    store: PushStore,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    why: str,
) -> None:
    yahoo, phone = watching(store, waivers=True)
    yahoo.now = DEADLINE_DAY
    league = yahoo._league
    if why == "last season's":
        monkeypatch.setattr(yahoo, "_league", lambda x: league(x) | {"season": str(SEASON - 1)})
    elif why == "not drafted":
        yahoo.status = "predraft"
    elif why == "over":
        yahoo.finished = 1
    else:
        yahoo.deadline = None
    run(deadlines(store, yahoo, phone), yahoo, yahoo.now)
    assert yahoo.calls["settings"] == 1
    assert phone.sent == []


@pytest.mark.parametrize(("start", "told"), [(3, True), (4, False)])
def test_a_league_that_starts_late_has_no_recap_of_the_weeks_before(
    store: PushStore,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    start: int,
    told: bool,
) -> None:
    yahoo, phone = watching(store, recap=True)
    yahoo.now, yahoo.current_week = TUESDAY, 4
    league = yahoo._league
    monkeypatch.setattr(yahoo, "_league", lambda x: league(x) | {"start_week": str(start)})
    run(recaps(store, yahoo, phone, 4), yahoo, yahoo.now)
    assert bool(phone.sent) is told


@pytest.mark.parametrize(("status", "told"), [("postdraft", True), ("predraft", False)])
def test_a_league_that_never_drafted_has_no_recap(
    store: PushStore,  # noqa: F811
    status: str,
    told: bool,
) -> None:
    yahoo, phone = watching(store, recap=True)
    yahoo.now, yahoo.current_week, yahoo.status = TUESDAY, 4, status
    run(recaps(store, yahoo, phone, 4), yahoo, yahoo.now)
    assert bool(phone.sent) is told


def test_the_last_week_is_told_once_yahoo_says_the_season_is_over(
    store: PushStore,  # noqa: F811
) -> None:
    yahoo, phone = watching(store, recap=True)
    yahoo.now = datetime(2027, 12, 28, 15, 0, tzinfo=UTC)
    yahoo.current_week = 17  # the last one: Yahoo doesn't count past it
    alerts = recaps(store, yahoo, phone, 18)
    run(alerts, yahoo, yahoo.now)
    assert phone.sent == []
    yahoo.finished = 1
    yahoo.now += timedelta(hours=2)
    run(alerts, yahoo, yahoo.now)
    assert [m["title"] for m in phone.sent] == ["Your week 17 recap is ready"]


def test_what_yahoo_leaves_out_is_filled_in_safely() -> None:
    facts = facts_of({"league_key": f"471.l.{int(LID[3:])}"})
    assert (facts.name, facts.season) == ("", 0)
    assert (facts.start_week, facts.end_week, facts.current_week) == (1, LAST_WEEK, 1)
    assert (facts.draft_time, facts.deadline) == (0.0, None)


# -------------------------------------------------------------------------- drafts


def test_an_auction_says_no_draft_spot(
    store: PushStore,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    yahoo, phone, reminders = drafting(store)
    person = yahoo.person

    def auction(account: int) -> Any:
        async def setup_facts(_: str) -> tuple[dict[str, Any], dict[str, Any]]:
            return {}, {"type": "auction", "draft_order": {"me": 3}}

        found = person(account)
        found.client.setup_facts = setup_facts
        return found

    monkeypatch.setattr(yahoo, "person", auction)
    yahoo.now = DRAFT - timedelta(minutes=50)
    run(reminders, yahoo, yahoo.now)
    assert [m["body"] for m in phone.sent] == ["Zzsecret League."]


@pytest.mark.parametrize("change", ["put off", "begun early"])
def test_a_draft_that_changed_since_the_morning_is_looked_at_before_it_is_announced(
    store: PushStore,  # noqa: F811
    change: str,
) -> None:
    yahoo, phone, reminders = drafting(store)
    yahoo.now = DRAFT - timedelta(hours=1, minutes=10)
    store.save_setting(
        1,
        Setting(
            drafts=True,
            zone=ZONE,
            yahoo_told=((store.tag_of("yahoo", LID), "day", yahoo.now.timestamp() - 9000),),
        ),
    )
    run(reminders, yahoo, yahoo.now)  # the date is read and held for the day
    assert phone.sent == []
    if change == "put off":
        yahoo.draft_time = None
    else:
        yahoo.status = "inprogress"
    run(reminders, yahoo, DRAFT + timedelta(minutes=10))
    assert phone.sent == []


@pytest.mark.parametrize("end", ["drafts off", "disconnected"])
def test_nothing_is_sent_when_it_is_switched_off_while_the_draft_is_read(
    store: PushStore,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    end: str,
) -> None:
    yahoo, phone, reminders = drafting(store)
    slot = yahoo.reader.slot

    async def then_off(account: int, league_id: str) -> int:
        found = await slot(account, league_id)
        if end == "drafts off":
            store.update_setting(account, lambda s: replace(s, drafts=False))
        else:
            yahoo.connected = None
        return found

    monkeypatch.setattr(yahoo.reader, "slot", then_off)
    yahoo.now = DRAFT - timedelta(minutes=50)
    run(reminders, yahoo, yahoo.now)
    assert yahoo.calls["setup"] == 2
    assert phone.sent == []


def test_a_draft_that_moves_after_a_restart_is_said(store: PushStore) -> None:  # noqa: F811
    yahoo, phone, reminders = drafting(store)
    run(reminders, yahoo, DRAFT - timedelta(hours=22))
    reminders = again(store, yahoo, phone)
    run(reminders, yahoo, yahoo.now)
    assert len(phone.sent) == 1
    yahoo.draft_time = DRAFT + timedelta(days=2)
    run(reminders, yahoo, yahoo.now + timedelta(hours=25), timedelta(minutes=20))
    assert phone.sent[1]["title"].startswith("Draft moved to Sun 7:00 PM")


def test_an_account_switched_off_gets_no_reminder_and_costs_no_call(
    store: PushStore,  # noqa: F811
) -> None:
    yahoo, phone, reminders = drafting(store)
    reminders.active = lambda _: False
    yahoo.now = DRAFT - timedelta(minutes=50)
    run(reminders, yahoo, yahoo.now)
    assert (phone.sent, sum(yahoo.calls.values())) == ([], 0)


def test_one_account_that_fails_keeps_no_other_from_its_reminder(
    store: PushStore,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    yahoo, phone, reminders = drafting(store)
    store.add(2, device("phone2"))
    store.save_setting(2, Setting(drafts=True, zone=ZONE))
    setting = store.setting

    def broken(account: int) -> Setting:
        if account == 1:
            raise RuntimeError("a damaged record")
        return setting(account)

    monkeypatch.setattr(store, "setting", broken)
    yahoo.now = DRAFT - timedelta(minutes=50)
    run(reminders, yahoo, yahoo.now)
    assert [m["title"] for m in phone.sent] == ["Your draft starts at 7:00 PM"]


def test_two_drafts_an_evening_are_each_told_and_neither_twice(
    store: PushStore,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    yahoo, phone, reminders = drafting(store)
    other = "471000000002"
    yahoo.leagues[1] = [LID, other]
    later = DRAFT + timedelta(hours=2)
    league = yahoo._league

    def each(league_id: str) -> dict[str, Any]:
        found = league(league_id)
        if league_id == other:
            found["name"] = "Second"
            found["settings"]["draft_time"] = str(int(later.timestamp()))
        return found

    monkeypatch.setattr(yahoo, "_league", each)
    yahoo.now = DRAFT - timedelta(minutes=55)
    run(reminders, yahoo, yahoo.now + FIVE)
    # The first is said, the second waits for its own hour; a restart in between.
    first, reminders = len(phone.sent), again(store, yahoo, phone)
    run(reminders, yahoo, later)
    hours = [m for m in phone.sent if m["title"].startswith("Your draft starts")]
    assert [m["title"] for m in hours] == [
        "Your draft starts at 7:00 PM",
        "Your draft starts at 9:00 PM",
    ]
    assert first == 1
    assert "Second" in hours[1]["body"]


# ----------------------------------------------------------- how much of Yahoo they take


def reader(clock: list[float]) -> YahooReader:
    return YahooReader(
        lambda: None,
        SimpleNamespace(),  # type: ignore[arg-type]
        lambda _: SimpleNamespace(),  # type: ignore[arg-type, return-value]
        allowed=lambda _: True,
        clock=lambda: datetime.fromtimestamp(clock[0], UTC),
    )


def served(yahoo: YahooReader, accounts: list[int]) -> list[int]:
    out = []
    for account in accounts:
        try:
            yahoo._spend(account, 1, urgent=False)
        except NotYetError:
            continue
        out.append(account)
    return out


def test_a_check_takes_so_many_calls_and_an_account_its_share() -> None:
    clock = [1_800_000_000.0]
    yahoo = reader(clock)
    assert served(yahoo, [1] * 8) == [1] * READS_PER_ACCOUNT
    assert len(served(yahoo, list(range(2, 40)))) == READS_PER_CHECK - READS_PER_ACCOUNT
    assert served(yahoo, [50]) == []
    clock[0] += CHECK_SECONDS
    assert served(yahoo, [1]) == [1]


def test_accounts_refused_a_call_come_first_at_the_next_check() -> None:
    clock = [1_800_000_000.0]
    yahoo = reader(clock)
    everyone = list(range(1, 2 * READS_PER_CHECK + 1))
    first = served(yahoo, everyone)
    clock[0] += CHECK_SECONDS
    second = served(yahoo, everyone)  # the same order again
    assert sorted(first + second) == everyone


def test_an_account_that_no_longer_asks_loses_its_place_in_line() -> None:
    clock = [1_800_000_000.0]
    yahoo = reader(clock)
    served(yahoo, list(range(1, 2 * READS_PER_CHECK + 1)))
    new = list(range(100, 100 + READS_PER_CHECK))
    for _ in range(WAITING_CHECKS):
        clock[0] += CHECK_SECONDS
        assert served(yahoo, new) == []  # their calls are still held back for the others
    clock[0] += CHECK_SECONDS
    assert served(yahoo, new) == new


def test_a_reminder_that_is_due_is_never_put_off() -> None:
    clock = [1_800_000_000.0]
    yahoo = reader(clock)
    served(yahoo, list(range(1, 30)))
    yahoo._spend(1, 2, urgent=True)
    # What it took counts: nobody else is served in this check.
    assert served(yahoo, [60]) == []


def test_only_the_account_that_left_is_forgotten(store: PushStore) -> None:  # noqa: F811
    yahoo = Yahoo()
    asyncio.run(yahoo.reader.facts(1, LID))
    asyncio.run(yahoo.reader.facts(2, LID))

    def gone(_: int) -> Any:
        async def settings_of(_: str) -> dict[str, Any]:
            raise YahooSignedOutError("no")

        return SimpleNamespace(client=SimpleNamespace(settings_of=settings_of))

    yahoo.person = gone  # type: ignore[assignment, method-assign]
    yahoo.now += timedelta(days=2)
    assert asyncio.run(yahoo.reader.facts(1, LID)) is None
    assert [account for account, _ in yahoo.reader._kept] == [2]


def test_what_was_read_is_not_used_with_another_yahoo_sign_in() -> None:
    yahoo = Yahoo()
    asyncio.run(yahoo.reader.facts(1, LID))
    asyncio.run(yahoo.reader.facts(1, LID))
    assert yahoo.calls["settings"] == 1
    yahoo.connected = yahoo.now  # disconnected, and somebody else's Yahoo connected
    asyncio.run(yahoo.reader.facts(1, LID))
    assert yahoo.calls["settings"] == 2
    yahoo.connected = None
    assert asyncio.run(yahoo.reader.connected(1)) is None
    assert yahoo.reader._kept == {}


def test_the_draft_spot_is_never_asked_for_without_a_sign_in_and_counts() -> None:
    yahoo = Yahoo()
    assert asyncio.run(yahoo.reader.slot(1, LID)) == 3
    assert served(yahoo.reader, [1] * 5) == [1] * (READS_PER_ACCOUNT - 2)
    yahoo.connected = None
    assert asyncio.run(yahoo.reader.slot(1, LID)) == 0
    assert yahoo.calls["setup"] == 2


def test_a_phone_that_took_the_reminder_counts_as_reached(store: PushStore) -> None:  # noqa: F811
    yahoo, phone, reminders = drafting(store)
    reached: list[int] = []
    reminders.delivered = reached.append
    yahoo.now = DRAFT - timedelta(minutes=50)
    phone.outcome = Delivery.FAILED
    run(reminders, yahoo, yahoo.now)
    assert reached == []
    phone.outcome = Delivery.SENT
    run(reminders, yahoo, yahoo.now)
    assert reached == [1]


def test_a_draft_told_of_long_ago_is_no_longer_on_record(store: PushStore) -> None:  # noqa: F811
    yahoo, _, reminders = drafting(store)
    now = (DRAFT - timedelta(minutes=50)).timestamp()
    old, recent = ("old", "hour", now - 8 * 86400), ("recent", "hour", now - 86400)
    store.save_setting(1, Setting(drafts=True, zone=ZONE, yahoo_told=(old, recent)))
    yahoo.now = DRAFT - timedelta(minutes=50)
    run(reminders, yahoo, yahoo.now)
    assert store.setting(1).yahoo_told == (recent, (store.tag_of("yahoo", LID), "hour", now))


def test_a_league_watched_elsewhere_is_not_a_yahoo_draft(store: PushStore) -> None:  # noqa: F811
    """A league that has drafted is not looked at for a date."""
    yahoo, phone, reminders = drafting(store)
    yahoo.status = "postdraft"
    store.watch(1, League("yahoo", LID, zone=ZONE))
    run(reminders, yahoo, yahoo.now + timedelta(hours=2))
    assert (yahoo.calls["settings"], phone.sent) == (0, [])
