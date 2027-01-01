"""``captures pull`` after the server lost its disk (issue #1023): a refused record still
copies the ESPN numbers and Wednesday files, and ``--new-record`` closes the old copy as
``before-<date>/`` and starts another. A stand-in server; all data is made up."""

from __future__ import annotations

import gzip
import os
from datetime import date
from pathlib import Path

import httpx
import pytest

from ontheclock import cli
from ontheclock.inseason import pull as pull_module
from ontheclock.inseason.pull import Pulled, PullError
from ontheclock.inseason.store import CaptureStore
from tests.unit.test_captures_pull import Stand, assert_same, fill, run, snapshot
from tests.unit.test_store_copies import ESPN, LINES, Server

TODAY = date(2027, 3, 3)
BEFORE = "before-2027-03-03"


class Both:
    """The old server (8 lines) copied once; then a new server with 2 lines."""

    def __init__(self, tmp_path: Path) -> None:
        self.out = tmp_path / "copy"
        self.old_store = CaptureStore(tmp_path / "old-server")
        fill(self.old_store, 8)
        self.old = Stand(self.old_store)
        self.old.other = Server()
        run(self.old, self.out)
        self.held = snapshot(self.out)
        self.new_store = CaptureStore(tmp_path / "new-server")
        fill(self.new_store, 2, tag="new")
        self.new = Stand(self.new_store)
        self.new_files = Server()
        self.new_files.espn = {**self.new_files.espn, ESPN: b"\x1f\x8bnewer"}
        self.new_files.wednesday = {LINES: b'{"lines":2}'}
        self.new.other = self.new_files

    def archive(self) -> Path:
        return self.out / BEFORE


@pytest.fixture
def both(tmp_path: Path) -> Both:
    return Both(tmp_path)


def old_record_files(held: dict[str, bytes]) -> dict[str, bytes]:
    """The captures part of a snapshot: the manifest and the folders of its kinds."""
    return {
        name: data
        for name, data in held.items()
        if not name.startswith(("espn-numbers/", "wednesday/"))
    }


def test_a_refused_record_still_copies_the_other_files_and_exits_1(both: Both) -> None:
    pulled = Pulled()
    with pytest.raises(PullError, match="fewer than the 8 known here") as caught:
        run(both.new, both.out, pulled=pulled)
    assert caught.value.exit_code == 1
    assert "--new-record" in str(caught.value)
    assert "lost its disk" in str(caught.value)
    after = snapshot(both.out)
    # The old record is unchanged byte for byte.
    assert old_record_files(after) == old_record_files(both.held)
    # ESPN's file and the Wednesday file were copied (the new one), not skipped.
    assert (both.out / "espn-numbers" / ESPN).read_bytes() == b"\x1f\x8bnewer"
    assert (both.out / "wednesday" / LINES).read_bytes() == b'{"lines":2}'
    assert pulled.stores >= 2
    # The server is not told "copied": the alarm must keep counting.
    assert ("POST", "/api/v1/admin/captures/copied") not in both.new.other_calls
    assert not any(method == "POST" for method, _ in both.new.other_calls)


def test_a_refusal_stops_the_run_with_the_other_stores_failing_too(both: Both) -> None:
    both.new.other = lambda request: httpx.Response(500)
    with pytest.raises(PullError, match="fewer than"):
        run(both.new, both.out)
    assert old_record_files(snapshot(both.out)) == old_record_files(both.held)


