"""``/sleeper/leagues/{id}/format`` says when trades or pickups are switched off, and then
whether the season holds any all the same (issue #1743)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.transactions.made import Made, made_in
from tests.conftest import FakeSleeperAPI

LEAGUE = "1743"
TRADE = {"type": "trade", "status": "complete", "roster_ids": [1, 2], "adds": {"11": 1}}
PICKUP = {"type": "free_agent", "status": "complete", "adds": {"12": 3}, "drops": None}


def _league(sleeper: FakeSleeperAPI, settings: Any, status: str = "in_season") -> None:
    sleeper.responses[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE,
        "season": "2026",
        "status": status,
        "settings": settings,
    }


def _weeks(sleeper: FakeSleeperAPI, moves: dict[int, list[Any]] | None = None) -> None:
    for week in range(1, 19):
        sleeper.responses[f"/league/{LEAGUE}/transactions/{week}"] = (moves or {}).get(week, [])


def _format(sleeper: FakeSleeperAPI) -> dict[str, Any]:
    with TestClient(create_app(Settings(environment="test"))) as api:
        response = api.get(f"/api/v1/sleeper/leagues/{LEAGUE}/format")
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def _asked(sleeper: FakeSleeperAPI) -> list[str]:
    return [path for path in sleeper.calls if "/transactions/" in path]


def test_neither_switch_off_says_nothing_and_reads_nothing_more(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    _league(fake_sleeper, {"type": 0, "disable_trades": 0, "disable_adds": 0})
    _weeks(fake_sleeper, {3: [TRADE, PICKUP]})
    body = _format(fake_sleeper)
    for key in ("tradesOff", "addsOff", "tradesMade", "addsMade"):
        assert key not in body
    assert _asked(fake_sleeper) == []


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        ({"disable_trades": 1}, {"tradesOff": True, "tradesMade": False}),
        ({"disable_adds": 1}, {"addsOff": True, "addsMade": False}),
        (
            {"disable_trades": 1, "disable_adds": 1},
            {"tradesOff": True, "tradesMade": False, "addsOff": True, "addsMade": False},
        ),
    ],
)
def test_each_switch_alone_and_both_in_a_season_without_moves(
    fake_sleeper: FakeSleeperAPI, settings: dict[str, int], expected: dict[str, bool]
) -> None:
    """The other switch's two fields are left out: nothing is said of what is allowed."""
    _league(fake_sleeper, settings)
    _weeks(fake_sleeper)
    body = _format(fake_sleeper)
    said = {k: body[k] for k in ("tradesOff", "tradesMade", "addsOff", "addsMade") if k in body}
    assert said == expected
    assert len(_asked(fake_sleeper)) == 18


def test_a_trade_and_a_pickup_from_before_the_switch_are_found(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    _league(fake_sleeper, {"disable_trades": 1, "disable_adds": 1})
    _weeks(fake_sleeper, {2: [PICKUP], 5: [TRADE]})
    body = _format(fake_sleeper)
    assert body["tradesMade"] is True
    assert body["addsMade"] is True


def test_a_week_that_cannot_be_read_says_null_not_none_made(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    """``null`` is left out of the answer; a pickup found in another week still counts."""
    _league(fake_sleeper, {"disable_trades": 1, "disable_adds": 1})
    _weeks(fake_sleeper, {2: [PICKUP]})
    fake_sleeper.broken[f"/league/{LEAGUE}/transactions/7"] = 503
    body = _format(fake_sleeper)
    assert body["tradesOff"] is True
    assert "tradesMade" not in body
    assert body["addsMade"] is True


def test_before_the_season_nothing_is_read(fake_sleeper: FakeSleeperAPI) -> None:
    _league(fake_sleeper, {"disable_trades": 1}, status="pre_draft")
    body = _format(fake_sleeper)
    assert body["tradesOff"] is True
    assert "tradesMade" not in body
    assert _asked(fake_sleeper) == []


def test_a_whole_answer_is_kept_and_a_partial_one_is_asked_again(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    _league(fake_sleeper, {"disable_trades": 1})
    _weeks(fake_sleeper)
    fake_sleeper.broken[f"/league/{LEAGUE}/transactions/7"] = 503
    with TestClient(create_app(Settings(environment="test"))) as api:
        path = f"/api/v1/sleeper/leagues/{LEAGUE}/format"
        assert "tradesMade" not in api.get(path).json()
        del fake_sleeper.broken[f"/league/{LEAGUE}/transactions/7"]
        assert api.get(path).json()["tradesMade"] is False
        before = len(_asked(fake_sleeper))
        assert api.get(path).json()["tradesMade"] is False
        assert len(_asked(fake_sleeper)) == before


@pytest.mark.parametrize(
    ("weeks", "made"),
    [
        ([[]], Made(False, False)),
        ([[TRADE]], Made(True, False)),
        ([[PICKUP]], Made(False, True)),
        ([[{**TRADE, "status": "failed"}, {**PICKUP, "status": "failed"}]], Made(False, False)),
        # A drop alone, or a claim that added nobody, is no pickup.
        (
            [[{"type": "free_agent", "status": "complete", "adds": None, "drops": {"1": 2}}]],
            Made(False, False),
        ),
        ([[{"type": "commissioner", "status": "complete", "adds": {"9": 1}}]], Made(False, True)),
        ([None, [TRADE]], Made(True, None)),
        ([None, []], Made(None, None)),
        ([["odd", 3, None, {"type": 7}]], Made(False, False)),
    ],
)
def test_made_in(weeks: list[Any], made: Made) -> None:
    assert made_in(weeks) == made
