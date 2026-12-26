"""Open sign-up (#278): the switch, the account cap and the day cap.

Store-level checks run on a fake clock; the API ones go through Google's callback for
the browser and the extension. Default settings are covered by ``test_signin.py``,
which this file does not touch."""

from __future__ import annotations

import secrets
import threading
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ontheclock.accounts import AccountError, AccountStore, SignInRefusedError
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.signin import SignIn, pkce_challenge
from tests.conftest import FakeSleeperAPI
from tests.unit.test_signin import (
    ADMIN_EMAIL,
    EXT_REDIRECT,
    FRIEND,
    ORIGIN,
    Clock,
    FakeGoogle,
    browser_sign_in,
    settings,
)

DATA_KEY = "k" * 43


@pytest.fixture
def clock() -> Clock:
    return Clock()


def make_store(
    tmp_path: Path, clock: Clock, *, sealed: bool = False, **values: object
) -> AccountStore:
    return AccountStore(
        tmp_path / "accounts.sqlite3",
        now=clock,
        always_allowed=frozenset({ADMIN_EMAIL}),
        key=DataKey(DATA_KEY) if sealed else None,
        **values,  # type: ignore[arg-type]
    )


def stranger(number: int) -> tuple[str, str]:
    return f"sub-{number}", f"person{number}@example.com"


# ------------------------------------------------------------ the store's decision


def test_a_closed_store_lets_in_only_the_invited_and_the_operator(
    tmp_path: Path, clock: Clock
) -> None:
    with make_store(tmp_path, clock) as store:
        assert store.sign_in_check(*stranger(1)) == "not_invited"
        assert store.sign_in_check("op", ADMIN_EMAIL) == "allowed"
        store.allow_email(FRIEND)
        assert store.sign_in_check("f", FRIEND) == "allowed"
        with pytest.raises(SignInRefusedError) as refused:
            store.admit_google(*stranger(1))
        assert refused.value.reason == "not_invited"
        assert len(store) == 0  # nothing was made for the refused


@pytest.mark.parametrize("sealed", [False, True])
def test_an_open_store_makes_accounts_until_the_cap(
    tmp_path: Path, clock: Clock, sealed: bool
) -> None:
    with make_store(tmp_path, clock, sealed=sealed, signup_open=True, max_accounts=3) as store:
        for number in range(3):
            assert store.admit_google(*stranger(number)).email == stranger(number)[1]
        assert store.sign_in_check(*stranger(9)) == "full"
        with pytest.raises(SignInRefusedError) as refused:
            store.admit_google(*stranger(9))
        assert refused.value.reason == "full"
        assert len(store) == 3
        assert store.signup_stats().state == "full"


def test_invited_people_and_the_operator_skip_both_caps_and_existing_ones_always_get_in(
    tmp_path: Path, clock: Clock
) -> None:
    with make_store(tmp_path, clock, signup_open=True, max_accounts=2, new_per_day=2) as store:
        first = store.admit_google(*stranger(1))
        store.admit_google(*stranger(2))
        assert store.sign_in_check(*stranger(3)) == "full"
        store.allow_email(FRIEND)
        assert store.sign_in_check("f", FRIEND) == "allowed"
        assert store.admit_google("f", FRIEND).email == FRIEND  # past both caps
        assert store.admit_google("op", ADMIN_EMAIL).email == ADMIN_EMAIL
        # An existing account gets in at the cap, by Google id or after changing email.
        assert store.admit_google(*stranger(1)).id == first.id
        assert store.admit_google("sub-1", "moved@example.com").id == first.id
        assert len(store) == 4


def test_the_day_cap_survives_a_restart_and_resets_at_midnight_utc(
    tmp_path: Path, clock: Clock
) -> None:
    with make_store(tmp_path, clock, signup_open=True, new_per_day=2) as store:
        store.admit_google(*stranger(1))
        store.admit_google(*stranger(2))
        assert store.sign_in_check(*stranger(3)) == "full_today"
    # A restart: a new store on the same file counts from created_at, not from memory.
    with make_store(tmp_path, clock, signup_open=True, new_per_day=2) as store:
        assert store.sign_in_check(*stranger(3)) == "full_today"
        assert store.signup_stats().new_today == 2
        clock.advance(timedelta(hours=11, minutes=59))  # 23:59 UTC the same day
        assert store.sign_in_check(*stranger(3)) == "full_today"
        clock.advance(timedelta(minutes=2))  # 00:01 UTC the next day
        assert store.sign_in_check(*stranger(3)) == "allowed"
        assert store.signup_stats().new_today == 0
        store.admit_google(*stranger(3))
        assert store.signup_stats().new_today == 1


