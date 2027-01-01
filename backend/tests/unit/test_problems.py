"""Problem reports (issue #1162): the store, ``POST /api/v1/problems`` and the operator's
``/admin/problems`` page."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.accounts import AccountStore
from ontheclock.api.auth import form_token
from ontheclock.api.problems import ADDRESS_MESSAGE, OFF_MESSAGE
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.pages import load_league_ids
from ontheclock.problems import store as store_module
from ontheclock.problems.names import KINDS, LEAGUE_TABS, PAGES, page_label
from ontheclock.problems.store import (
    AddressLimit,
    LimitError,
    NewReport,
    ProblemStore,
)
from ontheclock.sealing import DataKey
from ontheclock.signin import SESSION_COOKIE

ORIGIN = "https://testserver"
SAME = {"Origin": ORIGIN}
ADMIN_EMAIL = "boss@example.com"
FRIEND = "friend@example.com"
URL = "/api/v1/problems"
SECRET_TEXT = "the quarterback card showed Dana Whitfield-Okafor twice"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2027, 8, 1, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


def report(text: str = SECRET_TEXT, *, may_email: bool = False) -> NewReport:
    return NewReport(
        kind="wrong",
        text=text,
        page="league-waivers",
        version="3f2a91c",
        extension="0.1.2",
        browser="Chrome",
        browser_version=143,
        system="Windows",
        width=1366,
        height=768,
        may_email=may_email,
    )


def body(**changes: Any) -> dict[str, Any]:
    sent: dict[str, Any] = {
        "kind": "wrong",
        "text": SECRET_TEXT,
        "from": "league-waivers",
        "mayEmail": False,
        "version": "3f2a91c",
        "extension": "0.1.2",
        "browser": "Chrome",
        "browserVersion": 143,
        "system": "Windows",
        "width": 1366,
        "height": 768,
    }
    sent.update(changes)
    return {k: v for k, v in sent.items() if v is not ...}


def file_bytes(path: Path) -> bytes:
    """The file and its log, as a copy of the volume would hold them."""
    return b"".join(p.read_bytes() for p in sorted(path.parent.glob(path.name + "*")))


# ------------------------------------------------------------------ the store


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path: Path, clock: Clock) -> Iterator[ProblemStore]:
    with ProblemStore(tmp_path / "problems.sqlite3", key=DataKey("k" * 43), now=clock) as opened:
        yield opened


def test_a_report_is_kept_and_its_text_is_not_in_the_file(
    store: ProblemStore, tmp_path: Path
) -> None:
    number = store.add(report(), 7)
    [kept] = store.page(1)
    assert (kept.number, kept.text, kept.account, kept.page) == (
        number,
        SECRET_TEXT,
        7,
        "league-waivers",
    )
    assert (kept.browser, kept.browser_version, kept.width, kept.height) == (
        "Chrome",
        143,
        1366,
        768,
    )
    raw = file_bytes(tmp_path / "problems.sqlite3")
    assert b"Whitfield" not in raw
    assert b"quarterback" not in raw


def test_a_report_moved_to_another_row_does_not_open(store: ProblemStore, tmp_path: Path) -> None:
    store.add(report("one"), None)
    store.add(report("two"), None)
    with closing(sqlite3.connect(tmp_path / "problems.sqlite3")) as db:
        first = db.execute("SELECT body FROM reports WHERE number = 1").fetchone()[0]
        db.execute("UPDATE reports SET body = ? WHERE number = 2", (first,))
        db.commit()
    assert [r.text for r in store.page(1)] == [store_module.CANT_OPEN, "one"]


def test_the_sixth_report_from_one_account_in_a_day_is_refused(
    store: ProblemStore, clock: Clock
) -> None:
    for _ in range(5):
        store.add(report(), 7)
    with pytest.raises(LimitError, match="5 reports"):
        store.add(report(), 7)
    store.add(report(), 8)  # another account has its own allowance
    clock.advance(hours=24, seconds=1)
    store.add(report(), 7)


def test_signed_out_reports_are_thirty_a_day_in_all_and_a_restart_forgets_nothing(
    tmp_path: Path, clock: Clock
) -> None:
    path = tmp_path / "problems.sqlite3"
    key = DataKey("k" * 43)
    with ProblemStore(path, key=key, now=clock) as first:
        for _ in range(30):
            first.add(report(), None)
    with ProblemStore(path, key=key, now=clock) as again:
        with pytest.raises(LimitError, match="signed out"):
            again.add(report(), None)
        again.add(report(), 3)  # signed in is another allowance
        clock.advance(hours=25)
        again.add(report(), None)


def test_an_address_may_send_three_an_hour_and_is_forgotten_after() -> None:
    now = [0.0]
    limit = AddressLimit(clock=lambda: now[0])
    for _ in range(3):
        assert limit.take("1.2.3.4")
    assert not limit.take("1.2.3.4")
    assert limit.take("5.6.7.8")
    limit.give_back("5.6.7.8")
    assert list(limit._seen) == ["1.2.3.4"]  # a report that wasn't kept counts for nothing
    now[0] = 3601.0
    assert limit.take("5.6.7.8")
    assert list(limit._seen) == ["5.6.7.8"]


def test_signed_out_reports_leave_room_for_signed_in_ones(
    store: ProblemStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "SIGNED_OUT_KEPT", 2)
    first = store.add(report("a"), None)
    store.add(report("b"), None)
    with pytest.raises(LimitError, match="Please sign in") as full:
        store.add(report("c"), None)
    assert full.value.full
    store.add(report("mine"), 1)  # signed in is not held back
    assert store.set_handled(first, True)
    store.add(report("c"), None)  # the handled one makes room
    assert sorted(r.text for r in store.page(1)) == ["b", "c", "mine"]


def test_a_full_address_list_turns_new_addresses_away_until_one_is_forgotten() -> None:
    now = [100.0]
    limit = AddressLimit(most=2, clock=lambda: now[0])
    assert limit.take("a")
    assert limit.take("b")
    assert not limit.take("c")
    assert limit.take("a")  # an address already on the list keeps its own allowance
    now[0] += 3600
    assert limit.take("c")


def test_a_full_address_list_is_walked_at_most_once_a_minute() -> None:
    now = [0.0]
    limit = AddressLimit(most=1, clock=lambda: now[0])
    assert limit.take("a")
    now[0] = 3570.0
    assert not limit.take("b")  # walks: "a" is not old yet
    now[0] = 3601.0
    assert not limit.take("b")  # "a" is old now, but the walk was under a minute ago
    now[0] = 3630.0
    assert limit.take("b")


def test_a_full_store_drops_handled_reports_first_and_never_an_open_one(
    store: ProblemStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "MAX_KEPT", 3)
    first = store.add(report("a"), None)
    second = store.add(report("b"), None)
    third = store.add(report("c"), None)
    with pytest.raises(LimitError, match="more reports than we can take") as full:
        store.add(report("d"), None)
    assert full.value.full
    assert store.set_handled(second, True)
    assert store.set_handled(third, True)
    fourth = store.add(report("d"), None)  # the oldest handled one (b) makes room
    assert sorted(r.number for r in store.page(1)) == [first, third, fourth]
    assert store.set_handled(first, True)
    store.add(report("e"), None)  # of the handled ones (a, c) the oldest, a, makes room
    assert sorted(r.text for r in store.page(1)) == ["c", "d", "e"]


def test_old_reports_go_after_180_days_and_handled_ones_30_days_after_that(
    store: ProblemStore, clock: Clock
) -> None:
    old = store.add(report("old"), None)
    handled = store.add(report("handled"), None)
    store.add(report("fresh"), None)
    store.set_handled(handled, True)
    clock.advance(days=29)
    assert store.expire() == 0
    clock.advance(days=2)  # handled 31 days ago
    assert store.expire() == 1
    assert {r.number for r in store.page(1)} >= {old}
    clock.advance(days=150)  # 181 days since the first
    store.add(report("new"), 1)
    assert [r.text for r in store.page(1)] == ["new"]


def test_the_store_prunes_as_it_opens(tmp_path: Path, clock: Clock) -> None:
    path = tmp_path / "problems.sqlite3"
    key = DataKey("k" * 43)
    with ProblemStore(path, key=key, now=clock) as first:
        first.add(report(), None)
    clock.advance(days=181)
    with ProblemStore(path, key=key, now=clock) as again:
        assert again.total() == 0


def test_deleting_an_account_removes_its_reports_only(store: ProblemStore) -> None:
    store.add(report(), 1)
    store.add(report(), 1)
    store.add(report(), 2)
    store.add(report(), None)
    assert store.count(1) == 2
    assert store.delete_account(1) == 2
    assert store.total() == 2


def test_a_store_without_the_data_key_keeps_and_shows_nothing_but_still_deletes(
    tmp_path: Path, clock: Clock
) -> None:
    path = tmp_path / "problems.sqlite3"
    with ProblemStore(path, key=DataKey("k" * 43), now=clock) as sealed:
        sealed.add(report(), 9)
    with ProblemStore(path, key=None, now=clock) as off:
        assert not off.on
        with pytest.raises(RuntimeError, match="switched off"):
            off.add(report(), 9)
        assert off.page(1)[0].text == store_module.CANT_OPEN
        assert off.delete_account(9) == 1


# ------------------------------------------------------------------ the route


def settings(tmp_path: Path, **values: object) -> Settings:
    base: dict[str, object] = {
        "environment": "test",
        "accounts_db": tmp_path / "accounts.sqlite3",
        "public_url": ORIGIN,
        "admin_emails": ADMIN_EMAIL,
        "data_key": SecretStr("k" * 44),
        "client_ip_header": "X-Real-IP",
        "api_requests_per_minute": 100_000,
        **values,
    }
    return Settings(**base)  # type: ignore[arg-type]


@pytest.fixture
def api(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(settings(tmp_path)), base_url=ORIGIN) as client:
        yield client


def reports(api: TestClient) -> ProblemStore:
    found: ProblemStore = api.app.state.problems  # type: ignore[attr-defined]
    return found


def accounts(api: TestClient) -> AccountStore:
    found: AccountStore = api.app.state.accounts  # type: ignore[attr-defined]
    return found


def key_for(api: TestClient, name: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {accounts(api).create(name)[1]}", **SAME}


def send(api: TestClient, headers: dict[str, str] | None = None, **changes: Any) -> Any:
    return api.post(URL, json=body(**changes), headers=SAME if headers is None else headers)


def test_a_signed_out_person_can_send_and_the_page_learns_the_version(
    api: TestClient, tmp_path: Path
) -> None:
    assert send(api).status_code == 201
    assert send(api).json() == {"sent": True}
    [kept, *_] = reports(api).page(1)
    assert (kept.account, kept.may_email, kept.text) == (None, False, SECRET_TEXT)
    about = api.get(URL + "/about")
    assert about.status_code == 200
    assert set(about.json()) == {"version", "on"}
    assert about.json()["on"] is True
    raw = file_bytes(tmp_path / "problems.sqlite3")
    assert b"Whitfield" not in raw


def test_the_version_is_the_first_seven_characters_of_the_commit(tmp_path: Path) -> None:
    commit = "ab12cd34" * 8
    with TestClient(create_app(settings(tmp_path, deployed_commit=commit))) as api:
        assert api.get(URL + "/about").json()["version"] == commit[:7]
    with TestClient(create_app(settings(tmp_path / "x"))) as api:
        assert re.fullmatch(r"[0-9A-Za-z.]+", api.get(URL + "/about").json()["version"])


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"kind": "bug"}, "kind"),
        ({"kind": ...}, "kind"),
        ({"text": ""}, "text"),
        ({"text": "   \n "}, "text"),
        ({"text": "x" * 2001}, "text"),
        ({"text": 5}, "text"),
        ({"from": "https://evil.example/"}, "from"),
        ({"from": "league-nothing"}, "from"),
        ({"from": ...}, "from"),
        ({"mayEmail": "yes"}, "mayEmail"),
        ({"mayEmail": ...}, "mayEmail"),
        ({"version": ""}, "version"),
        ({"version": "1.2.3 <b>"}, "version"),
        ({"version": "9" * 17}, "version"),
        ({"extension": "0.1/2"}, "extension"),
        ({"browser": "Mozilla/5.0 (X11)"}, "browser"),
        ({"browserVersion": -1}, "browserVersion"),
        ({"browserVersion": 10000}, "browserVersion"),
        ({"browserVersion": 1.5}, "browserVersion"),
        ({"browserVersion": "143"}, "browserVersion"),
        ({"system": "TempleOS"}, "system"),
        ({"width": -1}, "width"),
        ({"width": 20001}, "width"),
        ({"height": -1}, "height"),
        ({"height": 20001}, "height"),
        ({"height": "768"}, "height"),
    ],
)
def test_every_bad_value_is_refused_without_repeating_it(
    api: TestClient, changes: dict[str, Any], field: str
) -> None:
    answer = send(api, **changes)
    assert answer.status_code == 422
    assert any(field in item["loc"] for item in answer.json()["detail"])
    assert "Whitfield" not in answer.text
    assert reports(api).total() == 0


def test_an_unknown_field_is_refused(api: TestClient) -> None:
    sent = {**body(), "userAgent": "Mozilla/5.0", "url": "https://x/#league=1"}
    answer = api.post(URL, json=sent, headers=SAME)
    assert answer.status_code == 422
    assert "extra_forbidden" in answer.text
    assert reports(api).total() == 0


def test_a_text_that_is_too_long_is_refused_without_echoing_it(api: TestClient) -> None:
    secret = "Dana Whitfield-Okafor " * 200
    answer = send(api, text=secret)
    assert answer.status_code == 422
    assert "Dana" not in answer.text


def test_the_text_is_trimmed_and_control_characters_dropped(api: TestClient) -> None:
    assert send(api, text="  one\r\ntwo\x00 \x07three  \n").status_code == 201
    assert reports(api).page(1)[0].text == "one\ntwo three"


def test_the_longest_text_of_emoji_still_fits(api: TestClient) -> None:
    assert send(api, text="\U0001f600" * 2000).status_code == 201


def test_another_origin_or_none_is_refused(api: TestClient) -> None:
    for headers in ({"Origin": "https://evil.example"}, {}):
        assert api.post(URL, json=body(), headers=headers).status_code == 403
    assert reports(api).total() == 0
    # A browser that sends no Origin still says the request is from the site itself.
    assert api.post(URL, json=body(), headers={"Sec-Fetch-Site": "same-origin"}).status_code == 201


def test_a_body_over_12_kb_is_refused(api: TestClient) -> None:
    answer = api.post(URL, content=b"{" + b" " * 13_000 + b"}", headers=SAME)
    assert answer.status_code == 413


def test_an_account_may_send_five_a_day(api: TestClient) -> None:
    headers = key_for(api, "jake")
    for _ in range(5):
        assert send(api, headers).status_code == 201
    sixth = send(api, headers)
    assert sixth.status_code == 429
    assert "5 reports" in sixth.json()["detail"]
    assert send(api, key_for(api, "sam")).status_code == 201
    assert {r.account for r in reports(api).page(1, 100)} == {
        accounts(api).get("jake").id,
        accounts(api).get("sam").id,
    }


def test_signed_out_three_an_hour_from_one_address_and_thirty_a_day_in_all(
    api: TestClient,
) -> None:
    mine = {**SAME, "X-Real-IP": "9.9.9.9"}
    for _ in range(3):
        assert send(api, mine).status_code == 201
    fourth = send(api, mine)
    assert (fourth.status_code, fourth.json()["detail"]) == (429, ADDRESS_MESSAGE)
    assert fourth.headers["retry-after"] == "3600"
    # A signed-in person from the same address is not held by the address limit.
    assert send(api, {**key_for(api, "jake"), "X-Real-IP": "9.9.9.9"}).status_code == 201
    for n in range(27):  # 30 in all, with the three above
        assert send(api, {**SAME, "X-Real-IP": f"10.0.0.{n}"}).status_code == 201
    last = send(api, {**SAME, "X-Real-IP": "10.9.9.9"})
    assert last.status_code == 429
    assert "signed out" in last.json()["detail"]


def test_the_hourly_limit_counts_a_block_of_addresses_as_one(api: TestClient) -> None:
    codes = [send(api, {**SAME, "X-Real-IP": f"2001:db8:1:2::{n}"}).status_code for n in range(4)]
    assert codes == [201, 201, 201, 429]


def test_reports_sent_side_by_side_are_held_to_the_same_limit(api: TestClient) -> None:
    mine = {**SAME, "X-Real-IP": "8.8.8.8"}
    with ThreadPoolExecutor(8) as pool:
        codes = [f.result().status_code for f in [pool.submit(send, api, mine) for _ in range(12)]]
    assert sorted(codes) == [201] * 3 + [429] * 9


def test_a_wrong_key_is_just_signed_out_and_is_not_counted_against_the_address(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = {"Authorization": "Bearer otc_not-a-key-of-anyone", **SAME}
    assert send(api, headers).status_code == 201
    assert reports(api).page(1)[0].account is None
    counted: list[str] = []
    gate = api.app.state.gate  # type: ignore[attr-defined]

    def count_wrong(address: str) -> bool:
        counted.append(address)
        return False

    monkeypatch.setattr(gate, "count_wrong", count_wrong)
    assert send(api, headers).status_code == 201
    assert counted == []


def test_a_stale_key_does_not_hide_a_valid_session_cookie(api: TestClient) -> None:
    admin_session(api, FRIEND)
    stale = {"Authorization": "Bearer otc_not-a-key-of-anyone", **SAME}
    assert send(api, stale).status_code == 201
    assert reports(api).page(1)[0].account is not None


def test_may_email_counts_only_for_someone_signed_in(api: TestClient) -> None:
    assert send(api, mayEmail=True).status_code == 201
    assert send(api, key_for(api, "jake"), mayEmail=True).status_code == 201
    out, signed_in = sorted(reports(api).page(1), key=lambda r: r.number)
    assert (out.may_email, signed_in.may_email) == (False, True)


def test_a_full_store_says_so_to_the_sender(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "MAX_KEPT", 1)
    assert send(api).status_code == 201
    full = send(api, {**SAME, "X-Real-IP": "2.2.2.2"})
    assert full.status_code == 503
    assert "more reports than we can take" in full.json()["detail"]


def test_without_a_data_key_reports_are_switched_off(tmp_path: Path) -> None:
    with TestClient(create_app(settings(tmp_path, data_key=None)), base_url=ORIGIN) as api:
        assert api.get(URL + "/about").json()["on"] is False
        off = send(api)
        assert (off.status_code, off.json()["detail"]) == (503, OFF_MESSAGE)


def test_without_accounts_reports_are_switched_off(tmp_path: Path) -> None:
    with TestClient(create_app(settings(tmp_path, accounts_db=None)), base_url=ORIGIN) as api:
        assert send(api).status_code == 503


def test_the_file_holds_no_text_email_name_or_address(api: TestClient, tmp_path: Path) -> None:
    headers = {**key_for(api, "Dana Whitfield"), "X-Real-IP": "203.0.113.77"}
    assert send(api, headers, mayEmail=True).status_code == 201
    assert send(api, {**SAME, "X-Real-IP": "198.51.100.5"}).status_code == 201
    raw = file_bytes(tmp_path / "problems.sqlite3")
    for needle in (
        b"Whitfield",
        b"quarterback",
        b"203.0.113.77",
        b"198.51.100.5",
        b"Mozilla",
    ):
        assert needle not in raw, needle


def test_an_account_deleted_while_its_report_was_stored_leaves_nothing(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = key_for(api, "jake")
    jake = accounts(api).get("jake").id
    store = reports(api)
    original = store.add

    def add_then_delete(new: NewReport, account: int | None) -> int:
        number = original(new, account)
        accounts(api).delete_own(jake)  # the account goes right after the write
        return number

    monkeypatch.setattr(store, "add", add_then_delete)
    assert send(api, headers).status_code == 201
    assert store.count(jake) == 0


def test_deleting_an_account_removes_its_reports(api: TestClient) -> None:
    headers = key_for(api, "jake")
    assert send(api, headers).status_code == 201
    assert send(api, key_for(api, "sam")).status_code == 201
    jake = accounts(api).get("jake").id
    holders = api.app.state.account_data  # type: ignore[attr-defined]
    assert holders.counts(jake)["problem-reports"] == 1
    answer = api.request("DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=headers)
    assert answer.status_code == 200
    assert [r.account for r in reports(api).page(1)] == [accounts(api).get("sam").id]


def test_the_names_the_page_may_use_are_the_clients_list() -> None:
    assert len(set(PAGES)) == len(PAGES)
    assert {f"league-{tab}" for tab in LEAGUE_TABS} <= set(PAGES)
    assert set(KINDS) == {"wrong", "off", "idea"}
    assert page_label("league-waivers") == "League, Waivers"
    assert page_label("league-nonsense") == "Other page"
    assert all(page_label(name) for name in PAGES)


# -------------------------------------------------------- the operator's page


def admin_session(api: TestClient, email: str = ADMIN_EMAIL) -> str:
    store = accounts(api)
    if email != ADMIN_EMAIL:
        store.allow_email(email)
    account = store.account_for_google(f"sub-{email}", email)
    token = store.start_session(account.id, "web")[1]
    api.cookies.set(SESSION_COOKIE, token)
    return form_token(token)


def test_the_page_is_only_for_the_operator(api: TestClient) -> None:
    api.follow_redirects = False
    assert api.get("/admin/problems").headers["location"].startswith("/auth/google/start")
    admin_session(api, FRIEND)
    assert api.get("/admin/problems").status_code == 403
    api.cookies.clear()
    admin_session(api)
    assert api.get("/admin/problems").status_code == 200


def test_the_page_shows_reports_as_plain_text(api: TestClient) -> None:
    nasty = (
        '<script>alert(1)</script> <b>bold</b> "quoted" \u202eevil\u202c a@b.example http://x.test'
    )
    assert send(api, text=nasty).status_code == 201
    admin_session(api)
    page = api.get("/admin/problems")
    assert "<script>" not in page.text
    assert "<b>bold</b>" not in page.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page.text
    assert "&quot;quoted&quot;" in page.text
    assert "\u202eevil" in page.text  # shown as text, inside an isolated, auto-direction block
    assert 'dir="auto"' in page.text
    assert 'href="mailto' not in page.text
    assert 'href="http://x.test' not in page.text
    assert "League, Waivers" in page.text
    assert "Chrome 143 on Windows" in page.text
    assert "1366 x 768" in page.text
    assert "script-src" not in page.headers["content-security-policy"]
    assert "default-src 'none'" in page.headers["content-security-policy"]


def test_who_sent_it_shows_an_email_only_when_ticked(api: TestClient) -> None:
    account = accounts(api).account_for_google("sub-friend", FRIEND)
    accounts(api).allow_email(FRIEND)
    token = accounts(api).start_session(account.id, "web")[1]
    mine = {"Authorization": f"Bearer {token}", **SAME}
    assert send(api, mine, text="ticked", mayEmail=True).status_code == 201
    assert send(api, mine, text="not ticked", mayEmail=False).status_code == 201
    assert send(api, text="outside").status_code == 201
    admin_session(api)
    text = api.get("/admin/problems").text
    assert text.count(f"May email: {FRIEND}") == 1
    assert text.count("signed in") == 2
    assert text.count("signed out") == 1


def test_open_reports_come_first_newest_first_and_the_admin_page_counts_them(
    api: TestClient,
) -> None:
    for text in ("first", "second", "third"):
        assert send(api, {**SAME, "X-Real-IP": text}, text=text).status_code == 201
    csrf = admin_session(api)
    assert "Problem reports: 3 open" in api.get("/admin").text
    api.follow_redirects = False
    handled = api.post("/admin/problems/handled", data={"number": "3", "csrf": csrf}, headers=SAME)
    assert handled.status_code == 303
    page = api.get("/admin/problems").text
    assert [m for m in re.findall(r"(first|second|third)</pre>", page)] == [
        "second",
        "first",
        "third",
    ]
    assert "Problem reports: 2 open" in api.get("/admin").text
    api.post("/admin/problems/reopen", data={"number": "3", "csrf": csrf}, headers=SAME)
    assert "Problem reports: 3 open" in api.get("/admin").text
    api.post("/admin/problems/delete", data={"number": "1", "csrf": csrf}, headers=SAME)
    assert reports(api).total() == 2
    assert "first</pre>" not in api.get("/admin/problems").text


def test_the_page_is_paged_by_fifty(api: TestClient, clock: Clock) -> None:
    for n in range(55):
        reports(api).add(report(f"report number {n}"), n + 1000)
    admin_session(api)
    first = api.get("/admin/problems").text
    assert first.count('class="report') == 50
    assert 'href="/admin/problems?page=2"' in first
    second = api.get("/admin/problems", params={"page": 2}).text
    assert second.count('class="report') == 5
    assert api.get("/admin/problems", params={"page": 0}).status_code == 422


@pytest.mark.parametrize("action", ["handled", "reopen", "delete"])
def test_the_buttons_need_the_form_token_and_the_same_origin(api: TestClient, action: str) -> None:
    assert send(api).status_code == 201
    csrf = admin_session(api)
    api.follow_redirects = False
    url = f"/admin/problems/{action}"
    assert api.post(url, data={"number": "1"}, headers=SAME).status_code == 403
    assert api.post(url, data={"number": "1", "csrf": "0" * 64}, headers=SAME).status_code == 403
    other = {"Origin": "https://evil.example"}
    assert api.post(url, data={"number": "1", "csrf": csrf}, headers=other).status_code == 403
    assert api.post(url, data={"number": "1", "csrf": csrf}).status_code == 403
    assert reports(api).total() == 1
    assert reports(api).page(1)[0].handled_at is None


def test_the_buttons_are_for_the_operator_only(api: TestClient) -> None:
    assert send(api).status_code == 201
    token_form = admin_session(api, FRIEND)
    api.follow_redirects = False
    answer = api.post(
        "/admin/problems/delete", data={"number": "1", "csrf": token_form}, headers=SAME
    )
    assert answer.status_code == 403
    assert reports(api).total() == 1


def test_a_button_for_a_report_that_is_gone_says_so(api: TestClient) -> None:
    csrf = admin_session(api)
    api.follow_redirects = False
    answer = api.post("/admin/problems/delete", data={"number": "77", "csrf": csrf}, headers=SAME)
    assert answer.status_code == 303
    assert "already gone" in api.get(answer.headers["location"]).text
    junk = api.post("/admin/problems/delete", data={"number": "abc", "csrf": csrf}, headers=SAME)
    assert junk.status_code == 404


def test_the_page_says_when_reports_are_off(tmp_path: Path) -> None:
    with TestClient(create_app(settings(tmp_path, data_key=None)), base_url=ORIGIN) as api:
        admin_session(api)
        page = api.get("/admin/problems")
        assert page.status_code == 200
        assert "switched off" in page.text
        assert "Problem reports:" not in api.get("/admin").text


# ------------------------------------------------------- a person's own reports

MINE = URL + "/mine"


def mine(api: TestClient, headers: dict[str, str] | None = None) -> list[dict[str, Any]]:
    answer = api.get(MINE, headers=headers or {})
    assert answer.status_code == 200, answer.text
    assert answer.headers["cache-control"] == "no-store"
    found: list[dict[str, Any]] = answer.json()["reports"]
    return found


def test_your_reports_are_only_your_own_newest_first(api: TestClient) -> None:
    jake, dana = key_for(api, "jake"), key_for(api, "dana")
    assert send(api, jake, text="first of jake").status_code == 201
    assert send(api, dana, text="one of dana").status_code == 201
    assert send(api, jake, text="second of jake", kind="idea").status_code == 201
    assert send(api, text="signed out").status_code == 201

    found = mine(api, jake)
    assert [r["text"] for r in found] == ["second of jake", "first of jake"]
    assert sorted(found[0]) == ["at", "handledAt", "kind", "text"]
    assert (found[0]["kind"], found[0]["handledAt"]) == ("idea", None)
    assert [r["text"] for r in mine(api, dana)] == ["one of dana"]


def test_your_reports_work_with_the_session_cookie(api: TestClient) -> None:
    admin_session(api, FRIEND)
    assert send(api, text="by cookie").status_code == 201
    assert [r["text"] for r in mine(api)] == ["by cookie"]


def test_a_report_dealt_with_says_when(api: TestClient) -> None:
    jake = key_for(api, "jake")
    assert send(api, jake).status_code == 201
    reports(api).set_handled(1, True)
    assert mine(api, jake)[0]["handledAt"] is not None
    reports(api).set_handled(1, False)
    assert mine(api, jake)[0]["handledAt"] is None


def test_a_long_report_is_cut_to_its_first_120_characters(api: TestClient) -> None:
    jake = key_for(api, "jake")
    assert send(api, jake, text="a" * 120).status_code == 201
    assert send(api, jake, text="b" * 121).status_code == 201
    long, short = mine(api, jake)
    assert long["text"] == "b" * 120 + "…"
    assert short["text"] == "a" * 120


def test_at_most_twenty_are_listed(api: TestClient) -> None:
    jake = key_for(api, "jake")
    account = accounts(api).authenticate(jake["Authorization"].removeprefix("Bearer "))
    assert account is not None
    start = datetime(2026, 12, 1, tzinfo=UTC)
    store = reports(api)
    for n in range(25):
        store._now = lambda n=n: start + timedelta(days=n)  # type: ignore[misc]
        store.add(report(f"number {n}"), account.id)
    found = mine(api, jake)
    assert len(found) == 20
    assert found[0]["text"] == "number 24"
    assert found[-1]["text"] == "number 5"


def test_signed_out_and_wrong_keys_see_nothing(api: TestClient) -> None:
    assert send(api).status_code == 201
    assert api.get(MINE).status_code == 401
    assert api.get(MINE, headers={"Authorization": "Bearer otc_wrong"}).status_code == 401


def test_the_shared_token_has_no_reports_of_its_own(tmp_path: Path) -> None:
    app = create_app(settings(tmp_path, api_token=SecretStr("shared-token-" + "x" * 30)))
    with TestClient(app, base_url=ORIGIN) as api:
        assert send(api).status_code == 201
        assert mine(api, {"Authorization": "Bearer shared-token-" + "x" * 30}) == []


def test_without_a_data_key_your_list_is_empty(tmp_path: Path) -> None:
    with TestClient(create_app(settings(tmp_path, data_key=None)), base_url=ORIGIN) as api:
        assert mine(api, key_for(api, "jake")) == []


def test_a_report_the_key_cannot_open_is_left_out(api: TestClient) -> None:
    jake = key_for(api, "jake")
    assert send(api, jake).status_code == 201
    store = reports(api)
    store._db.execute("UPDATE reports SET body = 'not sealed'")
    assert mine(api, jake) == []


def test_deleting_the_account_takes_its_list_with_it(api: TestClient) -> None:
    jake = key_for(api, "jake")
    assert send(api, jake).status_code == 201
    account = reports(api).page(1)[0].account
    assert account is not None
    assert reports(api).mine(account) != []
    gone = api.request("DELETE", "/api/v1/account", headers=jake, json={"confirm": "jake"})
    assert gone.status_code == 200, gone.text
    assert reports(api).mine(account) == []
    assert api.get(MINE, headers=jake).status_code == 401


def test_the_league_pages_are_read_from_the_build_or_from_their_files(tmp_path: Path) -> None:
    source = tmp_path / "pages"
    source.mkdir()
    for key, order in (("b", 20), ("a", None), ("c", 10)):
        (source / f"{key}.json").write_text(json.dumps({"id": f"page-{key}", "order": order}))
    assert load_league_ids(None, source) == ("page-c", "page-b", "page-a")
    assert load_league_ids(tmp_path, source) == ("page-c", "page-b", "page-a")
    (tmp_path / "league-pages.json").write_text(json.dumps(["built"]))
    assert load_league_ids(tmp_path, source) == ("built",)
    ours = load_league_ids(None)
    assert ours
    assert set(ours) <= set(LEAGUE_TABS)
