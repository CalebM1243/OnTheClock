"""A made-up league history with known talent, for testing the backtest machinery."""

from __future__ import annotations

import random
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from ontheclock.nflverse.cache import Cache

from .helpers import cache_of, game_row, stat_row

QUOTAS = {"QB": 6, "RB": 12, "WR": 12, "TE": 6}
POSITION_TALENT = {"QB": 18.0, "RB": 12.0, "WR": 11.0, "TE": 8.0}


@contextmanager
def world(
    tmp_path: Path,
    *,
    seasons: range,
    per_position: int = 14,
    seed: int = 1,
    noise: float = 4.0,
    old_classes: bool = False,
) -> Iterator[Cache]:
    """Each player has a fixed talent (points per game) and plays most weeks; weekly points
    are talent plus noise. A rookie class of three per position (rounds 1-3) arrives each
    year with average talent and no history."""
    rng = random.Random(seed)  # noqa: S311
    talent: dict[str, float] = {}
    position: dict[str, str] = {}
    start: dict[str, int] = {}

    def add(pid: str, pos: str, year: int) -> None:
        talent[pid] = POSITION_TALENT[pos] * rng.uniform(0.5, 1.5)
        position[pid] = pos
        start[pid] = year

    for pos in QUOTAS:
        for i in range(per_position):
            add(f"{pos}{i}", pos, seasons.start)
    draft: list[str] = []
    if old_classes:  # drafted before the history starts: no first-year line anywhere
        for year in range(seasons.start - 6, seasons.start):
            for pos in QUOTAS:
                for rnd in (1, 2, 3):
                    pid = f"OLD{year}{pos}{rnd}"
                    draft.append(f"{year},{rnd},{rnd},T{rnd},{pid},{pos},{pid}")
    for year in seasons:
        for pos in QUOTAS:
            for rnd in (1, 2, 3):
                pid = f"R{year}{pos}{rnd}"
                add(pid, pos, year)
                draft.append(f"{year},{rnd},{rnd},T{rnd},{pid},{pos},{pid}")
    stats: dict[int, list[str]] = {}
    for year in seasons:
        rows: list[str] = []
        for pid, pos in position.items():
            if start[pid] > year:
                continue
            for week in range(1, 18):
                if rng.random() < 0.15:
                    continue  # missed
                pts = max(0.0, talent[pid] + rng.gauss(0, noise))
                rows.append(
                    stat_row(
                        pid,
                        year,
                        week,
                        f"T{zlib.crc32(pid.encode()) % 5}",
                        position=pos,
                        ppr=f"{pts:.2f}",
                        std=f"{pts * 0.8:.2f}",
                    )
                )
        stats[year] = rows
    games = [game_row(y, 1, "T0", "T1") for y in seasons]
    with cache_of(tmp_path, stats=stats, games=games, draft=draft) as cache:
        yield cache
