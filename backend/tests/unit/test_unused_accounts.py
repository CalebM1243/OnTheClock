"""Removing accounts nobody has used for a long time (issue #1350): who can never be
touched, wrong clocks, damaged files, and that nothing happens while it is off."""

from __future__ import annotations

import asyncio
import json
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from ontheclock import unused_accounts
from ontheclock.account_data import AccountDataHolders
from ontheclock.accounts import AccountStore, CannotJudgeError
from ontheclock.alerts_push.webpush import Delivery
from ontheclock.api.auth import _unused_line
from ontheclock.api.web import forget_sentence
from ontheclock.config import Settings
from ontheclock.main import _unused_notice, create_app
from ontheclock.sealing import DataKey
from ontheclock.unused_accounts import Outcome, check

DAYS = 400
OWNER = "owner@example.com"
START = datetime(2027, 8, 1, 9, 0, tzinfo=UTC)
KEY = DataKey("k" * 44)


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


class World:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.clock = Clock()
        self.store = self.open()
        self.holders = AccountDataHolders()
        self.forgotten: list[int] = []
        self.holders.register("test", "test", count=lambda _: 1, forget=self._forget)
        self.notices: list[int] = []
        self.number = 0
        self.busy_every = 1
        """Days between two uses of the busy accounts: more where there are hundreds."""

    def open(self, *, owner: str = OWNER, key: DataKey | None = KEY) -> AccountStore:
        return AccountStore(
            self.path,
            now=self.clock,
            always_allowed=frozenset({owner} if owner else set()),
            key=key,
            signup_open=True,
            max_accounts=5000,
            new_per_day=5000,
        )

    def _forget(self, account_id: int) -> int:
        self.forgotten.append(account_id)
        return 1

    async def notify(self, account_id: int) -> bool:
        self.notices.append(account_id)
        return True

    def signup(self, email: str | None = None) -> int:
        self.number += 1
        email = email or f"person{self.number}@example.com"
        return self.store.admit_google(f"sub-{email}", email).id

    def keep_busy(self, how_many: int = 12) -> list[int]:
        """Accounts in daily use, so one unused account is under a tenth of them."""
        self.busy = [self.signup(f"busy{n}@example.com") for n in range(how_many)]
        return self.busy

    def check(self, *, healthy: bool = True, days: int = DAYS) -> Outcome:
        return asyncio.run(
            check(self.store, self.holders, days, notify=self.notify, healthy=healthy)
        )

    def day(self) -> Outcome:
        self.clock.now += timedelta(days=1)
        if (self.clock.now - START).days % self.busy_every == 0:
            for account_id in getattr(self, "busy", []):
                self.store.note_use(account_id)
        return self.check()

    def days(self, how_many: int) -> list[Outcome]:
        return [self.day() for _ in range(how_many)]

    def has(self, account_id: int) -> bool:
        return self.store.account_by_id(account_id) is not None


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    made = World(tmp_path / "accounts.sqlite3")
    made.keep_busy()
    made.check()  # the watch starts
    yield made
    made.store.close()


def sql(world: World, statement: str, *values: object) -> None:
    with closing(sqlite3.connect(world.path)) as db, db:
        db.execute(statement, values)


# ------------------------------------------------------------------ the rule itself


def test_removed_on_the_day_and_not_the_day_before(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 1)
    assert world.has(account)
    assert world.day() == Outcome("done", 1)
    assert not world.has(account)
    assert world.forgotten == [account, account]  # as when its owner deletes it
    assert world.store.may_sign_in("person13@example.com") is False


def test_one_notice_thirty_days_before(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 31)
    assert world.notices == []
    world.days(20)
    assert world.notices == [account]


def test_a_notice_that_reached_nobody_is_tried_again(world: World) -> None:
    account = world.signup()

    async def no_phone(account_id: int) -> bool:
        world.notices.append(account_id)
        return False

    world.notify = no_phone  # type: ignore[method-assign]
    world.days(DAYS - 28)
    assert world.notices.count(account) == 3


def test_coming_back_starts_over(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 10)
    world.store.note_use(account)
    world.days(20)
    assert world.has(account)


