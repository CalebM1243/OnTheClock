"""An ESPN league's own name is kept with the weekly read (issue #1252)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.unit.test_league_copies import accounts, server  # noqa: F401
from tests.unit.test_waiver_espn import LEAGUE, _api, _snapshot

ROUTE = f"/api/v1/espn/leagues/{LEAGUE}/waivers"


@pytest.mark.parametrize(
    ("sent", "name"),
    [
        ({}, None),  # an older extension
        ({"name": None}, None),
        ({"name": "  "}, None),
        ({"name": " Sunday League "}, "Sunday League"),
        ({"name": "x" * 130}, "x" * 100),  # cut, never refused
        ({"name": 7}, None),
    ],
)
def test_the_name_is_listed_with_the_league(sent: dict[str, Any], name: str | None) -> None:
    with _api() as api:
        answer = api.post(ROUTE, content=json.dumps(_snapshot(**sent)))
        assert answer.status_code == 200, answer.text
        assert [k["name"] for k in api.get("/api/v1/espn/leagues").json()] == [name]


def test_the_name_is_there_after_a_restart(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        body = json.dumps(_snapshot(name="Sunday League"))
        assert api.post(ROUTE, content=body, headers=jake).status_code == 200
    with server(tmp_path) as api:
        listed = api.get("/api/v1/espn/leagues", headers=jake).json()
    assert [k["name"] for k in listed] == ["Sunday League"]
