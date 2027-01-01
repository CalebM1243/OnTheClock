"""One damaged side file must not stop the server from starting (issue #860).

Each case damages one file on a data folder, then starts the app the way the image
does (its lifespan), asks /healthz and asks for pick advice in a followed draft."""

from __future__ import annotations

import logging
import re
import sqlite3
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock import damaged
from ontheclock.accounts import SCHEMA_VERSION as ACCOUNTS_SCHEMA
from ontheclock.accounts import AccountStore
from ontheclock.board.notes import NOTES_FILE, NoteStore
from ontheclock.config import Settings
from ontheclock.imports import IMPORTS_FILE, ImportStore
from ontheclock.imports import SCHEMA_VERSION as IMPORTS_SCHEMA
from ontheclock.main import create_app
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import findings as findings_module
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api import ADVICE, FAST, serve_projections

ACCOUNTS_FILE = "accounts.sqlite3"


@pytest.fixture(autouse=True)
def in_the_fixtures_season(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 9, 5))
    monkeypatch.setattr(findings_module, "_today", lambda: date(2027, 9, 5))


def _folder(tmp_path: Path) -> tuple[Path, str]:
    """A data folder with an account, a note and an imports file; the account's key."""
    with AccountStore(tmp_path / ACCOUNTS_FILE) as store:
        account, key = store.create("jake")
    notes = NoteStore(tmp_path / NOTES_FILE)
    notes.put(f"account:{account.id}", "p1", "target", "my note")
    notes.close()
    ImportStore(tmp_path / IMPORTS_FILE, salt=bytes(16)).close()
    return tmp_path, key


def _junk(name: str) -> Callable[[Path], None]:
    def damage(folder: Path) -> None:
        (folder / name).write_bytes(b"\x00garbage" * 2000)

    return damage