def test_the_new_record_option_archives_and_starts_again(both: Both) -> None:
    pulled = Pulled()
    run(both.new, both.out, pulled=pulled, new_record=True, today=TODAY)
    # The old copy, in its new folder, passes today's check and still has its 8 lines.
    closed = CaptureStore(both.archive())
    assert closed.verify() == []
    assert len(closed.entries()) == 8
    assert closed.head() == both.old_store.head()
    for capture in closed.entries():
        assert closed.load(capture) == both.old_store.load(capture)
    # Every byte of the old record is in the archive.
    archived = snapshot(both.archive())
    assert archived == old_record_files(both.held)
    # The new record sits beside it, and nothing of the old one is left in the root.
    assert_same(both.out, both.new_store)
    in_root = {
        n
        for n in snapshot(both.out)
        if n.endswith(".json.gz") and not n.startswith((BEFORE, "espn-numbers", "wednesday"))
    }
    assert in_root == {c.file for c in both.new_store.entries()}
    assert ("POST", "/api/v1/admin/captures/copied") in both.new.other_calls
    # A second plain pull works and changes nothing.
    again = Pulled()
    run(both.new, both.out, pulled=again)
    assert again.lines == 0
    assert_same(both.out, both.new_store)
    assert CaptureStore(both.archive()).verify() == []


def test_the_new_record_option_leaves_the_espn_numbers_and_wednesday_files_alone(
    both: Both,
) -> None:
    run(both.new, both.out, new_record=True, today=TODAY)
    assert (both.out / "espn-numbers" / ESPN).exists()
    assert (both.out / "espn-numbers" / (ESPN + ".prev")).exists()  # kept, as always
    assert (both.out / "wednesday" / LINES).exists()
    assert not (both.archive() / "espn-numbers").exists()


def test_the_option_does_nothing_when_the_server_continues_the_record(tmp_path: Path) -> None:
    store = CaptureStore(tmp_path / "server")
    fill(store, 4)
    stand = Stand(store)
    stand.other = Server()
    out = tmp_path / "copy"
    run(stand, out)
    fill(store, 3, start=4)
    pulled = Pulled()
    run(stand, out, pulled=pulled, new_record=True, today=TODAY)
    assert pulled.lines == 3
    assert not list(out.glob("before-*"))
    assert_same(out, store)


def test_a_cut_record_is_refused_without_the_option(both: Both) -> None:
    lines = both.old_store.manifest.read_bytes().splitlines(keepends=True)
    cut = CaptureStore(both.out.parent / "cut-server")
    cut.root.mkdir()
    cut.manifest.write_bytes(b"".join(lines[:5]))
    for capture in both.old_store.entries()[:5]:
        target = cut.root / capture.file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((both.old_store.root / capture.file).read_bytes())
    stand = Stand(cut)
    stand.other = Server()
    with pytest.raises(PullError, match="fewer than the 8 known here"):
        run(stand, both.out)
    assert old_record_files(snapshot(both.out)) == old_record_files(both.held)
    assert not list(both.out.glob("before-*"))


def test_a_damaged_server_record_is_not_a_reason_for_a_new_record(both: Both) -> None:
    both.new.edit_page = lambda body: body.update(chainProblems=["line 1: the chain is broken"])
    with pytest.raises(PullError, match="damaged"):
        run(both.new, both.out, new_record=True, today=TODAY)
    assert not list(both.out.glob("before-*"))
    assert old_record_files(snapshot(both.out)) == old_record_files(both.held)


class StopError(Exception):
    """Stands in for the run being killed."""


