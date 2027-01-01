"""Pins for the finished-season rules (issue #813): each fails when its rule is removed."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import time_machine
from fastapi.testclient import TestClient

from ontheclock.alerts_push.espn import EspnReader, EspnWaiverReader
from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import League
from ontheclock.api.waivers import espn_tab
from ontheclock.keep_seconds import SEASON_OVER_SECONDS, WEEK_SECONDS
from tests.unit.test_alerts_espn import NOW, SCHEDULE, kept
from tests.unit.test_espn_injury_news import SNAPSHOT, WEEK
from tests.unit.test_espn_sleeper_word import ROUTE, _app, _raw
from tests.unit.test_history_kept_after_season import _history, _over

# A day in the 2026 season: from 12 January the server takes that season as over.
IN_SEASON = "2026-10-13T17:00:00Z"
DEC = datetime(2026, 12, 20, tzinfo=UTC)


def test_the_alert_tab_still_answers_for_a_finished_league() -> None:
    """The phone alerts read the tab itself: it must not raise for a finished league (the
    reader then says nothing)."""
    with TestClient(_app()) as api:
        raw = _raw(period=18, finalScoringPeriod=17)
        sent = api.post(f"{ROUTE}/waivers", content=json.dumps(raw))
        assert sent.status_code == 200
        (caller,) = api.app.state.espn_waivers._by_caller  # type: ignore[attr-defined]
        found = asyncio.run(espn_tab(api.app, caller, "11111111"))  # type: ignore[arg-type]
    assert found is not None


def test_the_waiver_reader_uses_the_nfl_week_too() -> None:
    """ESPN still at the last week while the NFL moved on: nothing to alert about, and
    no "open ESPN" nudge either."""
    body: dict[str, Any] = {**SNAPSHOT, "finalScoringPeriod": WEEK}
    league = League("espn", "11111111", zone="America/Chicago")

    async def tab(account: int, league_id: str) -> Any:
        return object(), kept(week=WEEK + 1, body=body)

    over = SCHEDULE.__class__(**{**SCHEDULE.__dict__, "week": WEEK + 1})
    found = asyncio.run(EspnWaiverReader(tab, clock=lambda: NOW)(1, league, over))
    assert found.advice is None
    assert not found.failed
    assert not found.say


def test_a_season_is_over_by_its_own_size_and_by_week_18() -> None:
    """Playoff rounds follow the teams there are (2 teams: one round), and no league's last
    week is past the NFL's 18th."""
    two = _history(15, regularWeeks=13, playoffTeams=8)
    two["teams"] = two["teams"][:2]
    assert _over(two, DEC)  # 13 + 1 round = 14
    full = _history(15, regularWeeks=13, playoffTeams=8)
    assert not _over(full, DEC)  # 12 teams: 13 + 3 rounds = 16
    assert _over(_history(18, regularWeeks=17, playoffTeams=6), DEC)  # capped at 18, not 20
    assert not _over(_history(17, regularWeeks=17, playoffTeams=6), DEC)


def test_a_finished_league_is_kept_for_months_in_every_store_through_the_routes() -> None:
    raw = _history(14, regularWeeks=11, playoffTeams=4)
    with TestClient(_app()) as api:
        assert api.post("/api/v1/espn/leagues/11111111/transactions", json=raw).status_code == 200
        (caller,) = api.app.state.power_store._by_caller  # type: ignore[attr-defined]
        state = api.app.state  # type: ignore[attr-defined]
        assert state.power_store.get(caller, "11111111").keep == SEASON_OVER_SECONDS
        assert state.espn_playoff_odds.get(caller, "11111111").keep == SEASON_OVER_SECONDS
        card = state.espn_transactions.get(caller, "11111111")
        assert card is not None
        assert card.keep == SEASON_OVER_SECONDS


@time_machine.travel(IN_SEASON)
def test_a_league_still_playing_is_kept_a_week() -> None:
    raw = _history(5, regularWeeks=14, playoffTeams=6)
    raw["weeks"] = raw["weeks"][:5]
    with TestClient(_app()) as api:
        assert api.post("/api/v1/espn/leagues/11111111/transactions", json=raw).status_code == 200
        (caller,) = api.app.state.power_store._by_caller  # type: ignore[attr-defined]
        kept = api.app.state.power_store.get(caller, "11111111")  # type: ignore[attr-defined]
        assert kept.keep == WEEK_SECONDS


def test_the_alert_reader_also_goes_quiet_when_the_nfl_has_moved_past_the_last_week() -> None:
    body: dict[str, Any] = {**SNAPSHOT, "finalScoringPeriod": WEEK}
    over = SCHEDULE.__class__(**{**SCHEDULE.__dict__, "week": WEEK + 1})

    async def keeper(account: int, league_id: str) -> Any:
        return kept(week=WEEK + 1, body=body)

    async def reporter(season: int, week: int, max_age: float) -> None:
        return None

    async def week_of(snapshot: Any, read_at: datetime, latest: Any) -> Any:
        raise AssertionError("a finished league is not advised")

    league = League("espn", "11111111", zone="America/Chicago")
    found = asyncio.run(EspnReader(keeper, reporter, week_of, clock=lambda: NOW)(1, league, over))
    assert found == Read(last_week=SCHEDULE.season * 100 + WEEK)


def test_the_start_of_the_season_over_sentence_is_what_the_pages_match() -> None:
    """The web pages (clients/src/league/season-over.ts) recognise the sentence by its
    start; changing it here breaks Lineup, Waivers and Trades of finished leagues (#961)."""
    from ontheclock.waivers.season_end import season_over_text

    assert season_over_text(17).startswith("This league's season ended after week")
    assert season_over_text(18).startswith("This league's season ended after week")
