"""ESPN's look-back pages after a new season's draft (issue #1038): last season's history
is never shown as this one, and before a week is played the pages say when they start."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api.look_back import ANY_SEASON, STARTS_START, starts_text
from tests.unit.test_history_kept_after_season import _history
from tests.unit.test_league_copies import ROUTES, _snapshot, accounts, server

__all__ = ["accounts"]  # the fixture, used by name

PAGES = (
    "transactions",
    "draft-report",
    "power",
    "playoff-odds",
    "rivalries",
    "story",
    "built",
)
WEEK_ONE = starts_text(1)


def _last_season(api: TestClient, who: dict[str, str]) -> None:
    for route, body in (
        ("transactions", _history(17)),
        ("rivalries", _snapshot("rivalries")),
    ):
        assert api.post(ROUTES + route, json=body, headers=who).status_code == 200


def _new_season_read(api: TestClient, who: dict[str, str], **change: Any) -> None:
    raw = {**_snapshot("waivers"), "season": 2027, "period": 1, **change}
    said = api.post(ROUTES + "waivers", json=raw, headers=who)
    assert said.status_code == 200, said.text


def _answers(api: TestClient, who: dict[str, str]) -> dict[str, Any]:
    return {p: api.get(ROUTES + p, headers=who) for p in PAGES}


def test_the_sentence_is_the_one_the_client_matches() -> None:
    assert starts_text(1) == "This page starts once week 1 has been played."
    assert starts_text(3).startswith(STARTS_START)
    assert ANY_SEASON > 2100


def test_old_history_and_a_week_one_read_of_the_new_season_say_when_it_starts(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _last_season(api, jake)
        assert {a.status_code for a in _answers(api, jake).values()} == {200}
        _new_season_read(api, jake)
        for page, answer in _answers(api, jake).items():
            assert answer.status_code == 409, page
            assert answer.json()["detail"] == WEEK_ONE


def test_prizes_can_be_set_up_before_week_one(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _last_season(api, jake)
        _new_season_read(api, jake)
        answer = api.get(ROUTES + "prizes", headers=jake)
    assert answer.status_code == 200, answer.text
    assert answer.json()["teams"]


def test_old_history_and_a_week_five_read_answer_404_as_before(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _last_season(api, jake)
        _new_season_read(api, jake, period=5)
        for page, answer in _answers(api, jake).items():
            assert answer.status_code == 404, page
            assert STARTS_START not in answer.text


def test_old_history_and_no_newer_read_is_unchanged(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _last_season(api, jake)
        _new_season_read(api, jake, season=2026)  # the same season's read
        assert {a.status_code for a in _answers(api, jake).values()} == {200}


@pytest.mark.parametrize(("period", "code"), [(1, 409), (5, 404)])
def test_no_history_at_all(
    tmp_path: Path, accounts: dict[str, dict[str, str]], period: int, code: int
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _new_season_read(api, jake, period=period)
        for page in ("transactions", "draft-report", "power", "playoff-odds", "story", "built"):
            answer = api.get(ROUTES + page, headers=jake)
            assert answer.status_code == code, page
            if code == 409:
                assert answer.json()["detail"] == WEEK_ONE


def test_no_read_at_all_is_the_404_of_today(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    with server(tmp_path) as api:
        for page, answer in _answers(api, accounts["jake"]).items():
            assert answer.status_code == 404, page


def test_after_a_restart_the_saved_copies_follow_the_same_rule(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _last_season(api, jake)
        _new_season_read(api, jake)
    with server(tmp_path) as api:
        for page, answer in _answers(api, jake).items():
            assert answer.status_code == 409, page
            assert answer.json()["detail"] == WEEK_ONE


def test_the_new_seasons_history_shows_once_it_arrives(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _last_season(api, jake)
        _new_season_read(api, jake, period=2)
        assert api.get(ROUTES + "power", headers=jake).status_code == 404
        sent = api.post(ROUTES + "transactions", json=_history(1, season=2027), headers=jake)
        assert sent.status_code == 200, sent.text
        for page in ("transactions", "power"):
            assert api.get(ROUTES + page, headers=jake).status_code == 200, page


def test_a_guillotine_league_that_starts_later_names_its_own_first_week(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake = accounts["jake"]
    with server(tmp_path) as api:
        _last_season(api, jake)
        _new_season_read(api, jake, period=3, firstScoringPeriod=3)
        for page in ("transactions", "power"):
            answer = api.get(ROUTES + page, headers=jake)
            assert answer.status_code == 409
            assert answer.json()["detail"] == starts_text(3)
        _new_season_read(api, jake, period=4, firstScoringPeriod=3)
        assert api.get(ROUTES + "power", headers=jake).status_code == 404


def test_another_account_is_not_told_by_this_ones_read(
    tmp_path: Path, accounts: dict[str, dict[str, str]]
) -> None:
    jake, sam = accounts["jake"], accounts["sam"]
    with server(tmp_path) as api:
        _last_season(api, sam)
        _new_season_read(api, jake)
        assert api.get(ROUTES + "power", headers=sam).status_code == 200


class _Store:
    def __init__(self, kept: Any) -> None:
        self._kept = kept

    def get(self, caller: str, league_id: str) -> Any:
        return self._kept


def _own(period: int, snapshot_period: int | None, first: int | None, season: int = 2027) -> Any:
    from types import SimpleNamespace

    from ontheclock.api.look_back import _own_read

    snapshot = (
        None
        if snapshot_period is None
        else SimpleNamespace(period=snapshot_period, first_scoring_period=first)
    )
    kept = SimpleNamespace(season=season, period=period, snapshot=snapshot)
    app = SimpleNamespace(state=SimpleNamespace(espn_waivers=_Store(kept)))
    return _own_read(app, "c", "1")  # type: ignore[arg-type]


def test_a_read_that_lost_its_period_falls_back_to_the_snapshots() -> None:
    assert _own(0, 1, None) == (2027, 1, 1)
    assert _own(0, 6, None) == (2027, 6, 1)
    assert _own(4, 1, None) == (2027, 4, 1)  # its own period wins


def test_a_read_that_says_no_week_is_no_read() -> None:
    assert _own(0, None, None) is None
    assert _own(0, 0, None) is None


def test_the_first_week_is_1_unless_the_snapshot_says_otherwise() -> None:
    assert _own(1, 1, None) == (2027, 1, 1)
    assert _own(2, 2, None) == (2027, 2, 1)
    assert _own(3, 3, 3) == (2027, 3, 3)
    assert _own(1, None, None) == (2027, 1, 1)  # no snapshot: first week 1


def test_a_read_without_a_kept_league_is_no_read() -> None:
    from types import SimpleNamespace

    from ontheclock.api.look_back import _own_read

    app = SimpleNamespace(state=SimpleNamespace(espn_waivers=_Store(None)))
    assert _own_read(app, "c", "1") is None  # type: ignore[arg-type]
