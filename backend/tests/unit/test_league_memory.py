"""The shared per-person, per-league memory behind the ESPN League-page stores."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import cast

import pytest

from ontheclock.league_memory import MAX_CALLERS, MAX_LEAGUES_PER_CALLER, LeagueMemory
from ontheclock.powerrank.service import LeagueWeeks
from ontheclock.powerrank.store import KEEP_SECONDS as POWER_KEEP_SECONDS
from ontheclock.powerrank.store import PowerStore

KEEP = 100.0


@dataclass(frozen=True)
class _Entry:
    name: str
    at: float


class _Store(LeagueMemory[_Entry]):
    def put(self, caller: str, league_id: str) -> _Entry:
        kept = _Entry(league_id, self._now())
        self._keep(caller, league_id, kept)
        return kept


@pytest.fixture
def clock() -> list[float]:
    return [0.0]


def _store(clock: list[float], **caps: int) -> _Store:
    return _Store(KEEP, lambda: clock[0], **caps)


def test_newest_first_and_a_resend_moves_to_the_front(clock: list[float]) -> None:
    store = _store(clock)
    for league in ("a", "b", "c"):
        store.put("me", league)
    store.put("me", "a")
    assert [e.name for e in store.leagues("me")] == ["a", "c", "b"]
    assert store.count("me") == 3
    assert store.get("me", "b") == _Entry("b", 0.0)
    assert store.get("me", "zz") is None
    assert store.get("nobody", "a") is None
    assert store.leagues("nobody") == []


def test_oldest_league_and_oldest_caller_are_dropped_past_the_caps(clock: list[float]) -> None:
    store = _store(clock, max_leagues_per_caller=2, max_callers=2)
    for league in ("a", "b", "c"):
        store.put("me", league)
    assert [e.name for e in store.leagues("me")] == ["c", "b"]
    store.put("you", "a")
    store.put("me", "d")  # "me" sent last: "you" is the least recent caller now
    store.put("them", "a")
    assert store.count("you") == 0
    assert store.count("me") == 2
    assert store.count("them") == 1


def test_default_caps() -> None:
    store = _Store(KEEP)
    assert (store._max_leagues, store._max_callers) == (MAX_LEAGUES_PER_CALLER, MAX_CALLERS)


def test_a_league_is_forgotten_at_the_keep_time(clock: list[float]) -> None:
    store = _store(clock)
    store.put("me", "old")
    clock[0] = 10.0
    store.put("me", "new")
    clock[0] = KEEP - 1
    assert store.count("me") == 2
    clock[0] = KEEP
    assert [e.name for e in store.leagues("me")] == ["new"]
    clock[0] = KEEP + 10.0
    assert store.get("me", "new") is None
    assert store.count("me") == 0
    assert store.forget("me") == 0


def test_forget_drops_everything_and_says_how_much(clock: list[float]) -> None:
    store = _store(clock)
    store.put("me", "a")
    store.put("me", "b")
    store.put("you", "a")
    assert store.forget("me") == 2
    assert store.forget("me") == 0
    assert store.count("you") == 1


def test_power_store_count_leaves_out_expired_leagues() -> None:
    """It used to count a league its own get() already refused."""
    clock = [0.0]
    store = PowerStore(lambda: clock[0])
    store.put("me", "1", 2026, cast(LeagueWeeks, object()), datetime(2026, 1, 1, tzinfo=UTC))
    clock[0] = POWER_KEEP_SECONDS
    assert store.count("me") == 0
    assert store.get("me", "1") is None
