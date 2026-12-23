"""The load test itself still runs: one draft of each kind, a few picks, the small
made-up models (CI's chaos job; docs/CAPACITY.md has the real runs)."""

from __future__ import annotations

import argparse

import pytest

from tests.load.run import run


@pytest.mark.chaos
@pytest.mark.timeout(120)  # a server to start, three drafts, a few picks
async def test_the_load_test_runs_one_draft_of_each_kind() -> None:
    args = argparse.Namespace(
        snake=1,
        fed=False,
        auction=1,
        espn=1,
        picks=3,
        every=2.0,
        settle=5.0,
        cpus="",
        advice_workers=1,
        models=None,
        server_log=None,
        sleeper_budget=600,
        out=None,
    )
    result = await run(args)
    # The alert names say why (errors or slowAdvice), so a flake on a busy runner is readable.
    assert result["health"] == "ok", result["alerts"]
    for kind in ("snake", "auction", "espn"):
        seen = result["kinds"][kind]
        assert seen["picks"] == 3, kind
        assert (seen["noBoard"], seen["noAdvice"], seen["problems"]) == (0, 0, 0), seen
        assert seen["advice"]["max"] is not None, kind
