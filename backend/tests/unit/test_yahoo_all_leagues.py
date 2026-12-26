"""What one opening of "Your leagues" costs Yahoo (issue #1466): the list, then each
league's lineup and waiver answers, one league at a time. A made-up league and Yahoo."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.yahoo_season.app import YAHOO, bearer, connect, made_up_world, make_account, settings
from tests.yahoo_season.fake_yahoo import FakeYahoo


@pytest.fixture
def world(tmp_path: Path) -> Iterator[tuple[TestClient, str, FakeYahoo]]:
    _, key = make_account(tmp_path, "jake")
    yahoo = FakeYahoo()
    yahoo.owned = {}  # Yahoo answers who is on waivers
    with made_up_world(yahoo, settings(tmp_path)) as (_, api):
        connect(api, key)
        yield api, key, yahoo


def _open_the_page(api: TestClient, key: str) -> int:
    """Ask what the page asks; how many leagues had a week to read."""
    listed = api.get(f"{YAHOO}/leagues", headers=bearer(key))
    assert listed.status_code == 200, listed.text
    playing = [one for one in listed.json() if one["status"] == "in_season"]
    for one in playing:
        for part in ("lineup", "waivers"):
            answer = api.get(f"{YAHOO}/leagues/{one['leagueId']}/{part}", headers=bearer(key))
            assert answer.status_code == 200, answer.text
    return len(playing)


def test_one_opening_asks_yahoo_little(world: tuple[TestClient, str, FakeYahoo]) -> None:
    api, key, yahoo = world
    assert _open_the_page(api, key) == 2
    first = len(yahoo.calls)
    # One for the list, then at most seven for each league (fewer where the week's moves
    # can't change who is on waivers).
    assert first <= 1 + 2 * 7, yahoo.calls

    assert _open_the_page(api, key) == 2  # straight back: what was read is still kept
    assert len(yahoo.calls) == first
