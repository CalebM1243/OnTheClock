"""An ESPN league says whether teams keep players, from ESPN's number of keepers (#1542)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.unit.test_finished_league_after_the_waivers_read import _history
from tests.unit.test_league_copies import ROUTES, accounts, server  # noqa: F401
from tests.unit.test_waiver_espn import LEAGUE, _api, _snapshot

ROUTE = f"/api/v1/espn/leagues/{LEAGUE}/waivers"
CASES = [
    ({}, None),  # an older extension
    ({"keeperCount": 0}, "redraft"),
    ({"keeperCount": 2}, "keeper"),
    ({"keeperCount": -1}, None),  # odd: not said, and the read is still taken
    ({"keeperCount": "lots"}, None),
]


def _without_kind(snapshot: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in snapshot.items() if key != "keeperCount"}


@pytest.mark.parametrize(("sent", "kind"), CASES)
def test_the_kind_is_listed_with_the_league(sent: dict[str, Any], kind: str | None) -> None:
    with _api() as api:
        body = _without_kind(_snapshot()) | sent
        answer = api.post(ROUTE, content=json.dumps(body))
        assert answer.status_code == 200, answer.text
        assert [k["leagueKind"] for k in api.get("/api/v1/espn/leagues").json()] == [kind]


@pytest.mark.parametrize(("count", "kind"), [(None, None), (0, "redraft"), (2, "keeper")])
def test_a_finished_league_keeps_its_kind_after_a_restart(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
    count: int | None,
    kind: str | None,
) -> None:
    jake = accounts["jake"]
    sent = _without_kind(_history(over=True))
    if count is not None:
        sent["keeperCount"] = count
    with server(tmp_path) as api:
        answer = api.post(ROUTES + "transactions", json=sent, headers=jake)
        assert answer.status_code == 200
        assert answer.json()["season"] == sent["season"]  # the season card's year
    with server(tmp_path) as api:
        listed = api.get("/api/v1/espn/leagues", headers=jake).json()
    assert [(k["seasonOver"], k["leagueKind"]) for k in listed] == [(True, kind)]
