"""Whether a league still takes trades, for the pages that say to find one (issue #1452)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.transactions.service import trades_closed
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_transactions import LEAGUE as LEAGUE_ID
from tests.unit.test_api_transactions import ROUTE, _api, _history, league

__all__ = ["league"]  # the Sleeper fixture, used by name


@pytest.mark.parametrize(
    ("settings", "closed"),
    [
        ({}, False),
        ({"trade_deadline": 0}, False),
        ({"trade_deadline": 99}, False),
        ({"trade_deadline": 12}, False),  # week 12 is still being played
        ({"trade_deadline": 11}, True),
        ({"trade_deadline": "11"}, False),
        ({"disable_trades": 1}, True),
        (None, False),
    ],
)
def test_a_sleeper_league_after_eleven_weeks(settings: Any, closed: bool) -> None:
    assert trades_closed({"settings": settings}, 11) is closed


def test_the_sleeper_card_says_so_only_when_closed(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert "tradesClosed" not in api.get(ROUTE).json()
    league.responses[f"/league/{LEAGUE_ID}"]["settings"]["disable_trades"] = 1
    with _api() as api:
        assert api.get(ROUTE).json()["tradesClosed"] is True


@pytest.mark.parametrize(("days", "closed"), [(-1, True), (1, False), (None, False)])
def test_an_espn_league_by_its_deadline(
    monkeypatch: pytest.MonkeyPatch, days: int | None, closed: bool
) -> None:
    ends = None if days is None else datetime.now(UTC) + timedelta(days=days)
    route = "/api/v1/espn/leagues/555/transactions"
    with _api() as api:
        assert api.post(route, json=_history()).status_code == 200
        monkeypatch.setattr(
            "ontheclock.api.transactions.get_trade_store_of",
            lambda app: SimpleNamespace(
                get=lambda caller, league: SimpleNamespace(deadline_at=ends)
            ),
        )
        assert api.get(route).json().get("tradesClosed", False) is closed
