"""Imported league drafts: kept per account without names or ids, listed and deleted by
their owner, exported and deleted by the operator."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.history import EspnPastSeason, past_season_draft
from ontheclock.config import Settings
from ontheclock.imports import (
    IMPORTS_FILE,
    MAX_LEAGUES,
    MAX_SEASONS_PER_LEAGUE,
    SCHEMA_VERSION,
    ImportLimitError,
    ImportStore,
)
from ontheclock.main import create_app
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.privacy import ExclusionList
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


def test_nothing_to_keep_writes_nothing(store: ImportStore) -> None:
    assert store.add("1", "espn", LEAGUE, []) == 0
    assert store.leagues("1") == []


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


def start_with_history(api: TestClient, headers: dict[str, str], **body: Any) -> None:
    sent = start_body(owner_keys=True)
    sent["history"] = [espn_past_season("2026"), espn_past_season("2025")]
    sent.update(body)
    started = api.post(FEEDS, json=sent, headers=headers)
    assert started.status_code == 201, started.text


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
