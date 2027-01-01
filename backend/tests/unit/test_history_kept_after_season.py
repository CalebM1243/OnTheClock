"""A finished season's history is kept for months (issue #813); the waivers read still
keeps the week."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.keep_seconds import SEASON_OVER_SECONDS
from ontheclock.league_copies import COPIES_FILE, Kind, LeagueCopies, family
from ontheclock.playoffodds.store import OddsStore
from ontheclock.powerrank.store import PowerStore
from ontheclock.sealing import DataKey
from ontheclock.transactions.espn import (
    EspnHistorySnapshot,
    kept_for_the_winter,
    season_is_over,
)
from ontheclock.transactions.store import CardStore
from tests.unit.test_league_copies import (
    DATA_KEY,
    ROUTES,
    _snapshot,
    accounts,
    server,
)

__all__ = ["accounts"]  # the fixture, used by name
DAY = 24 * 3600.0


def _history(weeks: int = 14, **change: Any) -> dict[str, Any]:
    raw = _snapshot("history")
    last = raw["weeks"][-1]
    raw["weeks"] = [*raw["weeks"], *({**last, "week": n} for n in range(15, weeks + 1))]
    return {**raw, **change}


def _over(raw: dict[str, Any], read_at: datetime) -> bool:
    return season_is_over(EspnHistorySnapshot.model_validate(raw), read_at)


DEC = datetime(2026, 12, 20, tzinfo=UTC)


def test_a_season_is_over_when_its_last_week_is_in_the_history() -> None:
    assert not _over(_history(14), DEC)  # regular season only: 6 teams play 3 more weeks
    assert not _over(_history(16), DEC)
    assert _over(_history(17), DEC)  # 14 regular weeks and 3 playoff rounds
    assert _over(_history(14, regularWeeks=11, playoffTeams=2), DEC)  # 11 + 1 round = 12
    assert not _over(_history(14, regularWeeks=15, playoffTeams=4), DEC)  # 15 + 2 = 17


def test_or_when_the_nfl_regular_season_is() -> None:
    assert not _over(_history(14), datetime(2027, 1, 11, tzinfo=UTC))
    assert _over(_history(14), datetime(2027, 1, 12, tzinfo=UTC))


def test_a_league_that_plays_week_18_is_over_in_week_18() -> None:
    wide = _history(17, regularWeeks=15, playoffTeams=6)
    assert not _over(wide, DEC)
    assert _over(_history(18, regularWeeks=15, playoffTeams=6), DEC)


@pytest.mark.parametrize(
    ("make", "get"),
    [
        (lambda c: CardStore(c), lambda s: s.get("c", "l")),
        (lambda c: PowerStore(c), lambda s: s.get("c", "l")),
    ],
)
def test_the_memory_stores_keep_a_finished_season_for_months(make: Any, get: Any) -> None:
    now = [1000.0]
    store = make(lambda: now[0])
    args: tuple[Any, ...] = ("c", "l", 2026, None, DEC)
    put = store.put
    put(*args, keep=SEASON_OVER_SECONDS)
    for days, alive in ((8, True), (100, True), (179, True), (181, False)):
        now[0] = 1000.0 + days * DAY
        assert (get(store) is not None) is alive, days


def test_the_odds_store_keeps_it_too_and_a_week_otherwise() -> None:
    now = [1000.0]
    store = OddsStore(lambda: now[0])
    store.put("c", "long", 2026, None, keep=SEASON_OVER_SECONDS)  # type: ignore[arg-type]
    store.put("c", "week", 2026, None)  # type: ignore[arg-type]
    now[0] = 1000.0 + 8 * DAY
    assert store.get("c", "long") is not None
    assert store.get("c", "week") is None
    now[0] = 1000.0 + 181 * DAY
    assert store.get("c", "long") is None


@pytest.fixture
def copies(tmp_path: Path) -> Iterator[LeagueCopies]:
    found = LeagueCopies(tmp_path / COPIES_FILE, key=DataKey(DATA_KEY))
    yield found
    found.close()


def _ago(**span: float) -> datetime:
    return datetime.now(UTC) - timedelta(**span)


def test_the_file_keeps_each_kind_as_long_as_it_is_meant_to(copies: LeagueCopies) -> None:
    copies.save(1, "a", Kind.HISTORY_OVER, b"x", _ago(days=100))
    copies.save(1, "b", Kind.HISTORY, b"x", _ago(days=8))
    copies.save(1, "c", Kind.WAIVERS, b"x", _ago(days=8))
    copies.save(1, "d", Kind.HISTORY_OVER, b"x", _ago(days=181))
    assert copies.count(1) == 1
    rows = copies.rows(1) or set()
    assert rows == {(copies.tag("a"), Kind.HISTORY_OVER)}


def test_one_upload_is_never_kept_under_two_kinds(copies: LeagueCopies) -> None:
    copies.save(1, "a", Kind.HISTORY, b"mid", _ago(days=2))
    copies.save(1, "a", Kind.HISTORY_OVER, b"done", _ago(days=1))
    assert copies.count(1) == 1
    copies.save(1, "a", Kind.HISTORY, b"again", _ago())
    assert copies.count(1) == 1
    assert family(Kind.HISTORY) == family(Kind.HISTORY_OVER)
    assert family(Kind.PRACTICE) == {Kind.PRACTICE}
    assert family(Kind.WAIVERS) == {Kind.WAIVERS, Kind.WAIVERS_PRE}


def test_a_finished_league_answers_after_a_restart_and_goes_with_the_account(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        said = api.post(ROUTES + "transactions", json=_history(17), headers=jake)
        assert said.status_code == 200, said.text
    rows = sqlite3.connect(tmp_path / COPIES_FILE)
    assert rows.execute("SELECT kind FROM copies").fetchall() == [("history_over",), ("scores",)]
    rows.close()
    with server(tmp_path) as api:
        for route in ("transactions", "power"):
            assert api.get(ROUTES + route, headers=jake).status_code == 200, route
        gone = api.request("DELETE", "/api/v1/account", json={"confirm": "jake"}, headers=jake)
        assert gone.status_code == 200, gone.text
    rows = sqlite3.connect(tmp_path / COPIES_FILE)
    assert rows.execute("SELECT COUNT(*) FROM copies").fetchone() == (0,)
    rows.close()


# --- issue #960: a last visit in the league's final week is enough ---------------------

JAN4 = datetime(2027, 1, 4, tzinfo=UTC)


def _winter(raw: dict[str, Any], read_at: datetime) -> bool:
    return kept_for_the_winter(EspnHistorySnapshot.model_validate(raw), read_at)


def test_a_history_without_only_the_final_is_kept_for_the_winter() -> None:
    # 17-week league (14 regular weeks, 3 playoff rounds): weeks 1 to 16 are enough
    assert _winter(_history(16), JAN4)
    assert not _over(_history(16), JAN4)  # the final is not in it: not "over"
    assert _winter(_history(17), JAN4)
    assert not _winter(_history(15), DEC)


def test_a_read_in_week_10_is_kept_for_a_week_only() -> None:
    assert not _winter(_history(10), datetime(2026, 11, 15, tzinfo=UTC))
    assert not _winter(_history(14), DEC)


def test_a_two_week_final_and_a_league_that_plays_to_week_18_cover_both_sides() -> None:
    # 4 playoff teams: two rounds (weeks 15 and 16), so the league ends in week 16
    two = {"regularWeeks": 14, "playoffTeams": 4}
    assert _winter(_history(16, **two), JAN4)
    assert _winter(_history(15, **two), JAN4)
    assert not _winter(_history(14, **two), JAN4)
    # guillotine-like league to week 18: 15 regular weeks and 3 rounds
    wide = {"regularWeeks": 15, "playoffTeams": 6}
    assert _winter(_history(17, **wide), JAN4)
    assert not _winter(_history(16, **wide), JAN4)
    assert _winter(_history(18, **wide), JAN4)


def test_the_history_read_on_4_january_is_there_on_20_february(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        said = api.post(ROUTES + "transactions", json=_history(16), headers=jake)
        assert said.status_code == 200, said.text
    rows = sqlite3.connect(tmp_path / COPIES_FILE)
    assert rows.execute("SELECT kind FROM copies").fetchall() == [("history_over",), ("scores",)]
    rows.close()
    # The stores keep it for 180 days (SEASON_OVER_SECONDS), not 7.
    now = [1000.0]
    store = CardStore(lambda: now[0])
    store.put("c", "l", 2026, None, JAN4, keep=SEASON_OVER_SECONDS)  # type: ignore[arg-type]
    now[0] += 47 * DAY  # 4 January to 20 February
    assert store.get("c", "l") is not None


def test_a_shorter_read_never_replaces_a_fuller_one_of_the_same_season(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        assert api.post(ROUTES + "transactions", json=_history(17), headers=jake).status_code == 200
        assert api.post(ROUTES + "transactions", json=_history(10), headers=jake).status_code == 200
        kept = api.get(ROUTES + "transactions", headers=jake)
        assert kept.status_code == 200
    rows = sqlite3.connect(tmp_path / COPIES_FILE)
    assert rows.execute("SELECT kind FROM copies").fetchall() == [("history_over",), ("scores",)]
    rows.close()
    # a longer one still replaces it
    with server(tmp_path) as api:
        assert api.post(ROUTES + "transactions", json=_history(17), headers=jake).status_code == 200


def _power(api: Any, jake: dict[str, str]) -> Any:
    return api.get(ROUTES + "power", headers=jake).json()


def test_a_shorter_read_after_a_restart_does_not_replace_the_saved_fuller_one(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        assert api.post(ROUTES + "transactions", json=_history(17), headers=jake).status_code == 200
        full = _power(api, jake)
    with server(tmp_path) as api:  # a deploy: memory is empty, the file has the full one
        assert api.post(ROUTES + "transactions", json=_history(15), headers=jake).status_code == 200
        assert _power(api, jake) == full
    rows = sqlite3.connect(tmp_path / COPIES_FILE)
    assert rows.execute("SELECT kind FROM copies").fetchall() == [("history_over",), ("scores",)]
    rows.close()


def test_a_read_with_the_same_weeks_replaces_the_old_one(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        first = api.post(ROUTES + "transactions", json=_history(17), headers=jake).json()
        again = api.post(ROUTES + "transactions", json=_history(17), headers=jake).json()
        assert first["readAt"] != again["readAt"]
        kept = api.get(ROUTES + "transactions", headers=jake).json()
        assert kept["readAt"] == again["readAt"]


def test_a_new_seasons_first_weeks_replace_last_seasons_full_history(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        assert api.post(ROUTES + "transactions", json=_history(17), headers=jake).status_code == 200
        new = _history(14, season=2027)
        short = {**new, "weeks": new["weeks"][:3]}
        said = api.post(ROUTES + "transactions", json=short, headers=jake)
        assert said.status_code == 200, said.text
        kept = api.get(ROUTES + "transactions", headers=jake).json()
        assert kept["readAt"] == said.json()["readAt"]


def test_a_short_history_read_from_12_january_is_kept_for_the_winter() -> None:
    assert not _winter(_history(10), datetime(2027, 1, 11, tzinfo=UTC))
    assert _winter(_history(10), datetime(2027, 1, 12, tzinfo=UTC))


def test_a_league_read_without_its_final_says_it_ended_after_its_real_last_week(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    """Weeks 1 to 16 of a 17-week league, waivers read gone: "after week 17", not 16."""
    jake = accounts["jake"]
    with server(tmp_path) as api:
        assert api.post(ROUTES + "transactions", json=_history(16), headers=jake).status_code == 200
        for run in range(2):  # the second time after a restart
            for tab in ("waivers", "lineup", "trade-league"):
                said = api.get(ROUTES + tab, headers=jake)
                assert said.status_code == 409, tab
                assert "season ended after week 17" in said.json()["detail"], tab
            listed = api.get("/api/v1/espn/leagues", headers=jake).json()
            assert [k["seasonOver"] for k in listed] == [True]
            if run == 0:
                break
    with server(tmp_path) as api:
        said = api.get(ROUTES + "lineup", headers=jake)
        assert "season ended after week 17" in said.json()["detail"]
