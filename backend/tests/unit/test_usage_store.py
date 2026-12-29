"""The usage counts' file (#1157), on a fake clock: days, totals, what is dropped when,
deletion, restarts and a disk that fails."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.usage.features import Feature
from ontheclock.usage.store import CENTRAL, UsageStore


class Clock:
    def __init__(self, at: datetime) -> None:
        self.now = at

    def __call__(self) -> datetime:
        return self.now

    def central(self, *when: int) -> None:
        self.now = datetime(*when, tzinfo=CENTRAL).astimezone(UTC)  # type: ignore[misc,arg-type]


def everyone(_: int) -> bool:
    return True


@pytest.fixture
def clock() -> Clock:
    clock = Clock(datetime(2027, 9, 1, tzinfo=UTC))
    clock.central(2027, 9, 1, 12, 0)
    return clock


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "usage.sqlite3"


@pytest.fixture
def store(path: Path, clock: Clock) -> Iterator[UsageStore]:
    store = UsageStore(path, now=clock)
    yield store
    store.close()


def rows(path: Path, sql: str) -> list[tuple[Any, ...]]:
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql).fetchall()


def totals(path: Path, day: str) -> dict[str, int]:
    return dict(rows(path, f"SELECT feature, people FROM totals WHERE day = '{day}'"))  # noqa: S608


def test_one_row_per_account_and_day_holds_every_part_used(store: UsageStore, path: Path) -> None:
    store.mark(1, Feature.LINEUP | Feature.SLEEPER)
    store.mark(1, Feature.WAIVERS)
    store.mark(1, Feature.LINEUP)
    store.mark(2, Feature.LINEUP | Feature.ESPN)
    store.flush(everyone)
    used = Feature.LINEUP | Feature.WAIVERS | Feature.SLEEPER
    assert rows(path, "SELECT * FROM marks ORDER BY account_id") == [
        ("2027-09-01", 1, int(used)),
        ("2027-09-01", 2, int(Feature.LINEUP | Feature.ESPN)),
    ]
    assert totals(path, "2027-09-01") == {
        "lineup": 2,
        "waivers": 1,
        "sleeper": 1,
        "espn": 1,
        "active": 2,
        "active_7": 2,
        "active_30": 2,
    }


def test_a_thousand_requests_from_fifty_accounts_cause_one_write(
    store: UsageStore, path: Path
) -> None:
    for number in range(1000):
        store.mark(number % 50, Feature.LINEUP)
    assert store.writes == 0
    assert rows(path, "SELECT COUNT(*) FROM marks") == [(0,)]
    store.flush(everyone)
    assert store.writes == 1
    assert totals(path, "2027-09-01")["active"] == 50
    assert not store.due()  # nothing changed, same day: nothing to do


def test_midnight_is_central_time(store: UsageStore, path: Path, clock: Clock) -> None:
    clock.central(2027, 9, 1, 23, 59)
    store.mark(1, Feature.LINEUP)
    clock.central(2027, 9, 2, 0, 1)
    store.mark(1, Feature.LINEUP)
    store.flush(everyone)
    assert rows(path, "SELECT day FROM marks ORDER BY day") == [("2027-09-01",), ("2027-09-02",)]
    both = totals(path, "2027-09-02")
    assert (both["active"], both["active_7"], both["active_30"]) == (1, 1, 1)


def test_seven_and_thirty_days_count_a_person_once_within_their_window(
    store: UsageStore, path: Path, clock: Clock
) -> None:
    for day, who in ((1, 1), (20, 2), (24, 3), (30, 1), (30, 3)):
        clock.central(2027, 9, day, 12, 0)
        store.mark(who, Feature.LINEUP)
        store.flush(everyone)
    last = totals(path, "2027-09-30")
    assert (last["active"], last["active_7"], last["active_30"]) == (2, 2, 3)


@pytest.mark.parametrize(("month", "day"), [(3, 14), (11, 7)])  # 2027's clock changes
def test_both_clock_change_days_work(
    store: UsageStore, path: Path, clock: Clock, month: int, day: int
) -> None:
    before = date(2027, month, day) - timedelta(days=1)
    for hour_of in ((before.day, 23, 30), (day, 0, 30), (day, 3, 30), (day, 23, 30)):
        clock.central(2027, month, *hour_of)
        store.mark(1, Feature.LINEUP)
    store.flush(everyone)
    assert rows(path, "SELECT day FROM marks ORDER BY day") == [
        (before.isoformat(),),
        (date(2027, month, day).isoformat(),),
    ]


def test_days_without_a_visit_still_get_their_totals(
    store: UsageStore, path: Path, clock: Clock
) -> None:
    store.mark(1, Feature.LINEUP)
    store.flush(everyone)
    clock.central(2027, 9, 4, 9, 0)
    assert store.due()  # a new day
    store.flush(everyone)
    for day in ("2027-09-02", "2027-09-03"):
        assert totals(path, day) == {"active": 0, "active_7": 1, "active_30": 1}


def test_account_rows_go_after_35_days_and_totals_after_800(
    store: UsageStore, path: Path, clock: Clock
) -> None:
    start = clock.now
    store.mark(1, Feature.LINEUP)
    store.turned_away("full")
    store.signed_up("direct")
    store.flush(everyone)
    clock.now = start + timedelta(days=34)
    store.flush(everyone)
    assert rows(path, "SELECT COUNT(*) FROM marks") == [(1,)]
    clock.now = start + timedelta(days=35)  # the row is now of 36 days, counting today
    store.flush(everyone)
    assert rows(path, "SELECT COUNT(*) FROM marks") == [(0,)]
    assert totals(path, "2027-09-01")["lineup"] == 1  # the total stays
    clock.now = start + timedelta(days=799)
    store.flush(everyone)
    assert totals(path, "2027-09-01") != {}
    clock.now = start + timedelta(days=800)
    store.flush(everyone)
    assert totals(path, "2027-09-01") == {}
    assert rows(path, "SELECT COUNT(*) FROM signups") == [(0,)]
    assert rows(path, "SELECT COUNT(*) FROM turned_away") == [(0,)]


def test_a_restart_in_the_middle_of_a_day_keeps_the_day_right(path: Path, clock: Clock) -> None:
    for features in (Feature.LINEUP, Feature.WAIVERS):
        store = UsageStore(path, now=clock)
        store.mark(1, features)
        store.flush(everyone)
        store.close()
    assert rows(path, "SELECT features FROM marks") == [(int(Feature.LINEUP | Feature.WAIVERS),)]
    assert totals(path, "2027-09-01")["active"] == 1


def test_signups_and_refusals_are_counted_by_day(store: UsageStore, path: Path) -> None:
    store.signed_up("direct")
    store.signed_up("direct")
    store.signed_up("extension")
    for _ in range(3):
        store.turned_away("full_today")
    store.flush(everyone)
    store.turned_away("full_today")
    store.flush(everyone)
    assert rows(path, "SELECT source, made FROM signups ORDER BY source") == [
        ("direct", 2),
        ("extension", 1),
    ]
    assert rows(path, "SELECT reason, times FROM turned_away") == [("full_today", 4)]


def test_forgetting_an_account_drops_its_days_and_keeps_the_totals(
    store: UsageStore, path: Path, clock: Clock
) -> None:
    store.mark(1, Feature.LINEUP)
    store.mark(2, Feature.LINEUP)
    store.flush(everyone)
    clock.central(2027, 9, 2, 12, 0)
    store.mark(1, Feature.WAIVERS)  # still in memory
    assert store.count(1) == 2
    assert store.forget(1) == 2
    assert store.count(1) == 0
    store.flush(everyone)
    assert rows(path, "SELECT account_id FROM marks") == [(2,)]
    assert totals(path, "2027-09-01")["lineup"] == 2


def test_a_write_skips_an_account_deleted_while_its_mark_waited(
    store: UsageStore, path: Path
) -> None:
    store.mark(1, Feature.LINEUP)
    store.mark(2, Feature.LINEUP)
    store.flush(lambda account_id: account_id != 1)
    assert rows(path, "SELECT account_id FROM marks") == [(2,)]
    assert totals(path, "2027-09-01")["active"] == 1


@pytest.mark.parametrize("counting", [True, False])
def test_days_of_an_account_deleted_while_an_earlier_version_ran_go_at_a_start(
    path: Path, clock: Clock, counting: bool
) -> None:
    first = UsageStore(path, now=clock)
    for account in (1, 2):
        first.mark(account, Feature.LINEUP)
    first.flush(everyone)
    first.close()

    # The server went back to a version without this file, and account 1 was deleted.
    again = UsageStore(path, counting=counting, now=clock)
    again.flush(lambda account: account != 1)
    assert path.with_name(path.name + "-wal").stat().st_size == 0  # no older copy of the row
    assert rows(path, "SELECT account_id FROM marks") == [(2,)]
    assert totals(path, "2027-09-01")["active"] == 2

    # Not only at a start: the next day's upkeep looks again.
    clock.central(2027, 9, 2, 12, 0)
    again.flush(lambda _: False)
    assert rows(path, "SELECT account_id FROM marks") == []
    again.close()


def test_counting_off_notes_nothing_but_still_deletes(path: Path, clock: Clock) -> None:
    on = UsageStore(path, now=clock)
    on.mark(1, Feature.LINEUP)
    on.flush(everyone)
    on.close()
    off = UsageStore(path, counting=False, now=clock)
    off.mark(2, Feature.LINEUP)
    off.signed_up("direct")
    off.turned_away("full")
    off.flush(everyone)
    assert rows(path, "SELECT account_id FROM marks") == [(1,)]
    assert rows(path, "SELECT COUNT(*) FROM signups") == [(0,)]
    clock.now += timedelta(days=40)
    off.flush(everyone)
    assert rows(path, "SELECT COUNT(*) FROM marks") == [(0,)]
    off.close()


def test_a_locked_file_keeps_the_marks_for_later_and_logs_once(
    store: UsageStore, path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store.mark(1, Feature.LINEUP)
    with closing(sqlite3.connect(path, isolation_level=None)) as other:
        other.execute("BEGIN EXCLUSIVE")
        store.flush(everyone)
        store.flush(everyone)
        store.signed_up("direct")  # lost, and the caller goes on
        other.execute("ROLLBACK")
    # The store's own lines: another test's background read can still log while this one runs.
    ours = [r for r in caplog.records if r.name == "ontheclock.usage.store"]
    assert [r.levelname for r in ours] == ["ERROR"]
    assert store.writes == 0
    store.flush(everyone)
    assert rows(path, "SELECT account_id FROM marks") == [(1,)]


def test_a_closed_store_takes_calls_without_failing(path: Path, clock: Clock) -> None:
    store = UsageStore(path, now=clock)
    store.close()
    store.mark(1, Feature.LINEUP)
    store.signed_up("direct")
    store.flush(everyone)


def test_at_most_twenty_tags_a_day_are_kept_and_the_rest_are_other(tmp_path: Path) -> None:
    with closing(UsageStore(tmp_path / "usage.sqlite3")) as store:
        for n in range(22):
            store.signed_up(f"tag-{n}")
        store.signed_up("tag-0")
        store.signed_up("direct")
        store.signed_up("extension")
        kept = {source: made for _, source, made in store.read().signups}
        waiting = store.waiting().sources
    assert kept["tag-0"] == 2
    assert "tag-19" in kept
    assert "tag-20" not in kept
    assert kept["other"] == 2
    assert (kept["direct"], kept["extension"]) == (1, 1)
    assert waiting == kept
