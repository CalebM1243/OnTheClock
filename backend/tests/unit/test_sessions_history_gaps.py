"""Pins found by mutation testing sessions/history.py."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from ontheclock.adapters.sleeper.history import MAX_SEASONS
from ontheclock.sessions.history import SERVER_PROFILE_LIMITS, HistorySettings, no_history
from tests.factories import make_context


def test_the_server_profile_limits_are_the_documented_ones() -> None:
    limits = SERVER_PROFILE_LIMITS
    assert limits.drafts_per_manager == 2
    assert limits.tries_per_manager == 4
    assert limits.max_calls == 120
    assert limits.max_seconds == 100.0


def test_history_settings_defaults_and_season_range() -> None:
    settings = HistorySettings(exclusions_file=Path("x"))
    assert settings.seasons == 3
    assert settings.salt_file is None
    with pytest.raises(FrozenInstanceError):
        settings.seasons = 1  # type: ignore[misc]
    HistorySettings(exclusions_file=Path("x"), seasons=1)
    HistorySettings(exclusions_file=Path("x"), seasons=MAX_SEASONS)
    with pytest.raises(ValueError, match="seasons must be in"):
        HistorySettings(exclusions_file=Path("x"), seasons=MAX_SEASONS + 1)


def test_no_history_reports_nothing_used_and_says_why() -> None:
    context = make_context()
    report = no_history(context, "because")
    assert report.managers_total == len(context.managers)
    assert report.managers_total > 0
    assert report.managers_matched == 0
    assert report.drafts_used == 0
    assert report.notes == ("because",)
