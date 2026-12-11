"""Checks against the real Sleeper API. Skipped unless explicitly enabled:

    ONTHECLOCK_LIVE_TESTS=1 ONTHECLOCK_LIVE_DRAFT_ID=<a mock draft id> uv run pytest tests/live

Use these to confirm the "(guess)" items in the Sleeper API notes against real data.
"""

from __future__ import annotations

import os

import pytest

from ontheclock.adapters.sleeper import SleeperClient, SleeperDraftSource

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("ONTHECLOCK_LIVE_TESTS") != "1", reason="set ONTHECLOCK_LIVE_TESTS=1"
    ),
]


@pytest.fixture
def draft_id() -> str:
    value = os.environ.get("ONTHECLOCK_LIVE_DRAFT_ID")
    if not value:
        pytest.skip("set ONTHECLOCK_LIVE_DRAFT_ID")
    return value


async def test_real_draft_maps_cleanly(draft_id: str, caplog: pytest.LogCaptureFixture) -> None:
    async with SleeperClient() as client:
        source = SleeperDraftSource(client, draft_id)
        context = await source.load_context()
        picks = await source.fetch_picks(context)

    assert context.settings.teams >= 2
    assert [p.pick_no for p in picks] == list(range(1, len(picks) + 1))
    if context.has_pick_order:
        for pick in picks:
            assert pick.manager.platform_id == context.owner_of_pick(pick.pick_no)
    # A warning here means our pick-order math disagrees with Sleeper's board.
    assert "we computed" not in caplog.text
