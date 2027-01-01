"""Deleting accounts again after an older copy of the disk was put back (#1351).

A restored copy brings back every account deleted since it was taken. The numbers of the
deleted accounts are saved before the restore (``GET /api/v1/admin/deleted-accounts``)
and sent back after it (``POST .../repeat``).
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.account_data import caller_key
from ontheclock.accounts import AccountStore, DeletedNumbers, OtherAccountsFileError
from ontheclock.cli import main as cli_main
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.waivers.espn_store import EspnWaiverStore

ADMIN = "a" * 40
LIST = "/api/v1/admin/deleted-accounts"
REPEAT = f"{LIST}/repeat"
SERVER = "https://otc.example.com"
START = datetime(2026, 6, 1, 12, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        self.now += timedelta(minutes=1)
        return self.now


def _bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def _copy(path: Path, to: Path) -> None:
    """A copy of the accounts file with its log, as a copy of the disk holds it."""
    for suffix in ("", "-wal", "-shm"):
        source = path.with_name(path.name + suffix)
        target = to.with_name(to.name + suffix)
        target.unlink(missing_ok=True)
        if source.exists():
            shutil.copy2(source, target)


def _number(store: AccountStore, name: str) -> int:
    return store.get(name).id


# --------------------------------------------------------------------- the store


def test_a_file_without_deletions_lists_none(tmp_path: Path) -> None:
    with AccountStore(tmp_path / "a.sqlite3", now=Clock()) as store:
        assert store.deleted_numbers().numbers == []
        assert store.deleted_numbers().issued == 0
        store.create("jake")
        saved = store.deleted_numbers()
    assert (saved.numbers, saved.issued, saved.file_id) == ([], 1, store.file_id)


def test_the_list_holds_deleted_accounts_however_they_were_deleted(tmp_path: Path) -> None:
    with AccountStore(tmp_path / "a.sqlite3", now=Clock()) as store:
        for name in ("jake", "sam", "ann", "bo"):
            store.create(name)
        store.delete("sam")
        store.delete_own(_number(store, "bo"))
        saved = store.deleted_numbers()
    assert saved.numbers == [2, 4]
    assert saved.issued == 4
    assert saved.saved_at.tzinfo is not None


def test_numbers_another_accounts_file_gave_out_are_not_called_deleted(tmp_path: Path) -> None:
    # After a lost disk the new file starts above the old numbers: nobody here ever had
    # 1 to 7, so they are not this file's deleted accounts.
    with AccountStore(tmp_path / "a.sqlite3", first_number=7, now=Clock()) as store:
        store.create("jake")
        store.create("sam")
        store.delete("sam")
        assert store.deleted_numbers().numbers == [9]


def _restored(tmp_path: Path) -> tuple[Path, DeletedNumbers]:
    """An accounts file put back from a copy: jake, sam and ann were there at the copy;
    afterwards sam was deleted, and bo signed up and was deleted too."""
    path = tmp_path / "accounts.sqlite3"
    backup = tmp_path / "backup.sqlite3"
    clock = Clock()
    with AccountStore(path, now=clock) as store:
        for name in ("jake", "sam", "ann"):
            store.create(name)
    _copy(path, backup)
    with AccountStore(path, now=clock) as store:
        store.delete_own(_number(store, "sam"))
        store.create("bo")
        store.delete("bo")
        saved = store.deleted_numbers()
    assert saved.numbers == [2, 4]
    _copy(backup, path)
    return path, saved


def test_a_restored_copy_says_which_deleted_accounts_are_back(tmp_path: Path) -> None:
    path, saved = _restored(tmp_path)
    with AccountStore(path) as store:
        assert [a.name for a in store.accounts()] == ["jake", "sam", "ann"]
        assert store.restored_before(saved) == [2]
        # Asking changes nothing about the accounts, and can be asked again.
        assert store.restored_before(saved) == [2]
        assert [a.name for a in store.accounts()] == ["jake", "sam", "ann"]


def test_after_the_list_was_read_nobody_new_gets_a_number_the_newer_file_gave_out(
    tmp_path: Path,
) -> None:
    path, saved = _restored(tmp_path)
    with AccountStore(path) as store:
        store.restored_before(saved)
        new, _ = store.create("newcomer")
        assert new.id == 5  # not 4, which was bo's
        # 4 was never an account of this copy: it isn't one of its deleted accounts,
        # so nothing kept under that number is taken for a leftover.
        assert store.gone({4}) == []
    with AccountStore(path) as store:  # and it stays so after a restart
        assert store.create("another")[0].id == 6


def test_somebody_who_got_an_old_number_after_the_restore_is_never_on_the_list(
    tmp_path: Path,
) -> None:
    # The list wasn't sent at once: a newcomer signed up on the restored copy first and
    # got number 4, which the list names (bo's). They were made after the list was
    # saved, so they are not the deleted account.
    path, saved = _restored(tmp_path)
    later = Clock()
    later.now = saved.saved_at + timedelta(days=1)
    with AccountStore(path, now=later) as store:
        assert store.create("newcomer")[0].id == 4
        assert store.restored_before(saved) == [2]
        assert store.get("newcomer").id == 4


def test_an_account_made_in_the_same_minute_as_the_list_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "a.sqlite3"
    with AccountStore(path, now=lambda: START) as store:
        store.create("jake")
        saved = DeletedNumbers(file_id=store.file_id, issued=1, saved_at=START, numbers=[1])
        assert store.restored_before(saved) == []


def test_a_list_from_another_accounts_file_is_refused(tmp_path: Path) -> None:
    with AccountStore(tmp_path / "other.sqlite3", now=Clock()) as other:
        other.create("x")
        other.delete("x")
        saved = other.deleted_numbers()
    with AccountStore(tmp_path / "a.sqlite3") as store:
        store.create("jake")
        with pytest.raises(OtherAccountsFileError):
            store.restored_before(saved)
        # Refused before anything changed: the next number is still 2.
        assert store.create("sam")[0].id == 2


def test_a_list_older_than_the_file_lowers_nothing(tmp_path: Path) -> None:
    path = tmp_path / "a.sqlite3"
    with AccountStore(path, now=Clock()) as store:
        store.create("jake")
        store.delete("jake")
        saved = store.deleted_numbers()
        store.create("sam")
        store.create("ann")
        assert store.restored_before(saved) == []
        assert store.create("bo")[0].id == 4


# ----------------------------------------------------------------------- the API


@pytest.fixture
def restored(tmp_path: Path) -> tuple[Path, DeletedNumbers]:
    return _restored(tmp_path)


@pytest.fixture
def app(restored: tuple[Path, DeletedNumbers]) -> FastAPI:
    return create_app(
        Settings(environment="production", accounts_db=restored[0], admin_token=ADMIN)  # type: ignore[arg-type]
    )


@pytest.fixture
def api(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


def _body(saved: DeletedNumbers, **more: Any) -> dict[str, Any]:
    return {
        "fileId": saved.file_id,
        "issued": saved.issued,
        "savedAt": saved.saved_at.isoformat(),
        "numbers": saved.numbers,
        **more,
    }


def _keep_league(app: FastAPI, account_id: int) -> EspnWaiverStore:
    store = app.state.espn_waivers
    assert isinstance(store, EspnWaiverStore)
    advice: Any = object()  # the store never looks inside it
    store.put(caller_key(account_id), "111", 2026, advice, datetime.now(UTC))
    return store


def _names(api: TestClient) -> list[str]:
    return [row["name"] for row in api.get("/api/v1/admin/accounts", headers=_bearer(ADMIN)).json()]


def test_the_list_is_read_with_the_admin_token_only(api: TestClient) -> None:
    assert api.get(LIST).status_code in (401, 429)
    assert api.post(REPEAT, json={}).status_code in (401, 429)
    listed = api.get(LIST, headers=_bearer(ADMIN))
    assert listed.status_code == 200
    assert set(listed.json()) == {"fileId", "issued", "savedAt", "numbers"}


def test_what_the_list_route_gives_is_what_the_repeat_route_takes(tmp_path: Path) -> None:
    # Save from the newer file through the route, restore, send the saved body as it is.
    path = tmp_path / "accounts.sqlite3"
    backup = tmp_path / "backup.sqlite3"
    with AccountStore(path) as store:
        for name in ("jake", "sam", "ann"):
            store.create(name)
    _copy(path, backup)
    settings = Settings(environment="production", accounts_db=path, admin_token=ADMIN)  # type: ignore[arg-type]
    with TestClient(create_app(settings)) as before:
        before.delete("/api/v1/admin/accounts/ann", headers=_bearer(ADMIN))
        saved = before.get(LIST, headers=_bearer(ADMIN)).json()
    assert saved["numbers"] == [3]
    _copy(backup, path)
    with TestClient(create_app(settings)) as after:
        assert _names(after) == ["jake", "sam", "ann"]
        answer = after.post(
            REPEAT, json={**saved, "apply": True, "expect": [3]}, headers=_bearer(ADMIN)
        )
        assert answer.status_code == 200
        assert answer.json()["deleted"] == [3]
        assert _names(after) == ["jake", "sam"]


def test_without_apply_it_only_says_who_is_back(
    api: TestClient, restored: tuple[Path, DeletedNumbers]
) -> None:
    answer = api.post(REPEAT, json=_body(restored[1]), headers=_bearer(ADMIN))
    assert answer.status_code == 200
    assert answer.json() == {
        "applied": False, "restored": [2], "deleted": [], "kept": [], "most": 1
    }  # fmt: skip
    assert _names(api) == ["jake", "sam", "ann"]


def test_applying_deletes_the_account_and_what_is_kept_for_it_only(
    app: FastAPI, api: TestClient, restored: tuple[Path, DeletedNumbers]
) -> None:
    leagues = _keep_league(app, 2)
    _keep_league(app, 1)
    answer = api.post(
        REPEAT, json=_body(restored[1], apply=True, expect=[2]), headers=_bearer(ADMIN)
    )
    assert answer.json()["deleted"] == [2]
    assert answer.json()["kept"] == []
    assert _names(api) == ["jake", "ann"]
    assert leagues.leagues(caller_key(2)) == []
    assert leagues.leagues(caller_key(1)) != []
    # Sent again, there is nobody left to delete.
    again = api.post(REPEAT, json=_body(restored[1], apply=True, expect=[]), headers=_bearer(ADMIN))
    assert (again.json()["restored"], again.json()["deleted"]) == ([], [])
    assert _names(api) == ["jake", "ann"]


def test_the_deleted_accounts_key_stops_working(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    clock = Clock()
    with AccountStore(path, now=clock) as store:
        key = store.create("sam")[1]
        store.create("jake")
    _copy(path, tmp_path / "backup.sqlite3")
    with AccountStore(path, now=clock) as store:
        store.delete("sam")
        saved = store.deleted_numbers()
    _copy(tmp_path / "backup.sqlite3", path)
    settings = Settings(environment="production", accounts_db=path, admin_token=ADMIN)  # type: ignore[arg-type]
    with TestClient(create_app(settings)) as api:
        assert api.get("/api/v1/account", headers=_bearer(key)).status_code == 200
        api.post(REPEAT, json=_body(saved, apply=True, expect=[1]), headers=_bearer(ADMIN))
        assert api.get("/api/v1/account", headers=_bearer(key)).status_code == 401


def test_an_account_whose_data_cant_be_deleted_is_kept_and_named(
    app: FastAPI, api: TestClient, restored: tuple[Path, DeletedNumbers]
) -> None:
    broken = {"on": True}

    def flaky(_: int) -> int:
        if broken["on"]:
            raise RuntimeError("disk is gone")
        return 0

    app.state.account_data.register("flaky", "Something", count=lambda _: 0, forget=flaky)
    answer = api.post(
        REPEAT, json=_body(restored[1], apply=True, expect=[2]), headers=_bearer(ADMIN)
    )
    assert (answer.json()["deleted"], answer.json()["kept"]) == ([], [2])
    assert _names(api) == ["jake", "sam", "ann"]
    broken["on"] = False
    answer = api.post(
        REPEAT, json=_body(restored[1], apply=True, expect=[2]), headers=_bearer(ADMIN)
    )
    assert answer.json()["deleted"] == [2]


def test_a_list_from_another_file_deletes_nobody(
    api: TestClient, restored: tuple[Path, DeletedNumbers]
) -> None:
    body = _body(restored[1], apply=True, expect=[2]) | {"fileId": "f" * 32}
    answer = api.post(REPEAT, json=body, headers=_bearer(ADMIN))
    assert answer.status_code == 409
    assert "another accounts file" in answer.json()["detail"]
    assert _names(api) == ["jake", "sam", "ann"]


def test_apply_deletes_only_what_the_first_call_showed(
    api: TestClient, restored: tuple[Path, DeletedNumbers]
) -> None:
    saved = restored[1]
    # Without the shown accounts it isn't a request to delete at all.
    assert (
        api.post(REPEAT, json=_body(saved, apply=True), headers=_bearer(ADMIN)).status_code == 422
    )
    for shown in ([], [1], [1, 2], [2, 3]):
        answer = api.post(
            REPEAT, json=_body(saved, apply=True, expect=shown), headers=_bearer(ADMIN)
        )
        assert answer.status_code == 409, shown
        assert "changed since they were shown" in answer.json()["detail"]
    assert _names(api) == ["jake", "sam", "ann"]
    # Order and repeats in what was shown don't matter.
    longer = [*saved.numbers, 1]  # jake too: deleted in the newer file, back in this copy
    body = _body(saved, apply=True, expect=[2, 1, 2]) | {"numbers": longer}
    refused = api.post(REPEAT, json=body, headers=_bearer(ADMIN))
    assert refused.status_code == 409  # two of three at once: the next test's stop
    assert "more than the 1" in refused.json()["detail"]


def test_more_accounts_back_than_a_tenth_are_never_deleted_at_once(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    clock = Clock()
    with AccountStore(path, now=clock) as store:
        for n in range(30):
            store.create(f"p{n}")
    _copy(path, tmp_path / "backup.sqlite3")
    with AccountStore(path, now=clock) as store:
        for n in range(4):
            store.delete(f"p{n}")
        four = store.deleted_numbers()
    with AccountStore(path, now=clock) as store:
        store.create("back")  # so that three of the four alone can be shown below
    _copy(tmp_path / "backup.sqlite3", path)
    settings = Settings(environment="production", accounts_db=path, admin_token=ADMIN)  # type: ignore[arg-type]
    with TestClient(create_app(settings)) as api:
        shown = api.post(REPEAT, json=_body(four), headers=_bearer(ADMIN)).json()
        assert (shown["restored"], shown["most"]) == ([1, 2, 3, 4], 3)
        refused = api.post(
            REPEAT, json=_body(four, apply=True, expect=[1, 2, 3, 4]), headers=_bearer(ADMIN)
        )
        assert refused.status_code == 409
        assert "4 accounts are back, more than the 3" in refused.json()["detail"]
        assert len(_names(api)) == 30
        # Three of thirty is within the share.
        three = _body(four, apply=True, expect=[1, 2, 3]) | {"numbers": [1, 2, 3]}
        done = api.post(REPEAT, json=three, headers=_bearer(ADMIN))
        assert done.json()["deleted"] == [1, 2, 3]
        assert len(_names(api)) == 27


def test_a_list_dated_in_the_future_is_refused(
    api: TestClient, restored: tuple[Path, DeletedNumbers]
) -> None:
    # Dated ahead, every account would count as "made before the list".
    for ahead in (timedelta(minutes=10), timedelta(days=400)):
        when = (datetime.now(UTC) + ahead).isoformat()
        for apply in (False, True):
            body = _body(restored[1], apply=apply, expect=[2]) | {"savedAt": when}
            answer = api.post(REPEAT, json=body, headers=_bearer(ADMIN))
            assert answer.status_code == 422
            assert "future" in answer.json()["detail"]
    assert _names(api) == ["jake", "sam", "ann"]
    # A clock a minute ahead of the server's is still fine.
    near = (datetime.now(UTC) + timedelta(minutes=1)).isoformat()
    body = _body(restored[1]) | {"savedAt": near}
    assert api.post(REPEAT, json=body, headers=_bearer(ADMIN)).status_code == 200


@pytest.mark.parametrize(
    "change",
    [
        {"savedAt": "2026-06-01T12:00:00"},  # no time zone
        {"savedAt": "soon"},
        {"numbers": "all"},
        {"numbers": [1.5]},
        {"issued": -1},
        {"fileId": ""},
    ],
)
def test_a_list_that_isnt_one_is_refused(
    api: TestClient, restored: tuple[Path, DeletedNumbers], change: dict[str, Any]
) -> None:
    body = _body(restored[1], apply=True, expect=[2]) | change
    assert api.post(REPEAT, json=body, headers=_bearer(ADMIN)).status_code == 422
    assert _names(api) == ["jake", "sam", "ann"]


# ----------------------------------------------------------------------- the CLI


def _saved_json() -> dict[str, Any]:
    return {"fileId": "f" * 32, "issued": 4, "savedAt": START.isoformat(), "numbers": [2, 4]}


def test_the_cli_saves_the_list_and_never_overwrites_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ONTHECLOCK_ADMIN_TOKEN", ADMIN)
    out = tmp_path / "deleted.json"
    with respx.mock(assert_all_called=True) as mock:
        route = mock.get(f"{SERVER}{LIST}").mock(
            return_value=httpx.Response(200, json=_saved_json())
        )
        assert cli_main(["admin", "deletions", "save", "--out", str(out), "--server", SERVER]) == 0
        assert route.calls.last.request.headers["Authorization"] == f"Bearer {ADMIN}"
    assert json.loads(out.read_text(encoding="utf-8")) == _saved_json()
    assert "2 deleted accounts" in capsys.readouterr().out
    # A second save, after the restore, would replace the right list by the old one.
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(f"{SERVER}{LIST}").mock(return_value=httpx.Response(200, json={}))
        assert cli_main(["admin", "deletions", "save", "--out", str(out), "--server", SERVER]) == 1
        assert not route.called
    assert "not overwritten" in capsys.readouterr().err
    assert json.loads(out.read_text(encoding="utf-8")) == _saved_json()


def _answer(applied: bool, deleted: list[int], kept: list[int], most: int = 1) -> httpx.Response:
    return httpx.Response(
        200,
        json={"applied": applied, "restored": [2], "deleted": deleted, "kept": kept, "most": most},
    )


def test_the_cli_deletes_only_with_yes_and_only_what_it_showed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ONTHECLOCK_ADMIN_TOKEN", ADMIN)
    saved = tmp_path / "deleted.json"
    saved.write_text(json.dumps(_saved_json()), encoding="utf-8")
    look = ["admin", "deletions", "repeat", str(saved), "--server", SERVER]
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(f"{SERVER}{REPEAT}").mock(return_value=_answer(False, [], []))
        # --yes before anything was shown sends nothing.
        assert cli_main([*look, "--yes"]) == 1
        assert "without --yes first" in capsys.readouterr().err
        assert not route.called
        assert cli_main(look) == 0
        assert json.loads(route.calls.last.request.content) == {**_saved_json(), "apply": False}
        shown = capsys.readouterr().out
        assert "Nothing was deleted" in shown
        assert "--yes" in shown
        assert "refused" not in shown
        route.mock(return_value=_answer(True, [2], []))
        assert cli_main([*look, "--yes"]) == 0
        assert json.loads(route.calls.last.request.content) == {
            **_saved_json(),
            "apply": True,
            "expect": [2],
        }
        assert "deleted again: 1 accounts [2]" in capsys.readouterr().out
        # Done: a second --yes needs a new look first.
        calls = route.call_count
        assert cli_main([*look, "--yes"]) == 1
        assert route.call_count == calls


def test_the_cli_warns_when_more_are_back_than_the_server_deletes_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ONTHECLOCK_ADMIN_TOKEN", ADMIN)
    saved = tmp_path / "deleted.json"
    saved.write_text(json.dumps(_saved_json()), encoding="utf-8")
    with respx.mock:
        respx.post(f"{SERVER}{REPEAT}").mock(return_value=_answer(False, [], [], most=0))
        assert cli_main(["admin", "deletions", "repeat", str(saved), "--server", SERVER]) == 0
    assert "--yes will be refused" in capsys.readouterr().out


def test_the_cli_fails_when_an_account_was_kept_or_the_server_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ONTHECLOCK_ADMIN_TOKEN", ADMIN)
    saved = tmp_path / "deleted.json"
    saved.write_text(json.dumps(_saved_json()), encoding="utf-8")
    look = ["admin", "deletions", "repeat", str(saved), "--server", SERVER]
    run = [*look, "--yes"]
    with respx.mock(assert_all_called=True) as mock:
        route = mock.post(f"{SERVER}{REPEAT}").mock(return_value=_answer(False, [], []))
        assert cli_main(look) == 0
        route.mock(return_value=_answer(True, [], [2]))
        assert cli_main(run) == 1
        assert "Run the command again" in capsys.readouterr().err
        # Run again as told: the kept account is what is expected now.
        route.mock(return_value=httpx.Response(409, json={"detail": "another accounts file"}))
        assert cli_main(run) == 1
        assert json.loads(route.calls.last.request.content)["expect"] == [2]
        assert "another accounts file" in capsys.readouterr().err
        route.mock(side_effect=httpx.ConnectError("down"))
        assert cli_main(run) == 1
        assert "could not reach" in capsys.readouterr().err


def test_the_cli_needs_a_readable_list_a_server_and_the_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ONTHECLOCK_SERVER", raising=False)
    monkeypatch.delenv("ONTHECLOCK_ADMIN_TOKEN", raising=False)
    missing = str(tmp_path / "nothing.json")
    with pytest.raises(SystemExit, match="which server"):
        cli_main(["admin", "deletions", "repeat", missing])
    with pytest.raises(SystemExit, match="ONTHECLOCK_ADMIN_TOKEN"):
        cli_main(["admin", "deletions", "repeat", missing, "--server", SERVER])
    monkeypatch.setenv("ONTHECLOCK_ADMIN_TOKEN", ADMIN)
    with respx.mock:  # nothing may be sent
        assert cli_main(["admin", "deletions", "repeat", missing, "--server", SERVER]) == 1
        assert "can't be read" in capsys.readouterr().err
        junk = tmp_path / "junk.json"
        junk.write_text("[1, 2]", encoding="utf-8")
        assert cli_main(["admin", "deletions", "repeat", str(junk), "--server", SERVER]) == 1
        assert "not a saved list" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="https"):
        cli_main(["admin", "deletions", "save", "--out", missing, "--server", "http://x.example"])
