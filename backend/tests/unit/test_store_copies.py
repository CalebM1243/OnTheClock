"""Copying the server's ESPN numbers and Wednesday files to the PC (issue #862):
``ontheclock admin captures pull`` against a stand-in server, and the server's own routes
against the real app. All data is made up."""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.inseason.pull import Limits, PullError
from ontheclock.inseason.store import CaptureStore
from ontheclock.main import create_app
from ontheclock.waivers.espn_numbers import EspnNumbers
from tests.unit.test_captures_pull import Stand, fill, run

ESPN = "7/2027/0123456789abcdef/w03.json.gz"
LIST = "7/2027/draft-lists/2027-08-30.json.gz"
OTHER = "9/2027/0123456789abcdef/w03.json.gz"
LINES = "wednesday-lines-2027.json"
RANKS = "wednesday-ranks-2027.json"


def _gz(text: str) -> bytes:
    return gzip.compress(text.encode(), mtime=0)


class Server:
    """The two stores' routes and the copy's time, served from dictionaries."""

    def __init__(self) -> None:
        self.espn: dict[str, bytes] = {ESPN: _gz("a"), LIST: _gz("b"), OTHER: _gz("c")}
        self.wednesday: dict[str, bytes] = {LINES: b'{"lines":1}', RANKS: b'{"ranks":1}'}
        self.accounts: list[int] | None = [7, 9]
        self.gets: list[str] = []
        self.posts = 0
        self.damage: dict[str, bytes] = {}

    @staticmethod
    def _listing(files: dict[str, bytes]) -> list[dict[str, Any]]:
        return [
            {"file": n, "size": len(b), "sha256": hashlib.sha256(b).hexdigest()}
            for n, b in sorted(files.items())
        ]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST":
            self.posts += 1
            return httpx.Response(200, json={"copiedAt": "2027-09-01T00:00:00+00:00"})
        stores = {
            "/api/v1/admin/espn-numbers": self.espn,
            "/api/v1/admin/wednesday": self.wednesday,
        }
        for route, files in stores.items():
            if path == route:
                body: dict[str, Any] = {"files": self._listing(files)}
                if files is self.espn:
                    body["accounts"] = self.accounts
                return httpx.Response(200, json=body)
            if path == route + "/file":
                name = request.url.params["path"]
                self.gets.append(name)
                return httpx.Response(200, content=self.damage.get(name, files[name]))
        return httpx.Response(404)


@pytest.fixture
def stand(tmp_path: Path) -> tuple[Stand, Server]:
    store = CaptureStore(tmp_path / "server")
    fill(store, 3)
    stand = Stand(store)
    server = Server()
    stand.other = server
    return stand, server


def test_both_stores_are_copied_and_a_second_run_fetches_nothing(
    tmp_path: Path, stand: tuple[Stand, Server]
) -> None:
    captures, server = stand
    out = tmp_path / "pc"
    pulled = run(captures, out)
    assert pulled.stores == 5
    assert (out / "espn-numbers" / ESPN).read_bytes() == server.espn[ESPN]
    assert (out / "wednesday" / RANKS).read_bytes() == server.wednesday[RANKS]
    assert server.posts == 1  # the server is told once, at the end
    server.gets.clear()
    pulled = run(captures, out)
    assert (pulled.stores, server.gets) == (0, [])


def test_a_changed_file_replaces_the_copy_and_keeps_the_previous_once(
    tmp_path: Path, stand: tuple[Stand, Server]
) -> None:
    captures, server = stand
    out = tmp_path / "pc"
    run(captures, out)
    server.wednesday[LINES] = b'{"lines":2}'
    run(captures, out)
    target = out / "wednesday" / LINES
    assert target.read_bytes() == b'{"lines":2}'
    assert (out / "wednesday" / (LINES + ".prev")).read_bytes() == b'{"lines":1}'
    server.wednesday[LINES] = b'{"lines":3}'
    run(captures, out)
    assert (out / "wednesday" / (LINES + ".prev")).read_bytes() == b'{"lines":2}'