def test_the_account_cap_wins_over_the_day_cap_when_both_hold(tmp_path: Path, clock: Clock) -> None:
    with make_store(tmp_path, clock, signup_open=True, max_accounts=1, new_per_day=1) as store:
        store.admit_google(*stranger(1))
        assert store.sign_in_check(*stranger(2)) == "full"


def test_two_sign_ins_for_the_last_place_make_one_account(tmp_path: Path, clock: Clock) -> None:
    path_stores = [make_store(tmp_path, clock, signup_open=True, max_accounts=1) for _ in range(2)]
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def sign_in(index: int) -> None:
        barrier.wait(timeout=10)
        try:
            path_stores[index].admit_google(*stranger(index))
            outcomes.append("made")
        except SignInRefusedError as exc:
            outcomes.append(exc.reason)

    threads = [threading.Thread(target=sign_in, args=(index,)) for index in range(2)]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
            assert not thread.is_alive()
        assert sorted(outcomes) == ["full", "made"]
        assert len(path_stores[0]) == 1
    finally:
        for store in path_stores:
            store.close()


def test_closing_sign_up_signs_nobody_out_and_deleting_lets_them_come_back(
    tmp_path: Path, clock: Clock
) -> None:
    with make_store(tmp_path, clock, signup_open=True) as store:
        account = store.admit_google(*stranger(1))
        token = store.start_session(account.id, "web")[1]
        assert [entry.email for entry in store.allowed_emails()] == [stranger(1)[1]]
    with make_store(tmp_path, clock, signup_open=False) as store:  # closed again
        assert store.authenticate(token) is not None  # still signed in
        assert store.sign_in_check(*stranger(1)) == "allowed"  # and can sign in again
        assert store.sign_in_check(*stranger(2)) == "not_invited"  # but no new people
        store.delete_own(account.id)
        assert store.sign_in_check(*stranger(1)) == "not_invited"  # the entry went with it
    with make_store(tmp_path, clock, signup_open=True) as store:
        assert store.admit_google(*stranger(1)).id != account.id  # open: straight back


def test_a_turned_off_account_cannot_use_its_session_to_delete_itself(
    tmp_path: Path, clock: Clock
) -> None:
    with make_store(tmp_path, clock, signup_open=True) as store:
        account = store.admit_google(*stranger(1))
        token = store.start_session(account.id, "web")[1]
        store.set_disabled(account.name, True)
        assert store.authenticate(token) is None  # no session, so no way to delete itself
        # Signing in again finds the same (disabled) account: a ban can't be escaped by
        # making a new one.
        again = store.admit_google(*stranger(1))
        assert again.id == account.id
        assert again.disabled
        assert len(store) == 1


def test_the_account_list_is_paged_and_counts_are_numbers_only(
    tmp_path: Path, clock: Clock
) -> None:
    with make_store(tmp_path, clock, signup_open=True, max_accounts=300, new_per_day=300) as store:
        for number in range(250):
            store.admit_google(*stranger(number))
        first, pages = store.accounts_page(0, 100)
        last, _ = store.accounts_page(2, 100)
        beyond, _ = store.accounts_page(99, 100)
        assert (len(first), pages, len(last), beyond) == (100, 3, 50, last)
        stats = store.signup_stats()
        assert (stats.accounts, stats.max_accounts, stats.new_today) == (250, 300, 250)
        assert stats.state == "open"


# ------------------------------------------------------------------- the settings


def test_the_settings_default_to_closed_and_are_bounded() -> None:
    default = Settings(environment="test")
    assert (default.signup, default.max_accounts, default.new_accounts_per_day) == (
        "invite",
        200,
        50,
    )
    for bad in ({"max_accounts": 5001}, {"max_accounts": 0}, {"new_accounts_per_day": 0}):
        with pytest.raises(ValidationError):
            Settings(environment="test", **bad)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        Settings(environment="test", signup="everyone")  # type: ignore[arg-type]


def test_production_does_not_start_open_without_the_data_key(tmp_path: Path) -> None:
    values: dict[str, object] = {
        "environment": "production",
        "accounts_db": tmp_path / "accounts.sqlite3",
        "signup": "open",
    }
    with pytest.raises(RuntimeError, match=r"ONTHECLOCK_DATA_KEY.*unsealed"):
        create_app(Settings(**values))  # type: ignore[arg-type]
    # With the key (or while closed) it starts.
    create_app(Settings(**values, data_key=DATA_KEY))  # type: ignore[arg-type]
    create_app(Settings(**{**values, "signup": "invite"}))  # type: ignore[arg-type]
    assert Settings(environment="test", signup="open").signup_problem is None


