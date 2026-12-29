"""A week of Sleeper's matchups with no games in it (guillotine, points only, median only):
one rule, read by every page through :meth:`SleeperClient.get_raw`."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.matchups import games_only


def _row(team: int, matchup: int | None) -> dict[str, Any]:
    return {"roster_id": team, "matchup_id": matchup, "points": 90.0}


def test_teams_alone_in_their_own_matchups_play_nobody() -> None:
    alone = [_row(1, 1), _row(2, 2), _row(3, None)]
    assert [r["matchup_id"] for r in games_only(alone)] == [None, None, None]
    assert alone[0]["matchup_id"] == 1  # the kept answer is not changed


def test_one_game_leaves_the_week_as_sent() -> None:
    week = [_row(1, 1), _row(2, 1), _row(3, 2)]  # team 3 has no opponent
    assert games_only(week) is week
    assert games_only(None) is None
    assert games_only(["x"]) == ["x"]


@pytest.mark.parametrize("kind", ["matchups", "transactions"])
async def test_the_client_applies_it_to_matchups_alone(kind: str) -> None:
    sent = [_row(1, 1), _row(2, 2)]
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=sent))
    async with SleeperClient(http=httpx.AsyncClient(transport=transport)) as client:
        got = await client.get_raw(f"/league/7/{kind}/3")
    assert [r["matchup_id"] for r in got] == ([None, None] if kind == "matchups" else [1, 2])
