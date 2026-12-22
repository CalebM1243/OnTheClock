"""Earlier projections read back from real snapshot files."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ontheclock.adapters.sleeper.snapshots import SnapshotStore
from ontheclock.news.effects import Snapshot
from ontheclock.news.reference import snapshot_history

DAY = datetime(2027, 8, 1, 12, 0, tzinfo=UTC)


def payload(points: float) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [
        {"player_id": str(i), "season": "2027", "stats": {"pts_ppr": float(i)}} for i in range(120)
    ]
    rows[0]["stats"] = {"pts_ppr": points}
    rows[1]["stats"] = {"adp_ppr": 5.0}  # listed, but with no points
    return rows


def test_each_snapshot_gives_the_players_points_at_its_time(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    store.record("2027", payload(200.0), DAY)
    store.record("2027", payload(200.0), DAY + timedelta(days=1))  # unchanged
    store.record("2027", payload(150.0), DAY + timedelta(days=2))
    found = snapshot_history(store, "2027", ["0", "1", "999"])
    assert found["0"] == [
        Snapshot(DAY, 200.0),
        Snapshot(DAY + timedelta(days=1), 200.0),
        Snapshot(DAY + timedelta(days=2), 150.0),
    ]
    assert found["1"] == []
    assert found["999"] == []
    assert snapshot_history(store, "2026", ["0"]) == {"0": []}
