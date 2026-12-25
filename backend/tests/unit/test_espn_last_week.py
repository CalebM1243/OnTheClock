"""No week past the league's last one is graded or kept (issue #1312)."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from tests.unit.test_espn_sleeper_word import _app
from tests.unit.test_history_kept_after_season import _history

ROUTE = "/api/v1/espn/leagues/11111111/transactions"


def _season(weeks: int, **more: Any) -> dict[str, Any]:
    """A read of ``weeks`` weeks, naming the last week only when given."""
    raw = _history(weeks, regularWeeks=14, playoffTeams=6)
    raw.pop("finalScoringPeriod", None)
    return {**raw, **more}


def _post(api: TestClient, raw: dict[str, Any]) -> None:
    assert api.post(ROUTE, json=raw).status_code == 200


def _kept(api: TestClient) -> tuple[int, int]:
    state = api.app.state  # type: ignore[attr-defined]
    (caller,) = state.power_store._by_caller
    card = state.espn_transactions.get(caller, "11111111")
    power = state.power_store.get(caller, "11111111")
    return card.last_week, max(power.league.weekly)


def test_weeks_past_the_leagues_last_one_are_left_out() -> None:
    raw = _season(18, finalScoringPeriod=17)
    raw["moves"] = [
        *raw["moves"],
        {
            "kind": "free_agent",
            "week": 18,
            "sides": [{"team": raw["weeks"][0]["teams"][0]["id"], "gets": [], "gives": []}],
        },
    ]
    with TestClient(_app()) as api:
        _post(api, raw)
        assert _kept(api) == (17, 17)


def test_without_the_last_week_nothing_changes() -> None:
    with TestClient(_app()) as api:
        _post(api, _season(18))
        assert _kept(api) == (18, 18)


def test_a_card_with_a_week_too_many_is_replaced() -> None:
    with TestClient(_app()) as api:
        _post(api, _season(18))
        _post(api, _season(17, finalScoringPeriod=17))
        assert _kept(api) == (17, 17)


def test_a_shorter_read_still_replaces_nothing_fuller() -> None:
    with TestClient(_app()) as api:
        _post(api, _season(17, finalScoringPeriod=17))
        _post(api, _season(12, finalScoringPeriod=17))
        assert _kept(api) == (17, 17)
