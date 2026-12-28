"""A week recap as a link that opens without an account (#2151)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import Account
from ontheclock.damaged import account_numbers
from ontheclock.main import create_app
from ontheclock.story import shared
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_transactions import LEAGUE, _history, league  # noqa: F401
from tests.unit.test_features import ADMIN_EMAIL, FRIEND, _as, _session, _settings

MAKE = f"/api/v1/sleeper/leagues/{LEAGUE}/recaps"
TELLING = "MANAGERNAME"


def _app(tmp_path: Path, level: str = "all") -> TestClient:
    settings = _settings(tmp_path, features=f"recap_link={level}")
    return TestClient(create_app(settings), base_url="https://testserver")


def _name_the_teams(league: FakeSleeperAPI) -> None:  # noqa: F811
    league.responses[f"/league/{LEAGUE}/users"] = [
        {
            "user_id": str(n),
            "display_name": f"{TELLING}{n}",
            "metadata": {"team_name": "<script>alert(1)</script>" if n == 1 else "Sunday Best"},
        }
        for n in (1, 2)
    ]


def _made(api: TestClient, key: str, **body: Any) -> dict[str, Any]:
    response = api.post(MAKE, json={"week": 2, **body}, headers=_as(key))
    assert response.status_code == 200, response.text
    made: dict[str, Any] = response.json()
    return made


def test_a_link_is_made_opened_by_anyone_and_taken_back(
    tmp_path: Path,
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    _name_the_teams(league)
    with _app(tmp_path) as api:
        _, key = _session(api, "a", FRIEND)
        _, other = _session(api, "b", "other@example.com")
        link = _made(api, key)
        assert (link["week"], link["season"], link["leagueName"]) == (2, 2026, None)
        assert len(link["id"]) >= 22  # 128 random bits
        lasts = datetime.fromisoformat(link["expires"]) - datetime.fromisoformat(link["made"])
        assert lasts == timedelta(days=60)

        api.cookies.clear()
        opened = api.get(f"/api/v1/recaps/{link['id']}")
        assert opened.status_code == 200, opened.text
        assert opened.headers["x-robots-tag"].startswith("noindex")
        assert opened.headers["cache-control"] == "no-store"
        recap = opened.json()
        assert recap["headline"]
        names = {team["name"] for team in recap["table"]}
        assert names == {"<script>alert(1)</script>", "Sunday Best"}  # a name stays a name
        assert recap["games"][0]["firstPoints"] == 28.0
        assert TELLING not in opened.text
        assert LEAGUE not in opened.text
        assert not {"playerId", "leagueId", "team", "mine"} & _keys(recap)

        # Another account neither lists it nor takes it back.
        assert api.get("/api/v1/recaps", headers=_as(other)).json() == {"links": []}
        api.delete(f"/api/v1/recaps/{link['id']}", headers=_as(other))
        assert [x["id"] for x in api.get("/api/v1/recaps", headers=_as(key)).json()["links"]] == [
            link["id"]
        ]
        assert api.delete(f"/api/v1/recaps/{link['id']}", headers=_as(key)).status_code == 204

        gone = api.get(f"/api/v1/recaps/{link['id']}")
        guessed = api.get("/api/v1/recaps/AAAAAAAAAAAAAAAAAAAAAA")
        assert gone.status_code == guessed.status_code == 404
        assert gone.json() == guessed.json()


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {key for item in value.values() for key in _keys(item)}
    if isinstance(value, list):
        return {key for item in value for key in _keys(item)}
    return set()


def test_the_league_name_is_there_only_when_ticked_and_later_weeks_change_nothing(
    tmp_path: Path,
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    with _app(tmp_path) as api:
        _, key = _session(api, "a", FRIEND)
        link = _made(api, key, leagueName="  Thursday Club  ")
        before = api.get(f"/api/v1/recaps/{link['id']}").json()
        assert before["leagueName"] == "Thursday Club"
        for row in league.responses[f"/league/{LEAGUE}/matchups/2"]:
            row["points"] = 0
        assert api.get(f"/api/v1/recaps/{link['id']}").json() == before


def test_an_unfinished_week_gets_no_link(
    tmp_path: Path,
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    with _app(tmp_path) as api:
        _, key = _session(api, "a", FRIEND)
        assert api.post(MAKE, json={"week": 9}, headers=_as(key)).status_code == 409
        assert api.post(MAKE, json={"week": 2}).status_code == 401
        assert api.get("/api/v1/recaps", headers=_as(key)).json() == {"links": []}


def test_an_espn_league_makes_a_link_too(tmp_path: Path) -> None:
    with _app(tmp_path) as api:
        _, key = _session(api, "a", FRIEND)
        sent = api.post("/api/v1/espn/leagues/555/transactions", json=_history(), headers=_as(key))
        assert sent.status_code == 200, sent.text
        made = api.post("/api/v1/espn/leagues/555/recaps", json={"week": 2}, headers=_as(key))
        assert made.status_code == 200, made.text
        opened = api.get(f"/api/v1/recaps/{made.json()['id']}")
        assert opened.status_code == 200
        assert "555" not in opened.text


def test_switched_off_nothing_is_made_or_read(
    tmp_path: Path,
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    with _app(tmp_path) as api:
        _, key = _session(api, "a", FRIEND)
        link = _made(api, key)
    with _app(tmp_path, "off") as api:
        _, boss = _session(api, "c", ADMIN_EMAIL)
        _, key = _session(api, "a", FRIEND)
        for who in (key, boss):
            assert api.post(MAKE, json={"week": 2}, headers=_as(who)).status_code == 404
        api.cookies.clear()
        answer = api.get(f"/api/v1/recaps/{link['id']}")
        assert (answer.status_code, answer.json()) == (404, {"detail": "Not Found"})
        # What was made before can still be taken back.
        assert api.get("/api/v1/recaps", headers=_as(key)).json()["links"]
        assert api.delete(f"/api/v1/recaps/{link['id']}", headers=_as(key)).status_code == 204


def test_at_the_owner_level_a_stranger_reads_nothing(
    tmp_path: Path,
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    with _app(tmp_path, "owner") as api:
        _, boss = _session(api, "c", ADMIN_EMAIL)
        _, key = _session(api, "a", FRIEND)
        assert api.post(MAKE, json={"week": 2}, headers=_as(key)).status_code == 404
        link = _made(api, boss)
        assert api.get(f"/api/v1/recaps/{link['id']}", headers=_as(boss)).status_code == 200
        api.cookies.clear()
        assert api.get(f"/api/v1/recaps/{link['id']}").status_code == 404


def test_the_links_go_with_the_account(
    tmp_path: Path,
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    with _app(tmp_path) as api:
        account: Account
        account, key = _session(api, "a", FRIEND)
        link = _made(api, key)
        holders = api.app.state.account_data  # type: ignore[attr-defined]
        assert holders.counts(account.id)["shared-recaps"] == 1
        assert account.id in account_numbers(tmp_path)
        holders.forget(account.id)
        api.cookies.clear()
        assert api.get(f"/api/v1/recaps/{link['id']}").status_code == 404


def test_a_link_ends_after_sixty_days() -> None:
    now = datetime(2027, 1, 1, tzinfo=UTC)
    store = shared.SharedStore(now=lambda: now)
    kept = store.put("a", "{}")
    now += timedelta(days=59)
    assert store.get(kept.id) is not None
    now += timedelta(days=1)
    assert store.get(kept.id) is None
    assert store.of_account("a") == []
    store.close()


def test_an_account_holds_only_so_many_links_and_so_much_text() -> None:
    store = shared.SharedStore()
    for _ in range(shared.MAX_LINKS):
        store.put("a", "{}")
    with pytest.raises(shared.SharedLimitError):
        store.put("a", "{}")
    store.put("b", "é" * (shared.MAX_BYTES_PER_ACCOUNT // 2))  # bytes are counted
    with pytest.raises(shared.SharedLimitError):
        store.put("b", "x")
    assert store.delete_account("a") == shared.MAX_LINKS
    store.close()


def test_a_chat_preview_says_the_week_and_shows_our_picture(tmp_path: Path) -> None:
    built = tmp_path / "built"
    (built / "recap").mkdir(parents=True)
    (built / "index.html").write_text("<head></head>")
    (built / "recap" / "index.html").write_text(
        '<head><meta property="og:title" content="Week recap · Handcuff">'
        '<meta property="og:image" content="/app/share.png"></head>',
        encoding="utf-8",
    )
    settings = _settings(tmp_path, dashboard_dir=built)
    with TestClient(create_app(settings), base_url="https://testserver") as api:
        page = api.get("/app/recap/", params={"id": "x", "w": "14"})
        assert 'content="Week 14 recap"' in page.text
        assert 'content="https://testserver/app/share.png"' in page.text
        assert page.headers["x-robots-tag"].startswith("noindex")
        for odd in ("99", '"><script>', ""):
            assert "Week recap · Handcuff" in api.get("/app/recap/", params={"w": odd}).text
