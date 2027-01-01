"""A keeper that stops is said on /healthz: what it misses can't be fetched later."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from ontheclock.board.snapshots import FAILED_LOOKS, AdpSnapshotLoop
from ontheclock.club_changes import ClubChanges
from ontheclock.main import KEEPER_STALE_DAYS, _keepers_health


def loop_with(clubs: Any) -> AdpSnapshotLoop:
    return AdpSnapshotLoop(None, lambda: None, clubs=clubs)  # type: ignore[arg-type]


def test_a_day_of_failed_looks_is_a_stop_and_one_good_look_ends_it() -> None:
    broken = [True]

    async def keep(today: date) -> None:
        if broken[0]:
            raise OSError("down")

    loop = loop_with(keep)

    async def run(times: int) -> None:
        for _ in range(times):
            await loop.run_once()

    asyncio.run(run(FAILED_LOOKS - 1))
    assert loop.failing() == []
    asyncio.run(run(1))
    assert loop.failing() == ["club changes"]
    broken[0] = False
    asyncio.run(run(1))
    assert loop.failing() == []


def app_with(loop: AdpSnapshotLoop | None, clubs: ClubChanges) -> Any:
    return SimpleNamespace(state=SimpleNamespace(keepers=loop, club_changes=clubs))


def test_a_list_not_looked_at_for_days_is_said(tmp_path: Path) -> None:
    today = datetime.now(UTC).date()
    old = ClubChanges(tmp_path / "clubs.json")
    old.look({}, today - timedelta(days=KEEPER_STALE_DAYS + 2))
    assert _keepers_health(app_with(loop_with(None), old)) == {"keepersStopped": ["club changes"]}
    old.look({}, today)
    assert _keepers_health(app_with(loop_with(None), old)) == {}


def test_nothing_is_said_before_the_first_look_or_without_keepers(tmp_path: Path) -> None:
    never = ClubChanges(tmp_path / "clubs.json")
    assert never.last_day() is None
    assert _keepers_health(app_with(loop_with(None), never)) == {}
    assert _keepers_health(app_with(None, never)) == {}