def test_a_file_gone_on_the_server_stays_on_the_pc(
    tmp_path: Path, stand: tuple[Stand, Server]
) -> None:
    captures, server = stand
    out = tmp_path / "pc"
    run(captures, out)
    del server.wednesday[LINES]
    run(captures, out)
    assert (out / "wednesday" / LINES).exists()


def test_a_damaged_download_is_refused_and_the_server_is_not_told(
    tmp_path: Path, stand: tuple[Stand, Server]
) -> None:
    captures, server = stand
    server.damage[ESPN] = b"not what was listed"
    out = tmp_path / "pc"
    with pytest.raises(PullError, match="does not match"):
        run(captures, out)
    assert not (out / "espn-numbers" / ESPN).exists()
    assert server.posts == 0


def test_the_folder_of_a_deleted_account_goes_too(
    tmp_path: Path, stand: tuple[Stand, Server]
) -> None:
    captures, server = stand
    out = tmp_path / "pc"
    run(captures, out)
    assert (out / "espn-numbers" / "9").exists()
    del server.espn[OTHER]
    server.accounts = [7]  # account 9 was deleted
    run(captures, out)
    assert not (out / "espn-numbers" / "9").exists()
    assert (out / "espn-numbers" / ESPN).exists()


def test_a_rebuilt_accounts_file_removes_nothing(
    tmp_path: Path, stand: tuple[Stand, Server]
) -> None:
    """If the server names none of the accounts held here, these copies are all that is
    left of them."""
    captures, server = stand
    out = tmp_path / "pc"
    run(captures, out)
    server.espn = {}
    server.accounts = [1]
    pulled = run(captures, out)
    assert (out / "espn-numbers" / "7").exists()
    assert any("no folder was removed" in note for note in pulled.notes)
    server.accounts = []
    run(captures, out)
    assert (out / "espn-numbers" / "7").exists()


def test_an_older_server_is_skipped_with_one_line_each(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path / "server")
    fill(store, 3)
    old = Stand(store)  # every other route answers 404
    pulled = run(old, tmp_path / "pc")
    assert pulled.stores == 0
    assert len(pulled.notes) == 4  # one a store, and the copy's time
    assert not (tmp_path / "pc" / "wednesday").exists()


@pytest.mark.parametrize(
    "name",
    ["../x.json.gz", "7/../../x.json.gz", "wednesday-lines-2027.json.exe", "etc/passwd", ""],
)
def test_a_name_outside_the_patterns_is_refused(
    tmp_path: Path, stand: tuple[Stand, Server], name: str
) -> None:
    captures, server = stand
    server.espn[name] = b"x"
    with pytest.raises(PullError):
        run(captures, tmp_path / "pc")
    assert server.gets == []


def test_a_file_that_started_again_does_not_push_out_the_full_history(
    tmp_path: Path, stand: tuple[Stand, Server]
) -> None:
    captures, server = stand
    out = tmp_path / "pc"
    full = json.dumps({str(w): {"games": [w] * 50} for w in range(1, 12)}).encode()
    server.wednesday[LINES] = full
    run(captures, out)
    # The server's file was unreadable, so it starts again with this week only.
    server.wednesday[LINES] = b'{"12": {"games": [12]}}'
    pulled = run(captures, out)
    assert any("fuller one is kept" in note for note in pulled.notes)
    server.wednesday[LINES] = b'{"12": {"games": [12]}, "13": {"games": [13]}}'
    run(captures, out)
    assert full in [p.read_bytes() for p in (out / "wednesday").iterdir()]
    assert list((out / "wednesday").glob(f"{LINES}.kept-*"))


def test_a_ranks_file_that_started_again_with_far_fewer_dates_is_kept(
    tmp_path: Path, stand: tuple[Stand, Server]
) -> None:
    """Same kinds, far fewer dates: only the half-size rule sees it."""
    captures, server = stand
    out = tmp_path / "pc"
    days = {f"2027-09-{d:02d}": {"id1": ["QB", 1.0]} for d in range(1, 31)}
    full = json.dumps({"pre": days, "wk": days}).encode()
    server.wednesday[RANKS] = full
    run(captures, out)
    server.wednesday[RANKS] = json.dumps(
        {"pre": {"2027-09-30": {"id1": ["QB", 1.0]}}, "wk": {"2027-09-30": {"id1": ["QB", 1.0]}}}
    ).encode()
    run(captures, out)
    kept = list((out / "wednesday").glob(f"{RANKS}.kept-*"))
    assert [p.read_bytes() for p in kept] == [full]


