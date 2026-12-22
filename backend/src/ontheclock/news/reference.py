"""A player's earlier Sleeper projections, read from the dated snapshots, so that news is
priced against what Sleeper said before it (:func:`ontheclock.news.effects.adjust`)."""

from __future__ import annotations

from collections.abc import Collection

from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.adapters.sleeper.snapshots import SnapshotStore
from ontheclock.news.effects import Snapshot


def snapshot_history(
    store: SnapshotStore, season: str, player_ids: Collection[str]
) -> dict[str, list[Snapshot]]:
    """Each wanted player's PPR points in every snapshot of the season that lists him,
    stamped with when it was taken. An ``unchanged`` day counts (Sleeper still served
    it); each stored file is read once."""
    wanted = set(player_ids)
    files: dict[str, dict[str, float]] = {}
    history: dict[str, list[Snapshot]] = {player: [] for player in wanted}
    for entry in store.entries(season):
        if entry.file not in files:
            rows = STAT_ROWS.validate_python(store.load(entry))
            files[entry.file] = {
                row.player_id: row.stats["pts_ppr"]
                for row in rows
                if row.player_id in wanted and row.stats.get("pts_ppr") is not None
            }
        for player, points in files[entry.file].items():
            history[player].append(Snapshot(entry.taken_at, points))
    return history
