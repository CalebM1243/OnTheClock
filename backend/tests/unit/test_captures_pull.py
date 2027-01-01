"""``ontheclock admin captures pull`` (``inseason/pull.py``): end to end against the real
app over a local port, and known answers against a stand-in that misbehaves. All data is
made up."""

from __future__ import annotations

import asyncio
import gzip
import json
import shutil
import socket
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from pydantic import SecretStr

from ontheclock import cli
from ontheclock.adapters.sleeper.snapshots import content_hash
from ontheclock.config import Settings
from ontheclock.inseason import pull as pull_module
from ontheclock.inseason.pull import RATE_LIMITED, Limits, Pulled, PullError, pull
from ontheclock.inseason.store import CaptureStore, line_hash
from ontheclock.main import create_app

TOKEN = "models-token-0123456789-abcdefghijklmnopqrstuvw"
WHEN = datetime(2027, 9, 23, 14, 0, tzinfo=UTC)
BASE = "https://captures.test"


def fill(store: CaptureStore, count: int, start: int = 0, *, tag: str = "a") -> None:
    """``count`` made-up captures; every third repeats the one before (``unchanged``)."""
    for i in range(start, start + count):
        payload = {"n": i - (i % 3 == 2), "tag": tag}
        store.record("week-projections", "2027/w03", payload, WHEN + timedelta(hours=i), rows=1)


class Unread(httpx.AsyncByteStream):
    """A body not read yet, as a real connection's is."""

    def __init__(self, data: bytes) -> None:
        self.data = data

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self.data


class Stand:
    """The captures routes served from a real store, with room to misbehave."""

    def __init__(self, store: CaptureStore, page: int = 2000) -> None:
        self.store = store
        self.page = page
        self.calls: list[str] = []
        self.other_calls: list[tuple[str, str]] = []
        """The routes for the other two stores and the copy's time (#862); an older
        server answers 404 to all of them."""
        self.other: Callable[[httpx.Request], httpx.Response] = lambda _: httpx.Response(404)
        self.files: list[str] = []
        self.override: Callable[[httpx.Request], httpx.Response | None] = lambda _: None
        self.edit_page: Callable[[dict[str, Any]], None] = lambda _: None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if not path.startswith("/api/v1/admin/captures") or path.endswith("/copied"):
            assert request.headers["authorization"] == f"Bearer {TOKEN}"
            self.other_calls.append((request.method, path))
            return self.other(request)
        self.calls.append(request.url.path)
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        forced = self.override(request)
        if forced is not None:
            return forced
        if request.url.path.endswith("/file"):
            path = request.url.params["path"]
            self.files.append(path)
            return httpx.Response(200, content=(self.store.root / path).read_bytes())
        since = int(request.url.params["since"])
        lines = [json.loads(c.to_json()) for c in self.store.entries()]
        body = {
            "chainProblems": self.store.verify(),
            "head": self.store.head(),
            "total": len(lines),
            "entries": lines[since : since + self.page],
        }
        self.edit_page(body)
        return httpx.Response(200, json=body)


def run(stand: Stand, out: Path, **kwargs: Any) -> Pulled:
    async def no_sleep(_: float) -> None:
        return None

    def unread(request: httpx.Request) -> httpx.Response:
        # As a real connection does: the body not read yet.
        answer = stand(request)
        body = Unread(answer.read())
        return httpx.Response(answer.status_code, headers=answer.headers, stream=body)

    kwargs.setdefault("sleep", no_sleep)
    return asyncio.run(pull(BASE, TOKEN, out, transport=httpx.MockTransport(unread), **kwargs))