@pytest.mark.parametrize("sign", ["note_use", "note_delivery"])
def test_any_use_lately_keeps_it(world: World, sign: str) -> None:
    account = world.signup()
    for _ in range(4):
        world.days(150)
        getattr(world.store, sign)(account)
    assert world.has(account)


def test_a_key_or_session_let_in_lately_keeps_it(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 100)
    token = world.store.start_session(account, "extension")[1]
    assert world.store.authenticate(token) is not None
    world.days(200)
    assert world.has(account)


def test_a_new_session_alone_counts(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 100)
    world.store.start_session(account, "web")
    world.days(150)
    assert world.has(account)


def test_an_account_never_noted_as_seen_counts_from_the_day_it_was_made(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 1)
    sql(world, "UPDATE accounts SET last_seen_at = NULL WHERE id = ?", account)
    world.day()
    assert not world.has(account)


def test_a_clock_that_stays_far_ahead_removes_nobody(world: World) -> None:
    account = world.signup()
    world.days(5)
    world.clock.now += timedelta(days=DAYS)
    world.days(32)
    assert world.has(account)


@pytest.mark.parametrize("watching", [True, False])
def test_an_old_copy_put_back_removes_nobody(tmp_path: Path, watching: bool) -> None:
    """``watching``: the copy was taken after the watch began, or before."""
    world = World(tmp_path / "accounts.sqlite3")
    world.keep_busy()
    account = world.signup()
    if watching:
        world.check()
        world.days(2)
    world.store.close()
    shutil.copy(world.path, tmp_path / "old")
    world.store = world.open()
    world.check()
    for n in range(DAYS):
        world.day()
        if n < DAYS - 10:
            world.store.note_use(account)
    world.store.close()
    for suffix in ("-wal", "-shm"):
        world.path.with_name(world.path.name + suffix).unlink(missing_ok=True)
    shutil.copy(tmp_path / "old", world.path)
    world.store = world.open()
    world.days(33)
    assert world.has(account)
    world.store.close()


@pytest.mark.parametrize("age", [2, 10])
def test_a_fresh_copy_put_back_keeps_someone_who_had_just_come_back(
    tmp_path: Path, age: int
) -> None:
    world = World(tmp_path / "accounts.sqlite3")
    world.keep_busy()
    account = world.signup()
    world.check()
    world.days(DAYS - 1 - age)
    world.store.close()
    shutil.copy(world.path, tmp_path / "old")
    world.store = world.open()
    world.days(age)
    world.store.note_use(account)
    world.store.close()
    for suffix in ("-wal", "-shm"):
        world.path.with_name(world.path.name + suffix).unlink(missing_ok=True)
    shutil.copy(tmp_path / "old", world.path)
    world.store = world.open()
    world.days(60)
    assert world.has(account)
    world.store.close()


def test_switching_off_for_a_month_starts_everyones_time_again(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 40)
    world.clock.now += timedelta(days=31)
    world.days(60)
    assert world.has(account)


# ------------------------------------------------------------ who is never touched


def _owner(world: World) -> int:
    return world.signup(OWNER)


def _invited_first(world: World) -> int:
    world.store.allow_email("friend@example.com")
    return world.signup("friend@example.com")


def _invited_after(world: World) -> int:
    account = world.signup("friend@example.com")
    world.store.allow_email("friend@example.com")
    return account


def _invited_then_moved_address(world: World) -> int:
    world.store.allow_email("friend@example.com")
    account = world.signup("friend@example.com")
    world.store.admit_google("sub-friend@example.com", "new@example.com")
    return account


def _invited_later_then_moved_address(world: World) -> int:
    account = _invited_after(world)
    world.store.admit_google("sub-friend@example.com", "new@example.com")
    return account


def _taken_off_the_list(world: World) -> int:
    account = world.signup("friend@example.com")
    world.store.disallow_email("friend@example.com")
    return account


def _turned_off(world: World) -> int:
    account = world.signup("friend@example.com")
    world.store.set_disabled("friend", True)
    return account


def _by_hand(world: World) -> int:
    return world.store.create("jake")[0].id


def _given_a_key(world: World) -> int:
    account = world.signup("friend@example.com")
    world.store.rotate("friend")
    return account


