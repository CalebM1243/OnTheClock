"""Epoch-millisecond stamps from the platforms, read once and the same way everywhere."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from ontheclock.adapters.epoch import LATEST_EPOCH_MS, from_epoch_ms


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1, datetime(1970, 1, 1, 0, 0, 0, 1000, tzinfo=UTC)),
        (1_786_000_000_000, datetime(2026, 8, 6, 7, 6, 40, tzinfo=UTC)),
        (LATEST_EPOCH_MS - 1, datetime(2099, 12, 31, 23, 59, 59, 999000, tzinfo=UTC)),
    ],
)
def test_a_real_time_is_read_in_utc(value: int, expected: datetime) -> None:
    assert from_epoch_ms(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        None,
        0,  # Sleeper's "not set"
        -5,
        -(10**15),  # before year 1: datetime can't hold it
        LATEST_EPOCH_MS,  # 2100-01-01
        253_402_300_800_000,  # year 10000: datetime can't hold it
        10**17,
        10**19,
    ],
)
def test_a_missing_or_impossible_time_is_none_and_never_raises(value: int | None) -> None:
    assert from_epoch_ms(value) is None
