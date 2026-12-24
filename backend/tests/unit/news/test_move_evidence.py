"""The claims of docs/NEW_PC.md about the news evidence log, shown on a small real one.

Moving the log to another PC is a folder copy: the copy must verify against the checkpoint
written down on the old PC, and two copies that both grow can no longer be joined.
"""

from __future__ import annotations

import shutil
import subprocess
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from ontheclock.cli import main
from ontheclock.news.evidence import EvidenceStore

T0 = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
MOVE_CHECK = Path(__file__).resolve().parents[4] / "deploy" / "move-check.ps1"
PWSH = shutil.which("pwsh")


def small_log(root: Path) -> tuple[EvidenceStore, str]:
    """A log of three lines with a checkpoint; returns it and its SEQ:HASH."""
    store = EvidenceStore(root)
    for n in range(3):
        store.append(
            "nflverse.trades", f"https://x/{n}", f"body {n}".encode(), T0 + timedelta(hours=n)
        )
    digest = store.checkpoint(date(2027, 3, 1))
    return store, f"{digest.through_seq}:{digest.head_hash}"


def verify(folder: Path, expect: str) -> int:
    return main(["news", "verify", "--out", str(folder), "--expect", expect])


def grow(folder: Path, body: bytes) -> str:
    """One more fetch and a new checkpoint in this copy; its new SEQ:HASH."""
    store = EvidenceStore(folder)
    store.append("nflverse.trades", "https://x/more", body, T0 + timedelta(days=1))
    digest = store.checkpoint(date(2027, 3, 2))
    return f"{digest.through_seq}:{digest.head_hash}"


def test_a_copied_log_verifies_against_the_checkpoint_written_down_before(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, checkpoint = small_log(tmp_path / "old" / "news")
    shutil.copytree(tmp_path / "old" / "news", tmp_path / "new" / "news")
    assert verify(tmp_path / "new" / "news", checkpoint) == 0
    assert capsys.readouterr().out.strip().endswith("ok")


def test_a_copy_that_lost_its_newest_lines_fails_the_checkpoint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store, _ = small_log(tmp_path / "old" / "news")
    shutil.copytree(tmp_path / "old" / "news", tmp_path / "new" / "news")
    later = grow(store.root, b"written after the copy was made")
    capsys.readouterr()
    assert verify(tmp_path / "new" / "news", later) == 1
    assert "does not hold the checkpoint" in capsys.readouterr().out


def test_two_copies_that_both_grow_cannot_be_joined(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    small_log(tmp_path / "a" / "news")
    shutil.copytree(tmp_path / "a" / "news", tmp_path / "b" / "news")
    in_a = grow(tmp_path / "a" / "news", b"seen only on the old PC")
    in_b = grow(tmp_path / "b" / "news", b"seen only on the new PC")
    assert in_a.split(":")[0] == in_b.split(":")[0]  # the same sequence number
    assert in_a != in_b  # a different head
    capsys.readouterr()
    # each copy is fine by itself and against its own checkpoint ...
    assert verify(tmp_path / "a" / "news", in_a) == 0
    assert verify(tmp_path / "b" / "news", in_b) == 0
    # ... and each fails against the other's checkpoint
    assert verify(tmp_path / "a" / "news", in_b) == 1
    assert verify(tmp_path / "b" / "news", in_a) == 1


def test_a_log_started_fresh_does_not_hold_the_old_checkpoint(tmp_path: Path) -> None:
    _, checkpoint = small_log(tmp_path / "old" / "news")
    fresh = EvidenceStore(tmp_path / "new" / "news")
    fresh.append("nflverse.trades", "https://x/0", b"body 0", T0 + timedelta(days=30))
    fresh.checkpoint(date(2027, 4, 1))
    assert verify(tmp_path / "new" / "news", checkpoint) == 1


@pytest.mark.skipif(PWSH is None, reason="PowerShell is not installed here")
def test_the_move_check_prints_a_checkpoint_the_real_verify_accepts(tmp_path: Path) -> None:
    clone = tmp_path / "Caleb's repo"
    (clone / "deploy").mkdir(parents=True)
    shutil.copy(MOVE_CHECK.parent / "pc-tasks.json", clone / "deploy" / "pc-tasks.json")
    store, checkpoint = small_log(clone / "data" / "news")
    grow(store.root, b"a second checkpoint, the newest")
    newest = EvidenceStore(store.root).digests()[-1]
    expected = f"{newest.through_seq}:{newest.head_hash}"
    assert expected != checkpoint
    assert PWSH is not None
    done = subprocess.run(  # noqa: S603
        [
            PWSH,
            "-NoProfile",
            "-File",
            str(MOVE_CHECK),
            "-RepoRoot",
            str(clone),
            "-HomeDir",
            str(tmp_path / "home"),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    printed = [line for line in done.stdout.splitlines() if line == expected]
    assert printed == [expected]
    assert verify(store.root, printed[0]) == 0