def _ticked(world: World) -> int:
    account = world.signup("friend@example.com")
    world.store.set_feature("friend", "stand_in", True)
    return account


def _from_before_this_was_kept(world: World) -> int:
    account = world.signup("friend@example.com")
    sql(world, "DELETE FROM open_accounts WHERE account_id = ?", account)
    return account


@pytest.mark.parametrize(
    "make",
    [
        _owner,
        _invited_first,
        _invited_after,
        _invited_then_moved_address,
        _invited_later_then_moved_address,
        _taken_off_the_list,
        _turned_off,
        _by_hand,
        _given_a_key,
        _ticked,
        _from_before_this_was_kept,
    ],
)
def test_never_removed(world: World, make: object) -> None:
    account = make(world)  # type: ignore[operator]
    world.days(DAYS + 40)
    assert world.has(account)
    assert account not in world.forgotten
    assert account not in world.notices


def test_nothing_without_an_operator_email(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 1)
    world.store.close()
    world.store = world.open(owner="")
    assert world.day() == Outcome("cannot")
    assert world.has(account)


@pytest.mark.parametrize("key", [None, DataKey("x" * 44)])
def test_nothing_while_sign_in_data_cannot_be_opened(world: World, key: DataKey | None) -> None:
    account = world.signup()
    world.days(DAYS - 1)
    world.store.close()
    world.store = world.open(key=key)
    assert world.day() == Outcome("cannot")
    assert world.has(account)


# ------------------------------------------------------------------- wrong clocks


def test_a_clock_that_jumps_ahead_removes_nobody_until_thirty_more_checks(world: World) -> None:
    account = world.signup()
    world.clock.now += timedelta(days=DAYS * 3)
    assert world.check() == Outcome("gap")
    for outcome in world.days(29):
        assert outcome.removed == 0
    assert world.has(account)


def test_a_jump_forgets_the_checks_already_counted(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 2)
    world.clock.now += timedelta(days=30)
    assert world.check() == Outcome("gap")
    world.days(29)
    assert world.has(account)
    world.day()
    assert not world.has(account)


def test_a_clock_that_goes_back_removes_nobody(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 1)
    world.clock.now -= timedelta(days=90)
    assert world.check() == Outcome("clock")
    assert world.has(account)


def test_a_visit_from_the_future_means_the_clock_is_wrong(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 1)
    later = (world.clock.now + timedelta(days=200)).isoformat()
    sql(world, "UPDATE accounts SET last_seen_at = ? WHERE id = ?", later, world.busy[0])
    world.clock.now += timedelta(days=1)
    assert world.check() == Outcome("clock")
    assert world.has(account)


def test_checks_run_again_and_again_count_once_a_day(world: World) -> None:
    account = world.signup()
    world.clock.now += timedelta(days=DAYS * 3)
    world.check()
    for _ in range(100):
        world.clock.now += timedelta(minutes=15)
        assert world.check().removed == 0
    assert world.has(account)


def test_more_than_a_tenth_at_once_removes_nobody(world: World) -> None:
    unused = [world.signup() for _ in range(3)]  # 3 of 15
    outcomes = world.days(DAYS + 5)
    assert outcomes[-1] == Outcome("stopped")
    assert all(world.has(account) for account in unused)


# 265 accounts over 90 days of checks: 10 s alone, over the 30 s limit on a busy runner.
@pytest.mark.timeout(120)
def test_twenty_a_day_at_most(world: World) -> None:
    unused = [world.signup() for _ in range(25)]
    world.keep_busy(0)
    world.busy = [world.signup(f"more{n}@example.com") for n in range(240)]
    world.busy += [a.id for a in world.store.accounts() if a.name.startswith("busy")]
    world.busy_every = 30
    world.days(DAYS - 1)
    assert world.day() == Outcome("done", 20)
    assert world.day() == Outcome("done", 5)
    assert not any(world.has(account) for account in unused)


# ------------------------------------------------------------------ damaged files


