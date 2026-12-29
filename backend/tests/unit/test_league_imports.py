"""Imported league drafts: kept per account without names or ids, listed and deleted by
their owner, exported and deleted by the operator."""

from __future__ import annotations

import asyncio
import base64
import json
import sqlite3
import zlib
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.accounts import AccountStore
from ontheclock.adapters.espn.history import EspnPastSeason, past_season_draft
from ontheclock.api.admin import export_imports
from ontheclock.api.imports import keep_history
from ontheclock.api.share import NOT_SAVED
from ontheclock.config import Settings
from ontheclock.imports import (
    IMPORTS_FILE,
    MAX_LEAGUES,
    MAX_SEASONS_PER_LEAGUE,
    RETENTION,
    SCHEMA_VERSION,
    ImportLimitError,
    ImportsClosedError,
    ImportStore,
)
from ontheclock.main import create_app
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.privacy import ExclusionList
from ontheclock.sealing import DataKey, SealError, is_sealed
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import espn_past_season, owner_key
from tests.unit.test_accounts import ADMIN, admin_headers
from tests.unit.test_api_espn import FEEDS, start_body

LEAGUE = "424242"
IMPORTS = "/api/v1/imports"
ADMIN_IMPORTS = "/api/v1/admin/imports"


def draft(season: str = "2026") -> CorpusDraft:
    return past_season_draft(
        EspnPastSeason.model_validate(espn_past_season(season)), None, league_id=LEAGUE
    )


@pytest.fixture
def store(tmp_path: Path) -> Iterator[ImportStore]:
    with ImportStore(tmp_path / IMPORTS_FILE) as opened:
        yield opened


# ------------------------------------------------------------------- the store


def test_a_kept_draft_has_no_ids_or_owner_keys(store: ImportStore, tmp_path: Path) -> None:
    assert store.add("1", "espn", LEAGUE, [draft()]) == 1
    with closing(sqlite3.connect(tmp_path / IMPORTS_FILE)) as db:
        raw = db.execute("SELECT * FROM imports").fetchall()
    text = repr(raw)
    assert LEAGUE not in text
    assert all(owner_key(team) not in text for team in range(1, 13))
    (kept,) = store.export()
    assert kept.league_hash == store.league_of("espn", LEAGUE)
    assert kept.draft_hash != f"espn-{LEAGUE}-2026"
    managers = list(kept.team_managers.values())
    assert len(set(managers)) == 10
    assert all(m is not None and len(m) == 16 for m in managers)
    # Everything else is the draft as it was.
    assert kept.picks == draft().picks
    assert (kept.season, kept.ppr, kept.teams) == ("2026", 1.0, 10)


def test_the_same_manager_hashes_the_same_in_every_season(store: ImportStore) -> None:
    store.add("1", "espn", LEAGUE, [draft("2025"), draft("2026")])
    first, second = store.export()
    assert first.team_managers == second.team_managers
    assert first.draft_hash != second.draft_hash


def test_hashes_depend_on_the_servers_own_secret(tmp_path: Path) -> None:
    def league(folder: str) -> str:
        with ImportStore(tmp_path / folder / IMPORTS_FILE) as opened:
            return opened.league_of("espn", LEAGUE)

    assert league("a") != league("b")
    assert league("a") == league("a")
    assert (tmp_path / "a" / "import_salt").stat().st_mode & 0o077 == 0


def test_people_who_asked_not_to_be_profiled_are_kept_as_unknown(store: ImportStore) -> None:
    store.add("1", "espn", LEAGUE, [draft()], excluded=frozenset({owner_key(5)}))
    (kept,) = store.export()
    assert sum(m is None for m in kept.team_managers.values()) == 1


def test_a_season_imported_again_replaces_the_old_copy(store: ImportStore) -> None:
    store.add("1", "espn", LEAGUE, [draft()])
    store.add("1", "espn", LEAGUE, [draft()])
    assert len(store) == 1


def test_only_the_newest_seasons_are_kept(store: ImportStore) -> None:
    seasons = [str(2000 + n) for n in range(MAX_SEASONS_PER_LEAGUE + 2)]
    store.add("1", "espn", LEAGUE, [draft(s) for s in seasons[:3]])
    store.add("1", "espn", LEAGUE, [draft(s) for s in seasons[3:]])
    (league,) = store.leagues("1")
    assert league.seasons == tuple(reversed(seasons))[:MAX_SEASONS_PER_LEAGUE]


def test_one_import_of_too_many_seasons_keeps_the_newest(store: ImportStore) -> None:
    seasons = [str(2000 + n) for n in range(MAX_SEASONS_PER_LEAGUE + 2)]
    assert store.add("1", "espn", LEAGUE, [draft(s) for s in seasons]) == MAX_SEASONS_PER_LEAGUE
    (league,) = store.leagues("1")
    assert league.seasons == tuple(reversed(seasons))[:MAX_SEASONS_PER_LEAGUE]


def test_retention_is_the_three_years_the_privacy_notice_promises() -> None:
    """The privacy notice and docs/SECURITY.md both say three years: a change here
    must change them too."""
    assert timedelta(days=3 * 365) == RETENTION


def test_an_account_may_keep_only_so_many_leagues(store: ImportStore) -> None:
    for n in range(MAX_LEAGUES):
        store.add("1", "espn", str(n), [draft()])
    with pytest.raises(ImportLimitError):
        store.add("1", "espn", "999", [draft()])
    store.add("1", "espn", "0", [draft("2025")])  # a league it has: fine
    store.add("2", "espn", "999", [draft()])  # another account: fine


