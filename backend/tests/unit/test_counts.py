"""Broken pages (#1345) and shared pictures (#1182): totals that name nobody."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.api.counts import CARDS, ERROR_TYPES, MOST_ADDRESSES, DayAllowance
from ontheclock.main import create_app
from ontheclock.monitor import Monitor
from ontheclock.usage.store import BrokenPage, UsageStore
from tests.unit.test_signin import ADMIN_EMAIL, ORIGIN, settings

BROKEN = "/api/v1/page-errors"
SHARED = "/api/v1/usage/shared"
SAME = {"Origin": ORIGIN}
REPO = Path(__file__).resolve().parents[3]


def broken(**changes: Any) -> dict[str, Any]:
    return {
        "page": "league-lineup",
        "type": "TypeError",
        "places": ["league-Ab1.js:3:4567"],
        "device": "phone",
        **changes,
    }


@pytest.fixture
def api(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(settings(tmp_path)), base_url=ORIGIN) as client:
        yield client


def key_for(api: TestClient, name: str) -> dict[str, str]:
    accounts: AccountStore = api.app.state.accounts  # type: ignore[attr-defined]
    return {"Authorization": f"Bearer {accounts.create(name)[1]}"}


def rows(api: TestClient, table: str) -> list[tuple[Any, ...]]:
    store: UsageStore = api.app.state.usage  # type: ignore[attr-defined]
    store.flush(lambda _: True)
    with closing(sqlite3.connect(store.path)) as db:
        return db.execute(f"SELECT * FROM {table}").fetchall()  # noqa: S608 - our own table names


def test_a_broken_page_is_counted_with_nothing_about_the_person(api: TestClient) -> None:
    assert api.post(BROKEN, json=broken(), headers=SAME).status_code == 204
    assert api.post(BROKEN, json=broken(), headers=SAME).status_code == 204
    ((day, page, kind, place, build, device, times),) = rows(api, "page_errors")
    assert (page, kind, place, device, times) == (
        "league-lineup",
        "TypeError",
        "league-Ab1.js:3:4567",
        "phone",
        2,
    )
    assert day
    assert build


def test_the_extension_needs_a_key_and_its_version_is_the_build(api: TestClient) -> None:
    theirs = {"Origin": "chrome-extension://abc"}
    body = broken(page="panel-espn", extension="0.1.2")
    assert api.post(BROKEN, json=body, headers=theirs).status_code == 403
    keyed = {**theirs, **key_for(api, "friend")}
    assert api.post(BROKEN, json=body, headers=keyed).status_code == 204
    assert rows(api, "page_errors")[0][4] == "ext-0.1.2"


@pytest.mark.parametrize(
    "bad",
    [
        {"page": "league-123456"},
        {"type": "PatSmithError"},
        {"places": ["https://x.test/?key=abc:1:1"]},
        {"places": ["a.js:1:1", "a.js:1:1", "a.js:1:1"]},
        {"device": "Pat's phone"},
        {"extension": "Pat"},
        {"message": "Pat Smith"},
    ],
)
def test_anything_off_the_lists_is_refused_and_not_repeated(
    api: TestClient, bad: dict[str, Any]
) -> None:
    answer = api.post(BROKEN, json=broken(**bad), headers=SAME)
    assert answer.status_code == 422
    assert "Pat" not in answer.text
    assert "abc" not in answer.text
    assert rows(api, "page_errors") == []


def test_another_site_and_a_big_body_are_refused(api: TestClient) -> None:
    assert api.post(BROKEN, json=broken()).status_code == 403
    other = {"Origin": "https://elsewhere.test"}
    assert api.post(BROKEN, json=broken(), headers=other).status_code == 403
    huge = broken(places=["a" * 2000])
    assert api.post(BROKEN, json=huge, headers=SAME).status_code == 413


def test_one_address_cannot_raise_the_alert(api: TestClient) -> None:
    codes = [api.post(BROKEN, json=broken(), headers=SAME).status_code for _ in range(6)]
    assert codes == [204, 204, 204, 204, 429, 429]
    monitor: Monitor = api.app.state.monitor  # type: ignore[attr-defined]
    assert "pages" not in monitor.health().alerts


def test_a_new_address_is_refused_once_the_list_is_full(api: TestClient) -> None:
    limit = api.app.state.page_error_limit  # type: ignore[attr-defined]
    for n in range(MOST_ADDRESSES):
        assert limit.take(f"address-{n}")
    answer = api.post(BROKEN, json=broken(), headers=SAME)
    assert answer.status_code == 429


def test_five_in_an_hour_raise_the_alert_and_it_passes() -> None:
    now = [0.0]
    monitor = Monitor(clock=lambda: now[0])
    for _ in range(4):
        monitor.page_broke()
    assert monitor.health().alerts == ()
    monitor.page_broke()
    assert monitor.health().alerts == ("pages",)
    now[0] = 3601
    assert monitor.health().alerts == ()


def test_the_day_has_room_for_200_different_rows(tmp_path: Path) -> None:
    store = UsageStore(tmp_path / "usage.sqlite3")
    for n in range(150):
        store.page_broke(BrokenPage("league", "Error", f"a.js:{n}:1", "x", "phone"))
    store.flush(lambda _: True)
    for n in range(100, 300):
        store.page_broke(BrokenPage("league", "Error", f"a.js:{n}:1", "x", "phone"))
    store.flush(lambda _: True)
    kept = store.read().broke
    assert len(kept) == 200
    assert sum(row[-1] for row in kept) == 150 + 50 + 50  # known rows still count
    store.close()


def test_old_rows_go(tmp_path: Path) -> None:
    now = [datetime(2027, 1, 1, 18, tzinfo=UTC)]
    store = UsageStore(tmp_path / "usage.sqlite3", now=lambda: now[0])
    store.page_broke(BrokenPage("league", "Error", "", "x", "phone"))
    store.shared("rivalry", "save")
    store.flush(lambda _: True)
    now[0] += timedelta(days=90)
    store.flush(lambda _: True)
    assert store.read().broke == []
    assert len(store.read().shares) == 1
    now[0] += timedelta(days=710)
    store.flush(lambda _: True)
    assert store.read().shares == []
    store.close()


def share(api: TestClient, headers: dict[str, str], **changes: Any) -> int:
    body = {"card": "rivalry", "how": "copy", **changes}
    return api.post(SHARED, json=body, headers=headers).status_code


def test_a_share_is_a_day_a_card_a_way_and_a_number(api: TestClient) -> None:
    mine = key_for(api, "friend")
    assert share(api, mine) == 204
    assert share(api, mine) == 204
    ((_day, card, how, times),) = rows(api, "shares")
    assert (card, how, times) == ("rivalry", "copy", 2)


def test_unknown_values_and_no_key(api: TestClient) -> None:
    mine = key_for(api, "friend")
    assert share(api, mine, card="my-league") == 422
    assert share(api, mine, how="post") == 422
    assert share(api, mine, team="Pat") == 422
    assert share(api, {}) == 401
    assert rows(api, "shares") == []


def test_the_owner_is_not_counted(api: TestClient) -> None:
    accounts: AccountStore = api.app.state.accounts  # type: ignore[attr-defined]
    account = accounts.account_for_google("sub-owner", ADMIN_EMAIL)
    session = accounts.start_session(account.id, "web")[1]
    assert share(api, {"Authorization": f"Bearer {session}"}) == 204
    assert rows(api, "shares") == []


def test_one_account_counts_twenty_a_day(api: TestClient) -> None:
    mine = key_for(api, "friend")
    assert [share(api, mine) for _ in range(22)] == [204] * 22
    assert rows(api, "shares")[0][3] == 20


def test_the_allowance_starts_again_each_day() -> None:
    allowance = DayAllowance(1)
    day = date(2027, 1, 1)
    assert allowance.take(1, day)
    assert not allowance.take(1, day)
    assert allowance.take(2, day)
    assert allowance.take(1, day + timedelta(days=1))


def test_counts_off_answers_and_keeps_nothing(tmp_path: Path) -> None:
    off = create_app(settings(tmp_path, usage_counts=False))
    with TestClient(off, base_url=ORIGIN) as api:
        assert share(api, key_for(api, "friend")) == 204
        assert api.post(BROKEN, json=broken(), headers=SAME).status_code == 204
        assert rows(api, "page_errors") == []


def test_the_lists_match_the_clients() -> None:
    source = (REPO / "clients" / "src" / "core" / "reports.ts").read_text(encoding="utf-8")
    for names, listed in (("ERROR_TYPES", ERROR_TYPES), ("SHARE_CARDS", CARDS)):
        block = source.split(f"export const {names} = [", 1)[1].split("]", 1)[0]
        assert tuple(part.strip().strip('"') for part in block.split(",") if part.strip()) == listed


def test_the_hourly_limit_is_for_a_whole_address_block(tmp_path: Path) -> None:
    named = settings(tmp_path).model_copy(update={"client_ip_header": "X-Real-IP"})
    with TestClient(create_app(named), base_url=ORIGIN) as api:
        codes = [
            api.post(
                BROKEN, json=broken(), headers={**SAME, "X-Real-IP": f"2001:db8:1:2::{n}"}
            ).status_code
            for n in range(1, 7)
        ]
    assert codes == [204] * 4 + [429] * 2


def test_a_fault_writing_broken_pages_does_not_count_a_refusal_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = UsageStore(tmp_path / "usage.sqlite3")
    store.turned_away("full")
    store.page_broke(BrokenPage("league", "Error", "", "x", "phone"))

    def fail(*_: object) -> None:
        raise sqlite3.OperationalError("disk full")

    with monkeypatch.context() as broken_disk:
        broken_disk.setattr(store, "_write_broken", fail)
        store.flush(lambda _: True)
    store.flush(lambda _: True)
    assert [row[-1] for row in store.read().refused] == [1]
    assert [row[-1] for row in store.read().broke] == [1]
    store.close()