def snapshot(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def assert_same(local: Path, server: CaptureStore) -> None:
    copy = CaptureStore(local)
    assert copy.verify() == []
    assert copy.head() == server.head()
    assert copy.manifest.read_bytes() == server.manifest.read_bytes()
    for capture in copy.entries():
        assert copy.load(capture) == server.load(capture)


@pytest.fixture
def server_store(tmp_path: Path) -> CaptureStore:
    store = CaptureStore(tmp_path / "server")
    fill(store, 6)
    return store


# ------------------------------------------------------------- against the real app


@pytest.fixture
def live(server_store: CaptureStore) -> Iterator[tuple[str, list[str]]]:
    """The real app on a local port, keeping ``server_store``; and the paths it served."""
    settings = Settings(
        captures_dir=server_store.root,
        models_token=SecretStr(TOKEN),
        api_requests_per_minute=10_000,
    )
    app = create_app(settings)
    paths: list[str] = []

    async def recording(scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            paths.append(scope["path"])
        await app(scope, receive, send)

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(recording, log_level="warning", lifespan="on"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started:
        assert thread.is_alive(), "the app stopped while starting"
        assert time.monotonic() < deadline, "the app did not start in time"
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{listener.getsockname()[1]}", paths
    finally:
        server.should_exit = True
        thread.join(30)
        listener.close()


def test_the_command_copies_the_real_server_and_then_only_what_is_new(
    live: tuple[str, list[str]],
    server_store: CaptureStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    base, paths = live
    out = tmp_path / "copy"
    monkeypatch.setenv("ONTHECLOCK_MODELS_TOKEN", TOKEN)
    args = ["admin", "captures", "pull", "--out", str(out), "--server", base]
    assert cli.main(args) == 0
    assert_same(out, server_store)
    saved = sum(c.status == "saved" for c in server_store.entries())
    assert sum(p.endswith("/file") for p in paths) == saved == 4
    assert "6 new manifest lines, 4 files" in capsys.readouterr().out

    paths.clear()
    assert cli.main(args) == 0
    assert not any(p.endswith("/file") for p in paths)
    assert "0 new manifest lines" in capsys.readouterr().out

    fill(server_store, 4, start=6)
    assert cli.main(args) == 0
    assert_same(out, server_store)


def test_an_analyst_ranks_capture_is_copied_like_the_others(
    live: tuple[str, list[str]],
    server_store: CaptureStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ranks = [{"id": 1, "pos": 2, "ranks": [{"rankType": "PPR", "slotId": 2, "rankSourceId": 3}]}]
    server_store.record("espn-rankers", "2027", ranks, WHEN + timedelta(days=1), rows=1)
    monkeypatch.setenv("ONTHECLOCK_MODELS_TOKEN", TOKEN)
    out = tmp_path / "copy"
    args = ["admin", "captures", "pull", "--out", str(out), "--server", live[0]]
    assert cli.main(args) == 0
    assert_same(out, server_store)
    copy = CaptureStore(out)
    got = copy.as_of("espn-rankers", "2027", WHEN + timedelta(days=2))
    assert got is not None
    assert copy.load(got) == ranks


def test_a_wrong_token_is_refused_and_never_printed(
    live: tuple[str, list[str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    base, _ = live
    wrong = "wrong-token-zyxwvutsrqponmlkjihgfedcba-0123456789"
    args = ["admin", "captures", "pull", "--out", str(tmp_path / "copy"), "--server", base]
    for token in (wrong, wrong + "\u00e9", wrong + "\nX: y"):
        monkeypatch.setenv("ONTHECLOCK_MODELS_TOKEN", token)
        assert cli.main(args) == 1
        printed = capsys.readouterr()
        assert "token" in printed.err
        assert wrong not in printed.out + printed.err
    assert not (tmp_path / "copy" / "manifest.jsonl").exists()


def test_the_command_needs_a_token_and_https(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ONTHECLOCK_MODELS_TOKEN", raising=False)
    monkeypatch.delenv("ONTHECLOCK_ADMIN_TOKEN", raising=False)
    args = ["admin", "captures", "pull", "--out", str(tmp_path), "--server"]
    with pytest.raises(SystemExit, match="ONTHECLOCK_MODELS_TOKEN"):
        cli.main([*args, "https://example.com"])
    monkeypatch.setenv("ONTHECLOCK_MODELS_TOKEN", TOKEN)
    with pytest.raises(SystemExit, match="https"):
        cli.main([*args, "http://example.com"])


# ------------------------------------------------------------------ known answers


def test_pages_are_followed(server_store: CaptureStore, tmp_path: Path) -> None:
    pulled = run(Stand(server_store, page=2), tmp_path / "copy")
    assert (pulled.lines, pulled.files) == (6, 4)
    assert_same(tmp_path / "copy", server_store)


def test_a_capture_added_between_lines_and_head_is_picked_up(
    server_store: CaptureStore, tmp_path: Path
) -> None:
    stand = Stand(server_store)

    def late(body: dict[str, Any]) -> None:
        stand.edit_page = lambda _: None
        fill(server_store, 1, start=6)
        body["head"] = server_store.head()

    stand.edit_page = late
    assert run(stand, tmp_path / "copy").lines == 7
    assert_same(tmp_path / "copy", server_store)


@pytest.mark.parametrize("rebuilt_lines", [3, 6, 9])
def test_a_rebuilt_record_is_refused_and_the_copy_untouched(
    server_store: CaptureStore, tmp_path: Path, rebuilt_lines: int
) -> None:
    out = tmp_path / "copy"
    run(Stand(server_store), out)
    before = snapshot(out)
    rebuilt = CaptureStore(tmp_path / "rebuilt")
    fill(rebuilt, rebuilt_lines, tag="b")
    stand = Stand(rebuilt)
    with pytest.raises(PullError, match="nothing was changed"):
        run(stand, out)
    assert snapshot(out) == before
    assert stand.files == []


def test_a_server_one_line_short_is_refused(server_store: CaptureStore, tmp_path: Path) -> None:
    out = tmp_path / "copy"
    run(Stand(server_store), out)
    before = snapshot(out)
    lines = server_store.manifest.read_bytes().splitlines(keepends=True)
    server_store.manifest.write_bytes(b"".join(lines[:-1]))
    with pytest.raises(PullError, match="fewer than the 6 known here"):
        run(Stand(server_store), out)
    assert snapshot(out) == before


def test_a_line_in_another_form_is_refused(server_store: CaptureStore, tmp_path: Path) -> None:
    stand = Stand(server_store)

    def edit(body: dict[str, Any]) -> None:
        body["entries"][0]["extra"] = 1

    stand.edit_page = edit
    with pytest.raises(PullError, match="unknown form"):
        run(stand, tmp_path / "copy")
    assert stand.files == []


def test_a_compressed_answer_is_refused(server_store: CaptureStore, tmp_path: Path) -> None:
    stand = Stand(server_store)
    stand.override = lambda _: httpx.Response(
        200, headers={"Content-Encoding": "gzip"}, content=gzip.compress(b"{}")
    )
    with pytest.raises(PullError, match="compressed"):
        run(stand, tmp_path / "copy")


def test_an_edited_line_held_here_is_refused(server_store: CaptureStore, tmp_path: Path) -> None:
    """The server's chain is whole and longer, but its sixth line is not ours: only the
    first new line's ``prev`` shows it."""
    out = tmp_path / "copy"
    run(Stand(server_store), out)
    before = snapshot(out)
    fill(server_store, 1, start=6)
    lines = server_store.manifest.read_text().splitlines()
    edited = json.loads(lines[5]) | {"rows": 2}
    lines[5] = json.dumps(edited, sort_keys=True)
    lines[6] = json.dumps(json.loads(lines[6]) | {"prev": line_hash(lines[5])}, sort_keys=True)
    server_store.manifest.write_text("\n".join(lines) + "\n")
    assert server_store.verify() == []
    stand = Stand(server_store)
    with pytest.raises(PullError, match="does not continue"):
        run(stand, out)
    assert snapshot(out) == before
    assert stand.files == []


def test_a_held_file_named_again_with_other_contents_is_refused(
    server_store: CaptureStore, tmp_path: Path
) -> None:
    out = tmp_path / "copy"
    run(Stand(server_store), out)
    before = snapshot(out)
    first = server_store.entries()[0]
    other = {"n": 999}
    reused = replace(
        first,
        taken_at=WHEN + timedelta(days=1),
        sha256=content_hash(other),
        prev=server_store.head(),
    )
    with server_store.manifest.open("a") as handle:
        handle.write(reused.to_json() + "\n")
    stand = Stand(server_store)
    # The server would hand over the other payload: without the guard it replaces ours.
    stand.override = lambda r: (
        httpx.Response(200, content=gzip.compress(json.dumps(other).encode(), mtime=0))
        if r.url.path.endswith("/file")
        else None
    )
    with pytest.raises(PullError, match="named again"):
        run(stand, out)
    assert snapshot(out) == before


def test_a_local_copy_with_a_broken_chain_is_refused(
    server_store: CaptureStore, tmp_path: Path
) -> None:
    out = tmp_path / "copy"
    run(Stand(server_store), out)
    lines = (out / "manifest.jsonl").read_bytes().splitlines(keepends=True)
    del lines[2]
    (out / "manifest.jsonl").write_bytes(b"".join(lines))
    before = snapshot(out)
    fill(server_store, 1, start=6)
    stand = Stand(server_store)
    with pytest.raises(PullError, match=r"copy .* is damaged"):
        run(stand, out)
    assert snapshot(out) == before
    assert stand.calls == []


def test_a_line_older_than_ours_is_refused_though_it_chains(
    server_store: CaptureStore, tmp_path: Path
) -> None:
    out = tmp_path / "copy"
    run(Stand(server_store), out)
    before = snapshot(out)
    early = replace(server_store.entries()[0], prev=server_store.head())
    with server_store.manifest.open("a") as handle:
        handle.write(early.to_json() + "\n")
    stand = Stand(server_store)
    # A server that doesn't report the problem itself: the check here must find it.
    stand.edit_page = lambda body: body.update(chainProblems=[])
    with pytest.raises(PullError, match="does not continue"):
        run(stand, out)
    assert snapshot(out) == before


def test_a_damaged_server_record_is_refused(server_store: CaptureStore, tmp_path: Path) -> None:
    lines = server_store.manifest.read_text().splitlines(keepends=True)
    del lines[2]
    server_store.manifest.write_text("".join(lines))
    with pytest.raises(PullError, match="damaged"):
        run(Stand(server_store), tmp_path / "copy")
    assert not (tmp_path / "copy" / "manifest.jsonl").exists()


@pytest.mark.parametrize(
    "bad",
    [
        # mtime=0: the header otherwise holds the current second, and xdist workers
        # would collect different test ids.
        gzip.compress(b'{"n": 999}', mtime=0),
        gzip.compress(b'{"n": 0, "tag": "a"}', mtime=0)[:-6],
        b"not gzip at all",
    ],
    ids=["wrong-payload", "cut-off", "not-gzip"],
)
def test_a_bad_file_is_not_kept(server_store: CaptureStore, tmp_path: Path, bad: bytes) -> None:
    stand = Stand(server_store)
    stand.override = lambda r: (
        httpx.Response(200, content=bad) if r.url.path.endswith("/file") else None
    )
    out = tmp_path / "copy"
    with pytest.raises(PullError, match="does not match"):
        run(stand, out)
    assert snapshot(out) == {}


def test_a_stop_half_way_is_resumed(server_store: CaptureStore, tmp_path: Path) -> None:
    stand = Stand(server_store)

    def cut(request: httpx.Request) -> httpx.Response | None:
        if request.url.path.endswith("/file") and len(stand.files) == 2:
            raise httpx.RemoteProtocolError("peer closed connection", request=request)
        return None

    stand.override = cut
    out = tmp_path / "copy"
    pulled = Pulled()
    with pytest.raises(PullError, match="RemoteProtocolError"):
        run(stand, out, pulled=pulled)
    assert pulled.files == 2
    assert CaptureStore(out).verify() == []
    assert not list(out.rglob("*.part"))

    stand.override = lambda _: None
    assert run(stand, out).files == 2
    assert len(stand.files) == len(set(stand.files)) == 4
    assert_same(out, server_store)


def test_a_file_saved_before_its_line_is_not_fetched_again(
    server_store: CaptureStore, tmp_path: Path
) -> None:
    out = tmp_path / "copy"
    first = server_store.entries()[0].file
    (out / first).parent.mkdir(parents=True)
    (out / first).write_bytes((server_store.root / first).read_bytes())
    stand = Stand(server_store)
    assert run(stand, out).files == 3
    assert first not in stand.files


@pytest.mark.parametrize(
    "path",
    [
        "../outside.json.gz",
        "week-projections/2027/w03/../../../../outside.json.gz",
        "/etc/outside.json.gz",
        "week-projections\\2027\\w03\\20270923T140000Z.json.gz",
        "manifest.jsonl",
    ],
)
def test_a_path_outside_the_folder_is_refused(
    server_store: CaptureStore, tmp_path: Path, path: str
) -> None:
    stand = Stand(server_store)

    def edit(body: dict[str, Any]) -> None:
        body["entries"][0]["file"] = path

    stand.edit_page = edit
    with pytest.raises(PullError, match="not a capture file"):
        run(stand, tmp_path / "copy")
    assert stand.files == []
    assert not (tmp_path / "outside.json.gz").exists()


@pytest.mark.parametrize(
    ("status", "headers", "message"),
    [
        (401, {}, "refused the token"),
        (404, {}, "keeps no captures"),
        (302, {"location": "https://elsewhere.test/"}, "redirect"),
        (503, {}, "answered 503"),
    ],
)
def test_refusals(
    server_store: CaptureStore,
    tmp_path: Path,
    status: int,
    headers: dict[str, str],
    message: str,
) -> None:
    stand = Stand(server_store)
    stand.override = lambda _: httpx.Response(status, headers=headers, text=f"echo {TOKEN}")
    with pytest.raises(PullError, match=message) as caught:
        run(stand, tmp_path / "copy")
    assert TOKEN not in str(caught.value)
    assert len(stand.calls) == 1  # not retried, not followed


def test_the_rate_limit_is_waited_out(server_store: CaptureStore, tmp_path: Path) -> None:
    stand = Stand(server_store)
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    stand.override = lambda _: (
        httpx.Response(429, headers={"Retry-After": "7"}) if len(stand.calls) == 3 else None
    )
    run(stand, tmp_path / "copy", sleep=sleep)
    assert waits == [7.0]
    assert_same(tmp_path / "copy", server_store)


def test_a_rate_limit_that_stays_stops_with_its_own_code(
    server_store: CaptureStore, tmp_path: Path
) -> None:
    stand = Stand(server_store)
    stand.override = lambda _: httpx.Response(429, headers={"Retry-After": "99999"})
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    with pytest.raises(PullError) as caught:
        run(stand, tmp_path / "copy", sleep=sleep)
    assert caught.value.exit_code == RATE_LIMITED
    assert len(stand.calls) == pull_module.TRIES_WHEN_LIMITED
    assert waits == [pull_module.MAX_WAIT_SECONDS] * (pull_module.TRIES_WHEN_LIMITED - 1)


@pytest.mark.parametrize(
    ("limits", "message"),
    [
        (Limits(file_bytes=10), "larger than 10 bytes"),
        (Limits(page_bytes=10), "larger than 10 bytes"),
        (Limits(run_bytes=100), "its limit"),
        (Limits(min_free_bytes=10**18), "nearly full"),
    ],
)
def test_size_limits(
    server_store: CaptureStore, tmp_path: Path, limits: Limits, message: str
) -> None:
    with pytest.raises(PullError, match=message):
        run(Stand(server_store), tmp_path / "copy", limits=limits)
    assert CaptureStore(tmp_path / "copy").verify() == []


@pytest.mark.parametrize(
    ("limits", "message"),
    [
        (Limits(call_seconds=0.05), "took too long"),
        (Limits(run_seconds=0.05), "the run took too long"),
    ],
)
def test_time_limits(tmp_path: Path, limits: Limits, message: str) -> None:
    async def hang(_: httpx.Request) -> httpx.Response:
        await asyncio.sleep(10)
        return httpx.Response(200)

    with pytest.raises(PullError, match=message):
        asyncio.run(pull(BASE, TOKEN, tmp_path, limits=limits, transport=httpx.MockTransport(hang)))
    assert not (tmp_path / ".captures.lock").exists()


def test_a_second_run_at_once_is_refused(server_store: CaptureStore, tmp_path: Path) -> None:
    out = tmp_path / "copy"
    with CaptureStore(out).locked(), pytest.raises(PullError, match="in progress"):
        run(Stand(server_store), out)


def test_a_damaged_local_copy_is_left_alone(server_store: CaptureStore, tmp_path: Path) -> None:
    out = tmp_path / "copy"
    run(Stand(server_store), out)
    (out / "manifest.jsonl").write_text("nonsense\n")
    stand = Stand(server_store)
    with pytest.raises(PullError, match="bad manifest line"):
        run(stand, out)
    assert stand.calls == []
    assert (out / "manifest.jsonl").read_text() == "nonsense\n"


def test_the_copy_put_back_over_a_new_servers_record_goes_on(tmp_path: Path) -> None:
    """The restore in docs/DEPLOY.md, on files alone (#1294): the new server has recorded
    something of its own by the time the saved files are put over it."""
    old = CaptureStore(tmp_path / "old-server")
    fill(old, 6)
    pc = tmp_path / "pc"
    run(Stand(old), pc)

    fresh = CaptureStore(tmp_path / "new-server")
    fill(fresh, 1, start=200, tag="new")
    shutil.copytree(pc, fresh.root, dirs_exist_ok=True)

    restored = CaptureStore(fresh.root)
    assert restored.verify() == []
    assert restored.head() == old.head()
    fill(restored, 1, start=300, tag="after")
    run(Stand(restored), pc)
    assert snapshot(pc)["manifest.jsonl"] == (restored.root / "manifest.jsonl").read_bytes()