def _half(name: str) -> Callable[[Path], None]:
    def damage(folder: Path) -> None:
        data = (folder / name).read_bytes()
        (folder / name).write_bytes(data[: len(data) // 2])

    return damage


def _settings(folder: Path) -> Settings:
    return Settings(environment="test", accounts_db=folder / ACCOUNTS_FILE)


def _client(folder: Path) -> TestClient:
    return TestClient(
        create_app(
            Settings(
                environment="test",
                accounts_db=folder / ACCOUNTS_FILE,
                api_requests_per_minute=100_000,
                sleeper_retry_backoff_seconds=0,
                advice_projections="sleeper",
            ),
            polling=FAST,
        )
    )


@pytest.mark.parametrize(
    "damage",
    [
        _junk(NOTES_FILE),
        _half(NOTES_FILE),
        _junk(IMPORTS_FILE),
        _half(IMPORTS_FILE),
    ],
    ids=["junk-notes", "half-notes", "junk-imports", "half-imports"],
)
def test_a_damaged_side_file_still_lets_the_server_start_and_give_advice(
    fake_sleeper: FakeSleeperAPI,
    tmp_path: Path,
    damage: Callable[[Path], None],
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper)
    folder, key = _folder(tmp_path)
    damage(folder)
    with caplog.at_level(logging.ERROR), _client(folder) as api:
        health = api.get("/healthz").json()
        assert health["status"] == "ok"
        assert health["data"] == "damaged"
        assert health["accounts"] == "present"
        headers = {"Authorization": f"Bearer {key}"}
        assert api.get(ADVICE, params={"slot": 3}, headers=headers).status_code == 200
    assert "was damaged" in caplog.text
    assert len(list(folder.glob("*.damaged-*"))) == 1


def test_a_damaged_accounts_file_starts_empty_and_refuses_every_key(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    folder, key = _folder(tmp_path)
    _junk(ACCOUNTS_FILE)(folder)
    with _client(folder) as api:
        health = api.get("/healthz").json()
        assert health["data"] == "damaged"
        assert health["accounts"] == "none"
        headers = {"Authorization": f"Bearer {key}"}
        assert api.get(ADVICE, params={"slot": 3}, headers=headers).status_code == 401
    assert len(list(folder.glob(f"{ACCOUNTS_FILE}.damaged-*"))) == 1


def test_a_half_accounts_file_is_treated_the_same(tmp_path: Path) -> None:
    folder, _ = _folder(tmp_path)
    _half(ACCOUNTS_FILE)(folder)
    with _client(folder) as api:
        assert api.get("/healthz").json()["data"] == "damaged"


def test_a_locked_or_full_disk_renames_nothing_and_notes_run_in_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, _ = _folder(tmp_path)
    original = NoteStore.__init__

    def locked(self: NoteStore, path: Path | None = None, key: object = None) -> None:
        if path is not None:
            raise sqlite3.OperationalError("database or disk is full")
        original(self, None, key)  # type: ignore[arg-type]

    monkeypatch.setattr(NoteStore, "__init__", locked)
    with _client(folder) as api:
        health = api.get("/healthz").json()
        assert health["data"] == "damaged"  # a store is off
    assert list(folder.glob("*.damaged-*")) == []
    assert (folder / NOTES_FILE).exists()


def test_opened_or_replaced_renames_only_damage(tmp_path: Path) -> None:
    health = damaged.DataHealth()
    path = tmp_path / "x.sqlite3"
    path.write_bytes(b"junk" * 100)
    calls = []

    def make() -> str:
        calls.append(1)
        if path.exists() and path.read_bytes().startswith(b"junk"):
            raise sqlite3.DatabaseError("file is not a database")
        path.write_bytes(b"new")
        return "store"

    assert damaged.opened_or_replaced(make, path, "x", health) == "store"
    assert len(calls) == 2
    assert len(damaged.damaged_files(path)) == 1
    assert not health.off

    def locked() -> str:
        raise sqlite3.OperationalError("database is locked")

    before = sorted(p.name for p in tmp_path.iterdir())
    assert damaged.opened_or_replaced(locked, path, "x", health) is None
    assert sorted(p.name for p in tmp_path.iterdir()) == before
    assert health.off == {"x"}

    def full() -> str:
        raise OSError(28, "No space left on device")

    assert damaged.opened_or_replaced(full, path, "y", health) is None
    assert sorted(p.name for p in tmp_path.iterdir()) == before


def test_a_bug_of_ours_still_fails_loudly(tmp_path: Path) -> None:
    def broken() -> str:
        raise ValueError("our bug")

    with pytest.raises(ValueError, match="our bug"):
        damaged.opened_or_replaced(broken, tmp_path / "x", "x", damaged.DataHealth())


def test_only_two_damaged_files_are_kept_and_wal_and_shm_move_too(tmp_path: Path) -> None:
    path = tmp_path / "notes.sqlite3"
    for hour in (1, 2, 3):
        path.write_bytes(b"a")
        (tmp_path / "notes.sqlite3-wal").write_bytes(b"w")
        damaged.move_aside(path, datetime(2026, 12, 23, hour, tzinfo=UTC))
    kept = damaged.damaged_files(path)
    assert [p.name[-8:] for p in kept] == ["T020000Z", "T030000Z"]
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.endswith("-wal")) == [
        "notes.sqlite3.damaged-20261223T020000Z-wal",
        "notes.sqlite3.damaged-20261223T030000Z-wal",
    ]
    assert not path.exists()


def test_recent_damage_lasts_seven_days(tmp_path: Path) -> None:
    path = tmp_path / "notes.sqlite3"
    path.write_bytes(b"a")
    when = datetime(2026, 12, 23, 12, tzinfo=UTC)
    damaged.move_aside(path, when)
    assert damaged.recent_damage(tmp_path, when + timedelta(days=6))
    assert not damaged.recent_damage(tmp_path, when + timedelta(days=8))


def test_a_new_accounts_file_does_not_reuse_numbers_that_notes_still_hold(
    tmp_path: Path,
) -> None:
    folder, _ = _folder(tmp_path)  # account 1 and its note
    (folder / ACCOUNTS_FILE).unlink()
    (folder / "espn-numbers" / "7").mkdir(parents=True)
    with _client(folder) as api:
        assert api.get("/healthz").json()["accounts"] == "none"
    assert damaged.highest_account_number(folder) == 7
    with AccountStore(folder / ACCOUNTS_FILE, first_number=7) as store:
        assert store.create("new")[0].id == 8
    notes = NoteStore(folder / NOTES_FILE)
    try:
        assert notes.all("account:8") == []
        assert [n.note for n in notes.all("account:1")] == ["my note"]
    finally:
        notes.close()


def test_numbers_are_found_in_the_notes_file(tmp_path: Path) -> None:
    folder, _ = _folder(tmp_path)
    assert damaged.highest_account_number(folder) == 1
    # A file that can't be read is skipped, not an error.
    (folder / IMPORTS_FILE).write_bytes(b"junk" * 100)
    assert damaged.highest_account_number(folder) == 1


def test_deleting_an_account_removes_the_damaged_files(tmp_path: Path) -> None:
    folder, key = _folder(tmp_path)
    (folder / f"{NOTES_FILE}.damaged-20261223T010000Z").write_bytes(b"old notes")
    with _client(folder) as api:
        answer = api.request(
            "DELETE",
            "/api/v1/account",
            json={"confirm": "jake"},
            headers={"Authorization": f"Bearer {key}"},
        )
        assert answer.status_code == 200, answer.text
    assert list(folder.glob("*.damaged-*")) == []


def test_data_and_accounts_on_healthz_for_an_ordinary_server(tmp_path: Path) -> None:
    folder, _ = _folder(tmp_path)
    with _client(folder) as api:
        health = api.get("/healthz").json()
    assert (health["data"], health["accounts"]) == ("ok", "present")


def test_rollbacks_stay_possible_while_the_schemas_do_not_change() -> None:
    """A server rolled back after a deploy refuses a file with a newer schema number. So
    a change of a SCHEMA_VERSION must ship in two releases: first one that can run on the
    new schema, then the one that writes it."""
    assert (ACCOUNTS_SCHEMA, IMPORTS_SCHEMA) == (2, 1), (
        "SCHEMA_VERSION changed in accounts.py or imports.py: first release a version "
        "that can run on the new schema (it must accept it without writing it), then "
        "the one that writes it, then update this test (issue #860, docs/DEPLOY.md)."
    )


def _count_aside(folder: Path, name: str) -> int:
    return len(list(folder.glob(f"{name}.damaged-*")))


def test_a_file_damaged_in_the_middle_that_still_opens_is_moved_aside(tmp_path: Path) -> None:
    """The first page is fine, so opening and reading the schema work: only the
    integrity check (``verify``) sees it."""
    folder, _ = _folder(tmp_path)
    notes = NoteStore(folder / NOTES_FILE)
    for n in range(400):
        notes.put("account:1", f"p{n}", "target", "note " * 80)
    notes.close()
    path = folder / NOTES_FILE
    data = bytearray(path.read_bytes())
    assert len(data) > 4096 * 6
    data[4096 * 3 : 4096 * 3 + 4096] = b"\xff" * 4096
    path.write_bytes(bytes(data))
    db = sqlite3.connect(path)
    db.execute("SELECT name FROM sqlite_master").fetchall()  # it does open and read
    with pytest.raises(sqlite3.DatabaseError):
        damaged.verify(db)
    db.close()
    with _client(folder) as api:
        assert api.get("/healthz").json()["data"] == "damaged"
    assert _count_aside(folder, NOTES_FILE) == 1


def test_numbers_are_also_found_in_phone_alerts_and_espn_copies(tmp_path: Path) -> None:
    from ontheclock.alerts_push.store import PUSH_FILE, PushStore
    from ontheclock.league_copies import COPIES_FILE, LeagueCopies

    PushStore(tmp_path / PUSH_FILE, key=None).close()
    LeagueCopies(tmp_path / COPIES_FILE, key=None).close()
    assert damaged.highest_account_number(tmp_path) == 0
    db = sqlite3.connect(tmp_path / PUSH_FILE)
    db.execute("INSERT INTO sent VALUES (31, 'l', 1.0, x'00')")
    db.commit()
    db.close()
    assert damaged.highest_account_number(tmp_path) == 31
    db = sqlite3.connect(tmp_path / COPIES_FILE)
    db.execute("INSERT INTO copies VALUES (47, 'l', 'k', 1.0, x'00')")
    db.commit()
    db.close()
    assert damaged.highest_account_number(tmp_path) == 47


def test_an_existing_smaller_sequence_is_raised_not_ignored(tmp_path: Path) -> None:
    path = tmp_path / ACCOUNTS_FILE
    with AccountStore(path) as store:
        store.create("a")
        store.delete("a")  # the sequence now holds 1
    with AccountStore(path, first_number=20) as store:
        assert store.create("b")[0].id == 21
    with AccountStore(path, first_number=5) as store:  # never lowered
        assert store.create("c")[0].id == 22


class _Rows:
    """A connection whose quick_check answers with the given rows."""

    def __init__(self, rows: list[tuple[str]]) -> None:
        self._rows = rows

    def execute(self, sql: str) -> _Rows:
        assert sql == "PRAGMA quick_check"
        return self

    def fetchall(self) -> list[tuple[str]]:
        return self._rows


def test_verify_raises_on_a_problem_row_and_not_on_ok() -> None:
    damaged.verify(_Rows([("ok",)]))  # type: ignore[arg-type]
    with pytest.raises(sqlite3.DatabaseError):
        damaged.verify(_Rows([("row 3 missing from index i",)]))  # type: ignore[arg-type]


# ------------------------------------------------------------------ trade offers and alert settings


OFFER_KEY = "k" * 44


def _offer(folder: Path, account: str) -> None:
    from ontheclock.sealing import DataKey
    from ontheclock.trades.offers import OFFERS_FILE, OfferStore, Status

    store = OfferStore(folder / OFFERS_FILE, DataKey(OFFER_KEY))
    store.mark(
        account,
        store.league_tag("sleeper", "1"),
        team_id="2",
        label="Team B",
        gives=("a1",),
        gets=("b1",),
        week=9,
        yours=1.5,
        theirs=-0.5,
        status=Status.OFFERED,
    )
    store.close()


def _offer_client(folder: Path) -> TestClient:
    return TestClient(
        create_app(
            Settings(
                environment="test",
                accounts_db=folder / ACCOUNTS_FILE,
                data_key=SecretStr(OFFER_KEY),
                api_requests_per_minute=100_000,
                sleeper_retry_backoff_seconds=0,
            ),
            polling=FAST,
        )
    )


def test_numbers_are_found_in_the_trade_offers_file(tmp_path: Path) -> None:
    _offer(tmp_path, "account:41")
    assert damaged.highest_account_number(tmp_path) == 41
    _offer(tmp_path, "account:5")
    assert damaged.highest_account_number(tmp_path) == 41


def test_numbers_are_found_in_the_alert_settings_alone(tmp_path: Path) -> None:
    from ontheclock.alerts_push.store import PUSH_FILE, PushStore

    PushStore(tmp_path / PUSH_FILE, key=None).close()
    db = sqlite3.connect(tmp_path / PUSH_FILE)
    db.execute("INSERT INTO account_alerts VALUES (63, x'00')")
    db.commit()
    db.close()
    assert damaged.highest_account_number(tmp_path) == 63


def test_a_new_account_after_a_damaged_accounts_file_sees_no_old_offers(tmp_path: Path) -> None:
    from ontheclock.sealing import DataKey
    from ontheclock.trades.offers import OFFERS_FILE, OfferStore

    folder, _ = _folder(tmp_path)  # account 1
    (folder / NOTES_FILE).unlink()  # only the saved offers still hold the number
    _offer(folder, "account:1")
    _junk(ACCOUNTS_FILE)(folder)
    with _offer_client(folder) as api:
        assert api.get("/healthz").json()["accounts"] == "none"
    with AccountStore(folder / ACCOUNTS_FILE) as accounts:
        newest = accounts.create("new")[0].id
    assert newest == 2
    offers = OfferStore(folder / OFFERS_FILE, DataKey(OFFER_KEY))
    try:
        assert offers.offers(f"account:{newest}") == []
        assert len(offers.offers("account:1")) == 1
    finally:
        offers.close()


@pytest.mark.parametrize("damage", [_junk, _half], ids=["junk", "half"])
def test_a_damaged_trade_offers_file_is_moved_aside_and_the_server_starts(
    tmp_path: Path,
    damage: Callable[[str], Callable[[Path], None]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    from ontheclock.trades.offers import OFFERS_FILE

    folder, _ = _folder(tmp_path)
    _offer(folder, "account:1")
    damage(OFFERS_FILE)(folder)
    with caplog.at_level(logging.ERROR), _offer_client(folder) as api:
        health = api.get("/healthz").json()
        assert health["status"] == "ok"
        assert health["data"] == "damaged"
        assert api.app.state.trade_offers.enabled is True  # type: ignore[attr-defined]
    assert _count_aside(folder, OFFERS_FILE) == 1
    assert "trade offers: its file was damaged" in caplog.text


def test_a_locked_trade_offers_file_renames_nothing_and_starts_with_offers_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ontheclock.trades.offers import OFFERS_FILE, OfferStore

    folder, _ = _folder(tmp_path)
    _offer(folder, "account:1")
    original = OfferStore.__init__

    def locked(self: OfferStore, path: Path | None = None, key: object = None) -> None:
        if path is not None:
            raise sqlite3.OperationalError("database is locked")
        original(self, None, key)  # type: ignore[arg-type]

    monkeypatch.setattr(OfferStore, "__init__", locked)
    with _offer_client(folder) as api:
        assert api.get("/healthz").json()["data"] == "damaged"
        assert api.app.state.trade_offers.enabled is False  # type: ignore[attr-defined]
    assert list(folder.glob("*.damaged-*")) == []
    assert (folder / OFFERS_FILE).exists()


@pytest.mark.rule
def test_every_side_file_that_holds_an_account_number_is_searched_for_numbers() -> None:
    """The next store that keeps rows per account must be added to ``damaged._QUERIES``,
    table by table, or a new account could be given an old account's number."""
    source = Path(damaged.__file__).parent
    searched = {name: " ".join(queries) for name, queries in damaged._QUERIES}
    seen: set[str] = set()
    for path in source.rglob("*.py"):
        text = path.read_text()
        match = re.search(r'^[A-Z_]+_FILE = "([a-z_]+\.sqlite3)"', text, re.MULTILINE)
        if match is None or match.group(1) == ACCOUNTS_FILE:
            continue
        name = match.group(1)
        for table, body in re.findall(
            r"CREATE TABLE IF NOT EXISTS (\w+) \(([^;]*?)\);", text, re.DOTALL
        ):
            if re.search(r"^\s*account\s", body, re.MULTILINE):
                seen.add(name)
                assert f"FROM {table}" in searched.get(name, ""), (
                    f"{name}: table {table} has an account column but isn't in damaged._QUERIES"
                )
    assert seen == {
        "picks.sqlite3",
        "notes.sqlite3",
        "followed.sqlite3",
        "champions.sqlite3",
        "advice_record.sqlite3",
        "chance_lines.sqlite3",
        "prizes.sqlite3",
        "lineup_orders.sqlite3",
        "season_previews.sqlite3",
        "monday_mocks.sqlite3",
        "past_years.sqlite3",
        "imports.sqlite3",
        "phone_alerts.sqlite3",
        "espn_leagues.sqlite3",
        "trade_offers.sqlite3",
        "connector.sqlite3",
        "problems.sqlite3",
        "yahoo.sqlite3",
        "shared_recaps.sqlite3",
    }


def test_a_trade_offers_file_broken_inside_that_still_opens_is_moved_aside(tmp_path: Path) -> None:
    """Opening and the schema work; only the integrity check sees the broken page."""
    from ontheclock.sealing import DataKey
    from ontheclock.trades.offers import OFFERS_FILE, OfferStore, Status

    folder, _ = _folder(tmp_path)
    store = OfferStore(folder / OFFERS_FILE, DataKey(OFFER_KEY))
    league = store.league_tag("sleeper", "1")
    for n in range(400):
        store.mark(
            "account:1",
            league,
            team_id="2",
            label="Team B " * 20,
            gives=(f"a{n}",),
            gets=(f"b{n}",),
            week=9,
            yours=1.5,
            theirs=-0.5,
            status=Status.OFFERED,
        )
    store.close()
    path = folder / OFFERS_FILE
    data = bytearray(path.read_bytes())
    assert len(data) > 4096 * 6
    data[4096 * 3 : 4096 * 3 + 4096] = b"\xff" * 4096
    path.write_bytes(bytes(data))
    with _offer_client(folder) as api:
        assert api.get("/healthz").json()["data"] == "damaged"
    assert _count_aside(folder, OFFERS_FILE) == 1


def test_the_accounts_files_id_lasts_until_the_file_is_replaced(tmp_path: Path) -> None:
    """What the PC's copy will read to tell a rebuilt server from a deleted account."""
    settings = Settings(
        environment="test",
        accounts_db=tmp_path / ACCOUNTS_FILE,
        captures_dir=tmp_path / "captures",
        admin_token=SecretStr("x" * 44),
    )

    def listed() -> str:
        with TestClient(create_app(settings)) as api:
            answer = api.get(
                "/api/v1/admin/espn-numbers", headers={"Authorization": f"Bearer {'x' * 44}"}
            )
            assert answer.status_code == 200, answer.text
            found = answer.json()["accountsFile"]
        assert re.fullmatch(r"[0-9a-f]{32}", found)
        return str(found)

    first = listed()
    assert listed() == first  # a restart
    (tmp_path / ACCOUNTS_FILE).write_bytes(b"\x00junk" * 2000)  # damaged: moved aside
    second = listed()
    assert second != first
    for path in tmp_path.glob(ACCOUNTS_FILE + "*"):  # lost
        path.unlink()
    assert listed() not in (first, second)


def test_an_accounts_file_from_before_gets_an_id(tmp_path: Path) -> None:
    with AccountStore(tmp_path / ACCOUNTS_FILE) as store:
        store.create("jake")
    db = sqlite3.connect(tmp_path / ACCOUNTS_FILE)
    db.execute("DROP TABLE file_id")
    db.commit()
    db.close()
    with AccountStore(tmp_path / ACCOUNTS_FILE) as store:
        made = store.file_id
        assert [a.name for a in store.accounts()] == ["jake"]
    with AccountStore(tmp_path / ACCOUNTS_FILE) as again:
        assert again.file_id == made


def test_numbers_go_on_above_files_put_back_on_a_new_server(tmp_path: Path) -> None:
    """A lost disk: the server starts empty, the saved files come back, then it restarts."""
    settings = Settings(
        environment="test",
        accounts_db=tmp_path / ACCOUNTS_FILE,
        admin_token=SecretStr("x" * 44),
    )
    with TestClient(create_app(settings)) as api:
        assert api.get("/healthz").json()["accounts"] == "none"
    for account in ("1", "2"):
        (tmp_path / "espn-numbers" / account / "2026").mkdir(parents=True)
    with TestClient(create_app(settings)) as api:
        made = api.post(
            "/api/v1/admin/accounts",
            json={"name": "jake"},
            headers={"Authorization": f"Bearer {'x' * 44}"},
        )
        assert made.status_code in (200, 201), made.text
        assert [a.id for a in api.app.state.accounts.accounts()] == [3]  # type: ignore[attr-defined]
