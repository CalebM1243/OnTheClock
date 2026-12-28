"""Temporary folders in memory, and on the disk for the files about the disk (#2349)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import NamedTuple

import pytest

from tests.measure_heavy import listing, seconds_per_file
from tests.temp_folders import ON_DISK, ROOM_NEEDED, use_memory


class _Usage(NamedTuple):
    free: int


def test_memory_is_used_when_it_has_room(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "disk_usage", lambda _: _Usage(ROOM_NEEDED))
    environment: dict[str, str] = {}
    assert use_memory(environment, tmp_path)
    assert environment == {"PYTEST_DEBUG_TEMPROOT": str(tmp_path)}


def test_a_small_or_missing_one_and_a_named_place_are_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shutil, "disk_usage", lambda _: _Usage(64_000_000))
    assert not use_memory({}, tmp_path)
    assert not use_memory({}, tmp_path / "none")
    monkeypatch.setattr(shutil, "disk_usage", lambda _: _Usage(ROOM_NEEDED))
    named = {"PYTEST_DEBUG_TEMPROOT": "/elsewhere"}
    assert not use_memory(named, tmp_path)
    assert named["PYTEST_DEBUG_TEMPROOT"] == "/elsewhere"


def test_the_files_kept_on_the_disk_exist() -> None:
    here = Path(__file__).parent
    assert [name for name in ON_DISK if not (here / name).is_file()] == []


def test_the_list_of_slow_files_is_made_from_the_reports(tmp_path: Path) -> None:
    report = tmp_path / "part.xml"
    case = '<testcase file="tests/unit/{}" time="{}"/>'
    cases = case.format("a.py", 3.0) + case.format("a.py", 2.0) + case.format("b.py", 1.0)
    cases += case.format("c.py", 0.4)  # too quick to be worth a line
    report.write_text(f"<testsuites><testsuite>{cases}</testsuite></testsuites>")
    assert listing(seconds_per_file([report])) == '    "unit/a.py": 5,\n    "unit/b.py": 1,'
