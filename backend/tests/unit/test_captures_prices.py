"""Fantasy Football Calculator's draft prices are kept daily before the season (#955)."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ontheclock.inseason.capture import Prices
from ontheclock.inseason.store import CaptureStore


def answer(pick: float = 1.5) -> bytes:
    players = [{"name": f"P{i}", "position": "RB", "adp": pick + i} for i in range(120)]
    meta = {"start_date": "2027-08-20", "end_date": "2027-08-27"}
    return json.dumps({"status": "Success", "meta": meta, "players": players}).encode()


CLOSED = json.dumps({"status": "Error", "errors": ["Invalid year"]}).encode()


class Site:
    def __init__(self) -> None:
        self.body = answer()
        self.asked: list[str] = []

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.asked.append(url)
        return 200, self.body


def run(prices: Prices, store: CaptureStore, now: datetime) -> list[tuple[str, str]]:
    found = asyncio.run(prices.outcomes(store, lambda: now, 5))
    return [(o.key, o.status) for o in found]


def test_each_format_is_kept_once_a_day_from_july(tmp_path: Path) -> None:
    site = Site()
    prices = Prices(site, call_gap=0)
    store = CaptureStore(tmp_path)
    assert run(prices, store, datetime(2027, 6, 30, 12, tzinfo=UTC)) == []
    assert site.asked == []
    day = datetime(2027, 7, 1, 12, tzinfo=UTC)
    assert run(prices, store, day) == [
        (f"2027/{f}", "saved") for f in ("ppr", "halfppr", "standard", "2qb")
    ]
    assert "year=2027" in site.asked[0]
    assert run(prices, store, day + timedelta(hours=1)) == []
    assert {s for _, s in run(prices, store, day + timedelta(days=1))} == {"unchanged"}
    assert store.last("ffc-adp", "2027/ppr").info == "2027-08-20 to 2027-08-27"  # type: ignore[union-attr]
    assert run(prices, store, datetime(2027, 9, 16, 12, tzinfo=UTC)) == []


def test_a_season_not_served_yet_waits_in_july_and_fails_in_august(tmp_path: Path) -> None:
    site = Site()
    site.body = CLOSED
    prices = Prices(site, call_gap=0)
    store = CaptureStore(tmp_path)
    day = datetime(2027, 7, 1, 12, tzinfo=UTC)
    assert {s for _, s in run(prices, store, day)} == {"too soon"}
    # Not asked again every hour.
    assert run(prices, store, day + timedelta(hours=1)) == []
    assert len(site.asked) == 4
    assert {s for _, s in run(prices, store, datetime(2027, 8, 2, tzinfo=UTC))} == {"failed"}


def test_a_refused_answer_or_a_broken_site_keeps_nothing_and_never_raises(
    tmp_path: Path,
) -> None:
    store = CaptureStore(tmp_path)
    site = Site()
    site.body = b"<html>"
    day = datetime(2027, 8, 27, tzinfo=UTC)
    assert {s for _, s in run(Prices(site, call_gap=0), store, day)} == {"failed"}

    def broken(url: str) -> Any:
        raise OSError("down")

    assert {s for _, s in run(Prices(broken, call_gap=0), store, day)} == {"failed"}
    assert store.entries("ffc-adp") == []
