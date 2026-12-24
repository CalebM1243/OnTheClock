"""Server memory on a small plan (#1020): shared field sets for parsed rows, and the
container's memory limit and peak on /healthz."""

from __future__ import annotations

from pathlib import Path

import httpx

from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL, SleeperClient
from ontheclock.adapters.sleeper.projections import STAT_ROWS, share_field_sets
from ontheclock.sessions.planning import memory_mb
from tests.conftest import FakeSleeperAPI

PAYLOAD = [
    {
        "player_id": "1",
        "stats": {"pts_ppr": 10.0},
        "player": {"first_name": "A", "position": "QB", "metadata": {"rookie_year": "2020"}},
        "season": "2026",
    },
    {
        "player_id": "2",
        "stats": {"pts_ppr": 12.0},
        "player": {"first_name": "B", "position": "RB", "metadata": {"rookie_year": "2021"}},
        "season": "2026",
    },
    {"player_id": "3", "stats": {}, "player": {"first_name": "C"}},
    {"player_id": "4"},
]


def test_rows_with_the_same_fields_share_one_set_and_read_the_same() -> None:
    plain = STAT_ROWS.validate_python(PAYLOAD)
    shared = share_field_sets(STAT_ROWS.validate_python(PAYLOAD))
    assert shared == plain
    assert STAT_ROWS.dump_python(shared) == STAT_ROWS.dump_python(plain)
    assert STAT_ROWS.dump_python(shared, exclude_unset=True) == STAT_ROWS.dump_python(
        plain, exclude_unset=True
    )
    assert [r.model_fields_set for r in shared] == [r.model_fields_set for r in plain]
    first, second = shared[0], shared[1]
    assert first.model_fields_set is second.model_fields_set
    assert first.player is not None
    assert second.player is not None
    assert first.player.model_fields_set is second.player.model_fields_set
    assert first.player.metadata is not None
    assert second.player.metadata is not None
    assert first.player.metadata.model_fields_set is second.player.metadata.model_fields_set


def test_rows_with_different_fields_do_not_share_a_set() -> None:
    shared = share_field_sets(STAT_ROWS.validate_python(PAYLOAD))
    assert shared[0].model_fields_set is not shared[2].model_fields_set
    assert shared[2].model_fields_set is not shared[3].model_fields_set
    assert shared[2].model_fields_set == {"player_id", "stats", "player"}
    assert shared[3].model_fields_set == {"player_id"}
    assert share_field_sets([]) == []


def _cgroup(root: Path, folder: str, files: dict[str, str]) -> None:
    (root / folder).mkdir(exist_ok=True)
    for name, text in files.items():
        (root / folder / name).write_text(text)


MB = 1 << 20


def test_memory_limit_and_peak_from_cgroup_v2(tmp_path: Path) -> None:
    assert memory_mb(tmp_path) == {}
    _cgroup(
        tmp_path,
        ".",
        {
            "memory.max": f"{512 * MB}\n",
            "memory.peak": f"{433 * MB + 5}\n",
            "memory.current": f"{400 * MB}\n",
            "memory.stat": f"anon 1\ninactive_file {100 * MB}\n",
        },
    )
    assert memory_mb(tmp_path) == {
        "memoryLimitMb": 512,
        "memoryPeakMb": 433,
        "memoryUsedMb": 300,  # file pages the system can take back are not counted
    }


def test_memory_limit_and_peak_from_cgroup_v1(tmp_path: Path) -> None:
    _cgroup(
        tmp_path,
        "memory",
        {"memory.limit_in_bytes": f"{1024 * MB}\n", "memory.max_usage_in_bytes": f"{300 * MB}\n"},
    )
    assert memory_mb(tmp_path) == {"memoryLimitMb": 1024, "memoryPeakMb": 300}


def test_no_limit_shows_only_the_peak(tmp_path: Path) -> None:
    _cgroup(tmp_path, ".", {"memory.max": "max\n", "memory.peak": f"{200 * MB}\n"})
    assert memory_mb(tmp_path) == {"memoryPeakMb": 200}
    (tmp_path / "memory.peak").unlink()
    assert memory_mb(tmp_path) == {}


def test_v1_no_limit_number_and_odd_files_show_nothing(tmp_path: Path) -> None:
    _cgroup(
        tmp_path,
        "memory",
        {"memory.limit_in_bytes": "9223372036854771712\n", "memory.max_usage_in_bytes": "x\n"},
    )
    assert memory_mb(tmp_path) == {}


def test_v1_limit_peak_and_use_all_show(tmp_path: Path) -> None:
    _cgroup(
        tmp_path,
        "memory",
        {
            "memory.limit_in_bytes": f"{512 * MB}\n",
            "memory.max_usage_in_bytes": f"{512 * MB}\n",
            "memory.usage_in_bytes": f"{500 * MB}\n",
            "memory.stat": f"total_rss 1\ntotal_inactive_file {110 * MB}\n",
        },
    )
    assert memory_mb(tmp_path) == {
        "memoryLimitMb": 512,
        "memoryPeakMb": 512,
        "memoryUsedMb": 390,
    }


async def test_the_client_hands_back_rows_that_share_their_field_sets(
    fake_sleeper: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    """Held, so that removing the sharing from the client's path fails a test."""
    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        return_value=httpx.Response(200, json=PAYLOAD)
    )
    rows = await sleeper_client.get_season_projections("2027")
    assert [row.player_id for row in rows] == ["1", "2", "3", "4"]
    assert rows[0].model_fields_set is rows[1].model_fields_set
    assert rows[0].model_fields_set is not rows[2].model_fields_set
    assert rows[0].player is not None
    assert rows[1].player is not None
    assert rows[0].player.model_fields_set is rows[1].player.model_fields_set
