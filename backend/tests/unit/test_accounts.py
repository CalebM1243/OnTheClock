"""Accounts: the store, the gate that checks keys, per-account limits, the admin API and
its command line."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from ontheclock import accounts as accounts_module
from ontheclock.accounts import (
    KEY_LENGTH,
    AccountError,
    AccountNotFoundError,
    AccountStore,
    key_hash,
    looks_like_key,
)
from ontheclock.admin_cli import _base_url
from ontheclock.api.security import Caller, DraftAllowance, Gate
from ontheclock.cli import main as cli_main
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

ADMIN = "admin-token-for-tests-0123456789-abcdefghij"
CONTEXT = "/api/v1/sleeper/drafts/1180000000000000101/context"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2027, 8, 1, 12, 0, tzinfo=UTC)
        self.mono = 1000.0

    def __call__(self) -> datetime:
        return self.now

    def monotonic(self) -> float:
        return self.mono


@pytest.fixture
def store(tmp_path: Path) -> Iterator[AccountStore]:
    with AccountStore(tmp_path / "data" / "accounts.sqlite3") as store:
        yield store


# ------------------------------------------------------------------------ store


def test_a_new_account_gets_a_key_that_lets_it_in(store: AccountStore) -> None:
    account, key = store.create("caleb")
    assert looks_like_key(key)
    assert len(key) == KEY_LENGTH
    assert account.key_hint == key[:8]
    found = store.authenticate(key)
    assert found is not None
    assert found.name == "caleb"
    assert found.id == account.id


def test_keys_are_random_and_never_stored(store: AccountStore) -> None:
    _, first = store.create("one")
    _, second = store.create("two")
    assert first != second
    store.close()
    raw = store.path.read_bytes()
    wal = store.path.with_name(store.path.name + "-wal")
    if wal.exists():
        raw += wal.read_bytes()
    for key in (first, second):
        assert key.encode() not in raw
        assert key[8:].encode() not in raw


@pytest.mark.parametrize(
    "sent",
    ["", "otc_", "otc_" + "a" * 42, "otc_" + "a" * 44, "xyz_" + "a" * 43, "otc_" + "!" * 43],
)
def test_anything_but_a_real_key_is_refused(store: AccountStore, sent: str) -> None:
    store.create("caleb")
    assert store.authenticate(sent) is None


def test_names_are_unique_whatever_the_case(store: AccountStore) -> None:
    store.create("Caleb")
    with pytest.raises(AccountError, match="already"):
        store.create("caleb")
    assert store.get("CALEB").name == "Caleb"


@pytest.mark.parametrize("name", ["", " ", "-dash-first", "a" * 41, "semi;colon", "new\nline"])
def test_bad_names_are_refused(store: AccountStore, name: str) -> None:
    with pytest.raises(AccountError, match="name is"):
        store.create(name)


def test_rotating_a_key_retires_the_old_one(store: AccountStore) -> None:
    _, old = store.create("caleb")
    _, new = store.rotate("caleb")
    assert store.authenticate(old) is None
    assert store.authenticate(new) is not None


def test_a_disabled_account_is_refused_until_enabled(store: AccountStore) -> None:
    _, key = store.create("jake")
    assert store.set_disabled("jake", True).disabled
    assert store.authenticate(key) is None
    assert not store.set_disabled("jake", False).disabled
    assert store.authenticate(key) is not None


def test_a_deleted_account_is_gone(store: AccountStore) -> None:
    _, key = store.create("jake")
    store.delete("jake")
    assert store.authenticate(key) is None
    assert store.accounts() == []
    for change in (store.delete, store.rotate, lambda n: store.set_disabled(n, True)):
        with pytest.raises(AccountNotFoundError):
            change("jake")


def test_accounts_survive_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    first = AccountStore(path)
    _, key = first.create("caleb")
    first.close()
    with AccountStore(path) as again:
        assert again.authenticate(key) is not None


def test_a_change_from_another_process_is_seen_at_once(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as server, AccountStore(path) as cli:
        _, key = cli.create("jake")
        assert server.authenticate(key) is not None
        cli.set_disabled("jake", True)
        assert server.authenticate(key) is None


def test_last_seen_is_written_at_most_hourly(tmp_path: Path) -> None:
    clock = Clock()
    with AccountStore(tmp_path / "a.sqlite3", now=clock) as store:
        check_last_seen(store, clock)


def check_last_seen(store: AccountStore, clock: Clock) -> None:
    _, key = store.create("caleb")
    assert store.get("caleb").last_seen_at is None
    store.authenticate(key)
    assert store.get("caleb").last_seen_at == clock.now
    first = clock.now
    clock.now += timedelta(minutes=30)
    store.authenticate(key)
    assert store.get("caleb").last_seen_at == first
    clock.now += timedelta(minutes=31)
    store.authenticate(key)
    assert store.get("caleb").last_seen_at == clock.now


def test_a_deleted_accounts_id_is_never_given_again(store: AccountStore) -> None:
    """Limits are counted by ``account:<id>``: a new account must not inherit them."""
    store.create("a")
    second, _ = store.create("b")
    store.delete("b")
    third, _ = store.create("c")
    assert third.id > second.id


def test_a_busy_accounts_file_never_refuses_a_right_key(tmp_path: Path) -> None:
    """Another process holding the write lock (the CLI with --db) must not make a key
    lookup wait seconds and fail: noting when the account was last seen is skipped."""
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        account, key = store.create("caleb")
        with closing(sqlite3.connect(path, isolation_level=None)) as other:
            other.execute("BEGIN IMMEDIATE")  # holds the write lock
            started = time.monotonic()
            found = store.authenticate(key)
            assert time.monotonic() - started < 1
            assert found is not None
            assert found.id == account.id
            assert store.still_valid(key_hash(key))
            other.execute("ROLLBACK")


def test_still_valid_never_waits_for_the_store(store: AccountStore) -> None:
    _, key = store.create("caleb")
    digest = key_hash(key)
    with store._lock:  # another thread is in the middle of a change
        started = time.monotonic()
        assert store.still_valid(digest)
        assert time.monotonic() - started < 0.5
    store.rotate("caleb")
    assert not store.still_valid(digest)


def test_the_gate_notices_a_rotated_disabled_or_deleted_key(store: AccountStore) -> None:
    gate = Gate(Settings(environment="test"), store)
    for change in ("rotate", "disable", "delete"):
        _, key = store.create(change)
        caller = gate.check(key, "1.2.3.4")
        assert isinstance(caller, Caller)
        assert gate.still_valid(caller)
        if change == "rotate":
            store.rotate(change)
        elif change == "disable":
            store.set_disabled(change, True)
        else:
            store.delete(change)
        assert not gate.still_valid(caller)
    assert gate.still_valid(Caller("1.2.3.4"))  # the shared token can't be taken away
    assert isinstance(caller, Caller)
    assert not Gate(Settings(environment="test"), None).still_valid(caller)


def test_the_number_of_accounts_is_bounded(
    store: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(accounts_module, "MAX_ACCOUNTS", 2)
    store.create("a")
    store.create("b")
    with pytest.raises(AccountError, match="already has 2"):
        store.create("c")
    assert len(store) == 2


def test_a_file_from_a_newer_version_is_not_touched(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version=99")
    with pytest.raises(RuntimeError, match="newer"):
        AccountStore(path)


def test_a_failed_change_leaves_nothing_behind(store: AccountStore) -> None:
    store.create("caleb")
    with pytest.raises(AccountError):
        store.create("CALEB")
    assert [account.name for account in store.accounts()] == ["caleb"]


# ------------------------------------------------------------------------- gate


def test_a_local_server_with_no_keys_is_open() -> None:
    gate = Gate(Settings(environment="local"), None)
    assert gate.is_open
    assert gate.check(None, "1.2.3.4") == Caller("1.2.3.4")


def test_a_production_server_with_no_keys_is_closed() -> None:
    gate = Gate(Settings(environment="production"), None)
    assert not gate.is_open
    status, detail = gate.check("anything", "1.2.3.4")  # type: ignore[misc]
    assert status == 503
    assert "ONTHECLOCK_ACCOUNTS_DB" in detail


def test_an_account_key_is_counted_as_its_account(store: AccountStore) -> None:
    account, key = store.create("caleb")
    gate = Gate(Settings(environment="production"), store)
    verdict = gate.check(f"  {key} ", "1.2.3.4")
    assert verdict == Caller(f"account:{account.id}", store.get("caleb"))
    assert gate.check(key, "5.6.7.8") == verdict  # the same account from anywhere


def test_the_shared_token_still_works_beside_accounts(store: AccountStore) -> None:
    token = "t" * 40
    gate = Gate(Settings(environment="production", api_token=token), store)  # type: ignore[arg-type]
    assert gate.check(token, "1.2.3.4") == Caller("1.2.3.4")


def test_wrong_keys_are_answered_429_after_a_few(store: AccountStore) -> None:
    clock = Clock()
    _, key = store.create("caleb")
    gate = Gate(
        Settings(environment="test"), store, wrong_keys_per_minute=3, monotonic=clock.monotonic
    )
    answers = [gate.check("otc_" + "x" * 43, "1.2.3.4") for _ in range(5)]
    assert [a[0] for a in answers] == [401, 401, 401, 429, 429]  # type: ignore[index]
    assert gate.check(None, "5.6.7.8") == (401, "Missing or wrong API key.")  # its own count
    assert isinstance(gate.check(key, "1.2.3.4"), Caller)  # a right key still gets in
    clock.mono += 60
    assert gate.check("wrong", "1.2.3.4")[0] == 401  # type: ignore[index]


def test_a_huge_key_is_not_even_looked_up(store: AccountStore) -> None:
    gate = Gate(Settings(environment="test", api_token="x" * 600), store)  # type: ignore[arg-type]
    assert gate.check("x" * 600, "1.2.3.4")[0] == 401  # type: ignore[index]


# ------------------------------------------------------------- draft allowance


def account(n: int = 1) -> Caller:
    return Caller(f"account:{n}", object())  # type: ignore[arg-type]


def test_an_account_may_follow_only_so_many_drafts() -> None:
    clock = Clock()
    allowance = DraftAllowance(2, 300, monotonic=clock.monotonic)
    assert allowance.use(account(), "d1") is None
    assert allowance.use(account(), "d2") is None
    assert allowance.use(account(), "d1") is None  # one already counted is fine
    refused = allowance.use(account(), "d3")
    assert refused is not None
    assert "limit" in refused
    assert allowance.use(account(2), "d3") is None  # another account has its own
    clock.mono += 299
    assert allowance.use(account(), "d3") is not None
    clock.mono += 1
    assert allowance.use(account(), "d3") is None  # d1 and d2 were let go
    assert allowance.following(account()) == 1


def test_the_operator_and_local_callers_are_not_counted() -> None:
    allowance = DraftAllowance(1, 300)
    for draft in ("d1", "d2", "d3"):
        assert allowance.use(Caller("1.2.3.4"), draft) is None
        with allowance.hold(Caller("1.2.3.4"), draft) as refused:
            assert refused is None


def test_an_open_channel_holds_its_draft() -> None:
    clock = Clock()
    allowance = DraftAllowance(1, 300, monotonic=clock.monotonic)
    with allowance.hold(account(), "d1") as refused:
        assert refused is None
        clock.mono += 10_000
        assert allowance.use(account(), "d2") is not None
        allowance.forget(account(), "d1")  # another holder: kept
        assert allowance.has(account(), "d1")
    assert allowance.use(account(), "d2") is not None  # just let go: idle time starts now
    clock.mono += 300
    assert allowance.use(account(), "d2") is None


def test_an_ended_draft_stops_counting_even_with_a_channel_open() -> None:
    allowance = DraftAllowance(1, 300)
    with allowance.hold(account(), "d1") as refused:
        assert refused is None
        assert allowance.use(account(), "d2") is not None
        allowance.end(account(), "d1")  # its feed finished or was lost
        assert allowance.following(account()) == 0
        assert allowance.use(account(), "d2") is None
        allowance.resume(account(), "d1")  # followed again
        assert allowance.following(account()) == 2


def test_a_forgotten_or_idle_ended_draft_counts_again_when_it_comes_back() -> None:
    clock = Clock()
    allowance = DraftAllowance(1, 300, monotonic=clock.monotonic)
    with allowance.hold(account(), "d1"):
        allowance.end(account(), "d1")
    clock.mono += 300  # let go for good once it is idle
    assert allowance.use(account(), "d1") is None  # the same id comes back
    assert allowance.use(account(), "d2") is not None  # and counts again
    allowance.forget(account(), "d1")

    with allowance.hold(account(), "d3"):
        allowance.end(account(), "d3")
    allowance.forget(account(), "d3")  # given back
    assert allowance.use(account(), "d3") is None
    assert allowance.use(account(), "d4") is not None


def test_a_draft_that_could_not_be_followed_is_given_back() -> None:
    allowance = DraftAllowance(1, 300)
    allowance.use(account(), "typo")
    allowance.forget(account(), "typo")
    assert allowance.use(account(), "d1") is None


def test_the_allowance_needs_sane_limits() -> None:
    with pytest.raises(ValueError, match="per_account"):
        DraftAllowance(0, 300)


# -------------------------------------------------------------- through the API


def accounts_api(tmp_path: Path, **settings: object) -> TestClient:
    values: dict[str, object] = {
        "environment": "test",
        "accounts_db": tmp_path / "accounts.sqlite3",
        "admin_token": ADMIN,
        **settings,
    }
    return TestClient(create_app(Settings(**values)))  # type: ignore[arg-type]


def admin_headers(token: str = ADMIN) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_an_account_made_through_the_admin_api_can_read_drafts(
    tmp_path: Path, fake_sleeper: FakeSleeperAPI
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with accounts_api(tmp_path) as api:
        assert api.get(CONTEXT).status_code == 401
        made = api.post("/api/v1/admin/accounts", json={"name": "caleb"}, headers=admin_headers())
        assert made.status_code == 201
        body = made.json()
        key = body["key"]
        assert body["account"]["name"] == "caleb"
        assert body["account"]["keyHint"] == key[:8]
        assert api.get(CONTEXT, headers={"Authorization": f"Bearer {key}"}).status_code == 200
        listed = api.get("/api/v1/admin/accounts", headers=admin_headers())
        assert listed.status_code == 200
        assert key not in listed.text
        assert [row["name"] for row in listed.json()] == ["caleb"]
        assert listed.json()[0]["lastSeenAt"] is not None


def test_the_admin_token_and_account_keys_are_not_interchangeable(
    tmp_path: Path, fake_sleeper: FakeSleeperAPI
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with accounts_api(tmp_path) as api:
        key = api.post(
            "/api/v1/admin/accounts", json={"name": "caleb"}, headers=admin_headers()
        ).json()["key"]
        assert api.get(CONTEXT, headers=admin_headers()).status_code == 401
        assert api.get("/api/v1/admin/accounts", headers=admin_headers(key)).status_code == 401


def test_rotate_disable_enable_and_delete(tmp_path: Path, fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    base = "/api/v1/admin/accounts"
    with accounts_api(tmp_path) as api:
        old = api.post(base, json={"name": "Jake M"}, headers=admin_headers()).json()["key"]
        rotated = api.post(f"{base}/Jake%20M/rotate", headers=admin_headers())
        assert rotated.status_code == 200
        new = rotated.json()["key"]
        sent = {"Authorization": f"Bearer {new}"}
        assert api.get(CONTEXT, headers={"Authorization": f"Bearer {old}"}).status_code == 401
        assert api.get(CONTEXT, headers=sent).status_code == 200
        assert api.post(f"{base}/jake m/disable", headers=admin_headers()).json()["disabled"]
        assert api.get(CONTEXT, headers=sent).status_code == 401
        assert not api.post(f"{base}/Jake M/enable", headers=admin_headers()).json()["disabled"]
        assert api.get(CONTEXT, headers=sent).status_code == 200
        assert api.delete(f"{base}/Jake M", headers=admin_headers()).status_code == 204
        assert api.get(CONTEXT, headers=sent).status_code == 401
        assert api.delete(f"{base}/Jake M", headers=admin_headers()).status_code == 404
        duplicate = api.post(base, json={"name": "x"}, headers=admin_headers())
        assert api.post(base, json={"name": "X"}, headers=admin_headers()).status_code == 409
        assert duplicate.status_code == 201
        assert api.post(base, json={"name": "no;pe"}, headers=admin_headers()).status_code == 409


def test_admin_routes_do_not_exist_without_an_admin_token(tmp_path: Path) -> None:
    with accounts_api(tmp_path, admin_token=None) as api:
        assert api.get("/api/v1/admin/accounts", headers=admin_headers()).status_code == 404


def test_wrong_admin_tokens_are_refused_then_slowed(tmp_path: Path) -> None:
    with accounts_api(tmp_path) as api:
        codes = [
            api.get("/api/v1/admin/accounts", headers=admin_headers("wrong")).status_code
            for _ in range(25)
        ]
        assert codes[0] == 401
        assert codes[-1] == 429
        assert api.get("/api/v1/admin/accounts").status_code in (401, 429)


def test_admin_without_an_accounts_file_says_so(tmp_path: Path) -> None:
    with accounts_api(tmp_path, accounts_db=None) as api:
        answer = api.get("/api/v1/admin/accounts", headers=admin_headers())
        assert answer.status_code == 409
        assert "ONTHECLOCK_ACCOUNTS_DB" in answer.json()["detail"]


def test_admin_routes_are_not_in_the_published_schema(tmp_path: Path) -> None:
    with accounts_api(tmp_path) as api:
        assert not any("admin" in path for path in api.app.openapi()["paths"])  # type: ignore[attr-defined]


def test_each_account_has_its_own_request_limit(
    tmp_path: Path, fake_sleeper: FakeSleeperAPI
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with accounts_api(tmp_path, api_requests_per_minute=2) as api:
        keys = [
            api.post("/api/v1/admin/accounts", json={"name": n}, headers=admin_headers()).json()[
                "key"
            ]
            for n in ("a", "b")
        ]
        first = {"Authorization": f"Bearer {keys[0]}"}
        second = {"Authorization": f"Bearer {keys[1]}"}
        assert [api.get(CONTEXT, headers=first).status_code for _ in range(3)] == [200, 200, 429]
        # The same address, another account: its own allowance.
        assert api.get(CONTEXT, headers=second).status_code == 200


def test_production_needs_a_long_admin_token(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="ONTHECLOCK_ADMIN_TOKEN is too short"):
        create_app(Settings(environment="production", admin_token="short"))  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="must not be the same"):
        create_app(Settings(environment="production", admin_token="a" * 40, api_token="a" * 40))  # type: ignore[arg-type]
    create_app(Settings(environment="production", admin_token="a" * 40, accounts_db=tmp_path / "x"))  # type: ignore[arg-type]


def test_a_production_server_with_accounts_is_open_to_them_only(
    tmp_path: Path, fake_sleeper: FakeSleeperAPI
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as made:
        _, key = made.create("caleb")
    with TestClient(create_app(Settings(environment="production", accounts_db=path))) as api:
        assert api.get(CONTEXT).status_code == 401
        assert api.get(CONTEXT, headers={"Authorization": f"Bearer {key}"}).status_code == 200


# ----------------------------------------------------------------- command line


def test_new_secret_is_long_enough_for_production(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_main(["admin", "new-secret"]) == 0
    secret = capsys.readouterr().out.strip()
    assert len(secret) >= 32


def test_new_secret_as_hex_is_a_valid_import_salt(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_main(["admin", "new-secret", "--hex"]) == 0
    salt = capsys.readouterr().out.strip()
    assert len(salt) == 64
    assert Settings(environment="test", import_salt=salt).import_salt is not None  # type: ignore[arg-type]
    assert cli_main(["admin", "new-secret"]) == 0
    key = capsys.readouterr().out.strip()
    assert Settings(environment="test", data_key=key).data_key is not None  # type: ignore[arg-type]


def test_the_cli_manages_a_local_accounts_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = ["--db", str(tmp_path / "a.sqlite3")]
    assert cli_main(["admin", "accounts", "list", *db]) == 0
    assert "no accounts yet" in capsys.readouterr().out
    assert cli_main(["admin", "accounts", "create", "caleb", *db]) == 0
    out = capsys.readouterr().out
    key = next(word for word in out.split() if word.startswith("otc_"))
    with AccountStore(tmp_path / "a.sqlite3") as check:
        assert check.authenticate(key) is not None
    assert cli_main(["admin", "accounts", "list", *db]) == 0
    listed = capsys.readouterr().out
    assert "caleb" in listed
    assert key not in listed
    assert cli_main(["admin", "accounts", "disable", "caleb", *db]) == 0
    assert "disabled" in capsys.readouterr().out
    assert cli_main(["admin", "accounts", "enable", "caleb", *db]) == 0
    assert cli_main(["admin", "accounts", "rotate", "caleb", *db]) == 0
    assert cli_main(["admin", "accounts", "delete", "caleb", *db]) == 0
    assert cli_main(["admin", "accounts", "delete", "caleb", *db]) == 1
    assert "no account named" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="NAME"):
        cli_main(["admin", "accounts", "create", *db])


@pytest.mark.parametrize(
    ("server", "ok"),
    [
        ("https://otc.up.railway.app", True),
        ("https://otc.up.railway.app/some/path", True),
        ("http://localhost:8000", True),
        ("http://127.0.0.1:8000", True),
        ("http://otc.up.railway.app", False),
        ("otc.up.railway.app", False),
        ("ftp://otc.up.railway.app", False),
    ],
)
def test_the_cli_sends_the_admin_token_only_over_https(server: str, ok: bool) -> None:
    if ok:
        assert _base_url(server).startswith(("https://", "http://"))
    else:
        with pytest.raises(SystemExit):
            _base_url(server)


def test_the_cli_takes_the_admin_token_from_the_environment_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ONTHECLOCK_ADMIN_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="ONTHECLOCK_ADMIN_TOKEN"):
        cli_main(["admin", "accounts", "list", "--server", "https://otc.example.com"])
    monkeypatch.delenv("ONTHECLOCK_SERVER", raising=False)
    monkeypatch.setenv("ONTHECLOCK_ADMIN_TOKEN", ADMIN)
    with pytest.raises(SystemExit, match="which server"):
        cli_main(["admin", "accounts", "list"])


def test_the_cli_talks_to_a_server(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ONTHECLOCK_ADMIN_TOKEN", ADMIN)
    base = "https://otc.example.com/api/v1/admin/accounts"
    row = {
        "name": "Jake M",
        "keyHint": "otc_AbCd",
        "createdAt": "2027-08-01T12:00:00Z",
        "disabled": False,
        "lastSeenAt": None,
    }
    with respx.mock(assert_all_called=True) as mock:
        listed = mock.get(base).mock(return_value=httpx.Response(200, json=[row]))
        made = mock.post(base).mock(
            return_value=httpx.Response(201, json={"account": row, "key": "otc_" + "k" * 43})
        )
        disabled = mock.post(f"{base}/Jake%20M/disable").mock(
            return_value=httpx.Response(200, json={**row, "disabled": True})
        )
        gone = mock.delete(f"{base}/Jake%20M").mock(return_value=httpx.Response(204))
        missing = mock.post(f"{base}/nobody/rotate").mock(
            return_value=httpx.Response(404, json={"detail": "no account named 'nobody'"})
        )
        server = ["--server", "https://otc.example.com"]
        assert cli_main(["admin", "accounts", "list", *server]) == 0
        assert "Jake M" in capsys.readouterr().out
        assert cli_main(["admin", "accounts", "create", "Jake M", *server]) == 0
        assert "otc_" + "k" * 43 in capsys.readouterr().out
        assert cli_main(["admin", "accounts", "disable", "Jake M", *server]) == 0
        assert "disabled" in capsys.readouterr().out
        assert cli_main(["admin", "accounts", "delete", "Jake M", *server]) == 0
        assert cli_main(["admin", "accounts", "rotate", "nobody", *server]) == 1
        assert "no account named" in capsys.readouterr().err
    assert listed.calls.last.request.headers["Authorization"] == f"Bearer {ADMIN}"
    assert made.calls.last.request.content == b'{"name":"Jake M"}'
    assert disabled.called
    assert gone.called
    assert missing.called


def test_the_cli_explains_a_server_without_admin_routes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ONTHECLOCK_ADMIN_TOKEN", ADMIN)
    with respx.mock:
        respx.get("https://otc.example.com/api/v1/admin/accounts").mock(
            return_value=httpx.Response(404, json={"detail": "Not Found"})
        )
        respx.get("https://down.example.com/api/v1/admin/accounts").mock(
            side_effect=httpx.ConnectError("down")
        )
        assert cli_main(["admin", "accounts", "list", "--server", "https://otc.example.com"]) == 1
        assert "ONTHECLOCK_ADMIN_TOKEN set on it" in capsys.readouterr().err
        assert cli_main(["admin", "accounts", "list", "--server", "https://down.example.com"]) == 1
        assert "could not reach" in capsys.readouterr().err
