"""ESPN's team names and the person's own team reach every tab of the same league from
the person's other reads of it (issue #812), also after a restart; never another account's."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.unit.test_league_copies import (
    ROUTES,
    _snapshot,
    accounts,  # noqa: F401
    server,
)

MADE_UP = {t: f"Falcons {t}" for t in range(1, 13)}
OTHER = {t: f"Hawks {t}" for t in range(1, 13)}
MINE = 4  # the saved waivers read's own team


def _named(name: str, names: dict[int, str]) -> dict[str, Any]:
    raw: dict[str, Any] = _snapshot(name)
    for team in raw["teams"]:
        team["name"] = names[team["id"]]
    return raw


def _post(api: TestClient, who: dict[str, str], name: str, names: dict[int, str]) -> None:
    body = _snapshot("rivalries") if name == "rivalries" else _named(name, names)
    route = {"history": "transactions"}.get(name, name)
    said = api.post(ROUTES + route, json=body, headers=who)
    assert said.status_code == 200, (name, said.text)


def _odds(api: TestClient, who: dict[str, str], query: str = "") -> dict[str, Any]:
    said = api.get(ROUTES + "playoff-odds" + query, headers=who)
    assert said.status_code == 200, said.text
    body: dict[str, Any] = said.json()
    return body


def _rivals(api: TestClient, who: dict[str, str]) -> dict[str, Any]:
    said = api.get(ROUTES + "rivalries", headers=who)
    assert said.status_code == 200, said.text
    body: dict[str, Any] = said.json()
    return body


def test_odds_get_names_from_the_history_and_mine_from_the_waivers(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _post(api, jake, "history", MADE_UP)
        alone = _odds(api, jake)
        assert alone["teamNames"] == {str(t): n for t, n in MADE_UP.items()}
        assert alone["mine"] == MINE  # no waivers read: the history says (issue #1616)
        _post(api, jake, "waivers", MADE_UP)
        assert _odds(api, jake)["mine"] == MINE
        assert _odds(api, jake, "?team=7")["mine"] == 7  # ?team= still wins


def test_odds_without_names_in_the_history_say_nothing(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        raw = _snapshot("history")
        for team in raw["teams"]:
            team["name"] = "  "  # ESPN gave none
        assert api.post(ROUTES + "transactions", json=raw, headers=jake).status_code == 200
        assert _odds(api, jake)["teamNames"] == {}


def test_rivalries_get_names_from_either_read(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _post(api, jake, "rivalries", MADE_UP)
        assert _rivals(api, jake)["teamNames"] == {}  # alone: "Team N"
        _post(api, jake, "waivers", MADE_UP)  # the waivers upload names the teams
        assert _rivals(api, jake)["teamNames"] == {str(t): n for t, n in MADE_UP.items()}
        _post(api, jake, "history", OTHER)  # the history is read first when both are kept
        assert _rivals(api, jake)["teamNames"] == {str(t): n for t, n in OTHER.items()}
        assert _rivals(api, jake)["myTeam"] == MINE


def test_another_accounts_names_are_never_shown(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake, sam = accounts["jake"], accounts["sam"]
    with server(tmp_path) as api:
        _post(api, sam, "history", OTHER)
        _post(api, sam, "waivers", OTHER)
        _post(api, jake, "rivalries", MADE_UP)
        assert _rivals(api, jake)["teamNames"] == {}
        older = _named("history", MADE_UP)
        del older["teamId"]  # an older extension: the history doesn't say whose team
        assert api.post(ROUTES + "transactions", json=older, headers=jake).status_code == 200
        assert _odds(api, jake)["teamNames"] == {str(t): n for t, n in MADE_UP.items()}
        assert _odds(api, jake)["mine"] is None  # Sam's waivers read is not Jake's
        assert "Hawks" not in api.get(ROUTES + "rivalries", headers=jake).text


@pytest.mark.parametrize("sent", [("history", "waivers"), ("waivers", "history")])
def test_names_and_my_team_survive_a_restart(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
    sent: tuple[str, str],
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        for name in (*sent, "rivalries"):
            _post(api, jake, name, MADE_UP)
        before = (_odds(api, jake), _rivals(api, jake))
    assert before[0]["mine"] == MINE
    assert before[1]["teamNames"]
    with server(tmp_path) as api:
        after = (_odds(api, jake), _rivals(api, jake))
    for now, then in zip(after, before, strict=True):
        now.pop("readAt", None)
        then.pop("readAt", None)
        assert now == then


def test_a_team_that_is_not_in_the_report_is_never_marked(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _post(api, jake, "history", MADE_UP)
        _post(api, jake, "waivers", MADE_UP)
        assert _odds(api, jake, "?team=99")["mine"] is None


@pytest.mark.parametrize("sent", [("history",), ("waivers",)])
def test_rivalries_asked_first_after_a_restart_restore_what_names_them(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
    sent: tuple[str, ...],
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        for name in (*sent, "rivalries"):
            _post(api, jake, name, MADE_UP)
    with server(tmp_path) as api:  # the rivalries tab is the first thing asked
        found = _rivals(api, jake)
    assert found["teamNames"] == {str(t): n for t, n in MADE_UP.items()}


def test_the_answer_to_the_upload_itself_is_named_too(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _post(api, jake, "history", MADE_UP)
        said = api.post(ROUTES + "rivalries", json=_snapshot("rivalries"), headers=jake)
        assert said.json()["teamNames"] == {str(t): n for t, n in MADE_UP.items()}


def test_names_of_teams_the_rivalries_do_not_have_are_left_out(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ontheclock.api import rivalries

    monkeypatch.setattr(
        rivalries, "team_names_of_league", lambda *_: {1: "Falcons 1", 99: "Ghosts"}
    )
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _post(api, jake, "rivalries", MADE_UP)
        assert _rivals(api, jake)["teamNames"] == {"1": "Falcons 1"}


def test_blank_or_missing_names_never_reach_a_tab(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        history = _named("history", MADE_UP)
        for team in history["teams"]:
            team["name"] = " "  # a history whose names are all blank: the waivers' count
        assert api.post(ROUTES + "transactions", json=history, headers=jake).status_code == 200
        waivers = _named("waivers", MADE_UP)
        waivers["teams"][0]["name"] = ""
        waivers["teams"][1]["name"] = "   "
        waivers["teams"][2]["name"] = None
        assert api.post(ROUTES + "waivers", json=waivers, headers=jake).status_code == 200
        _post(api, jake, "rivalries", MADE_UP)
        found = _rivals(api, jake)["teamNames"]
    left = {t["id"] for t in waivers["teams"][:3]}
    assert found
    assert not left & {int(t) for t in found}
    assert all(name.strip() for name in found.values())


def test_a_waivers_upload_that_can_no_longer_be_read_gives_no_names(
    tmp_path: Path,
    accounts: dict[str, dict[str, str]],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pydantic import ValidationError

    from ontheclock.waivers.espn import EspnWaiverSnapshot

    jake = accounts["jake"]
    with server(tmp_path) as api:
        _post(api, jake, "waivers", MADE_UP)
        _post(api, jake, "rivalries", MADE_UP)

        def broken(*_: object, **__: object) -> None:
            raise ValidationError.from_exception_data("EspnWaiverSnapshot", [])

        monkeypatch.setattr(EspnWaiverSnapshot, "model_validate_json", broken)
        assert _rivals(api, jake)["teamNames"] == {}