def test_a_file_that_only_grew_keeps_no_extra_copy(
    tmp_path: Path, stand: tuple[Stand, Server]
) -> None:
    captures, server = stand
    out = tmp_path / "pc"
    server.wednesday[LINES] = b'{"1": {"games": [1, 1, 1, 1]}}'
    run(captures, out)
    server.wednesday[LINES] = b'{"1": {"games": [1, 1, 1, 1]}, "2": {"games": [2, 2, 2, 2]}}'
    run(captures, out)
    assert not list((out / "wednesday").glob("*.kept-*"))


def test_a_store_that_is_down_is_not_a_finished_copy(
    tmp_path: Path, stand: tuple[Stand, Server]
) -> None:
    captures, server = stand
    out = tmp_path / "pc"
    run(captures, out)
    posts = server.posts
    captures.other = lambda r: httpx.Response(503) if "espn-numbers" in r.url.path else server(r)
    with pytest.raises(PullError, match="not finished"):
        run(captures, out)
    assert server.posts == posts


def test_a_store_that_is_down_on_a_first_run_is_skipped(
    tmp_path: Path, stand: tuple[Stand, Server]
) -> None:
    captures, server = stand
    captures.other = lambda r: httpx.Response(503) if "espn-numbers" in r.url.path else server(r)
    pulled = run(captures, tmp_path / "pc")
    assert pulled.notes
    assert server.posts == 1


def test_any_other_error_on_a_list_is_a_failure_not_none_to_copy(
    tmp_path: Path, stand: tuple[Stand, Server]
) -> None:
    captures, server = stand
    captures.other = lambda r: httpx.Response(500) if "wednesday" in r.url.path else server(r)
    with pytest.raises(PullError):
        run(captures, tmp_path / "pc")
    assert server.posts == 0


def test_a_refused_notice_that_the_copy_is_done_is_an_error(
    tmp_path: Path, stand: tuple[Stand, Server]
) -> None:
    captures, server = stand
    captures.other = lambda r: httpx.Response(500) if r.method == "POST" else server(r)
    with pytest.raises(PullError, match="telling the server"):
        run(captures, tmp_path / "pc")


def test_a_nearly_full_disk_stops_the_copy(tmp_path: Path, stand: tuple[Stand, Server]) -> None:
    captures, server = stand
    with pytest.raises(PullError, match="nearly full"):
        run(captures, tmp_path / "pc", limits=Limits(min_free_bytes=2**62))
    assert server.posts == 0


@pytest.mark.parametrize(
    "entry",
    [
        {"file": ESPN, "size": 3, "sha256": "ABC"},  # not lower-case hex
        {"file": ESPN, "size": 3, "sha256": "a" * 63},
        {"file": ESPN, "size": -1, "sha256": "a" * 64},
        {"file": ESPN, "size": True, "sha256": "a" * 64},
        {"file": ESPN, "size": 10**9, "sha256": "a" * 64},
        {"file": 5, "size": 3, "sha256": "a" * 64},
        "not an object",
    ],
)
def test_a_badly_formed_list_entry_is_refused(
    tmp_path: Path, stand: tuple[Stand, Server], entry: Any
) -> None:
    captures, server = stand
    real = server._listing

    def bad(files: dict[str, bytes]) -> list[Any]:
        return [*real(files), entry]

    server._listing = staticmethod(bad)  # type: ignore[method-assign]
    with pytest.raises(PullError):
        run(captures, tmp_path / "pc")
    assert server.gets == []


# ------------------------------------------------------- the server's own routes