# ---------------------------------------------------------------------- the routes


@pytest.fixture
def google(clock: Clock) -> FakeGoogle:
    return FakeGoogle(clock)


@pytest.fixture
def open_api(
    tmp_path: Path, google: FakeGoogle, clock: Clock, fake_sleeper: FakeSleeperAPI
) -> Iterator[TestClient]:
    fake_sleeper.load_scenario("league_snake_3rr")
    values = {"signup": "open", "max_accounts": 2, "new_accounts_per_day": 5}
    app = create_app(settings(tmp_path, **values))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        app.state.signin = SignIn(
            settings(tmp_path, **values),
            monotonic=clock.monotonic,
            wall_clock=clock.wall,
            transport=google.transport,
        )
        yield client


def store_of(api: TestClient) -> AccountStore:
    store: AccountStore = api.app.state.accounts  # type: ignore[attr-defined]
    return store


def extension_sign_in(api: TestClient, google: FakeGoogle) -> dict[str, list[str]]:
    verifier = secrets.token_urlsafe(48)
    started = api.get(
        "/auth/google/start",
        params={"client": "extension", "redirect_uri": EXT_REDIRECT,
                "code_challenge": pkce_challenge(verifier), "state": "extension-state-123"},
    )  # fmt: skip
    state, code = google.authorize(started.headers["location"])
    back = api.get("/auth/google/callback", params={"state": state, "code": code})
    assert back.status_code == 302
    return parse_qs(urlsplit(back.headers["location"]).query)


def test_a_new_google_user_gets_an_account_on_the_web_and_in_the_extension(
    open_api: TestClient, google: FakeGoogle
) -> None:
    done = browser_sign_in(open_api, google)
    assert done.status_code == 303
    assert open_api.get("/auth/me").json()["signedIn"] is True
    open_api.cookies.clear()
    google.email, google.subject = "second@example.com", "google-sub-2"
    query = extension_sign_in(open_api, google)
    assert "code" in query
    assert len(store_of(open_api)) == 2


def test_past_the_cap_the_browser_and_the_extension_are_told_it_is_full(
    open_api: TestClient, google: FakeGoogle
) -> None:
    for number in range(2):
        google.email, google.subject = stranger(number)[1], stranger(number)[0]
        browser_sign_in(open_api, google)
        open_api.cookies.clear()
    assert open_api.get("/auth/me").json()["signup"] == "full"
    google.email, google.subject = "late@example.com", "late-sub"
    page = browser_sign_in(open_api, google)
    assert page.status_code == 503
    assert "full right now" in page.text
    assert page.text.count('class="button primary"') == 1
    assert "Use another account" in page.text
    assert "Try again tomorrow" not in page.text  # that fits only the day cap
    assert "late@example.com" not in page.text  # nothing about them is shown or kept
    assert "set-cookie" not in {key.lower() for key in page.headers} or (
        "ots_" not in page.headers.get("set-cookie", "")
    )
    query = extension_sign_in(open_api, google)
    assert query["error"] == ["full"]
    assert len(store_of(open_api)) == 2
    # An existing one still gets in; an invited one gets in at the cap.
    google.email, google.subject = stranger(0)[1], stranger(0)[0]
    assert browser_sign_in(open_api, google).status_code == 303
    open_api.cookies.clear()
    store_of(open_api).allow_email(FRIEND)
    google.email, google.subject = FRIEND, "friend-sub"
    assert browser_sign_in(open_api, google).status_code == 303
    assert len(store_of(open_api)) == 3