def test_two_accounts_importing_one_league_give_it_once(store: ImportStore) -> None:
    store.add("1", "espn", LEAGUE, [draft()])
    store.add("2", "espn", LEAGUE, [draft()])
    assert len(store) == 2
    assert len(list(store.export())) == 1
    assert [lg.seasons for lg in store.leagues("2")] == [("2026",)]
    assert store.leagues("3") == []


def test_deleting(store: ImportStore) -> None:
    league = store.league_of("espn", LEAGUE)
    for account in ("1", "2"):
        store.add(account, "espn", LEAGUE, [draft()])
        store.add(account, "espn", "777", [draft()])
    assert store.delete("1", league) == 1
    assert store.delete("1", league) == 0
    assert [lg.league for lg in store.leagues("2")] == sorted(
        [league, store.league_of("espn", "777")]
    )
    assert store.delete_league(league) == 1  # account 2's copy
    assert store.delete_account("2") == 1
    assert store.delete_account("1") == 1
    assert len(store) == 0


def test_the_words_agreed_to_are_kept_with_a_league_and_go_with_it(
    store: ImportStore,
) -> None:
    league = store.league_of("espn", LEAGUE)
    store.add("a", "espn", LEAGUE, [], wording=2)
    assert store.wording("a", league) == 0  # nothing saved, nothing agreed to
    for account in ("a", "b", "c"):
        store.add(account, "espn", LEAGUE, [draft()], wording=2)
    store.add("a", "espn", LEAGUE, [draft("2025")])  # an older extension shares again
    assert (store.wording("a", league), store.seasons("a", league)) == (2, ("2026", "2025"))

    store.delete("a", league)
    store.delete_account("b")
    assert (store.wording("a", league), store.wording("b", league)) == (0, 0)
    store.delete_league(league)
    assert store.wording("c", league) == 0
    store.add("c", "espn", LEAGUE, [draft()])
    assert store.wording("c", league) == 0  # a later share starts afresh


def test_newer_words_replace_what_was_shared_under_older_ones(store: ImportStore) -> None:
    league = store.league_of("espn", LEAGUE)
    store.add("a", "espn", LEAGUE, [draft("2024"), draft("2025")])
    store.add("a", "espn", LEAGUE, [draft("2026")], only_existing=True)  # a refresh
    assert store.wording("a", league) == 0  # a refresh never raises the words
    store.add("a", "espn", LEAGUE, [draft("2026"), draft("2025")], wording=2)
    assert (store.wording("a", league), store.seasons("a", league)) == (2, ("2026", "2025"))


def test_a_share_that_fails_keeps_what_was_held(tmp_path: Path) -> None:
    with ImportStore(tmp_path / IMPORTS_FILE, salt=b"s" * 32) as small:
        small.add("a", "espn", LEAGUE, [draft("2024")])
        small.max_account_bytes = 1
        with pytest.raises(ImportLimitError):
            small.add("a", "espn", LEAGUE, [draft("2025"), draft("2026")], wording=2)
        league = small.league_of("espn", LEAGUE)
        assert (small.wording("a", league), small.seasons("a", league)) == (0, ("2024",))


def test_the_words_go_when_the_drafts_expire(store: ImportStore) -> None:
    store.add("a", "espn", LEAGUE, [draft()], wording=2)
    store.expire(datetime.now(UTC) + RETENTION + timedelta(days=1))
    assert store.wording("a", store.league_of("espn", LEAGUE)) == 0


def test_nothing_to_keep_writes_nothing(store: ImportStore) -> None:
    assert store.add("1", "espn", LEAGUE, []) == 0
    assert store.leagues("1") == []


def age(path: Path, season: str, by: timedelta) -> None:
    """Make ``season``'s rows look imported ``by`` ago."""
    when = (datetime.now(UTC) - by).isoformat()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE imports SET added_at = ? WHERE season = ?", (when, season))


def test_seasons_untouched_past_the_retention_limit_are_deleted(tmp_path: Path) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path) as store:
        store.add("1", "espn", LEAGUE, [draft("2023"), draft("2024"), draft("2026")])
        age(path, "2023", RETENTION + timedelta(days=1))
        age(path, "2024", RETENTION - timedelta(days=1))
        assert [lg.seasons for lg in store.leagues("1")] == [("2026", "2024")]
        assert len(store) == 2
        # A season imported again starts its clock over.
        age(path, "2024", RETENTION + timedelta(days=1))
        store.add("1", "espn", LEAGUE, [draft("2024")])
        assert len(store) == 2
        # An old but not yet expired season imported again lives a full term more.
        age(path, "2026", RETENTION - timedelta(days=1))
        store.add("1", "espn", LEAGUE, [draft("2026")])
        assert store.expire(datetime.now(UTC) + timedelta(days=2)) == 0
        assert len(store) == 2
        assert store.expire(datetime.now(UTC) + RETENTION + timedelta(days=1)) == 2
        assert len(store) == 0


