"""Day 8 of a finished ESPN season (issue #813): the waivers read has expired, the history
is kept for 180 days. The league is still listed, the look-back tabs open, and the advice
tabs say plainly that the season is over, also after a restart."""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Any

import pytest
import time_machine
from fastapi.testclient import TestClient

from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import League
from ontheclock.main import _espn_alert_reader
from ontheclock.waivers.matchup import Slate
from ontheclock.waivers.season_end import season_over_text
from tests.unit.test_league_copies import (  # noqa: F401
    LEAGUE,
    ROUTES,
    _snapshot,
    accounts,
    server,
)

# A day in the 2026 season: from 12 January the server takes that season as over.
IN_SEASON = "2026-10-13T17:00:00Z"
ADVICE = ("waivers", "lineup", "trade-league")


def _history(*, over: bool) -> dict[str, Any]:
    raw: dict[str, Any] = _snapshot("history")
    if over:
        raw |= {"regularWeeks": 11, "playoffTeams": 4}  # every week of the data is played
    else:
        raw |= {"regularWeeks": 14, "playoffTeams": 6}  # weeks left
        raw["weeks"] = raw["weeks"][:5]
    return raw


def _send(api: TestClient, who: dict[str, str], *, over: bool) -> None:
    said = api.post(ROUTES + "transactions", json=_history(over=over), headers=who)
    assert said.status_code == 200, said.text


def _check(api: TestClient, who: dict[str, str]) -> None:
    listed = api.get("/api/v1/espn/leagues", headers=who).json()
    assert [(k["leagueId"], k["seasonOver"]) for k in listed] == [(LEAGUE, True)]
    for tab in ADVICE:
        said = api.get(ROUTES + tab, headers=who)
        assert said.status_code == 409, tab
        assert "season ended after week 14" in said.json()["detail"], tab
    assert season_over_text(14) in api.get(ROUTES + "waivers", headers=who).text
    for tab in ("power", "playoff-odds", "rivalries"):
        # The look-back tabs: power and odds come from the history alone.
        if tab != "rivalries":
            assert api.get(ROUTES + tab, headers=who).status_code == 200, tab


def test_a_finished_league_is_listed_and_answers_plainly_without_a_waivers_read(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, over=True)
        _check(api, jake)


def test_the_same_after_a_restart(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, over=True)
    with server(tmp_path) as api:
        _check(api, jake)


@time_machine.travel(IN_SEASON)
def test_a_league_still_playing_is_not_listed_without_a_waivers_read(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, over=False)
        assert api.get("/api/v1/espn/leagues", headers=jake).json() == []
        for tab in ADVICE:
            assert api.get(ROUTES + tab, headers=jake).status_code == 404, tab


def test_another_accounts_finished_league_is_never_listed(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake, sam = accounts["jake"], accounts["sam"]
    with server(tmp_path) as api:
        _send(api, sam, over=True)
        assert api.get("/api/v1/espn/leagues", headers=jake).json() == []
        assert api.get(ROUTES + "waivers", headers=jake).status_code == 404


LIVE = "22222222"


def _live_league(api: TestClient, who: dict[str, str]) -> None:
    said = api.post(f"/api/v1/espn/leagues/{LIVE}/waivers", json=_snapshot("waivers"), headers=who)
    assert said.status_code == 200, said.text


def test_a_finished_league_is_listed_next_to_a_live_one_after_a_restart(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _live_league(api, jake)
        _send(api, jake, over=True)
        before = api.get("/api/v1/espn/leagues", headers=jake).json()
    assert {(k["leagueId"], k["seasonOver"]) for k in before} == {(LIVE, False), (LEAGUE, True)}
    with server(tmp_path) as api:  # the first ask after a restart
        after = api.get("/api/v1/espn/leagues", headers=jake).json()
    assert {(k["leagueId"], k["seasonOver"]) for k in after} == {(LIVE, False), (LEAGUE, True)}


def test_a_league_with_both_reads_is_listed_once(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        said = api.post(ROUTES + "waivers", json=_snapshot("waivers"), headers=jake)
        assert said.status_code == 200, said.text
        _send(api, jake, over=True)
        listed = api.get("/api/v1/espn/leagues", headers=jake).json()
    assert [(k["leagueId"], k["seasonOver"]) for k in listed] == [(LEAGUE, False)]


def test_a_finished_league_answers_plainly_when_its_tab_is_asked_first_after_a_restart(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _send(api, jake, over=True)
    with server(tmp_path) as api:  # no list first
        said = api.get(ROUTES + "waivers", headers=jake)
    assert said.status_code == 409
    assert "season ended after week 14" in said.json()["detail"]


@pytest.mark.parametrize(
    ("over", "week", "expected"),
    [(True, 15, "ended"), (True, 14, "missing"), (False, 15, "missing")],
    ids=["after its last week", "in its last week", "still playing"],
)
def test_the_phone_alerts_know_it_too_after_a_restart(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
    over: bool,
    week: int,
    expected: str,
) -> None:
    jake, season = accounts["jake"], _snapshot("history")["season"]
    with server(tmp_path) as api:
        _send(api, jake, over=over)
    with server(tmp_path) as api:
        app: Any = api.app
        account = next(a for a in app.state.accounts.accounts() if a.name == "jake")
        read = partial(_espn_alert_reader(app), account.id, League("espn", LEAGUE))
        assert api.portal is not None
        found = api.portal.call(read, Slate(season=season, week=week, kickoffs={}))
    ended = Read(last_week=season * 100 + 14)
    assert found == (ended if expected == "ended" else Read(missing=True, unopened=True))