@pytest.mark.parametrize(
    "damage",
    [
        "UPDATE unused_state SET since = 'junk'",
        "UPDATE unused_state SET last_run = '2027-01-01T00:00:00'",
        "UPDATE unused_watch SET checks = 'many'",
        "UPDATE accounts SET last_seen_at = 'junk'",
        "DROP TABLE unused_watch",
        "DROP TABLE open_accounts",
    ],
)
def test_nothing_from_a_damaged_file(world: World, damage: str) -> None:
    account = world.signup()
    world.days(DAYS - 1)
    sql(world, damage)
    world.clock.now += timedelta(days=1)
    assert world.check().removed == 0
    with closing(sqlite3.connect(world.path)) as db:
        assert db.execute("SELECT 1 FROM accounts WHERE id = ?", (account,)).fetchone()
    assert world.forgotten == []


@pytest.mark.parametrize("value", ["junk", "2027-01-01T00:00:00"])
def test_a_delivery_time_that_cannot_be_read_keeps_the_account(world: World, value: str) -> None:
    account = world.signup()
    world.store.note_delivery(account)
    sql(world, "UPDATE account_deliveries SET at = ?", value)
    world.days(DAYS + 40)
    assert world.has(account)


def test_nothing_while_any_file_of_the_server_is_damaged(world: World) -> None:
    account = world.signup()
    world.days(DAYS - 1)
    world.clock.now += timedelta(days=1)
    assert world.check(healthy=False) == Outcome("cannot")
    assert world.has(account)


def test_a_part_that_fails_keeps_the_account_for_the_next_day(world: World) -> None:
    account = world.signup()
    broken = [True]

    def forget(_: int) -> int:
        if broken[0]:
            raise OSError("disk")
        return 0

    world.holders.register("other", "other", count=lambda _: 0, forget=forget)
    world.days(DAYS)
    assert world.has(account)
    broken[0] = False
    assert world.day().removed == 1


def test_the_delete_itself_looks_again(world: World) -> None:
    account = world.signup()
    since = START
    world.clock.now += timedelta(days=DAYS)
    world.store.note_use(account)
    assert not world.store.delete_unused(account, since, world.clock.now - timedelta(days=DAYS))
    assert world.has(account)


# -------------------------------------------------------------------- off, counts


def test_off_writes_and_removes_nothing(tmp_path: Path) -> None:
    world = World(tmp_path / "accounts.sqlite3")
    account = world.signup()
    world.clock.now += timedelta(days=5000)
    assert world.check(days=0) == Outcome("off")
    assert world.store.unused_state() is None
    assert world.has(account)
    world.store.close()


def test_the_admin_count(world: World) -> None:
    world.signup()
    assert unused_accounts.would_be_removed(world.store, DAYS) == 0
    world.clock.now += timedelta(days=DAYS - 20)
    for account_id in world.busy:
        world.store.note_use(account_id)
    assert unused_accounts.would_be_removed(world.store, DAYS) == 1
    world.store.close()
    world.store = world.open(owner="")
    with pytest.raises(CannotJudgeError):
        unused_accounts.would_be_removed(world.store, DAYS)


def test_deleting_an_account_leaves_no_rows(world: World) -> None:
    account = world.signup()
    world.store.note_delivery(account)
    world.days(DAYS - 5)
    world.store.note_delivery(account)
    world.store.delete_own(account)
    with closing(sqlite3.connect(world.path)) as db:
        for table in ("open_accounts", "account_deliveries", "unused_watch"):
            assert not db.execute(
                f"SELECT 1 FROM {table} WHERE account_id = ?",  # noqa: S608
                (account,),
            ).fetchone()


# --------------------------------------------------------------------- the server


def settings(tmp_path: Path, **more: object) -> Settings:
    return Settings(
        environment="test",
        accounts_db=tmp_path / "accounts.sqlite3",
        admin_emails=OWNER,
        data_key=SecretStr("d" * 44),
        **more,  # type: ignore[arg-type]
    )


def pages(tmp_path: Path, *, mark: bool = True) -> Path:
    folder = tmp_path / "dashboard"
    for name in ("", "privacy", "terms"):
        (folder / name).mkdir(parents=True, exist_ok=True)
        hole = "<li hidden data-forget-unused></li>" if mark and name else ""
        (folder / name / "index.html").write_text(f"<ul>{hole}<li>{name}</li></ul>")
    return folder


