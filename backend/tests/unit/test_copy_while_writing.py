"""A copy of the disk taken while the server writes can be opened again (#1351).

The host copies the volume as it stands at one moment, whatever the server is doing: in
the middle of a new account, of a delete, or of folding the write-ahead log back into the
file after a delete (``sqlite_erase.erase_log``). Here another process keeps making and
deleting accounts; it is frozen at arbitrary moments (``SIGSTOP``, so between any two of
its writes), the accounts file is copied with its log, and the copy must open as an intact
accounts file that holds every change the writer had reported, and at most the one change
it was in the middle of.

What this can't show: a copy that keeps less than the operating system had been told to
write. SQLite's log is built for that case (a power cut), and the store uses it as is.
"""

from __future__ import annotations

import os
import random
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from itertools import islice
from pathlib import Path

import pytest

from ontheclock.accounts import AccountStore
from ontheclock.damaged import damaged_files

pytestmark = pytest.mark.skipif(
    not hasattr(signal, "SIGSTOP"), reason="freezes another process, which Windows can't"
)

COPIES = 8
WAIT_SECONDS = 30.0
DELETE_EVERY = 3

WRITER = f"""
import sys
from pathlib import Path
from ontheclock.accounts import AccountStore

store = AccountStore(Path(sys.argv[1]))
print("ready", flush=True)
i = 0
while True:
    i += 1
    store.create(f"p{{i}}")
    print(f"+p{{i}}", flush=True)
    if i % {DELETE_EVERY} == 0:
        store.delete(f"p{{i - 1}}")
        print(f"-p{{i - 1}}", flush=True)
"""


def _steps() -> Iterator[str]:
    """What the writer does, in order."""
    i = 0
    while True:
        i += 1
        yield f"+p{i}"
        if i % DELETE_EVERY == 0:
            yield f"-p{i - 1}"


def _after(steps: int) -> set[str]:
    """The accounts there are after the writer's first ``steps`` changes."""
    names: set[str] = set()
    for step in islice(_steps(), steps):
        if step[0] == "+":
            names.add(step[1:])
        else:
            names.discard(step[1:])
    return names


class _Writer:
    def __init__(self, path: Path) -> None:
        self.process = subprocess.Popen(  # noqa: S603
            [sys.executable, "-c", WRITER, str(path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.lines: list[str] = []
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self.lines.append(line.strip())

    def wait_for(self, count: int) -> None:
        """Until the writer has printed ``count`` lines; fails rather than hangs."""
        deadline = time.monotonic() + WAIT_SECONDS
        while len(self.lines) < count:
            if self.process.poll() is not None:
                assert self.process.stderr is not None
                pytest.fail(f"the writer ended: {self.process.stderr.read()[-2000:]}")
            if time.monotonic() > deadline:
                pytest.fail(f"the writer printed only {len(self.lines)} of {count} lines")
            time.sleep(0.005)

    def freeze(self) -> int:
        """Stop the writer where it is. How many changes it had reported: all of those
        were committed before it printed them."""
        os.kill(self.process.pid, signal.SIGSTOP)
        _, status = os.waitpid(self.process.pid, os.WUNTRACED)
        assert os.WIFSTOPPED(status)
        # It writes no more: what is still in the pipe arrives within a moment.
        seen = -1
        while seen != len(self.lines):
            seen = len(self.lines)
            time.sleep(0.05)
        return seen - 1  # without "ready"

    def thaw(self) -> None:
        os.kill(self.process.pid, signal.SIGCONT)

    def end(self) -> None:
        self.process.kill()
        self.process.wait(timeout=WAIT_SECONDS)
        self._reader.join(timeout=WAIT_SECONDS)
        for pipe in (self.process.stdout, self.process.stderr):
            if pipe is not None:
                pipe.close()


def _copy(path: Path, to: Path) -> None:
    to.mkdir()
    for suffix in ("", "-wal", "-shm"):
        source = path.with_name(path.name + suffix)
        if source.exists():
            shutil.copy2(source, to / source.name)


def test_a_copy_taken_while_accounts_are_made_and_deleted_opens_whole(tmp_path: Path) -> None:
    path = tmp_path / "live" / "accounts.sqlite3"
    path.parent.mkdir()
    rng = random.Random(1351)  # noqa: S311 (when to freeze the writer)
    writer = _Writer(path)
    taken: list[tuple[Path, int]] = []
    try:
        writer.wait_for(1)
        for n in range(COPIES):
            # Let it get on by a few changes, then stop it somewhere inside the next ones.
            writer.wait_for(len(writer.lines) + rng.randint(2, 6))
            time.sleep(rng.uniform(0, 0.004))
            reported = writer.freeze()
            copy = tmp_path / f"copy-{n}"
            try:
                _copy(path, copy)
            finally:
                writer.thaw()
            taken.append((copy / path.name, reported))
    finally:
        writer.end()

    assert len({reported for _, reported in taken}) > 1  # the writer went on between copies
    for copied, reported in taken:
        # Intact as copied, before anything of ours has opened (and so repaired) it.
        raw = sqlite3.connect(copied)
        try:
            assert raw.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        finally:
            raw.close()
        with AccountStore(copied) as store:
            names = {account.name for account in store.accounts()}
        assert damaged_files(copied) == [], "the copy was taken for a damaged file"
        # Every reported change is there; the one it was in the middle of may be too.
        assert names in (_after(reported), _after(reported + 1)), (reported, sorted(names))
        # And it works as an accounts file: a new account gets a number nobody had.
        with AccountStore(copied) as store:
            top = max((account.id for account in store.accounts()), default=0)
            new, _ = store.create("after the restore")
            assert new.id > top
            assert new.id > sum(step[0] == "+" for step in islice(_steps(), reported))
