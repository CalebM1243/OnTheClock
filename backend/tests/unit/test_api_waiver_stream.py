"""The stream on the waiver routes: Sleeper and ESPN, apart from the helper's moves."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.waivers.matchup import Game, WeekLines
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import LEAGUE, PROJECTED, ROUTE, _api, _row, league  # noqa: F401

SUNDAY = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)


class Lines:
    """Stands in for :class:`~ontheclock.waivers.matchup.GameLines`."""

    def __init__(self, week: WeekLines | None) -> None:
        self.answer = week
        self.asked: list[tuple[int, int]] = []

    def now(self) -> datetime:
        return SUNDAY - timedelta(days=2)

    async def week(self, season: int, week: int) -> WeekLines | None:
        self.asked.append((season, week))
        return self.answer


WEEK = WeekLines(
    {"KC": Game(-10, 44, True, SUNDAY), "BUF": Game(10, 44, True, SUNDAY)},
    SUNDAY - timedelta(days=3),
)


def _defense(team: str) -> dict[str, Any]:
    return {**_row(team, "DEF", 7), "player": {"position": "DEF", "team": team}}


def _with_defenses(sleeper: FakeSleeperAPI, mine: list[str]) -> None:
    rows = [*PROJECTED, _defense("KC"), _defense("BUF")]
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=rows)
        )
    info = sleeper.responses[f"/league/{LEAGUE}"]
    info["roster_positions"] = [*info["roster_positions"], "DEF"]
    rosters = sleeper.responses[f"/league/{LEAGUE}/rosters"]
    rosters[0]["players"] = [*rosters[0]["players"], *mine]


def _get(api: TestClient, lines: Lines) -> dict[str, Any]:
    api.app.state.game_lines = lines  # type: ignore[attr-defined]
    response = api.get(ROUTE, params={"user": "me_user"})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_a_better_free_defense_is_suggested_apart_from_the_moves(league: FakeSleeperAPI) -> None:  # noqa: F811
    _with_defenses(league, ["KC"])
    lines = Lines(WEEK)
    with _api() as api:
        body = _get(api, lines)
        [stream] = body["streams"]
        without = _get(api, Lines(None))
    assert lines.asked == [(2026, 15)]
    assert (stream["position"], stream["add"]["playerId"], stream["drop"]["playerId"]) == (
        "DEF", "BUF", "KC",
    )  # fmt: skip
    assert stream["current"]["playerId"] == "KC"
    assert stream["addPoints"] > stream["currentPoints"] + 1
    assert stream["bid"] == 0
    assert body["linesAt"] == "2026-12-17T18:00:00Z"
    # The helper's own moves are the same with and without the stream.
    assert without["streams"] == []
    assert without["linesAt"] is None
    assert body["moves"] == without["moves"]
    assert body["starters"] == without["starters"]


def test_a_defense_another_team_holds_is_never_offered(league: FakeSleeperAPI) -> None:  # noqa: F811
    _with_defenses(league, ["KC"])
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[1]["players"] = [*rosters[1]["players"], "BUF"]
    with _api() as api:
        body = _get(api, Lines(WEEK))
    assert body["streams"] == []
    assert body["linesAt"] is not None


def test_a_league_without_the_spots_never_reads_the_lines(league: FakeSleeperAPI) -> None:  # noqa: F811
    lines = Lines(WEEK)
    with _api() as api:
        body = _get(api, lines)
    assert lines.asked == []
    assert body["streams"] == []
    assert body["linesAt"] is None


def test_an_espn_league_gets_it_when_sent_and_when_shown() -> None:
    def player(pid: int, position: int, team: int, projected: float) -> dict[str, Any]:
        return {"id": pid, "fullName": f"P{pid}", "defaultPositionId": position,
                "proTeamId": team, "projected": projected, "seasonProjected": 100}  # fmt: skip

    snapshot = {
        "season": 2026, "period": 15, "teamId": 1, "lineupSlotCounts": {"17": 1, "20": 2},
        "teams": [{"id": 1, "players": [11]}, {"id": 2, "players": []}],
        # ESPN's pro team 12 is KC and 2 is BUF.
        "players": [player(11, 5, 12, 8), player(22, 5, 2, 8)],
    }  # fmt: skip
    with _api() as api:
        api.app.state.game_lines = Lines(WEEK)  # type: ignore[attr-defined]
        sent = api.post("/api/v1/espn/leagues/77/waivers", json=snapshot)
        shown = api.get("/api/v1/espn/leagues/77/waivers")
    assert sent.status_code == 200, sent.text
    for body in (sent.json(), shown.json()):
        [stream] = body["streams"]
        assert (stream["position"], stream["add"]["playerId"]) == ("K", "22")
        assert stream["bid"] is None


@pytest.mark.parametrize(("projected", "offered"), [(0, []), (8, ["22"])])
def test_a_kicker_without_a_projection_is_not_his_teams_kicker(
    projected: float, offered: list[str]
) -> None:
    def player(pid: int, team: int, points: float) -> dict[str, Any]:
        return {"id": pid, "fullName": f"P{pid}", "defaultPositionId": 5, "proTeamId": team,
                "projected": points}  # fmt: skip

    snapshot = {
        "season": 2026, "period": 15, "teamId": 1, "lineupSlotCounts": {"17": 1, "20": 2},
        "teams": [{"id": 1, "players": [11]}],
        "players": [player(11, 12, 8), player(22, 2, projected)],
    }  # fmt: skip
    with _api() as api:
        api.app.state.game_lines = Lines(WEEK)  # type: ignore[attr-defined]
        body = api.post("/api/v1/espn/leagues/77/waivers", json=snapshot).json()
    assert [s["add"]["playerId"] for s in body["streams"]] == offered
