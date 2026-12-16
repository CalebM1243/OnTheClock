"""Every ESPN league feature, end to end, on a REAL league (docs/REAL-LEAGUE-TEST.md).

``tests/fixtures/espn/league/snapshots/*.json`` are what the extension sends for a real
12-team ESPN league (captured December 2026, sanitized: teams are "Team N", no league id,
no account ids). The clients' test ``espn-league-real.test.ts`` builds them by running the
extension's real reader on the captured ESPN answers, and fails when they go stale, so
these are the extension's real payloads. Here they go through the real server endpoints,
and then EVERY ``GET /api/v1/espn/leagues/{league_id}/...`` route the server has must
answer 200 for the league: a new League page feature is covered the moment it adds a route.

This is the gate that synthetic tests missed (PR 283's trades tab: ESPN's negative D/ST ids
gave a 422 on the first real league).
"""

from __future__ import annotations

import gzip
import json
import math
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.trades.espn import espn_trade_league
from ontheclock.waivers.espn import EspnWaiverSnapshot

DIR = Path(__file__).parent.parent / "fixtures" / "espn" / "league" / "snapshots"
LEAGUE = "11111111"
TEAMS = 12
WEEKS = 14
LEAGUE_ROUTES = "/api/v1/espn/leagues/{league_id}/"
EXAMPLE_PARAMS = {"league_id": LEAGUE, "team": "1", "team_id": "1", "week": "1"}
"""A real value for each path parameter a League page route may have. A new route with
another parameter fails the sweep below until its real-league value is added here."""