def test_the_day_cap_is_told_apart_in_the_stats_but_worded_the_same(
    tmp_path: Path, google: FakeGoogle, clock: Clock, fake_sleeper: FakeSleeperAPI
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    values = {"signup": "open", "max_accounts": 50, "new_accounts_per_day": 1}
    app = create_app(settings(tmp_path, **values))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as api:
        app.state.signin = SignIn(
            settings(tmp_path, **values),
            monotonic=clock.monotonic,
            wall_clock=clock.wall,
            transport=google.transport,
        )
        browser_sign_in(api, google)
        api.cookies.clear()
        google.email, google.subject = "next@example.com", "next-sub"
        assert extension_sign_in(api, google)["error"] == ["full_today"]
        assert api.get("/auth/me").json()["signup"] == "full"


def test_me_says_invite_when_closed(tmp_path: Path, fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with TestClient(create_app(settings(tmp_path)), base_url=ORIGIN) as api:
        assert api.get("/auth/me").json()["signup"] == "invite"


def test_the_admin_page_shows_the_counts_and_pages_the_list(
    open_api: TestClient, google: FakeGoogle
) -> None:
    store = store_of(open_api)
    for number in range(130):
        store.create(f"person {number}")
    google.email, google.subject = ADMIN_EMAIL, "boss-sub"
    browser_sign_in(open_api, google, "/admin")
    page = open_api.get("/admin")
    assert page.status_code == 200
    assert "Sign-up is <strong>open</strong>" in page.text
    assert "131 of 2 places used" in page.text
    assert "0 of 5 new today" in page.text
    assert page.text.count("<tr><td>person") == 100  # 100 per page
    assert "Page 1 of 2" in page.text
    second = open_api.get("/admin", params={"page": 1})
    assert "Page 2 of 2" in second.text
    assert second.text.count("<tr><td>") >= 31  # 30 people and the operator
    assert open_api.get("/admin", params={"page": 5000}).status_code == 422


def test_healthz_shows_numbers_only_to_readers_of_the_details(
    tmp_path: Path, google: FakeGoogle, clock: Clock, fake_sleeper: FakeSleeperAPI
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    values = {"signup": "open", "max_accounts": 10, "status_token": "s" * 32}
    app = create_app(settings(tmp_path, **values, environment="local"))
    with TestClient(app, base_url=ORIGIN) as api:
        app.state.accounts.admit_google("a", "a@example.com")
        assert api.get("/healthz").json() == {"status": "ok"}
        shown = api.get("/healthz", headers={"Authorization": f"Bearer {'s' * 32}"}).json()
        assert (shown["signup"], shown["accountCount"], shown["accountMax"]) == ("open", 1, 10)
        assert (shown["newToday"], shown["newTodayMax"]) == (1, 50)
        assert "a@example.com" not in str(shown)


# ------------------------------------------------------- review findings (PR 1118)


def test_the_open_door_marks_its_entries_and_the_owner_can_take_one_over(
    tmp_path: Path, clock: Clock
) -> None:
    with make_store(tmp_path, clock, signup_open=True) as store:
        store.allow_email(FRIEND)  # the owner's own invite
        store.admit_google(*stranger(1))
        store.admit_google("f", FRIEND)
        assert [e.email for e in store.owner_invites()] == [FRIEND]
        assert {e.email: e.open_door for e in store.allowed_emails()} == {
            FRIEND: False,
            stranger(1)[1]: True,
        }
        store.allow_email(stranger(1)[1])  # the owner invites that person too
        assert sorted(e.email for e in store.owner_invites()) == sorted([FRIEND, stranger(1)[1]])


def test_a_file_from_before_the_mark_gets_the_column_and_its_entries_are_the_owners(
    tmp_path: Path, clock: Clock
) -> None:
    import sqlite3
    from contextlib import closing

    with make_store(tmp_path, clock) as store:
        store.allow_email(FRIEND)
    with closing(sqlite3.connect(tmp_path / "accounts.sqlite3", isolation_level=None)) as db:
        db.execute("ALTER TABLE allowed_emails DROP COLUMN source")
    with make_store(tmp_path, clock) as store:
        assert [e.email for e in store.owner_invites()] == [FRIEND]
        assert store.sign_in_check("f", FRIEND) == "allowed"


def test_a_turned_off_account_signing_in_again_does_not_put_its_email_back(
    tmp_path: Path, clock: Clock
) -> None:
    with make_store(tmp_path, clock, signup_open=True) as store:
        account = store.admit_google(*stranger(1))
        store.set_disabled(account.name, True)
        store.disallow_email(stranger(1)[1])  # the owner: Turn off, then Remove
        assert store.admit_google(*stranger(1)).disabled
        assert store.allowed_emails() == []


def test_changing_the_email_at_google_drops_the_open_doors_entry_for_the_old_one(
    tmp_path: Path, clock: Clock
) -> None:
    with make_store(tmp_path, clock, signup_open=True) as store:
        account = store.admit_google("sub-x", "one@example.com")
        store.admit_google("sub-x", "two@example.com")  # same Google id, new address
        assert [e.email for e in store.allowed_emails()] == ["two@example.com"]
        store.delete_own(account.id)
        assert store.allowed_emails() == []
        # An address the owner invited stays theirs when its person moves on.
        store.allow_email("old@example.com")
        store.admit_google("sub-y", "old@example.com")
        store.admit_google("sub-y", "new@example.com")
        assert sorted(e.email for e in store.allowed_emails()) == [
            "new@example.com",
            "old@example.com",
        ]


def test_the_admin_page_lists_only_the_owners_invites_and_says_remove_does_not_ban(
    open_api: TestClient, google: FakeGoogle
) -> None:
    store = store_of(open_api)
    store.max_accounts = 300
    store.new_per_day = 300
    for number in range(250):
        store.admit_google(*stranger(number))
    store.allow_email(FRIEND)
    google.email, google.subject = ADMIN_EMAIL, "boss-sub"
    browser_sign_in(open_api, google, "/admin")
    page = open_api.get("/admin")
    assert FRIEND in page.text
    assert "person7@example.com" in page.text  # in the accounts table
    assert page.text.count("/admin/disallow") == 1  # one Remove button: the owner's invite
    assert len(page.text) < 100_000
    assert "removing someone only signs them out" in page.text
    assert "Turn off" in page.text


def test_admin_buttons_bring_you_back_to_the_page_you_were_on(
    open_api: TestClient, google: FakeGoogle
) -> None:
    store = store_of(open_api)
    for number in range(130):
        store.create(f"person {number}")
    google.email, google.subject = ADMIN_EMAIL, "boss-sub"
    browser_sign_in(open_api, google, "/admin")
    page = open_api.get("/admin", params={"page": 1})
    assert 'name="page" value="1"' in page.text
    csrf = page.text.split('name="csrf" value="')[1].split('"')[0]
    done = open_api.post(
        "/admin/disable",
        data={"name": "person 125", "csrf": csrf, "page": "1"},
        headers={"Origin": ORIGIN},
    )
    assert done.status_code == 303
    assert "page=1" in done.headers["location"]
    nowhere = open_api.post(
        "/admin/disable",
        data={"name": "person 126", "csrf": csrf, "page": "junk"},
        headers={"Origin": ORIGIN},
    )
    assert "page=" not in nowhere.headers["location"]


def test_the_owner_deleting_an_account_drops_the_open_doors_entry_but_not_their_own(
    tmp_path: Path, clock: Clock
) -> None:
    with make_store(tmp_path, clock, signup_open=True) as store:
        store.allow_email(FRIEND)
        store.admit_google("f", FRIEND)
        stranger_account = store.admit_google(*stranger(1))
        store.delete(stranger_account.name)
        assert [e.email for e in store.allowed_emails()] == [FRIEND]
    with make_store(tmp_path, clock, signup_open=False) as store:
        assert store.sign_in_check(*stranger(1)) == "not_invited"  # nothing of them is kept
        friend = store.admit_google("f", FRIEND)
        store.delete(friend.name)
        assert store.sign_in_check("f", FRIEND) == "allowed"  # the owner's invite stays


def test_one_person_making_and_deleting_uses_one_place_and_cannot_use_up_the_day(
    tmp_path: Path, clock: Clock
) -> None:
    with make_store(tmp_path, clock, signup_open=True, new_per_day=3) as store:
        store.delete_own(store.admit_google(*stranger(1)).id)
        for _ in range(20):  # make, delete, make again, in a loop
            with pytest.raises(SignInRefusedError) as refused:
                store.admit_google(*stranger(1))
            assert refused.value.reason == "made_today"
        assert store.signup_stats().new_today == 1  # one place, not twenty-one
        assert len(store) == 0
        assert store.sign_in_check(*stranger(2)) == "allowed"  # a new person still gets in
        store.admit_google(*stranger(2))
        store.admit_google(*stranger(3))
        assert store.sign_in_check(*stranger(4)) == "full_today"  # three people, three places
    with make_store(tmp_path, clock, signup_open=True, new_per_day=3) as store:  # a restart
        assert store.signup_stats().new_today == 3  # the tally lasts
        assert store.sign_in_check(*stranger(4)) == "full_today"
        # The set of who was made today is only in memory: a restart lets that one back.
        assert store.sign_in_check(*stranger(1)) == "full_today"
        clock.advance(timedelta(hours=13))  # past 00:00 UTC
        assert store.sign_in_check(*stranger(4)) == "allowed"


def test_the_same_person_is_let_in_again_after_midnight_utc(tmp_path: Path, clock: Clock) -> None:
    with make_store(tmp_path, clock, signup_open=True) as store:
        store.delete_own(store.admit_google(*stranger(1)).id)
        assert store.sign_in_check(*stranger(1)) == "made_today"
        clock.advance(timedelta(hours=11, minutes=59))
        assert store.sign_in_check(*stranger(1)) == "made_today"
        clock.advance(timedelta(minutes=2))
        assert store.admit_google(*stranger(1)).email == stranger(1)[1]


def test_the_operator_and_invited_people_are_not_held_to_it_and_do_not_use_places(
    tmp_path: Path, clock: Clock
) -> None:
    with make_store(tmp_path, clock, signup_open=True, new_per_day=1) as store:
        store.allow_email(FRIEND)
        for _ in range(3):  # the operator makes and deletes the same day
            store.delete_own(store.admit_google("op", ADMIN_EMAIL).id)
        friend = store.admit_google("f", FRIEND)
        assert store.signup_stats().new_today == 0
        store.delete_own(friend.id)  # deleting takes the invite off, as always
        store.allow_email(FRIEND)  # the owner invites again
        assert store.admit_google("f", FRIEND).email == FRIEND  # back the same day
        assert store.sign_in_check(*stranger(1)) == "allowed"  # the day is still free
        assert store.signup_stats().new_today == 0


def test_nothing_about_who_was_made_today_is_in_the_database_file(
    tmp_path: Path, clock: Clock
) -> None:
    store = make_store(tmp_path, clock, signup_open=True)
    store.delete_own(store.admit_google("a-very-recognisable-google-id", "x@example.com").id)
    store.close()
    raw = b"".join(
        path.read_bytes() for path in tmp_path.iterdir() if path.name.startswith("accounts")
    )
    assert b"a-very-recognisable-google-id" not in raw
    assert b"x@example.com" not in raw


def test_an_existing_person_still_gets_in_when_the_day_is_full_and_old_days_are_dropped(
    tmp_path: Path, clock: Clock
) -> None:
    import sqlite3
    from contextlib import closing

    with make_store(tmp_path, clock, signup_open=True, new_per_day=1) as store:
        person = store.admit_google(*stranger(1))
        assert store.sign_in_check(*stranger(2)) == "full_today"
        assert store.admit_google(*stranger(1)).id == person.id
        clock.advance(timedelta(days=8))
        store.admit_google(*stranger(3))
    with closing(sqlite3.connect(tmp_path / "accounts.sqlite3")) as db:
        rows = db.execute("SELECT day, made FROM signup_days").fetchall()
    assert rows == [("2027-08-09", 1)]  # only a date and a number, and only recent days


def test_someone_who_deleted_their_account_today_is_told_so_on_the_web_and_in_the_extension(
    open_api: TestClient, google: FakeGoogle
) -> None:
    open_api.app.state.accounts.new_per_day = 50  # type: ignore[attr-defined]
    done = browser_sign_in(open_api, google)
    assert done.status_code == 303
    store = store_of(open_api)
    store.delete_own(store.accounts()[0].id)
    open_api.cookies.clear()
    page = browser_sign_in(open_api, google)
    assert page.status_code == 403
    assert "Your account was deleted today. You can sign up again tomorrow." in page.text
    assert 'class="button"' not in page.text  # signing in again today can't work
    assert extension_sign_in(open_api, google)["error"] == ["made_today"]
    assert len(store) == 0


def test_a_failed_write_does_not_use_up_the_persons_place_for_the_day(
    tmp_path: Path, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    with make_store(tmp_path, clock, signup_open=True) as store:
        real = AccountStore._add_to_invite_list
        calls = {"n": 0}

        def fail_once(self: AccountStore, db: object, email: str) -> None:
            calls["n"] += 1
            if calls["n"] == 1:
                raise AccountError("this server's invite list is full")
            real(self, db, email)  # type: ignore[arg-type]

        monkeypatch.setattr(AccountStore, "_add_to_invite_list", fail_once)
        with pytest.raises(AccountError, match="invite list is full"):
            store.admit_google(*stranger(1))
        assert len(store) == 0  # nothing was made, and the day's tally was rolled back too
        assert store.signup_stats().new_today == 0
        assert store.sign_in_check(*stranger(1)) == "allowed"  # not "deleted today"
        assert store.admit_google(*stranger(1)).email == stranger(1)[1]  # the second try gets in
        assert store.signup_stats().new_today == 1
