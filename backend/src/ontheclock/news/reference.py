"""The dated copies of Sleeper's season projections: the daily snapshots on the owner's
PC (:mod:`ontheclock.adapters.sleeper.snapshots`) and the captures the server takes
(:mod:`ontheclock.inseason.store`, copied down by ``admin captures pull``). News is priced
against what Sleeper said before it (:func:`ontheclock.news.effects.adjust`), and the 2027
test's forecasts start from the newest copy at the cutoff (:mod:`ontheclock.news.arms`)."""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.adapters.sleeper.snapshots import SnapshotError, SnapshotStore
from ontheclock.inseason.store import CaptureStore
from ontheclock.news.effects import Snapshot

Store = SnapshotStore | CaptureStore
Rows = dict[str, dict[str, Any]]


@dataclass(frozen=True)
class Copy:
    """One time Sleeper was seen serving a season's projections."""

    taken_at: datetime
    where: str
    """``snapshots`` (the PC) or ``captures`` (the server)."""
    sha256: str
    path: Path
    """The stored file: two copies with one path hold the same payload."""
    load: Callable[[], Any]

    @property
    def name(self) -> str:
        return f"{self.where} {self.taken_at.isoformat()}"


def copies(
    stores: Store | Sequence[Store], season: str, cutoff: datetime | None = None
) -> list[Copy]:
    """Every store's copies of the season, oldest first, never one taken after ``cutoff``.
    A day Sleeper had not changed (``unchanged``) counts: it was still serving that."""
    found: list[Copy] = []
    for store in [stores] if isinstance(stores, SnapshotStore | CaptureStore) else stores:
        if isinstance(store, SnapshotStore):
            found += [
                Copy(e.taken_at, "snapshots", e.sha256, store.root / e.file, partial(store.load, e))
                for e in store.entries(season)
            ]
        else:
            problems = store.verify()
            if problems:
                raise SnapshotError(f"{store.manifest}: {problems[0]}")
            found += [
                Copy(e.taken_at, "captures", e.sha256, store.root / e.file, partial(store.load, e))
                for e in store.entries("season-projections", season)
            ]
    if cutoff is not None:
        found = [c for c in found if c.taken_at <= cutoff]
    return sorted(found, key=lambda c: (c.taken_at, c.where))


def projected_rows(copy: Copy, season: str) -> Rows:
    """The copy's rows that have PPR points, by player id, as Sleeper sent them. A server
    capture only keeps those, so this makes both stores give the same rows."""
    raw = copy.load()
    parsed = STAT_ROWS.validate_python(raw)
    rows: Rows = {}
    for row, sent in zip(parsed, raw, strict=True):
        if row.season and row.season != season:
            raise SnapshotError(f"{copy.name} holds season {row.season}, not {season}")
        if row.stats.get("pts_ppr") is not None:
            rows[row.player_id] = sent
    return rows


def snapshot_history(
    stores: Store | Sequence[Store],
    season: str,
    player_ids: Collection[str],
    cutoff: datetime | None = None,
) -> dict[str, list[Snapshot]]:
    """Each wanted player's PPR points in every copy of the season that lists him,
    stamped with when it was taken, merged by time from all the stores. Each stored file
    is read once; a copy after ``cutoff`` is never read."""
    wanted = set(player_ids)
    files: dict[Path, dict[str, float]] = {}
    history: dict[str, list[Snapshot]] = {player: [] for player in wanted}
    for copy in copies(stores, season, cutoff):
        if copy.path not in files:
            files[copy.path] = {
                row.player_id: row.stats["pts_ppr"]
                for row in STAT_ROWS.validate_python(copy.load())
                if row.player_id in wanted and row.stats.get("pts_ppr") is not None
            }
        for player, points in files[copy.path].items():
            history[player].append(Snapshot(copy.taken_at, points, copy.name))
    return history