def test_expired_seasons_go_at_open_and_from_a_store_open_only_to_delete(
    tmp_path: Path,
) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path) as store:
        store.add("1", "espn", LEAGUE, [draft("2024"), draft("2026")])
        store.add("2", "espn", LEAGUE, [draft("2026")])
    age(path, "2024", RETENTION + timedelta(days=1))
    with ImportStore.for_deletion(path) as closed:
        assert len(closed) == 2  # gone at open, with neither key nor salt
    age(path, "2026", RETENTION + timedelta(days=1))
    with ImportStore(path) as store:
        assert len(store) == 0
        assert store.leagues("1") == []
        assert list(store.export()) == []


def test_a_newer_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / IMPORTS_FILE
    with closing(sqlite3.connect(path)) as db:
        db.execute(f"PRAGMA user_version={SCHEMA_VERSION + 1}")
    with pytest.raises(RuntimeError, match="newer"):
        ImportStore(path)


# --------------------------------------------------------------------- the API


def imports_api(tmp_path: Path, **settings: object) -> TestClient:
    values: dict[str, object] = {
        "environment": "test",
        "api_requests_per_minute": 100_000,
        "accounts_db": tmp_path / "accounts.sqlite3",
        "admin_token": ADMIN,
        "profile_exclusions_file": tmp_path / "ex",
        "profile_salt_file": tmp_path / "salt",
        **settings,
    }
    return TestClient(create_app(Settings(**values)))  # type: ignore[arg-type]


def new_account(api: TestClient, name: str = "caleb") -> dict[str, str]:
    made = api.post("/api/v1/admin/accounts", json={"name": name}, headers=admin_headers())
    assert made.status_code == 201, made.text
    return {"Authorization": f"Bearer {made.json()['key']}"}


def share(api: TestClient, headers: dict[str, str], **body: Any) -> Any:
    """Press "Share past drafts" on the league's ESPN page."""
    sent: dict[str, Any] = {
        "season": 2026,
        "seasons": [espn_past_season("2026"), espn_past_season("2025")],
        **body,
    }
    return api.post(f"/api/v1/espn/leagues/{LEAGUE}/share", json=sent, headers=headers)


def feed_with_history(api: TestClient, headers: dict[str, str], **body: Any) -> None:
    sent = start_body(owner_keys=True)
    sent["history"] = [espn_past_season("2026"), espn_past_season("2025")]
    sent.update(body)
    started = api.post(FEEDS, json=sent, headers=headers)
    assert started.status_code == 201, started.text


def start_with_history(api: TestClient, headers: dict[str, str], **body: Any) -> None:
    """A league shared (when this server takes shares), then drafted in."""
    share(api, headers)
    feed_with_history(api, headers, **body)


