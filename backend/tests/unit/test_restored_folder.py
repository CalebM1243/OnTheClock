"""A server started on a copy of the whole data folder has the person's account and notes
(#1351, "try it once").

The copy is taken while the first server runs, so its files are open with their
write-ahead logs, which is what the host's copy of the volume holds. The host's own copy
and restore are a written step for the owner (docs/DEPLOY.md, "Try a restore once").
"""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.main import create_app
from tests.conftest import FakeSleeperAPI

ACCOUNTS_FILE = "accounts.sqlite3"
NOTES = "/api/v1/board/notes"


def _server(folder: Path) -> TestClient:
    return TestClient(create_app(Settings(environment="test", accounts_db=folder / ACCOUNTS_FILE)))


def test_a_server_on_a_copy_of_the_folder_signs_the_person_in_with_their_notes(
    fake_sleeper: FakeSleeperAPI,  # nothing here goes to the real site
    tmp_path: Path,
) -> None:
    live, copy = tmp_path / "live", tmp_path / "copy"
    live.mkdir()
    with AccountStore(live / ACCOUNTS_FILE) as store:
        _, key = store.create("made-up")
    headers = {"Authorization": f"Bearer {key}"}

    with _server(live) as api:
        before = {"tag": "target", "note": "before the copy"}
        assert api.put(f"{NOTES}/sleeper:101", json=before, headers=headers).status_code == 200
        shutil.copytree(live, copy)
        later = {"tag": "avoid", "note": "after the copy"}
        assert api.put(f"{NOTES}/sleeper:102", json=later, headers=headers).status_code == 200

    with _server(copy) as restored:
        health = restored.get("/healthz").json()
        assert (health["status"], health["data"], health["accounts"]) == ("ok", "ok", "present")
        notes = restored.get(NOTES, headers=headers)
        assert notes.status_code == 200, notes.text
        assert [(n["playerId"], n["note"]) for n in notes.json()] == [
            ("sleeper:101", "before the copy")
        ]
