"""One league with an odd field must not hide a person's other leagues."""

from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.alerts_push.all_leagues import AppFinder

USER = "1001"
PATH = f"/user/{USER}/leagues/nfl/2026"


def league(league_id: str, **over: Any) -> dict[str, Any]:
    return {
        "league_id": league_id,
        "name": f"League {league_id}",
        "season": "2026",
        "status": "in_season",
        "sport": "nfl",
        "total_rosters": 12,
        "settings": {"num_teams": 12, "type": 0},
        "roster_positions": ["QB", "RB"],
        "scoring_settings": {"pass_td": 4.0},
        **over,
    }


async def test_odd_fields_keep_the_league_with_its_basics(
    fake_sleeper: Any, sleeper_client: Any, caplog: pytest.LogCaptureFixture
) -> None:
    odd = [
        league("2002", scoring_settings="none"),
        league("2003", settings=[1, 2]),
        league("2004", roster_positions=7, name=12),
        league("2005", season=None),
    ]
    fake_sleeper.responses[PATH] = [league("2001"), *odd, league("2006")]
    with caplog.at_level(logging.WARNING):
        found = await sleeper_client.get_user_leagues(USER, "2026")
    assert [x.league_id for x in found] == ["2001", "2002", "2003", "2004", "2005", "2006"]
    assert found[0].settings.num_teams == 12  # a good league keeps everything
    assert found[1].name == "League 2002"
    assert found[1].status == "in_season"
    assert found[4].season == "2026"  # the asked season stands in
    assert found[3].name is None  # a number is not a name
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "basics" in text
    assert "2002" not in text
    assert "League" not in text


async def test_entry_without_an_id_is_left_out(fake_sleeper: Any, sleeper_client: Any) -> None:
    fake_sleeper.responses[PATH] = [league("2001"), {"name": "x"}, "junk", None, league("2002")]
    found = await sleeper_client.get_user_leagues(USER, "2026")
    assert [x.league_id for x in found] == ["2001", "2002"]


@pytest.mark.parametrize("payload", [{"league_id": "1"}, "oops", 5, [{"x": 1}, "y"]])
async def test_wholly_broken_answer_is_an_error(
    fake_sleeper: Any, sleeper_client: Any, payload: Any
) -> None:
    fake_sleeper.responses[PATH] = payload
    with pytest.raises(UnexpectedPayloadError):
        await sleeper_client.get_user_leagues(USER, "2026")


async def test_really_empty_list_is_still_empty(fake_sleeper: Any, sleeper_client: Any) -> None:
    fake_sleeper.responses[PATH] = []
    assert await sleeper_client.get_user_leagues(USER, "2026") == []


async def test_alerts_finder_still_lists_the_odd_league(
    fake_sleeper: Any, sleeper_client: Any
) -> None:
    fake_sleeper.responses["/state/nfl"] = {"league_season": "2026"}
    fake_sleeper.responses["/user/fan"] = {"user_id": USER, "username": "fan"}
    fake_sleeper.responses[PATH] = [league("2001"), league("2002", scoring_settings=3)]
    finder = AppFinder(SimpleNamespace(client=sleeper_client), lambda a: asyncio.sleep(0, []))  # type: ignore[arg-type]
    found = await finder.sleeper("fan")
    assert found is not None
    assert [f.league_id for f in found] == ["2001", "2002"]
