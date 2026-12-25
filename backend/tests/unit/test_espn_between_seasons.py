"""What is still known of an ESPN league when only its finished season's history is left:
its name, the person's team, and that the season is over (issue #1616)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ontheclock.api.league_names import own_team
from ontheclock.api.powerrank import get_store_of
from ontheclock.api.waivers import get_espn_store_of
from ontheclock.league_copies import COPIES_FILE
from ontheclock.transactions.espn import EspnHistorySnapshot, league_name, sent_team
from tests.unit.test_history_kept_after_season import _history
from tests.unit.test_league_copies import LEAGUE, ROUTES, _snapshot, accounts, server

__all__ = ["accounts"]  # the fixture, used by name
DAY = 24 * 3600.0
NAME = "Sunday Neighbors"
LEAGUES = "/api/v1/espn/leagues"


def _team() -> int:
    return int(_snapshot("history")["weeks"][0]["teams"][1]["id"])


def _sent(**change: Any) -> dict[str, Any]:
    return _history(17, **{"leagueName": NAME, "teamId": _team(), **change})


def _post(api: TestClient, what: str, body: dict[str, Any], who: dict[str, str]) -> None:
    said = api.post(ROUTES + what, json=body, headers=who)
    assert said.status_code == 200, said.text


def _older(tmp_path: Path, days: float) -> None:
    """Every copy on the file was saved this much earlier."""
    rows = sqlite3.connect(tmp_path / COPIES_FILE)
    rows.execute("UPDATE copies SET saved = saved - ?", (days * DAY,))
    rows.commit()
    rows.close()


def test_two_months_later_the_league_has_its_name_and_the_persons_team(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _post(api, "transactions", _sent(), jake)
    _older(tmp_path, 60)
    with server(tmp_path) as api:
        (listed,) = api.get(LEAGUES, headers=jake).json()
        assert (listed["name"], listed["seasonOver"]) == (NAME, True)
        assert listed["teams"] == len(_history(17)["weeks"][0]["teams"])
        assert api.get(ROUTES + "transactions", headers=jake).json()["mine"] == _team()
        assert api.get(ROUTES + "power", headers=jake).json()["myTeam"] == _team()
        assert api.get(ROUTES + "story", headers=jake).json()["mine"] is not None
        assert api.get(LEAGUES, headers=accounts["sam"]).json() == []


def test_an_older_extensions_upload_still_opens_without_them(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    old = {k: v for k, v in _history(17).items() if k not in ("leagueName", "teamId")}
    with server(tmp_path) as api:
        _post(api, "transactions", old, jake)
    with server(tmp_path) as api:
        (listed,) = api.get(LEAGUES, headers=jake).json()
        assert (listed["name"], listed["seasonOver"]) == (None, True)
        assert api.get(ROUTES + "transactions", headers=jake).json().get("mine") is None


def test_the_name_is_cut_and_a_team_not_in_the_league_is_not_taken() -> None:
    def read(**change: Any) -> EspnHistorySnapshot:
        return EspnHistorySnapshot.model_validate(_sent(**change))

    assert league_name(read(leagueName="  " + "x" * 150)) == "x" * 100
    assert league_name(read(leagueName="   ")) is None
    assert sent_team(read()) == _team()
    assert sent_team(read(teamId=999)) is None


@pytest.mark.parametrize(
    ("waivers_season", "expected"),
    [(None, 7), (2026, 3), (2027, 7), (2025, 7)],
)
def test_the_team_of_another_season_is_never_used(
    waivers_season: int | None, expected: int
) -> None:
    app = FastAPI()
    get_store_of(app).put("me", LEAGUE, 2026, None, None, team=7)  # type: ignore[arg-type]
    if waivers_season is not None:
        store = get_espn_store_of(app)
        store.put("me", LEAGUE, waivers_season, None, None)  # type: ignore[arg-type]
        kept = store.get("me", LEAGUE)
        object.__setattr__(kept, "snapshot", SimpleNamespace(team_id=3))
    assert own_team(app, "me", LEAGUE) == expected
    assert own_team(app, "me", "999") is None
    assert own_team(app, "someone else", LEAGUE) is None


class _News:
    """The NFL week as Sleeper says it, and how often it was asked."""

    def __init__(self, week: int | None) -> None:
        self.week, self.asked = week, 0

    async def week_now(self, season: int) -> int | None:
        self.asked += 1
        return self.week

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the list asked for {name}")


@pytest.mark.parametrize(
    ("final", "week", "over"),
    [(17, 18, True), (17, 17, False), (17, None, False), (None, 99, False)],
)
def test_a_league_is_over_from_the_day_its_last_week_is(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],
    final: int | None,
    week: int | None,
    over: bool,
) -> None:
    """5 January, read three days ago: over, not a week later when the read runs out."""
    jake = accounts["jake"]
    body = _snapshot("waivers")
    body.pop("finalScoringPeriod", None)
    if final is not None:
        body["finalScoringPeriod"] = final
    with server(tmp_path) as api:
        for league in (LEAGUE, "222"):
            said = api.post(f"{LEAGUES}/{league}/waivers", json=body, headers=jake)
            assert said.status_code == 200, said.text
        news = _News(week)
        api.app.state.espn_news = news  # type: ignore[attr-defined]
        listed = api.get(LEAGUES, headers=jake).json()
        assert [one["seasonOver"] for one in listed] == [over, over]
        assert news.asked == (0 if final is None else 1)  # once a season, not once a league
