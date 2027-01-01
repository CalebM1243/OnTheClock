"""Opening last year's ESPN league page leaves this year's pages alone (issue #1267)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.espn_helpers import espn_league
from tests.unit.test_history_kept_after_season import _history
from tests.unit.test_league_copies import (
    ROUTES,
    UPLOADS,
    _answers,
    _send,
    _snapshot,
    accounts,
    server,
)

__all__ = ["accounts"]

LAST = 2025


def _older(name: str) -> Any:
    """Last season's read of one page: a finished season."""
    if name == "practice":
        return {"season": LAST, "teamId": 3, "league": espn_league()}
    if name == "transactions":
        return _history(17, season=LAST)
    raw = _snapshot(name)
    if name == "waivers":
        return {**raw, "season": LAST, "period": 18}
    if name == "rivalries":
        return {**raw, "seasons": [{**s, "season": LAST} for s in raw["seasons"]]}
    return {**raw, "season": LAST}


def _send_older(api: Any, who: dict[str, str]) -> None:
    for name in (*UPLOADS, "practice"):
        said = api.post(ROUTES + name, json=_older(name), headers=who)
        assert said.status_code == 200, (name, said.text)
        if name == "waivers":
            assert said.json()["season"] == LAST + 1


@pytest.mark.timeout(90)  # two server runs and two sets of pages: 26 s seen on a busy runner
def test_last_years_page_changes_nothing(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake)
        before = _answers(api, jake)
        _send_older(api, jake)
        assert _answers(api, jake) == before
    with server(tmp_path) as api:
        assert _answers(api, jake) == before


@pytest.mark.timeout(90)  # two server runs and two sets of pages: 24 s seen on a busy runner
def test_first_thing_after_a_restart_it_still_changes_nothing(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake)
        before = _answers(api, jake)
    with server(tmp_path) as api:
        _send_older(api, jake)
        assert _answers(api, jake) == before


def test_this_years_page_replaces_last_years(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send_older_first(api, jake)
        _send(api, jake)
        assert api.get(ROUTES + "waivers", headers=jake).json()["season"] == LAST + 1
        leagues = api.get("/api/v1/espn/leagues", headers=jake).json()
        assert [league["season"] for league in leagues] == [LAST + 1]


def _send_older_first(api: Any, who: dict[str, str]) -> None:
    """With nothing kept, an older season is taken."""
    for name in (*UPLOADS, "practice"):
        said = api.post(ROUTES + name, json=_older(name), headers=who)
        assert said.status_code == 200, (name, said.text)
    assert api.get("/api/v1/espn/leagues", headers=who).json()[0]["season"] == LAST