def test_an_accounts_feed_keeps_its_leagues_past_drafts(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        start_with_history(api, caleb)
        listed = api.get(IMPORTS, headers=caleb)
        assert listed.status_code == 200, listed.text
        (league,) = listed.json()
        assert (league["platform"], league["seasons"]) == ("espn", ["2026", "2025"])
        assert LEAGUE not in listed.text
        # Another account sees none of it.
        assert api.get(IMPORTS, headers=new_account(api, "friend")).json() == []
        # The operator's export: corpus lines, no league id, no owner keys.
        exported = api.get(ADMIN_IMPORTS, headers=admin_headers())
        assert exported.status_code == 200
        assert exported.headers["content-type"].startswith("application/x-ndjson")
        lines = [CorpusDraft.model_validate_json(x) for x in exported.text.splitlines()]
        assert [d.season for d in lines] == ["2025", "2026"]
        assert LEAGUE not in exported.text
        assert owner_key(5) not in exported.text
        # The owner deletes it.
        assert api.delete(f"{IMPORTS}/{league['league']}", headers=caleb).status_code == 204
        assert api.delete(f"{IMPORTS}/{league['league']}", headers=caleb).status_code == 404
        assert api.get(IMPORTS, headers=caleb).json() == []


@pytest.mark.parametrize(("sent", "kept"), [({}, 0), ({"wording": 2}, 2)])
def test_a_share_records_which_words_were_agreed_to(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, sent: dict[str, int], kept: int
) -> None:
    with imports_api(tmp_path) as api:
        headers = new_account(api)
        assert share(api, headers, **sent).json()["shared"] is True
        store: ImportStore = api.app.state.imports  # type: ignore[attr-defined]
        (account,) = {row[0] for row in store._db.execute("SELECT account FROM imports")}
        assert store.wording(account, store.league_of("espn", LEAGUE)) == kept


def test_the_operator_deletes_a_league_for_everyone_by_its_id(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with imports_api(tmp_path) as api:
        caleb, friend = new_account(api), new_account(api, "friend")
        start_with_history(api, caleb)
        start_with_history(api, friend)
        gone = api.post(
            f"{ADMIN_IMPORTS}/delete",
            json={"platform": "espn", "leagueId": LEAGUE},
            headers=admin_headers(),
        )
        assert gone.status_code == 200, gone.text
        assert gone.json()["deleted"] == 4
        assert api.get(ADMIN_IMPORTS, headers=admin_headers()).text == ""
        # Accounts can't use the operator's routes.
        assert api.get(ADMIN_IMPORTS, headers=caleb).status_code == 401


def test_deleting_an_account_deletes_its_imports(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with imports_api(tmp_path) as api:
        start_with_history(api, new_account(api))
        assert api.get(ADMIN_IMPORTS, headers=admin_headers()).text
        gone = api.delete("/api/v1/admin/accounts/caleb", headers=admin_headers())
        assert gone.status_code == 204
        assert api.get(ADMIN_IMPORTS, headers=admin_headers()).text == ""


def test_a_person_sees_and_deletes_their_imports_with_their_account(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    label = "Past league drafts your extension sent, without names or ids"
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        start_with_history(api, caleb)
        page = api.get("/api/v1/account", headers=caleb)
        assert page.status_code == 200, page.text
        assert {"what": label, "count": 2} in page.json()["kept"]
        gone = api.request("DELETE", "/api/v1/account", json={"confirm": "caleb"}, headers=caleb)
        assert gone.status_code == 200, gone.text
        assert {"what": label, "count": 2} in gone.json()["removed"]
        assert api.get(ADMIN_IMPORTS, headers=admin_headers()).text == ""


def test_drafts_kept_while_an_account_is_deleted_are_deleted_too(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with imports_api(tmp_path) as api:
        new_account(api)
        accounts = api.app.state.accounts  # type: ignore[attr-defined]
        imports: ImportStore = api.app.state.imports  # type: ignore[attr-defined]
        account_id = str(accounts.get("caleb").id)
        delete = accounts.delete

        def delete_while_a_feed_starts(name: str) -> None:
            # A feed start by the account lands while it is being deleted.
            imports.add(account_id, "espn", LEAGUE, [draft()])
            delete(name)

        monkeypatch.setattr(accounts, "delete", delete_while_a_feed_starts)
        gone = api.delete("/api/v1/admin/accounts/caleb", headers=admin_headers())
        assert gone.status_code == 204
        assert len(imports) == 0


def test_excluded_managers_are_stored_as_unknown(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    exclusions = ExclusionList.load(tmp_path / "ex", salt_file=tmp_path / "salt")
    exclusions.add(owner_key(5))
    exclusions.save(tmp_path / "ex")
    with imports_api(tmp_path) as api:
        start_with_history(api, new_account(api))
        lines = api.get(ADMIN_IMPORTS, headers=admin_headers()).text.splitlines()
    for line in lines:
        managers = json.loads(line)["team_managers"].values()
        assert sum(m is None for m in managers) == 1


@pytest.mark.parametrize(
    "settings", [{"profile_exclusions_file": None}, {"accounts_db": None, "api_token": "t" * 40}]
)
def test_nothing_is_kept_without_an_exclusion_list_or_an_account(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, settings: dict[str, object]
) -> None:
    with imports_api(tmp_path, **settings) as api:
        headers = (
            {"Authorization": "Bearer " + "t" * 40}
            if settings.get("api_token")
            else new_account(api)
        )
        start_with_history(api, headers)
        store: ImportStore | None = api.app.state.imports  # type: ignore[attr-defined]
        assert store is None or len(store) == 0
        assert api.get(IMPORTS, headers=headers).status_code == (404 if store is None else 200)


def test_a_store_that_fails_does_not_stop_the_draft(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object, **__: object) -> int:
        raise sqlite3.OperationalError("disk I/O error")

    with imports_api(tmp_path) as api:
        monkeypatch.setattr(api.app.state.imports, "add", broken)  # type: ignore[attr-defined]
        start_with_history(api, new_account(api))  # 201 all the same


def test_a_league_to_delete_is_named_by_its_hash(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        assert api.delete(f"{IMPORTS}/{LEAGUE}", headers=caleb).status_code == 422


# ------------------------------------------------------- encryption at rest (H1)

DATA_KEY = "made-up-data-key-0123456789-abcdefghijklmnop"
SALT = "ab" * 32


def raw_drafts(path: Path) -> list[str]:
    with closing(sqlite3.connect(path)) as db:
        return [row[0] for row in db.execute("SELECT draft FROM imports")]


def test_with_a_key_drafts_are_sealed_on_disk(tmp_path: Path) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path, key=DataKey(DATA_KEY), salt=bytes.fromhex(SALT)) as store:
        store.add("1", "espn", LEAGUE, [draft("2026"), draft("2025")])
        assert [d.season for d in store.export()] == ["2025", "2026"]
        (listed,) = store.leagues("1")
        assert (listed.platform, listed.seasons) == ("espn", ("2026", "2025"))
    stored = raw_drafts(path)
    assert len(stored) == 2
    assert all(is_sealed(text) for text in stored)
    # Quoted keys: quotes can't occur in base64, bare words can by chance.
    assert all('"espn"' not in text and '"picks"' not in text for text in stored)
    # The salt came from the settings: no salt file was written beside the store.
    assert not (tmp_path / "import_salt").exists()


def test_a_draft_is_kept_packed_and_comes_back_exactly(tmp_path: Path) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path, salt=bytes.fromhex(SALT)) as store:
        store.add("1", "espn", LEAGUE, [draft()])
        (kept,) = store.export()
    (stored,) = raw_drafts(path)
    plain = kept.model_dump_json()
    assert len(stored) * 3 < len(plain)
    assert stored.isascii()
    assert json.loads(stored)["platform"] == "espn"  # what an earlier version lists by
    assert kept.picks == draft().picks
    unchanged = {"draft_hash", "league_hash", "team_managers"}
    assert kept.model_dump(exclude=unchanged) == draft().model_dump(exclude=unchanged)


@pytest.mark.parametrize("key", [None, DataKey(DATA_KEY)])
def test_a_draft_an_earlier_version_kept_unpacked_is_read_as_before(
    tmp_path: Path, key: DataKey | None
) -> None:
    path = tmp_path / IMPORTS_FILE
    salt = bytes.fromhex(SALT)
    with ImportStore(path, salt=salt, key=key) as store:
        store.add("1", "espn", LEAGUE, [draft("2025"), draft("2026")])
        before = list(store.export())
        with closing(sqlite3.connect(path)) as db, db:  # 2025 as it was written before
            old = before[0].model_dump_json()
            (who, league) = db.execute("SELECT account, league FROM imports").fetchone()
            sealed = old if key is None else key.seal(old, store._context(who, league, "2025"))
            db.execute("UPDATE imports SET draft = ? WHERE season = '2025'", (sealed,))
        assert list(store.export()) == before
        (listed,) = store.leagues("1")
        assert (listed.platform, listed.seasons) == ("espn", ("2026", "2025"))


@pytest.mark.parametrize(
    "damaged",
    [
        '{"packed":"~~~~","platform":"espn"}',
        '{"packed":5,"platform":"espn"}',
        '{"packed":"","platform":"espn"}',
    ],
)
def test_a_packed_draft_that_cannot_be_unpacked_is_left_out(tmp_path: Path, damaged: str) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path, salt=bytes.fromhex(SALT)) as store:
        store.add("1", "espn", LEAGUE, [draft("2025"), draft("2026")])
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE imports SET draft = ? WHERE season = '2025'", (damaged,))
        assert [d.season for d in store.export()] == ["2026"]
        (listed,) = store.leagues("1")
        assert listed.platform == "espn"


def test_drafts_kept_before_the_key_was_set_are_sealed_at_the_next_open(tmp_path: Path) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path, salt=bytes.fromhex(SALT)) as store:
        store.add("1", "espn", LEAGUE, [draft()])
    assert not any(is_sealed(text) for text in raw_drafts(path))
    with ImportStore(path, key=DataKey(DATA_KEY), salt=bytes.fromhex(SALT)) as store:
        (kept,) = store.export()
        assert kept.season == "2026"
    assert all(is_sealed(text) for text in raw_drafts(path))


@pytest.mark.parametrize("key", [None, DATA_KEY + "-another"])
def test_a_wrong_or_missing_key_is_found_at_open(tmp_path: Path, key: str | None) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path, key=DataKey(DATA_KEY), salt=bytes.fromhex(SALT)) as store:
        store.add("1", "espn", LEAGUE, [draft()])
    with pytest.raises(SealError):
        ImportStore(path, key=None if key is None else DataKey(key), salt=bytes.fromhex(SALT))
    # Nothing was changed by the failed open.
    with ImportStore(path, key=DataKey(DATA_KEY), salt=bytes.fromhex(SALT)) as store:
        assert len(list(store.export())) == 1


def test_a_sealed_draft_moved_to_another_row_does_not_open(tmp_path: Path) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path, key=DataKey(DATA_KEY), salt=bytes.fromhex(SALT)) as store:
        store.add("1", "espn", LEAGUE, [draft("2026"), draft("2025")])
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "UPDATE imports SET draft = (SELECT draft FROM imports WHERE season = '2026') "
            "WHERE season = '2025'"
        )
    with pytest.raises(SealError):
        ImportStore(path, key=DataKey(DATA_KEY), salt=bytes.fromhex(SALT))