@pytest.mark.parametrize("days", [1, 299, -1, 100_000])
def test_too_short_a_time_is_refused(tmp_path: Path, days: int) -> None:
    with pytest.raises(ValidationError):
        settings(tmp_path, forget_after_days=days)


def test_off_by_default_and_the_pages_say_nothing(tmp_path: Path) -> None:
    made = settings(tmp_path, dashboard_dir=pages(tmp_path))
    assert made.forget_after_days == 0
    app = create_app(made)
    with TestClient(app) as api:
        assert "We delete" not in api.get("/app/privacy/").text
        assert app.state.unused_accounts is None
        assert "unusedAccounts" not in api.get("/healthz").json()


def test_on_the_pages_say_so(tmp_path: Path) -> None:
    app = create_app(settings(tmp_path, forget_after_days=400, dashboard_dir=pages(tmp_path)))
    with TestClient(app) as api:
        for path in ("/app/privacy/", "/app/terms/", "/app/privacy/index.html"):
            answer = api.get(path)
            assert "We delete an account that hasn't been used for 13 months." in answer.text
            assert "script-src" in answer.headers["content-security-policy"]
        app.state.unused_accounts = "stopped"
        assert api.get("/healthz").json()["unusedAccounts"] == "stopped"


def test_on_with_no_place_to_say_it_does_not_start(tmp_path: Path) -> None:
    made = settings(tmp_path, forget_after_days=400, dashboard_dir=pages(tmp_path, mark=False))
    with pytest.raises(RuntimeError):
        create_app(made)


def test_the_server_notes_a_signed_in_page_and_a_delivery(tmp_path: Path) -> None:
    app = create_app(settings(tmp_path, forget_after_days=400))
    clock = Clock()
    with TestClient(app, base_url="https://testserver") as api:
        store: AccountStore = app.state.accounts
        store._now = clock
        store.signup_open = True
        account = store.admit_google("s", "p@example.com").id
        token = store.start_session(account, "web")[1]
        clock.now += timedelta(days=3)
        me = api.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
        assert me["signedIn"]
        found = store.account_by_id(account)
        assert found is not None
        assert found.last_seen_at == clock.now
        store.note_delivery(account)
        assert store.removable_accounts(START)[0][1] == clock.now


def test_the_one_notice_goes_to_every_phone_and_is_not_use(tmp_path: Path) -> None:
    sent: list[bytes] = []

    class Sender:
        async def send(self, _: object, payload: bytes, *, ttl: int) -> Delivery:
            sent.append(payload)
            return Delivery.SENT

    class Store:
        def devices(self, _: int) -> list[str]:
            return ["one", "two"]

    class Ready:
        store = Store()
        sender = Sender()

    app = create_app(settings(tmp_path, forget_after_days=400))
    app.state.alerts = Ready()

    async def send() -> bool:
        return await _unused_notice(app)(7)

    assert asyncio.run(send())
    assert [json.loads(p)["title"] for p in sent] == ["Open Handcuff to keep your account"] * 2


def test_the_admin_page_gives_the_number_only(tmp_path: Path) -> None:
    with AccountStore(tmp_path / "a.sqlite3", always_allowed=frozenset({OWNER})) as store:
        assert _unused_line(store, 0) == (
            "Removing unused accounts is off. Would be removed in the next 30 days at 400 days: 0."
        )
        assert "removed after 500 days" in _unused_line(store, 500)
    with AccountStore(tmp_path / "a.sqlite3") as store:
        assert "can't tell" in _unused_line(store, 0)


@pytest.mark.parametrize("address", ["/app/privacy/", "/app/privacy/index.html", "/app/terms/"])
def test_the_line_is_there_while_search_engines_are_let_in(tmp_path: Path, address: str) -> None:
    listed = settings(
        tmp_path,
        forget_after_days=400,
        dashboard_dir=pages(tmp_path),
        search_listing=True,
        public_url="https://testserver",
    )
    with TestClient(create_app(listed), base_url="https://testserver") as api:
        assert api.get(address).text.count(forget_sentence(400)) == 1
