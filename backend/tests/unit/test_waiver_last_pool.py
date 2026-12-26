"""An ESPN read whose free agents ESPN didn't give keeps the last read's."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

import pytest

from ontheclock.waivers.last_pool import with_last_pool
from ontheclock.waivers.matchup import Game, WeekLines
from tests.unit.test_league_copies import accounts, server  # noqa: F401
from tests.unit.test_waiver_espn import AT, LEAGUE, _api, _snapshot

ROUTE = f"/api/v1/espn/leagues/{LEAGUE}/waivers"


def _without_pool(**changes: Any) -> dict[str, Any]:
    read = _snapshot(**changes)
    on_teams = {p for team in read["teams"] for p in team["players"]}
    return read | {"players": [p for p in read["players"] if p["id"] in on_teams]}


def _added(answer: dict[str, Any]) -> list[str]:
    return [move["add"]["playerId"] for move in answer["moves"]]


def test_a_read_without_free_agents_keeps_the_last_ones() -> None:
    with _api() as api:
        first = api.post(ROUTE, content=json.dumps(_snapshot())).json()
        assert "10" in _added(first)
        second = api.post(ROUTE, content=json.dumps(_without_pool()))
        assert second.status_code == 200, second.text
        assert _added(second.json()) == _added(first)
        # And again: what was filled in is what the next one goes by.
        assert "10" in _added(api.post(ROUTE, content=json.dumps(_without_pool())).json())
        assert "10" in _added(api.get(ROUTE).json())


def test_someone_picked_up_since_is_not_offered() -> None:
    teams = _snapshot()["teams"]
    teams[1]["players"] = [11, 10]
    with _api() as api:
        api.post(ROUTE, content=json.dumps(_snapshot()))
        answer = api.post(ROUTE, content=json.dumps(_without_pool(teams=teams))).json()
    assert "10" not in _added(answer)


@pytest.mark.parametrize("last", [b"", json.dumps(_snapshot(period=13)).encode()])
def test_another_weeks_free_agents_are_never_used(last: bytes) -> None:
    sent = json.dumps(_without_pool()).encode()
    assert with_last_pool(sent, last, AT, AT, None) == sent


def test_a_read_with_its_own_free_agents_is_left_alone() -> None:
    sent = json.dumps(_snapshot()).encode()
    assert with_last_pool(sent, json.dumps(_snapshot()).encode(), AT, AT, None) is sent


class _Lines:
    """The schedule: the free player's game (Buffalo), which a test can move."""

    def __init__(self) -> None:
        self.kickoff = datetime.now(UTC) + timedelta(hours=1)

    def now(self) -> datetime:
        return datetime.now(UTC)

    async def byes(self, season: int) -> None:
        return None

    async def week(self, season: int, week: int) -> WeekLines:
        return WeekLines({"BUF": Game(None, None, True, self.kickoff)}, self.now())


def _free_player(**facts: Any) -> dict[str, Any]:
    read = _snapshot()
    return read | {
        "players": [p | {"proTeamId": 2} | facts if p["id"] == 10 else p for p in read["players"]]
    }


def _said(answer: dict[str, Any]) -> str:
    [move] = [m for m in answer["moves"] if m["add"]["playerId"] == "10"]
    said: str = move["addable"]
    return said


def test_a_kept_free_agent_whose_game_has_started_since_is_not_there_to_add() -> None:
    """His "free" is as old as the read he came with: ESPN locks him at his kickoff."""
    with _api() as api:
        schedule = api.app.state.game_lines = _Lines()  # type: ignore[attr-defined]
        first = api.post(ROUTE, json=_free_player(status="FREEAGENT")).json()
        assert _said(first) == "now"
        assert _said(api.post(ROUTE, json=_without_pool()).json()) == "now"
        schedule.kickoff = datetime.now(UTC)
        assert _said(api.post(ROUTE, json=_without_pool()).json()) == "unknown"
        # And it stays so in the reads after it.
        assert _said(api.post(ROUTE, json=_without_pool()).json()) == "unknown"


def test_a_kept_player_whose_waivers_have_run_since_is_there_to_add(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ahead = timedelta()

    class Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> Clock:
            return super().now(tz) + ahead

    # The server's clock and the schedule's, moved together. The run is minutes off, so a
    # slow machine can't reach it before the first read does.
    monkeypatch.setattr("ontheclock.api.waivers.datetime", Clock)
    with _api() as api:
        schedule = api.app.state.game_lines = _Lines()  # type: ignore[attr-defined]
        schedule.now = lambda: Clock.now(UTC)  # type: ignore[method-assign]
        run = datetime.now(UTC) + timedelta(minutes=10)
        waiting = _free_player(status="WAIVERS", waiverProcessDate=int(run.timestamp() * 1000))
        assert _said(api.post(ROUTE, json=waiting).json()) == "claim"
        ahead = timedelta(minutes=20)
        assert _said(api.post(ROUTE, json=_without_pool()).json()) == "now"
        assert _said(api.post(ROUTE, json=_without_pool()).json()) == "now"


def test_the_first_read_after_a_restart_keeps_the_free_agents_saved_before_it(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        assert "10" in _added(api.post(ROUTE, json=_snapshot(), headers=jake).json())
    with server(tmp_path) as api:  # nothing else is asked first
        answer = api.post(ROUTE, json=_without_pool(), headers=jake)
        assert answer.status_code == 200, answer.text
        assert "10" in _added(answer.json())
