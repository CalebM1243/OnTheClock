"""Each stage's rows on disk, one line a league, so a run that died goes on."""

from __future__ import annotations

import json
import os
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

    def read(self) -> Iterator[dict[str, Any]]:
        """Every league's row, by league, whatever order they were worked out in."""
        if not self.path.is_file():
            return
        lines = self.path.read_text("utf-8").splitlines()
        yield from sorted((json.loads(x) for x in lines), key=lambda r: r["league"])
