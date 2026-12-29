"""The Rivalries tab of a finished ESPN league keeps working like the other look-back
tabs (issue #975): its games are kept as long as the league's history is."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import time_machine

from ontheclock.keep_seconds import SEASON_OVER_SECONDS
from ontheclock.league_copies import COPIES_FILE, Kind, LeagueCopies, family
from ontheclock.rivalry.service import LeagueRivalries
from ontheclock.rivalry.store import KEEP_SECONDS, RivalryStore
from ontheclock.sealing import DataKey
from tests.unit.test_history_kept_after_season import _history
from tests.unit.test_league_copies import (
    DATA_KEY,
    ROUTES,
    _snapshot,
    accounts,
    server,
)

__all__ = ["accounts"]  # the fixture, used by name
# A day in the 2026 season: from 12 January the server takes that season as over.
IN_SEASON = "2026-10-13T17:00:00Z"
DAY = 24 * 3600.0


def _kinds(path: Path) -> list[str]:
    rows = sqlite3.connect(path / COPIES_FILE)
    try:
        return sorted(k for (k,) in rows.execute("SELECT kind FROM copies"))
    finally:
        rows.close()


def _send(api: Any, who: dict[str, str], weeks: int) -> None:
    for route, body in (
        ("transactions", _history(weeks)),
        ("rivalries", _snapshot("rivalries")),
    ):
        said = api.post(ROUTES + route, json=body, headers=who)
        assert said.status_code == 200, (route, said.text)


def test_the_rivalries_of_a_league_read_in_its_last_week_are_kept_for_months(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, 16)  # weeks 1 to 16 of a 17-week league
        assert api.get(ROUTES + "rivalries", headers=jake).status_code == 200
    assert _kinds(tmp_path) == ["history_over", "rivalries_over", "scores"]
    with server(tmp_path) as api:  # a restart: the file brings it back
        assert api.get(ROUTES + "rivalries", headers=jake).status_code == 200


def _lives(api: Any) -> list[float]:
    """How long each kept rivalries read in memory lives (all callers, all leagues)."""
    store = api.app.state.espn_rivalries
    return [v.keep for leagues in store._by_caller.values() for v in leagues.values()]


def test_the_memory_store_and_the_restore_use_the_long_life(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, 16)
        assert _lives(api) == [SEASON_OVER_SECONDS]
    with server(tmp_path) as api:  # a restart: brought back from the file
        assert api.get(ROUTES + "rivalries", headers=jake).status_code == 200
        assert _lives(api) == [SEASON_OVER_SECONDS]


def test_the_games_sent_after_a_restart_still_follow_the_saved_history(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        said = api.post(ROUTES + "transactions", json=_history(16), headers=jake)
        assert said.status_code == 200, said.text
    with server(tmp_path) as api:  # memory is empty: the history comes back from the file
        said = api.post(ROUTES + "rivalries", json=_snapshot("rivalries"), headers=jake)
        assert said.status_code == 200, said.text
        assert _lives(api) == [SEASON_OVER_SECONDS]
    assert "rivalries_over" in _kinds(tmp_path)


def test_another_seasons_games_do_not_borrow_this_seasons_long_history(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    games = _snapshot("rivalries")
    for one in games["seasons"]:
        one["season"] += 1  # the history above is 2026
    with server(tmp_path) as api:
        assert api.post(ROUTES + "transactions", json=_history(16), headers=jake).status_code == 200
        said = api.post(ROUTES + "rivalries", json=games, headers=jake)
        assert said.status_code == 200, said.text
        assert _lives(api) == [KEEP_SECONDS]
    assert _kinds(tmp_path) == ["history_over", "rivalries", "scores"]


@time_machine.travel(IN_SEASON)
def test_a_read_in_week_10_is_kept_for_a_week_only(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, 10)
    assert _kinds(tmp_path) == ["history", "rivalries", "scores"]


def test_the_rivalries_alone_are_kept_for_a_week(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        said = api.post(ROUTES + "rivalries", json=_snapshot("rivalries"), headers=jake)
        assert said.status_code == 200
    assert _kinds(tmp_path) == ["rivalries"]


def test_the_memory_store_keeps_a_long_one_for_months_and_a_short_one_a_week() -> None:
    now = [1000.0]
    store = RivalryStore(lambda: now[0])
    value: LeagueRivalries = None  # type: ignore[assignment]
    read = datetime(2027, 1, 4, tzinfo=UTC)
    store.put("c", "long", value, read, keep=SEASON_OVER_SECONDS)
    store.put("c", "week", value, read)
    now[0] += 8 * DAY
    assert store.get("c", "long") is not None
    assert store.get("c", "week") is None
    now[0] = 1000.0 + 47 * DAY  # 4 January to 20 February
    assert store.get("c", "long") is not None
    now[0] = 1000.0 + 181 * DAY
    assert store.get("c", "long") is None
    assert KEEP_SECONDS == 7 * DAY


@pytest.fixture
def copies(tmp_path: Path) -> Iterator[LeagueCopies]:
    found = LeagueCopies(tmp_path / COPIES_FILE, key=DataKey(DATA_KEY))
    yield found
    found.close()


def test_the_file_keeps_the_long_kind_for_months_and_one_upload_under_one_kind(
    copies: LeagueCopies,
) -> None:
    now = datetime.now(UTC)
    copies.save(1, "a", Kind.RIVALRIES_OVER, b"x", now - timedelta(days=100))
    copies.save(1, "b", Kind.RIVALRIES, b"x", now - timedelta(days=8))
    copies.save(1, "d", Kind.RIVALRIES_OVER, b"x", now - timedelta(days=181))
    assert copies.rows(1) == {(copies.tag("a"), Kind.RIVALRIES_OVER)}
    copies.save(1, "e", Kind.RIVALRIES, b"1", now)
    copies.save(1, "e", Kind.RIVALRIES_OVER, b"2", now)
    assert copies.count(1) == 2
    assert family(Kind.RIVALRIES) == {Kind.RIVALRIES, Kind.RIVALRIES_OVER}


def test_deleting_the_account_removes_the_long_copy_too(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, 16)
        gone = api.request("DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=jake)
        assert gone.status_code == 200, gone.text
    assert _kinds(tmp_path) == []
