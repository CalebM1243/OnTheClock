"""A finished ESPN league has no week to advise (issue #813)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.alerts_push.espn import EspnWaiverReader
from ontheclock.alerts_push.store import League
from ontheclock.waivers.espn import season_ended
from ontheclock.waivers.espn_news import PAST_SEASON, EspnNews
from ontheclock.waivers.season_end import season_over_text
from tests.unit.test_alerts_espn import NOW, SCHEDULE, kept, news
from tests.unit.test_alerts_espn import read as espn_read
from tests.unit.test_espn_injury_news import SNAPSHOT, WEEK
from tests.unit.test_espn_sleeper_word import ROUTE, _app, _raw, _snapshot

TEXT = "This league's season ended after week 17. The pages under More still work."


@pytest.mark.parametrize(
    ("final", "period", "now", "over"),
    [
        (17, 17, None, False),  # the last week itself
        (17, 17, 17, False),
        (17, 18, None, True),  # ESPN moved on to 18
        (17, 17, 18, True),  # the NFL moved on, ESPN still at 17
        (18, 18, 18, False),  # a league that plays week 18
        (None, 18, 99, False),  # a last week nobody said: as today
    ],
)
def test_the_last_week_is_behind_us(
    final: int | None, period: int, now: int | None, over: bool
) -> None:
    snapshot = _snapshot(period=period, finalScoringPeriod=final)
    assert season_ended(snapshot, now) is over


def test_the_text_names_the_last_week() -> None:
    assert season_over_text(17) == TEXT


def test_the_nfl_week_now_is_past_any_league_after_the_season() -> None:
    class State(EspnNews):
        def __init__(self, state: tuple[str, str, int]) -> None:
            self._answer = state
            self._read_seconds = 5.0

        async def _nfl_state(self) -> tuple[str, str, int]:
            return self._answer

    def week(state: tuple[str, str, int]) -> int | None:
        return asyncio.run(State(state).week_now(2026))

    assert week(("2026", "regular", 18)) == 18
    assert week(("2026", "post", 1)) == PAST_SEASON
    assert week(("2027", "pre", 0)) == PAST_SEASON
    assert week(("2025", "regular", 4)) is None


def _post(api: TestClient, **change: Any) -> None:
    raw = _raw(**change)
    assert api.post(f"{ROUTE}/waivers", content=json.dumps(raw)).status_code == 200


@pytest.mark.parametrize("tab", ["waivers", "lineup", "trade-league"])
def test_a_finished_league_gets_a_plain_answer_on_every_advice_tab(tab: str) -> None:
    with TestClient(_app()) as api:
        _post(api, period=18, finalScoringPeriod=17)
        answer = api.get(f"{ROUTE}/{tab}")
    assert answer.status_code == 409
    assert answer.json()["detail"] == TEXT


@pytest.mark.parametrize("change", [{"period": 18, "finalScoringPeriod": 18}, {"period": 17}])
def test_a_league_that_plays_on_or_doesnt_say_is_advised_as_before(change: dict[str, int]) -> None:
    with TestClient(_app()) as api:
        _post(api, **change)
        answer = api.get(f"{ROUTE}/waivers")
    assert answer.status_code != 409 or answer.json()["detail"] != TEXT


def test_no_kickoff_alert_goes_out_for_a_finished_league() -> None:
    over = {**SNAPSHOT, "finalScoringPeriod": WEEK - 1}
    found = espn_read(kept(body=over), news())
    assert found.week is None
    assert not found.failed
    assert not found.missing
    live = {**SNAPSHOT, "finalScoringPeriod": WEEK}
    assert espn_read(kept(body=live), news()).week is not None


def test_nor_a_waiver_alert() -> None:
    over = {**SNAPSHOT, "finalScoringPeriod": WEEK - 1}
    league = League("espn", "11111111", zone="America/Chicago")

    async def tab(account: int, league_id: str) -> Any:
        return object(), kept(body=over)

    found = asyncio.run(EspnWaiverReader(tab, clock=lambda: NOW)(1, league, SCHEDULE))
    assert found.advice is None
    assert not found.failed
    assert not found.say
