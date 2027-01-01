"""A kept Sunday (:mod:`ontheclock.inseason.live_day`) played back with a moved clock.

The full day is Sleeper's data and stays out of the repository: copy it with
``ontheclock captures pull`` and name the folder in ``OTC_LIVE_DAY``.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from ontheclock.inseason.live_day import read_day


class Replay:
    """Answers as Sleeper did at ``now``: set it to any moment, forwards or back."""

    def __init__(self, path: Path) -> None:
        self.lines, _ = read_day(path)
        if not self.lines:
            raise ValueError(f"no live day in {path}")
        self.times = [datetime.fromisoformat(line["takenAt"]) for line in self.lines]
        self.now = self.times[0]

    def _upto(self) -> list[dict[str, Any]]:
        return [line for line, at in zip(self.lines, self.times, strict=True) if at <= self.now]

    async def get_raw_nfl_state(self) -> dict[str, Any]:
        first = self.lines[0]
        return {"season": str(first["season"]), "week": first["week"], "season_type": "regular"}

    async def get_raw_scores(self, season: int, week: int) -> Any:
        seen = self._upto()
        return (seen[-1] if seen else self.lines[0])["scores"]

    async def get_raw_week_stats(self, season: str, week: int, *, fresh: bool = False) -> Any:
        rows: dict[str, Any] = {}
        for line in self._upto():
            if line["whole"]:
                rows = {}
            rows.update({row["player_id"]: row for row in line["stats"]})
            for gone in line["gone"]:
                rows.pop(gone, None)
        return list(rows.values())


def reopened(replay: Replay) -> list[str]:
    """Games the day showed over and later not over."""
    over: set[str] = set()
    found = []
    for line in replay.lines:
        for game in line["scores"]:
            data = game.get("metadata") or {}
            name = f"{data.get('away_team')} at {data.get('home_team')}"
            if data.get("is_over") is True:
                over.add(name)
            elif name in over:
                found.append(name)
    return found


async def drops(replay: Replay, stat: str = "pts_ppr") -> list[tuple[datetime, str, float, float]]:
    """Each time a player's total went down: ``(when, player, from, to)``."""
    best: dict[str, float] = {}
    found = []
    for at in replay.times:
        replay.now = at
        for row in await replay.get_raw_week_stats("", 0):
            value = row["stats"].get(stat)
            if isinstance(value, int | float):
                pid = row["player_id"]
                if value < best.get(pid, value):
                    found.append((at, pid, best[pid], value))
                best[pid] = value
    return found
