"""The counts made from the NFL's play file run once each, with or without kept files."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from ontheclock import main
from ontheclock.config import Settings


@pytest.mark.parametrize("keeps", [True, False])
def test_each_count_runs_once(keeps: bool, tmp_path: Path) -> None:
    app = main.create_app(Settings(kept_dir=tmp_path if keeps else None))

    async def running() -> list[str]:
        async with main._public_files_kept(app):
            return [task.get_name() for task in asyncio.all_tasks()]

    names = asyncio.run(running())
    assert names.count("near-goal") == 1
    assert names.count("offenses") == 1