@pytest.mark.parametrize(
    "after", ["copy-file", "manifest-copy", "manifest-removed", "files-removed"]
)
def test_a_stop_after_each_step_then_a_rerun_ends_in_the_same_place(
    both: Both, monkeypatch: pytest.MonkeyPatch, after: str
) -> None:
    # The end state of an uninterrupted run, on a copy of the same inputs.
    clean = Both(both.out.parent / "clean")  # its own folders
    run(clean.new, clean.out, new_record=True, today=TODAY)
    expected = snapshot(clean.out)

    real_write = pull_module._write
    real_unlink = Path.unlink
    count = {"writes": 0, "unlinks": 0}

    def write(target: Path, data: bytes) -> None:
        real_write(target, data)
        if BEFORE in target.as_posix():
            count["writes"] += 1
            if after == "copy-file" and count["writes"] == 3:
                raise StopError
            if after == "manifest-copy" and target.name == "manifest.jsonl":
                raise StopError

    def unlink(self: Path, missing_ok: bool = False) -> None:
        real_unlink(self, missing_ok=missing_ok)
        if (
            self.name == "manifest.jsonl"
            and BEFORE not in self.as_posix()
            and after == "manifest-removed"
        ):
            raise StopError

    monkeypatch.setattr(pull_module, "_write", write)
    monkeypatch.setattr(Path, "unlink", unlink)
    if after == "files-removed":
        original = pull_module._remove_archived

        def partial(root: Path, closed: CaptureStore) -> None:
            original(root, closed)
            raise StopError

        monkeypatch.setattr(pull_module, "_remove_archived", partial)

    with pytest.raises(StopError):
        run(both.new, both.out, new_record=True, today=TODAY)
    monkeypatch.undo()

    if after in ("copy-file", "manifest-copy"):
        # Stopped before the old manifest left: the old copy is whole where it was.
        assert old_record_files(
            {n: d for n, d in snapshot(both.out).items() if not n.startswith(BEFORE)}
        ) == old_record_files(both.held)
    run(both.new, both.out, new_record=True, today=TODAY)
    again = snapshot(both.out)
    assert _without_logs(again) == _without_logs(expected)
    assert CaptureStore(both.archive()).verify() == []


def _without_logs(shot: dict[str, bytes]) -> dict[str, bytes]:
    """The files that matter, compared by content: a gzip header holds the time it was
    made, which differs between the two stand-in servers."""
    return {
        n: gzip.decompress(d)
        if n.endswith(".json.gz") and "/" in n and not n.startswith("espn-numbers")
        else d
        for n, d in shot.items()
        if not n.endswith((".prev", ".part"))
    }


def test_a_plain_pull_after_a_stop_finishes_the_cleanup(
    both: Both, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = pull_module._remove_archived

    def stop(root: Path, closed: CaptureStore) -> None:
        raise StopError

    monkeypatch.setattr(pull_module, "_remove_archived", stop)
    with pytest.raises(StopError):
        run(both.new, both.out, new_record=True, today=TODAY)
    monkeypatch.setattr(pull_module, "_remove_archived", original)
    leftovers = [
        n
        for n in snapshot(both.out)
        if n.endswith(".gz") and not n.startswith(("before-", "espn", "wed"))
    ]
    assert leftovers  # the old files are still in the root
    run(both.new, both.out)  # no option: the next daily run
    assert_same(both.out, both.new_store)
    root_gz = [
        n
        for n in snapshot(both.out)
        if n.endswith(".json.gz") and not n.startswith(("before-", "espn", "wed"))
    ]
    assert set(root_gz) == {c.file for c in both.new_store.entries()}


def test_two_closings_on_one_day_get_their_own_folders(both: Both, tmp_path: Path) -> None:
    run(both.new, both.out, new_record=True, today=TODAY)
    third = CaptureStore(tmp_path / "third-server")
    fill(third, 1, tag="third")
    stand = Stand(third)
    stand.other = Server()
    with pytest.raises(PullError, match="fewer than the 2 known here"):
        run(stand, both.out)
    run(stand, both.out, new_record=True, today=TODAY)
    assert CaptureStore(both.out / BEFORE).verify() == []
    assert len(CaptureStore(both.out / f"{BEFORE}-2").entries()) == 2
    assert len(CaptureStore(both.out / BEFORE).entries()) == 8


def test_the_command_has_the_option_and_a_plain_run_never_uses_it(
    both: Both, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[bool] = []

    async def fake_pull(*args: object, **kwargs: object) -> Pulled:
        seen.append(bool(kwargs["new_record"]))
        return Pulled()

    monkeypatch.setattr("ontheclock.admin_cli.captures_pull.pull", fake_pull)
    monkeypatch.setenv("ONTHECLOCK_MODELS_TOKEN", "t" * 40)
    base = ["admin", "captures", "pull", "--out", str(both.out), "--server", "https://x.test"]
    assert cli.main(base) == 0
    assert cli.main([*base, "--new-record"]) == 0
    assert seen == [False, True]
    assert os.path.isdir(both.out)