def test_deleting_needs_no_key(tmp_path: Path) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path, key=DataKey(DATA_KEY), salt=bytes.fromhex(SALT)) as store:
        store.add("1", "espn", LEAGUE, [draft()])
        league = store.league_of("espn", LEAGUE)
    with closing(sqlite3.connect(path)) as db, db:
        assert db.execute("DELETE FROM imports WHERE league = ?", (league,)).rowcount == 1


def production_api(tmp_path: Path, **settings: object) -> TestClient:
    return imports_api(
        tmp_path, environment="production", api_token="t" * 40, admin_token=ADMIN, **settings
    )


@pytest.mark.parametrize(
    "secrets",
    [{}, {"data_key": DATA_KEY}, {"import_salt": SALT}],
    ids=["neither", "no salt", "no key"],
)
def test_production_keeps_no_imports_without_the_key_and_salt(
    fake_sleeper: FakeSleeperAPI,
    tmp_path: Path,
    secrets: dict[str, str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    with production_api(tmp_path, **secrets) as api:
        assert api.app.state.imports is None  # type: ignore[attr-defined]
        caleb = new_account(api)
        start_with_history(api, caleb)
    assert not (tmp_path / IMPORTS_FILE).exists()
    assert "not kept" in caplog.text
    assert DATA_KEY not in caplog.text
    assert SALT not in caplog.text


def test_production_with_both_keeps_them_sealed(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with production_api(tmp_path, data_key=DATA_KEY, import_salt=SALT) as api:
        caleb = new_account(api)
        start_with_history(api, caleb)
        (league,) = api.get(IMPORTS, headers=caleb).json()
        assert league["seasons"] == ["2026", "2025"]
    stored = raw_drafts(tmp_path / IMPORTS_FILE)
    assert stored
    assert all(is_sealed(text) for text in stored)


def test_a_key_that_cant_open_the_store_keeps_the_server_running(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with production_api(tmp_path, data_key=DATA_KEY, import_salt=SALT) as api:
        start_with_history(api, new_account(api))
    with production_api(tmp_path, data_key=DATA_KEY + "-lost", import_salt=SALT) as api:
        # Open for deletion only: nothing is read or added.
        assert not api.app.state.imports.readable  # type: ignore[attr-defined]
        assert api.get("/healthz").status_code == 200
    assert "can't open" in caplog.text


@pytest.mark.parametrize(
    ("name", "value"),
    [("data_key", "short"), ("import_salt", "not hex"), ("import_salt", "ab")],
)
def test_bad_secrets_are_refused(name: str, value: str) -> None:
    with pytest.raises(ValueError, match=name.upper()):
        Settings(environment="test", **{name: value})  # type: ignore[arg-type]


# ------------------------------------- deleting while imports are off (review L1)


def test_a_store_open_only_to_delete(tmp_path: Path) -> None:
    path = tmp_path / IMPORTS_FILE
    with ImportStore(path, key=DataKey(DATA_KEY), salt=bytes.fromhex(SALT)) as store:
        store.add("1", "espn", LEAGUE, [draft()])
        store.add("2", "espn", LEAGUE, [draft()])
        store.add("2", "espn", "515151", [draft()])
        league = store.league_of("espn", LEAGUE)
    with ImportStore.for_deletion(path) as closed:
        assert not closed.readable
        assert not closed.can_hash
        for refused in (
            lambda: closed.add("1", "espn", LEAGUE, [draft()]),
            lambda: closed.leagues("1"),
            lambda: list(closed.export()),
            lambda: closed.league_of("espn", LEAGUE),
        ):
            with pytest.raises(ImportsClosedError):
                refused()
        assert closed.delete_account("1") == 1
        assert closed.delete("2", league) == 1
    assert not (tmp_path / "import_salt").exists()  # no salt made just to delete
    with ImportStore.for_deletion(path, salt=bytes.fromhex(SALT)) as closed:
        assert closed.delete_league(closed.league_of("espn", "515151")) == 1
    assert raw_drafts(path) == []


def test_an_account_is_deleted_with_its_drafts_while_imports_are_off(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with production_api(tmp_path, data_key=DATA_KEY, import_salt=SALT) as api:
        start_with_history(api, new_account(api, "caleb"))
        start_with_history(api, new_account(api, "jake"))
    assert len(raw_drafts(tmp_path / IMPORTS_FILE)) == 4
    with production_api(tmp_path, import_salt=SALT) as api:  # the key went missing
        listed = api.get(IMPORTS, headers=new_account(api, "friend"))
        assert listed.status_code == 503
        assert api.get(ADMIN_IMPORTS, headers=admin_headers()).status_code == 503
        gone = api.delete("/api/v1/admin/accounts/caleb", headers=admin_headers())
        assert gone.status_code == 204
        assert len(raw_drafts(tmp_path / IMPORTS_FILE)) == 2
        # With the salt, the operator can still delete a league for everyone.
        deleted = api.post(
            f"{ADMIN_IMPORTS}/delete",
            json={"platform": "espn", "leagueId": LEAGUE},
            headers=admin_headers(),
        )
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["deleted"] == 2
    assert raw_drafts(tmp_path / IMPORTS_FILE) == []


def test_naming_a_league_needs_the_salt(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with production_api(tmp_path, data_key=DATA_KEY, import_salt=SALT) as api:
        start_with_history(api, new_account(api))
    with production_api(tmp_path, data_key=DATA_KEY) as api:  # the salt went missing
        refused = api.post(
            f"{ADMIN_IMPORTS}/delete",
            json={"platform": "espn", "leagueId": LEAGUE},
            headers=admin_headers(),
        )
        assert refused.status_code == 503
        assert (
            api.delete("/api/v1/admin/accounts/caleb", headers=admin_headers()).status_code == 204
        )
    assert raw_drafts(tmp_path / IMPORTS_FILE) == []


def test_an_account_is_kept_when_its_drafts_cant_be_deleted(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with production_api(tmp_path, data_key=DATA_KEY, import_salt=SALT) as api:
        start_with_history(api, new_account(api))
    (tmp_path / IMPORTS_FILE).write_bytes(b"not a database, " * 512)  # damaged
    with production_api(tmp_path, import_salt=SALT) as api:  # and the key is missing
        assert api.app.state.imports is None  # type: ignore[attr-defined]
        refused = api.delete("/api/v1/admin/accounts/caleb", headers=admin_headers())
        assert refused.status_code == 503
        assert "the account was kept" in refused.json()["detail"]
        listed = api.get("/api/v1/admin/accounts", headers=admin_headers()).json()
        assert [a["name"] for a in listed] == ["caleb"]


def test_drafts_kept_by_a_feed_started_while_its_account_is_deleted_are_dropped(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #226: the feed was let in before DELETE, and its history lands after the
    delete's last drop. The write is undone and the feed ends."""
    from ontheclock.api import espn as espn_api

    real = espn_api.keep_history  # type: ignore[attr-defined]

    async def delete_first(request: Any, *args: Any) -> int:
        accounts = request.app.state.accounts
        account_id = request.state.caller.account.id
        await asyncio.to_thread(accounts.delete, "caleb")
        request.app.state.account_data.forget(account_id)  # the delete's last drop
        return await real(request, *args)  # then the late write

    monkeypatch.setattr(espn_api, "keep_history", delete_first)
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        sent = start_body(owner_keys=True)
        sent["history"] = [espn_past_season("2026")]
        started = api.post(FEEDS, json=sent, headers=caleb)
        assert started.status_code == 401
        imports = api.app.state.imports  # type: ignore[attr-defined]
        assert len(imports) == 0
        assert api.app.state.espn_feeds.of_client("account:1") == []  # type: ignore[attr-defined]


SHARE = f"/api/v1/espn/leagues/{LEAGUE}/share"


def test_nothing_is_kept_until_the_league_is_shared(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        feed_with_history(api, caleb)  # the draft room reads the past seasons anyway
        assert api.get(IMPORTS, headers=caleb).json() == []
        assert api.get(SHARE, headers=caleb).json() == {"shared": False, "seasons": [], "notes": []}


def test_sharing_saves_and_later_reads_refresh(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        shared = share(api, caleb, seasons=[espn_past_season("2025")])
        assert shared.status_code == 200, shared.text
        assert shared.json() == {"shared": True, "seasons": ["2025"], "notes": []}
        assert LEAGUE not in api.get(ADMIN_IMPORTS, headers=admin_headers()).text
        feed_with_history(api, caleb)
        assert api.get(SHARE, headers=caleb).json()["seasons"] == ["2026", "2025"]
        # Stopped: gone, and a later read brings nothing back.
        assert api.delete(SHARE, headers=caleb).status_code == 204
        feed_with_history(api, caleb)
        assert api.get(IMPORTS, headers=caleb).json() == []


def test_sharing_is_per_account(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with imports_api(tmp_path) as api:
        caleb, friend = new_account(api), new_account(api, "friend")
        assert share(api, caleb).status_code == 200
        feed_with_history(api, friend)
        assert api.get(IMPORTS, headers=friend).json() == []
        assert api.delete(SHARE, headers=friend).status_code == 204
        assert api.get(SHARE, headers=caleb).json()["shared"] is True


def test_a_share_with_no_finished_draft_saves_nothing(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    unfinished = espn_past_season("2026")
    unfinished["league"]["draftDetail"]["drafted"] = False
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        answer = share(api, caleb, seasons=[unfinished]).json()
        assert (answer["shared"], answer["seasons"]) == (False, [])
        assert answer["notes"] == ["2026: its draft was not finished"]


def test_sharing_says_why_it_cannot_save(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with imports_api(tmp_path, api_token="shared-token-for-tests") as api:
        nobody = share(api, {"Authorization": "Bearer shared-token-for-tests"})
        assert nobody.status_code == 409
        assert "account" in nobody.json()["detail"]
        assert share(api, {}).status_code == 401
    with imports_api(tmp_path / "bare", profile_exclusions_file=None) as api:
        refused = share(api, new_account(api))
        assert refused.status_code == 503
        assert "not to be profiled" in refused.json()["detail"]
    with production_api(tmp_path / "prod") as api:
        refused = share(api, new_account(api))
        assert refused.status_code == 503
        assert "ONTHECLOCK_DATA_KEY" in refused.json()["detail"]


def test_a_delete_during_a_read_is_not_undone(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The person presses Delete while a draft-room read is saving."""
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        assert share(api, caleb).status_code == 200
        real = ExclusionList.load

        def delete_then_load(*args: Any, **kwargs: Any) -> ExclusionList:
            # After the read has decided to save, before it writes.
            assert api.app.state.imports.delete_league(  # type: ignore[attr-defined]
                api.app.state.imports.league_of("espn", LEAGUE)  # type: ignore[attr-defined]
            )
            return real(*args, **kwargs)

        monkeypatch.setattr(ExclusionList, "load", delete_then_load)
        feed_with_history(api, caleb)
        assert api.get(IMPORTS, headers=caleb).json() == []


def test_a_refresh_writes_only_what_is_still_held(store: ImportStore) -> None:
    assert store.add("1", "espn", LEAGUE, [draft()], only_existing=True) == 0
    assert len(store) == 0
    store.add("1", "espn", LEAGUE, [draft()])
    assert store.add("1", "espn", LEAGUE, [draft("2025")], only_existing=True) == 1
    assert len(store) == 2


def test_a_read_says_how_many_seasons_it_refreshed(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept: list[int] = []
    real = keep_history

    async def counted(*args: Any) -> int:
        kept.append(await real(*args))
        return kept[-1]

    monkeypatch.setattr("ontheclock.api.espn.keep_history", counted)
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        feed_with_history(api, caleb)  # not shared
        share(api, caleb)
        feed_with_history(api, caleb)  # refreshed
        feed_with_history(api, caleb, history=[])  # nothing brought

        def broken(*_: Any, **__: Any) -> int:
            raise OSError("disk full")

        monkeypatch.setattr(ImportStore, "add", broken)
        feed_with_history(api, caleb)  # the draft still starts
    assert kept == [0, 2, 0, 0]


def test_a_shared_season_is_the_pages_own_or_earlier(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        # The page's season, just drafted, counts.
        assert share(api, caleb, season=2026, seasons=[espn_past_season("2026")]).json()["shared"]
        for season in (1999, 2101):
            assert share(api, caleb, season=season).status_code == 422
        too_big = api.post(SHARE, content=b" " * 2_000_001, headers=caleb)
        assert too_big.status_code == 413


def test_sharing_without_a_player_list_still_saves(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        api.app.state.sleeper_players = None  # type: ignore[attr-defined]
        assert share(api, caleb).json()["shared"] is True


def test_sharing_past_the_league_limit_is_refused(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ontheclock.imports.MAX_LEAGUES", 0)
    with imports_api(tmp_path) as api:
        refused = share(api, new_account(api))
        assert refused.status_code == 409
        assert "imported leagues" in refused.json()["detail"]


def test_a_share_that_cannot_be_saved_logs_no_league_data(
    fake_sleeper: FakeSleeperAPI,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken(*_: Any, **__: Any) -> int:
        raise OSError(f"disk full writing {LEAGUE} {owner_key(5)}")

    monkeypatch.setattr(ImportStore, "add", broken)
    with imports_api(tmp_path) as api:
        refused = share(api, new_account(api))
    assert refused.status_code == 503
    assert refused.json()["detail"] == NOT_SAVED
    assert "OSError" in caplog.text
    assert owner_key(5) not in caplog.text


def test_an_account_deleted_mid_share_keeps_nothing(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        state: Any = api.app.state  # type: ignore[attr-defined]
        account_id = state.accounts.get("caleb").id
        real = ImportStore.add

        def delete_then_add(*args: Any, **kwargs: Any) -> int:
            state.accounts.delete("caleb")
            state.account_data.forget(account_id)  # the delete's last drop
            return real(*args, **kwargs)

        monkeypatch.setattr(ImportStore, "add", delete_then_add)
        assert share(api, caleb).status_code == 401
        assert len(state.imports) == 0


def test_stopping_needs_the_salt(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with imports_api(tmp_path) as api:
        caleb = new_account(api)
        api.app.state.imports = None  # type: ignore[attr-defined]
        refused = api.delete(SHARE, headers=caleb)
        assert refused.status_code == 503
        assert "account page" in refused.json()["detail"]


def _add_a_field(path: Path, store: ImportStore, key: DataKey, season: str) -> None:
    """What a newer version's field looks like to this one (#1295)."""
    db = sqlite3.connect(path)
    query = "SELECT id, account, league, season, draft FROM imports WHERE season = ?"
    for row, who, league, year, stored in db.execute(query, (season,)).fetchall():
        context = store._context(who, league, year)
        kept = json.loads(key.open(stored, context))
        body = json.loads(zlib.decompress(base64.b85decode(kept["packed"])))
        body["picks"][0]["weather"] = "rain"
        kept["packed"] = base64.b85encode(zlib.compress(json.dumps(body).encode())).decode()
        sealed = key.seal(json.dumps(kept, separators=(",", ":")), context)
        db.execute("UPDATE imports SET draft = ? WHERE id = ?", (sealed, row))
    db.commit()
    db.close()


def _stored(path: Path) -> list[str]:
    db = sqlite3.connect(path)
    rows = [str(r[0]) for r in db.execute("SELECT draft FROM imports ORDER BY id")]
    db.close()
    return rows


def test_a_draft_from_a_newer_version_is_skipped_and_kept(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "imports.sqlite3"
    key, salt = DataKey("k" * 48), bytes.fromhex("ab" * 16)
    with ImportStore(path, salt=salt, key=key) as store:
        store.add("account:1", "sleeper", "123456789012345678", [draft()])
        store.add("account:1", "espn", "4444", [draft(season="2024")])
    _add_a_field(path, store, key, "2024")
    before = _stored(path)

    with ImportStore(path, salt=salt, key=key) as store:  # the older server starts
        assert [d.season for d in store.export()] == [draft().season]
        listed = {entry.seasons: entry for entry in store.leagues("account:1")}
        assert set(listed) == {(draft().season,), ("2024",)}
        newer = listed[("2024",)]
        assert newer.platform == draft().platform  # read though the draft can't be
        assert _stored(path) == before  # still there, byte for byte
        assert "1 stored drafts can't be read" in caplog.text
        assert "account:1" not in caplog.text
        assert newer.league not in caplog.text
        assert store.delete("account:1", newer.league) == 1
        assert [entry.seasons for entry in store.leagues("account:1")] == [(draft().season,)]


def test_a_draft_from_a_newer_version_does_not_stop_the_server(tmp_path: Path) -> None:
    path = tmp_path / "imports.sqlite3"
    key, salt = DataKey("k" * 48), "ab" * 16
    with AccountStore(tmp_path / "accounts.sqlite3") as accounts:
        account, _ = accounts.create("jake")
    with ImportStore(path, salt=bytes.fromhex(salt), key=key) as store:
        store.add(f"account:{account.id}", "sleeper", "123456789012345678", [draft()])
    _add_a_field(path, store, key, draft().season)
    app = create_app(
        Settings(
            environment="test",
            accounts_db=tmp_path / "accounts.sqlite3",
            data_key=SecretStr("k" * 48),
            import_salt=SecretStr(salt),
        )
    )
    with TestClient(app) as api:
        health = api.get("/healthz").json()
    assert health["status"] == "ok"
    assert health["data"] == "ok"  # not moved aside as damaged


def test_the_export_is_sent_in_pieces(store: ImportStore) -> None:
    store.add("1", "espn", LEAGUE, [draft("2025"), draft("2026")])
    answer = export_imports(store)
    assert isinstance(answer, StreamingResponse)  # not one body holding every draft

    async def pieces() -> list[str]:
        return [str(piece) async for piece in answer.body_iterator]

    sent = asyncio.run(pieces())
    assert [CorpusDraft.model_validate_json(line).season for line in sent] == ["2025", "2026"]
