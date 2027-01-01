"""A Yahoo league's trades close on a day, not after a week's last game."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.trades.deadline import CLOSES_AT, closes_at, end_of
from ontheclock.transactions.service import trades_closed
from tests.yahoo_season import fake_yahoo
from tests.yahoo_season.app import YAHOO, bearer, connect, made_up_world, make_account, settings


def _pages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, day: str) -> dict[str, Any]:
    """What the pages about trades answer for a league whose trades close on ``day``."""
    plain = fake_yahoo.settings

    def with_deadline(key: str) -> list[Any]:
        first, *rest = plain(key)
        return [{**first, "trade_end_date": day}, *rest]

    monkeypatch.setattr(fake_yahoo, "settings", with_deadline)
    _, key = make_account(tmp_path, "jake")
    with made_up_world(fake_yahoo.FakeYahoo(), settings(tmp_path)) as (_, api):
        connect(api, key)
        root, who = f"{YAHOO}/leagues/{fake_yahoo.LEAGUE_IDS[0]}", bearer(key)
        league = api.get(f"{root}/trade-league", headers=who)
        ideas = api.post(f"{root}/trade-ideas", json={"team": "1"}, headers=who)
        card = api.get(f"{root}/transactions", headers=who)
        for answer in (league, ideas, card):
            assert answer.status_code == 200, answer.text
    return {"league": league.json(), "ideas": ideas.json(), "card": card.json()}


def test_after_the_day_every_page_says_trades_are_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = _pages(tmp_path, monkeypatch, "2025-09-27")  # a Saturday
    assert said["league"]["deadlineAt"].startswith("2025-09-28T03:59")
    assert said["league"]["deadlineWeek"] is None
    assert said["ideas"]["hidden"] is True
    assert said["ideas"]["ideas"] == []
    assert said["card"]["tradesClosed"] is True


def test_until_the_day_trades_are_open(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ahead = (datetime.now(UTC) + timedelta(days=3)).date().isoformat()
    said = _pages(tmp_path, monkeypatch, ahead)
    assert said["league"]["deadlineAt"] is not None
    assert said["ideas"]["hidden"] is False
    assert not said["card"].get("tradesClosed")  # left out while they are open


def test_the_day_is_the_same_all_over_the_country() -> None:
    at = closes_at(end_of(date(2026, 11, 14)))
    assert at == datetime(2026, 11, 15, 4, 59, tzinfo=UTC)
    for hours in (-5, -6, -7, -8, -10):
        assert (at + timedelta(hours=hours)).date() == date(2026, 11, 14)


def test_a_sleeper_league_still_closes_after_its_week() -> None:
    assert not trades_closed({"settings": {"trade_deadline": 11}}, 10)
    assert trades_closed({"settings": {"trade_deadline": 11}}, 11)
    # Nothing but our own number counts as a moment.
    assert not trades_closed({"settings": {CLOSES_AT: "1"}}, 11)
