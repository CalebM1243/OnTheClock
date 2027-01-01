"""Each club's bye week, for the draft panel (issue #2110)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from tests.unit.test_lineup_api import _api, league

__all__ = ["league"]  # the Sleeper fixture, used by name


class _Schedule:
    def __init__(self, byes: Mapping[str, int] | None) -> None:
        self.asked: list[int] = []
        self._byes = byes

    async def byes(self, season: int) -> Mapping[str, int] | None:
        self.asked.append(season)
        return self._byes


def _ask(schedule: _Schedule, headers: dict[str, str] | None = None) -> Any:
    with _api() as api:
        api.app.state.game_lines = schedule  # type: ignore[attr-defined]
        return api.get("/api/v1/nfl/byes", headers=headers)


def test_the_byes_of_this_season_are_kept_an_hour(league: object) -> None:
    schedule = _Schedule({"KC": 10, "BUF": 7})
    response = _ask(schedule)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["byes"] == {"BUF": 7, "KC": 10}
    assert body["season"] == str(schedule.asked[0])
    assert response.headers["cache-control"] == "private, max-age=3600"

    again = _ask(schedule, {"If-None-Match": response.headers["etag"]})
    assert (again.status_code, again.content) == (304, b"")


def test_no_schedule_is_an_empty_answer_that_is_not_kept(league: object) -> None:
    response = _ask(_Schedule(None))
    assert response.json() == {"season": None, "byes": {}}
    assert response.headers["cache-control"] == "no-store"
    assert "etag" not in response.headers
