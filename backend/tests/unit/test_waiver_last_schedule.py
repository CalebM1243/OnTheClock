"""An ESPN read whose schedule ESPN didn't give keeps the last read's opponent (#1762)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from ontheclock.waivers.last_schedule import with_last_opponent
from tests.unit.test_waiver_espn import LEAGUE, _api, _snapshot

ROUTE = f"/api/v1/espn/leagues/{LEAGUE}/waivers"
LINEUP = f"/api/v1/espn/leagues/{LEAGUE}/lineup"


def _read(**changes: Any) -> bytes:
    return json.dumps(_snapshot(**changes)).encode()


def _opponent(sent: bytes) -> object:
    return json.loads(sent).get("opponentTeamId")


def test_the_opponent_stays_on_the_lineup_page() -> None:
    with _api() as api:
        first = api.post(ROUTE, content=_read(opponentTeamId=5, matchupWeeks=1))
        assert first.status_code == 200, first.text
        before = api.get(LINEUP).json()
        assert before["opponent"] is not None
        for _ in range(2):  # what was filled in is what the next one goes by
            assert api.post(ROUTE, content=_read(matchupWeeks=1)).status_code == 200
            assert api.get(LINEUP).json()["opponent"] == before["opponent"]


@pytest.mark.parametrize(
    "last",
    [
        b"",
        _read(),  # a bye
        _read(opponentTeamId=5, period=13),  # another week
        _read(opponentTeamId=99),  # a team that is no longer there
    ],
)
def test_nothing_is_carried(last: bytes) -> None:
    sent = _read()
    assert with_last_opponent(sent, last) is sent


def test_a_read_with_its_own_opponent_is_left_alone() -> None:
    sent = _read(opponentTeamId=5)
    assert with_last_opponent(sent, _read(opponentTeamId=3)) is sent


def test_the_two_weeks_of_a_matchup_go_with_the_opponent() -> None:
    filled = with_last_opponent(_read(), _read(opponentTeamId=5, matchupWeeks=2))
    assert (_opponent(filled), json.loads(filled)["matchupWeeks"]) == (5, 2)
