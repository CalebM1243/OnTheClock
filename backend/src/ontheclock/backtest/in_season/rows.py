"""Each stage's rows on disk, one line a league, so a run that died goes on."""

from __future__ import annotations

import json
import os
import traceback
from collections.abc import Iterator
from pathlib import Path
from typing import Any


class Rows:
    def __init__(self, folder: Path, stage: str) -> None:
        self.path = folder / f"{stage}.jsonl"
        self._done = folder / f"{stage}.done"

    @property
    def finished(self) -> bool:
        return self._done.is_file()

    def finish(self) -> None:
        self._done.write_text("")

    def saved(self) -> set[str]:
        """The leagues already saved. A line cut off when the run died is dropped."""
        if not self.path.is_file():
            return set()
        kept = []
        cut = False
        for line in self.path.read_text("utf-8").splitlines(keepends=True):
            try:
                if not line.endswith("\n"):
                    raise ValueError("cut off")
                json.loads(line)
            except ValueError:
                cut = True
                break
            kept.append(line)
        if cut:
            part = self.path.with_suffix(".part")
            part.write_text("".join(kept), "utf-8")
            os.replace(part, self.path)
        return {json.loads(line)["league"] for line in kept}

    def add(self, league: str, row: dict[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"league": league, **row}) + "\n")

    def _all(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        lines = self.path.read_text("utf-8").splitlines()
        return sorted((json.loads(x) for x in lines), key=lambda r: r["league"])

    def read(self) -> Iterator[dict[str, Any]]:
        """Every league's row, by league, whatever order they were worked out in. A league
        that raised an error (:func:`failure`) has no row here: it is left out."""
        yield from (row for row in self._all() if FAILED not in row)

    def failures(self) -> list[dict[str, str]]:
        """What each failed league raised: ``{"type": ..., "at": "file.py:line"}``."""
        return [row[FAILED] for row in self._all() if FAILED in row]


def compare(first: Rows, second: Rows) -> tuple[int, int]:
    """How many leagues that worked in both runs have the same row, and how many differ.
    Nothing of a row is returned or printed."""
    before = {row["league"]: row for row in first.read()}
    same = differ = 0
    for row in second.read():
        if (other := before.get(row["league"])) is not None:
            same += other == row
            differ += other != row
    return same, differ


FAILED = "failed"
"""The key of a league's saved row when it raised an error."""


def failure(exc: BaseException) -> dict[str, Any]:
    """A failed league's row: the error's type and where it was raised, never its message
    (which can hold numbers)."""
    where = "unknown"
    root = Path(__file__).resolve().parents[2]  # the ontheclock package
    frames = traceback.extract_tb(exc.__traceback__)
    if frames:
        inside = [f for f in frames if Path(f.filename).resolve().is_relative_to(root)]
        last = (inside or frames)[-1]
        name = Path(last.filename).resolve()
        shown = name.relative_to(root).as_posix() if name.is_relative_to(root) else name.name
        where = f"{shown}:{last.lineno}"
    return {FAILED: {"type": type(exc).__name__, "at": where}}