TOKEN = "models-token-0123456789-abcdefghijklmnopqrstuvw"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def real(tmp_path: Path) -> Any:
    own = tmp_path / "own_week"
    own.mkdir()
    (own / LINES).write_text('{"lines":1}')
    (own / RANKS).write_text('{"ranks":1}')
    (own / "wednesday-ids-2027.json").write_text("{}")  # not one of the three kinds
    (own / "preseason-ranks-2027.json").write_text("{}")
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts) as store:
        store.create("jake")
    numbers = tmp_path / "espn-numbers" / "1" / "2027" / "0123456789abcdef"
    numbers.mkdir(parents=True)
    (numbers / "w03.json.gz").write_bytes(_gz("a"))
    settings = Settings(
        environment="test",
        accounts_db=accounts,
        captures_dir=tmp_path / "data" / "captures",
        own_week_dir=own,
        models_token=SecretStr(TOKEN),
        api_requests_per_minute=10_000,
    )
    with TestClient(create_app(settings)) as api:
        yield api, tmp_path


def test_the_routes_need_a_token(real: Any) -> None:
    api, _ = real
    for path in (
        "/api/v1/admin/wednesday",
        "/api/v1/admin/wednesday/file?path=" + LINES,
        "/api/v1/admin/espn-numbers",
    ):
        assert api.get(path).status_code == 401
        assert api.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert api.post("/api/v1/admin/captures/copied").status_code == 401


def test_only_the_three_kinds_of_wednesday_file_are_listed_and_sent(real: Any) -> None:
    api, _ = real
    listing = api.get("/api/v1/admin/wednesday", headers=AUTH).json()
    assert [f["file"] for f in listing["files"]] == [LINES, RANKS]
    assert listing["files"][0]["sha256"] == hashlib.sha256(b'{"lines":1}').hexdigest()
    assert api.get(
        "/api/v1/admin/wednesday/file", params={"path": LINES}, headers=AUTH
    ).content == (b'{"lines":1}')
    for bad in ("wednesday-ids-2027.json", "preseason-ranks-2027.json", "../accounts.sqlite3", ""):
        answer = api.get("/api/v1/admin/wednesday/file", params={"path": bad}, headers=AUTH)
        assert answer.status_code in (404, 422), bad
    for bad in ("..%2Faccounts.sqlite3", "%2e%2e/accounts.sqlite3"):
        raw = api.get(f"/api/v1/admin/wednesday/file?path={bad}", headers=AUTH)
        assert raw.status_code == 404, bad


def test_the_espn_numbers_list_names_the_accounts_that_exist(real: Any) -> None:
    api, _ = real
    listing = api.get("/api/v1/admin/espn-numbers", headers=AUTH).json()
    assert listing["accounts"] == [1]
    assert len(listing["files"]) == 1


def test_a_copied_time_is_kept_and_shown_on_healthz(real: Any) -> None:
    api, tmp_path = real
    before = api.get("/healthz").json()
    assert before["capturesCopiedAt"] == ""
    assert before["capturesWatchedSince"] != ""
    answer = api.post("/api/v1/admin/captures/copied", headers=AUTH)
    assert answer.status_code == 200
    after = api.get("/healthz").json()
    assert after["capturesCopiedAt"] == answer.json()["copiedAt"]
    assert after["capturesWatchedSince"] == before["capturesWatchedSince"]
    saved = json.loads((tmp_path / "data" / "captures-copied.json").read_text())
    assert set(saved) == {"since", "at"}  # a time, and nothing else


def test_a_store_opened_on_the_copy_reads_what_the_server_does(tmp_path: Path, real: Any) -> None:
    api, server_root = real
    served = EspnNumbers(server_root / "espn-numbers").files()
    # Copy it over the real routes' answers, as the pull does.
    copy = tmp_path / "pc" / "espn-numbers"
    for kept in served:
        target = copy / kept.file
        target.parent.mkdir(parents=True)
        target.write_bytes(
            api.get(
                "/api/v1/admin/espn-numbers/file", params={"path": kept.file}, headers=AUTH
            ).content
        )
    assert EspnNumbers(copy).files() == served
