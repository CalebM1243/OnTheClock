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
        spread=0.0,
        settle=5.0,
        cpus="",
        advice_workers=1,
        prediction_workers=1,
        models=None,
        server_log=None,
        sleeper_budget=600,
        sunday=0,
        max_advised=0,
        out=None,
    )
    result = await run(args)
    # The alert names say why (errors or slowAdvice), and the times show how far over a
    # slow one was, so a flake on a busy runner is readable.
    waited = {kind: seen["advice"] for kind, seen in result["kinds"].items()}
    assert result["health"] == "ok", (result["alerts"], waited)
    for kind in ("snake", "auction", "espn"):
        seen = result["kinds"][kind]
        assert seen["picks"] == 3, kind
        assert (seen["noBoard"], seen["noAdvice"], seen["problems"]) == (0, 0, 0), seen
        assert seen["advice"]["max"] is not None, kind


@pytest.mark.chaos
@pytest.mark.timeout(240)  # a server to start, four accounts, one alert check
async def test_the_sunday_load_test_runs_four_accounts() -> None:
    args = argparse.Namespace(
        sunday=4,
        window=5.0,
        stay=0.0,
        live=False,
        pace=0.0,
        alert_wait=40.0,
        cpus="",
        advice_workers=1,
        max_advised=0,
        server_log=None,
    )
    result = await run(args)
    assert result["setupProblems"] == [], result["setupProblems"]
    assert (result["pageRequests"], result["refused"]) == (8, 0), result["refusalNotes"]
    assert result["unknownPaths"] == {}, result["unknownPaths"]
    assert result["sleeperCallsPerAccount"]["mean"] > 5
    assert result["alertsSent"] >= 2, result  # both accounts with alerts on were told
    assert result["alertAccountsReached"] == 2


@pytest.mark.chaos
@pytest.mark.timeout(240)  # a server to start, six accounts, a few reads again
async def test_the_live_sunday_load_test_runs_six_accounts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # ESPN players are matched to Sleeper's through the news service, which tests switch off.
    monkeypatch.setenv("ONTHECLOCK_ESPN_INJURY_NEWS", "true")
    args = argparse.Namespace(
        sunday=6,
        window=3.0,
        stay=7.0,
        live=True,
        pace=2.0,
        alert_wait=0.0,
        cpus="",
        advice_workers=1,
        max_advised=0,
        server_log=None,
    )
    result = await run(args)
    assert result["setupProblems"] == [], result["setupProblems"]
    assert result["refused"] == 0, result["refusalNotes"]
    assert result["unknownPaths"] == {}, result["unknownPaths"]
    assert result["seconds"]["again"]["p95"] is not None
    seen = result["answersWith"]
    assert seen["statLines"] > 0, seen
    assert seen["minutesLeft"] > 0, seen
    assert result["espnAccounts"] == 2
    assert seen["espnCounted"] == seen["espnLineups"] > 0, seen


@pytest.mark.chaos
@pytest.mark.timeout(240)  # a server to start, six accounts, a few pages each
async def test_the_visit_load_test_runs_six_accounts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ONTHECLOCK_ESPN_INJURY_NEWS", "true")
    args = argparse.Namespace(
        sunday=6,
        window=3.0,
        stay=8.0,
        live=False,
        visit=True,
        pace=2.0,
        alert_wait=0.0,
        cpus="",
        advice_workers=1,
        max_advised=0,
        server_log=None,
    )
    result = await run(args)
    assert result["setupProblems"] == [], result["setupProblems"]
    assert result["refused"] == 0, result["refusalNotes"]
    assert result["unknownPaths"] == {}, result["unknownPaths"]
    assert result["visit"], result
    assert result["live"], result
    assert result["seconds"]["thisWeek"]["p95"] is not None
    opened = [s for s, spread in result["seconds"].items() if spread["p95"] is not None]
    assert len(opened) > 4, result["seconds"]  # several different pages, not only one