def _snapshot(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((DIR / f"{name}.json").read_text(encoding="utf-8"))
    return data


@pytest.fixture
def api() -> Any:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as client:
        yield client


def _post_both(api: TestClient) -> tuple[dict[str, Any], dict[str, Any]]:
    waivers = api.post(f"/api/v1/espn/leagues/{LEAGUE}/waivers", json=_snapshot("waivers"))
    assert waivers.status_code == 200, waivers.text
    history = api.post(f"/api/v1/espn/leagues/{LEAGUE}/transactions", json=_snapshot("history"))
    assert history.status_code == 200, history.text
    return waivers.json(), history.json()


def _finite(value: Any) -> bool:
    """No NaN or infinity anywhere in an answer (they break the page's charts)."""
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(_finite(v) for v in value.values())
    if isinstance(value, list):
        return all(_finite(v) for v in value)
    return True


def test_the_real_league_gets_waiver_advice(api: TestClient) -> None:
    advice, _ = _post_both(api)
    assert _finite(advice)
    assert api.get("/api/v1/espn/leagues").json()[0]["leagueId"] == LEAGUE


def test_the_real_league_gets_a_full_report_card(api: TestClient) -> None:
    _, card = _post_both(api)
    assert _finite(card)
    assert card["weeksGraded"] == WEEKS
    assert len(card["teams"]) == TEAMS
    assert card["teamNames"] == {str(t): f"Team {t}" for t in range(1, TEAMS + 1)}
    sent_trades = [m for m in _snapshot("history")["moves"] if m["kind"] == "trade"]
    assert len([m for m in card["moves"] if m["kind"] == "trade"]) == len(sent_trades) == 31
    # Manager profiles (PR 299): one per team.
    assert len(card["profiles"]) == TEAMS
    kinds = {m["kind"] for m in card["moves"]}
    assert kinds == {"trade", "waiver", "free_agent"}
    for move in card["moves"]:
        assert move["sides"], move
        for side in move["sides"]:
            assert side["gets"] or side["gives"], move
            # Players are named, never shown as bare ESPN ids.
            assert not any(name.lstrip("-").isdigit() for name in side["gets"] + side["gives"])


def test_the_real_league_gets_the_trade_analyzer(api: TestClient) -> None:
    """Trade analyzer (PR 329): the league's 12 teams with their real records, the
    league's own season shape, and a real two-for-one trade with finite numbers."""
    _post_both(api)
    sent = _snapshot("waivers")
    league = api.get(f"/api/v1/espn/leagues/{LEAGUE}/trade-league")
    assert league.status_code == 200, league.text
    body = league.json()
    assert _finite(body)
    records = {str(t["id"]): f"{t['wins']}-{t['losses']}" for t in sent["teams"]}
    assert {t["teamId"]: (t["label"], t["record"]) for t in body["teams"]} == {
        str(t): (f"Team {t}", records[str(t)]) for t in range(1, TEAMS + 1)
    }
    assert [t["teamId"] for t in body["teams"] if t["mine"]] == [str(sent["teamId"])]
    # The season shape comes from the league's settings, not the defaults.
    shape = espn_trade_league(EspnWaiverSnapshot.model_validate(sent), datetime.now(UTC))
    assert (shape.regular_weeks, shape.playoff_teams) == (
        sent["regularWeeks"],
        sent["playoffTeams"],
    )
    assert body["week"] == sent["period"]
    assert body["weeksCounted"] == shape.last_week - sent["period"] + 1  # playoffs under way

    teams = {t["teamId"]: t for t in body["teams"]}
    a, b = "1", "2"
    gives = [p["playerId"] for p in teams[a]["players"][:2]]
    gets = [teams[b]["players"][0]["playerId"]]
    trade = {"teamA": a, "teamB": b, "aGives": gives, "bGives": gets}
    analysis = api.post(f"/api/v1/espn/leagues/{LEAGUE}/trade-analysis", json=trade)
    assert analysis.status_code == 200, analysis.text
    result = analysis.json()
    assert _finite(result)
    mine, theirs = result["sides"]
    assert [p["playerId"] for p in mine["gives"]] == sorted(gives)
    assert [p["playerId"] for p in mine["gets"]] == gets
    assert mine["pointsGiven"] > 0
    assert mine["pointsGot"] > 0
    assert mine["delta"] == pytest.approx(-theirs["delta"], abs=0.11)
    # Names, never bare ESPN ids (D/ST ids are negative).
    assert not any(p["name"].lstrip("-").isdigit() for p in mine["gives"] + mine["gets"])


def _league_get_routes(api: TestClient) -> list[str]:
    """Every GET route under an ESPN league, from the app's own OpenAPI document."""
    app: Any = api.app
    paths: dict[str, dict[str, Any]] = app.openapi()["paths"]
    return sorted(p for p, ops in paths.items() if p.startswith(LEAGUE_ROUTES) and "get" in ops)


def test_every_espn_league_page_route_works_on_the_real_league(api: TestClient) -> None:
    routes = _league_get_routes(api)
    assert LEAGUE_ROUTES + "transactions" in routes
    assert LEAGUE_ROUTES + "waivers" in routes
    _post_both(api)
    broken = {}
    for route in routes:
        params = re.findall(r"{(\w+)(?::[^}]*)?}", route)
        unknown = [p for p in params if p not in EXAMPLE_PARAMS]
        if unknown:
            broken[route] = f"add a real value for {unknown} to EXAMPLE_PARAMS"
            continue
        url = re.sub(r"{(\w+)(?::[^}]*)?}", lambda m: EXAMPLE_PARAMS[m.group(1)], route)
        response = api.get(url)
        if response.status_code != 200 or not _finite(response.json()):
            broken[route] = f"{response.status_code} {response.text[:300]}"
    assert broken == {}, f"League page routes broken on the real ESPN league: {broken}"


def test_the_capture_holds_no_real_account_ids_or_logos() -> None:
    """The capture script maps every ESPN account id to a made-up one and replaces logos;
    a re-capture that skipped the script (or a script change that broke it) fails here."""
    raw = gzip.decompress((DIR.parent / "espn-league-fixture.json.gz").read_bytes()).decode()
    guids = re.findall(
        r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}", raw
    )
    assert guids
    assert all(g.startswith("00000000-0000-4000-8000-") for g in guids)
    bundle = json.loads(raw)
    assert bundle["leagueId"] == LEAGUE
    names = {t["name"] for t in bundle["requests"][0]["body"]["teams"]}
    assert names == {f"Team {t}" for t in range(1, TEAMS + 1)}
    logos = {t.get("logo") for t in bundle["requests"][0]["body"]["teams"]}
    assert logos == {"https://example.invalid/logo.png"}
    members = {m["displayName"] for m in bundle["requests"][0]["body"]["members"]}
    assert all(re.fullmatch(r"manager\d+", m) for m in members)
