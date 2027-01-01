"""Yesterday's order of each ranking, so that the page can say who moved (issue #2196).

One small file of player ids, days only: no account, league or person in it. A file that
can't be read or written costs the arrows and nothing else."""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

_log = logging.getLogger(__name__)

FILE = "rankings-places.json"
KEPT_PLACES = 250
"""The most players of one list whose place is kept."""
KEPT_DAYS = 2
"""Today's and yesterday's."""


class Places:
    def __init__(self, directory: Path | None) -> None:
        self._path = None if directory is None else directory / FILE
        self._days: dict[str, dict[str, list[str]]] = self._read()

    def _read(self) -> dict[str, dict[str, list[str]]]:
        if self._path is None or not self._path.is_file():
            return {}
        try:
            held = json.loads(self._path.read_text("utf-8"))
            return {
                str(day): {str(k): [str(p) for p in ids] for k, ids in lists.items()}
                for day, lists in held.items()
            }
        except (OSError, ValueError, AttributeError, TypeError):
            _log.warning("the kept rankings can't be read", exc_info=True)
            return {}

    def moves(self, key: str, today: date, order: Sequence[str]) -> dict[str, int]:
        """Places each player rose (below 0: fell) since yesterday's first reading of
        ``key``; empty when none was kept. Today's first reading is kept for tomorrow."""
        self._keep(key, today, order)
        before = self._days.get((today - timedelta(days=1)).isoformat(), {}).get(key)
        if before is None:
            return {}
        was = {player: at for at, player in enumerate(before)}
        return {p: was[p] - at for at, p in enumerate(order) if p in was}

    def _keep(self, key: str, today: date, order: Sequence[str]) -> None:
        day = today.isoformat()
        if key in self._days.get(day, {}):
            return
        self._days.setdefault(day, {})[key] = list(order[:KEPT_PLACES])
        for old in sorted(self._days)[:-KEPT_DAYS]:
            del self._days[old]
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            part = self._path.with_suffix(".part")
            part.write_text(json.dumps(self._days), "utf-8")
            part.replace(self._path)
        except OSError:
            _log.warning("the rankings can't be kept", exc_info=True)
