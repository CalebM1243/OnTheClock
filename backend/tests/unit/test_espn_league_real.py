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
import statistics
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.config import Settings
from ontheclock.luck.health import Files, HealthStore
from ontheclock.luck.injuries import Health
from ontheclock.main import create_app
from ontheclock.trades import lineup
from ontheclock.trades.analysis import analyze_trade
from ontheclock.trades.espn import espn_trade_league
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers.espn import EspnWaiverSnapshot, live_player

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
    rivalries = api.post(f"/api/v1/espn/leagues/{LEAGUE}/rivalries", json=_snapshot("rivalries"))
    assert rivalries.status_code == 200, rivalries.text
    scouting = api.post(f"/api/v1/espn/leagues/{LEAGUE}/scouting", json=_snapshot("scouting"))
    assert scouting.status_code == 200, scouting.text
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


@pytest.mark.parametrize("older_extension", [False, True])
def test_the_real_leagues_later_weeks_are_on_the_scale_of_this_week(
    older_extension: bool,
) -> None:
    """ESPN's season projection covers only the games left (week 15 here), so a game
    later on must be worth about what this week's is, with or without the average."""
    raw = _snapshot("waivers")
    if older_extension:
        for player in raw["players"]:
            del player["seasonPerGame"]
    snapshot = EspnWaiverSnapshot.model_validate(raw)
    players = [live_player(p, snapshot.period) for p in snapshot.players]
    ratios: dict[str, list[float]] = {}
    for p in players:
        if p.injury is None and p.this_week > 5:
            ratios.setdefault(str(p.position), []).append(p.per_game / p.this_week)
    everyone = [r for found in ratios.values() for r in found]
    assert len(everyone) > 100
    assert 0.9 <= statistics.median(everyone) <= 1.1
    # Each position on its own: team defenses alone can be wrong without moving the whole.
    assert len(ratios) == 6, ratios.keys()
    for position, found in ratios.items():
        assert len(found) >= 10, position
        assert 0.85 <= statistics.median(found) <= 1.15, position


def test_the_real_league_gets_news_alerts(api: TestClient) -> None:
    advice, _ = _post_both(api)
    snapshot = _snapshot("waivers")
    mine = next(t for t in snapshot["teams"] if t["id"] == snapshot["teamId"])
    active = {str(p) for p in mine["players"]} - {str(p) for p in mine.get("reserve", [])}
    alerts = advice["alerts"]
    injuries = [a for a in alerts if a["kind"] == "injury"]
    # The December capture (week 15, the first playoff week of a 14-week season) lists
    # two Questionable players on this team (a starting QB and a bench RB), so the ESPN
    # path gives exactly these two "watch" alerts; a change here means the reader, the
    # snapshot or the alert rules moved.
    assert sorted((a["player"]["position"], a["action"], a["inLineup"]) for a in injuries) == [
        ("QB", "watch", True),
        ("RB", "watch", False),
    ]
    assert [a for a in alerts if a["kind"] == "rising"] == []  # ESPN sends no trending
    by_pos = {m["add"]["position"] for m in advice["moves"]}
    for alert in injuries:
        player = alert["player"]
        assert player["playerId"] in active
        assert player["injury"] in {"Out", "Doubtful", "Questionable", "IR", "Sus"}
        assert player["name"] != player["playerId"]
        assert not player["name"].lstrip("-").isdigit()
        assert math.isfinite(alert["pointsAtStake"])
        assert alert["pointsAtStake"] >= 0
        assert alert["weeks"] == 1  # the playoffs: this week alone
        if alert["action"] == "replace":
            move = alert["replacement"]
            assert move is not None
            assert move["add"]["position"] == player["position"]
            assert move["add"]["position"] in by_pos
        else:
            assert alert["replacement"] is None
    stakes = [a["pointsAtStake"] for a in alerts]
    assert stakes == sorted(stakes, reverse=True)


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
    assert mine["pointsDelta"] == pytest.approx(-theirs["pointsDelta"], abs=0.11)
    assert mine["lineupBefore"] > 0
    assert mine["lineupAfter"] > 0
    assert mine["value"] == pytest.approx(mine["lineupDelta"], abs=0.11)
    assert result["confidence"]["favoured"] in {a, b}
    # PR 469's formula, capped at 95%: this lopsided trade (two starters for one, over
    # three weeks left) comes out near 81%.
    assert 0.5 <= result["confidence"]["rate"] <= 0.95
    assert len(theirs["gets"]) == 2  # a two-for-one: the receiver may have to drop someone
    assert all(not p["name"].lstrip("-").isdigit() for p in theirs["dropped"])
    # Names, never bare ESPN ids (D/ST ids are negative).
    assert not any(p["name"].lstrip("-").isdigit() for p in mine["gives"] + mine["gets"])


def test_the_real_leagues_lineups_worked_out_at_once_match_one_by_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every team's roster, and what trades do to it (drops included), comes to the
    same as seating one week and draw at a time, the way the analyzer did before."""
    sent = EspnWaiverSnapshot.model_validate(_snapshot("waivers"))
    league = espn_trade_league(sent, datetime.now(UTC))
    at_once = Lineups(PlayerPoints(league))
    assert at_once._matrix is not None  # this league takes the new path
    for team in league.teams:
        roster = sorted(team.active)
        assert at_once.points(roster) == pytest.approx(at_once._total_one_by_one(roster), abs=1e-6)

    a, b = league.teams[0], league.teams[1]
    trades = [([x], [y]) for x in a.active[:3] for y in b.active[:3]]
    trades.append((list(a.active[:2]), [b.active[0]]))
    new = [analyze_trade(league, a.team_id, b.team_id, x, y) for x, y in trades]
    monkeypatch.setattr(lineup, "_seat_matrix", lambda seats: None)
    old = [analyze_trade(league, a.team_id, b.team_id, x, y) for x, y in trades]
    for fast, slow in zip(new, old, strict=True):
        for one, other in zip(fast.sides, slow.sides, strict=True):
            assert one.dropped == other.dropped
            assert one.lineup_before == pytest.approx(other.lineup_before, abs=1e-6)
            assert one.lineup_after == pytest.approx(other.lineup_after, abs=1e-6)


def test_the_real_league_gets_power_rankings(api: TestClient) -> None:
    _post_both(api)
    response = api.get(f"/api/v1/espn/leagues/{LEAGUE}/power")
    assert response.status_code == 200, response.text
    power = response.json()
    assert _finite(power)
    assert power["week"] == WEEKS
    teams = power["teams"]
    assert len(teams) == TEAMS
    assert {t["name"] for t in teams} == {f"Team {t}" for t in range(1, TEAMS + 1)}
    assert [t["rank"] for t in teams] == sorted(t["rank"] for t in teams)
    assert teams[0]["rank"] == 1
    assert [t["rating"] for t in teams] == sorted((t["rating"] for t in teams), reverse=True)
    # Every pair of teams meets once a week in all-play: the wins add up to all the games.
    pairs = TEAMS * (TEAMS - 1) // 2
    assert sum(t["allPlayWins"] for t in teams) == pytest.approx(pairs * WEEKS, abs=0.6)
    assert all(t["allPlayGames"] == (TEAMS - 1) * WEEKS for t in teams)
    for team in teams:
        assert len(team["history"]) == WEEKS
        assert team["blurb"].endswith(".")
        assert team["averagePoints"] > 0
    # Somebody moved between weeks 13 and 14, and the moves cancel out.
    assert any(t["movement"] != 0 for t in teams)
    assert sum(t["movement"] for t in teams) == 0


def test_the_real_league_draft_is_graded_against_its_season(api: TestClient) -> None:
    _post_both(api)
    response = api.get(f"/api/v1/espn/leagues/{LEAGUE}/draft-report")
    assert response.status_code == 200, response.text
    report = response.json()
    assert _finite(report)
    sent = _snapshot("history")["draft"]
    assert len(sent) == 192  # 12 teams x 16 rounds, read from ?view=mDraftDetail
    assert report["kind"] == "snake"
    assert report["weeksGraded"] == WEEKS
    assert [p["pickNo"] for p in report["picks"]] == list(range(1, len(sent) + 1))
    # Every pick is named: one real pick (round 15) was dropped before week 1, so ESPN
    # lists him on no roster; he is labelled, worth 0, and the rest have positions.
    assert not any(p["name"] == "Unknown player" for p in report["picks"])
    gone = [p for p in report["picks"] if p["name"] == "Dropped before week 1"]
    assert [(p["pickNo"], p["value"]) for p in gone] == [(172, 0.0)]
    assert all(p["position"] is not None for p in report["picks"] if p not in gone)
    assert all(p["value"] >= 0 and p["expected"] >= 0 for p in report["picks"])
    assert len({p["round"] for p in report["picks"]}) == 16
    teams = report["teamDrafts"]
    assert sorted(t["team"] for t in teams) == list(range(1, TEAMS + 1))
    assert [t["rank"] for t in teams] == list(range(1, TEAMS + 1))
    assert all(t["picks"] == 16 for t in teams)
    assert {t["grade"] for t in teams} <= {"A+", "A", "A-", "B+", "B", "B-", "C+", "C", "D", "F"}
    assert len({t["grade"] for t in teams}) > 2  # real drafts differ
    assert report["teamNames"] == {str(t): f"Team {t}" for t in range(1, TEAMS + 1)}
    assert report["steals"]
    assert report["busts"]
    assert len(report["roundBests"]) == 16
    assert [c["slot"] for c in report["curve"]] == list(range(1, len(sent) + 1))


def _league_get_routes(api: TestClient) -> list[str]:
    """Every GET route under an ESPN league, from the app's own OpenAPI document."""
    app: Any = api.app
    paths: dict[str, dict[str, Any]] = app.openapi()["paths"]
    return sorted(
        p
        for p, ops in paths.items()
        if p.startswith(LEAGUE_ROUTES)
        and "get" in ops
        # Not a League page view: the extension's "is this league shared?", which needs
        # an account and import keys (test_league_imports.py).
        and not p.endswith("/share")
        # Nor one lineup change, which is there only once it was asked for
        # (test_lineup_orders.py).
        and "/lineup/orders/" not in p
    )


def test_every_espn_league_page_route_works_on_the_real_league(api: TestClient) -> None:
    routes = _league_get_routes(api)
    assert LEAGUE_ROUTES + "transactions" in routes
    assert LEAGUE_ROUTES + "waivers" in routes
    waivers, _ = _post_both(api)
    example = {**EXAMPLE_PARAMS, "player_id": waivers["roster"][0]["playerId"]}
    # A question about named players is asked about players of the real league.
    add = (waivers["moves"] or [{"add": waivers["roster"][0]}])[0]["add"]["playerId"]
    asked = {
        "swap": {"add": add},
        "drops": {"add": add},
        "player": {"name": waivers["roster"][0]["playerId"]},
        "owners": {"ids": "KC"},
        "games": {"with": "2"},
        "chance-line": {"week": "1"},
    }
    assert LEAGUE_ROUTES + "swap" in routes
    assert LEAGUE_ROUTES + "drops" in routes
    # Injury luck reads nflverse's files: a season with nobody hurt stands in for them.
    healthy = Health({}, frozenset(), frozenset(range(1, 19)))
    app: Any = api.app
    app.state.injury_health = HealthStore(lambda _season: Files(healthy, healthy))
    broken = {}
    for route in routes:
        params = re.findall(r"{(\w+)(?::[^}]*)?}", route)
        unknown = [p for p in params if p not in example]
        if unknown:
            broken[route] = f"add a real value for {unknown} to EXAMPLE_PARAMS"
            continue
        url = re.sub(r"{(\w+)(?::[^}]*)?}", lambda m: example[m.group(1)], route)
        response = api.get(url, params=asked.get(route.rsplit("/", 1)[-1]))
        # This league's season is under way, and a preview is only made before week 1.
        if route.endswith("/season-preview") and response.status_code == 409:
            assert "made before week 1" in response.json()["detail"]
            continue
        if response.status_code != 200 or not _finite(response.json()):
            broken[route] = f"{response.status_code} {response.text[:300]}"
    assert broken == {}, f"League page routes broken on the real ESPN league: {broken}"


def test_the_real_league_gets_a_scouting_report_with_what_the_tab_shows(tmp_path: Path) -> None:
    """The scouting tab on the real league: this season's finished draft is its one
    season of history, so every card says "1 season: low confidence" and shows only the
    habits that pass the bar on one season (first kicker, first D/ST)."""
    settings = Settings(
        environment="test",
        api_requests_per_minute=100_000,
        profile_exclusions_file=tmp_path / "exclusions",
        profile_salt_file=tmp_path / "salt",
    )
    with TestClient(create_app(settings)) as client:
        path = f"/api/v1/espn/leagues/{LEAGUE}/scouting"
        sent = client.post(path, json=_snapshot("scouting"))
        assert sent.status_code == 200, sent.text
        report = sent.json()
        assert _finite(report)
        assert client.get(path).json() == report
    assert report["platform"] == "espn"
    assert report["seasonsRead"] == [str(_snapshot("scouting")["season"])]
    cards = report["leaguemates"]
    assert sorted(m["teamName"] for m in cards) == sorted(f"Team {n}" for n in range(1, TEAMS + 1))
    assert {m["seasons"] for m in cards} == {1}
    assert {m["confidenceText"] for m in cards} == {"1 season: low confidence"}
    shown = {h["key"] for m in cards for h in m["habits"]}
    assert shown <= {"first_k", "first_def"}
    assert shown, "a one-season report shows the kicker and D/ST habits"
    assert all(m["earlyPicks"] == [] for m in cards)
    assert report["earlyRounds"] == 0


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


def _records(whatif: dict[str, Any], undone: set[int]) -> dict[int, tuple[int, int, float]]:
    """Wins, losses and points for of each team with the ``undone`` trades taken back: the
    page's arithmetic (clients/src/league/whatif-standings.ts), done again here."""
    effect: dict[tuple[int, int], float] = {}
    for cell in whatif["cells"]:
        mask = sum(1 << bit for bit, t in enumerate(cell["trades"]) if t in undone)
        extra = sum(
            e for t, e in zip(cell["extraTrades"], cell["extraEffects"], strict=True) if t in undone
        )
        effect[(cell["team"], cell["week"])] = cell["effects"][mask] + extra
    table = {team: [0, 0, 0.0] for team in whatif["teams"]}
    for g in whatif["games"]:
        home = g["homeScore"] + effect.get((g["home"], g["week"]), 0.0)
        away = g["awayScore"] + effect.get((g["away"], g["week"]), 0.0)
        table[g["home"]][2] += home
        table[g["away"]][2] += away
        winner, loser = (g["home"], g["away"]) if home > away else (g["away"], g["home"])
        table[winner][0] += 1
        table[loser][1] += 1
    return {team: (int(w), int(lost), pf) for team, (w, lost, pf) in table.items()}


def test_the_real_league_what_if_with_every_trade_is_the_real_record(api: TestClient) -> None:
    _, card = _post_both(api)
    whatif = card["whatif"]
    assert whatif is not None
    assert len(whatif["teams"]) == TEAMS
    assert len(whatif["games"]) == WEEKS * TEAMS // 2
    assert (whatif["regularWeeks"], whatif["playoffTeams"]) == (WEEKS, 6)
    trades = [m for m in card["moves"] if m["kind"] == "trade"]
    assert len(whatif["trades"]) == len(trades) > 0
    assert all(c["effects"][0] == 0 for c in whatif["cells"])
    switchable = {t for c in whatif["cells"] for t in [*c["trades"], *c["extraTrades"]]}
    assert switchable  # trades made before the last week change some team's lineup
    # With every trade on, the replay is ESPN's own regular-season record for every team.
    raw = json.loads(gzip.decompress((DIR.parent / "espn-league-fixture.json.gz").read_bytes()))
    league = next(r["body"] for r in raw["requests"] if r["path"] == "?view=mTeam")
    real = {
        t["id"]: (t["record"]["overall"]["wins"], t["record"]["overall"]["losses"])
        for t in league["teams"]
    }
    mine = _records(whatif, set())
    assert {team: (w, lost) for team, (w, lost, _) in mine.items()} == real
    # And with none, some records change (trades mattered in this league).
    assert _records(whatif, set(range(len(whatif["trades"])))) != mine


def test_the_real_league_rivalries_add_up_to_espns_own_records(api: TestClient) -> None:
    sent = _snapshot("rivalries")
    response = api.post(f"/api/v1/espn/leagues/{LEAGUE}/rivalries", json=sent)
    assert response.status_code == 200, response.text
    body = response.json()
    assert _finite(body)
    assert body == {**api.get(f"/api/v1/espn/leagues/{LEAGUE}/rivalries").json()}
    assert len(body["teams"]) == TEAMS
    assert body["myTeam"] in body["teams"]
    # A first-season league: this season only, every regular-season game, none left out.
    assert body["seasons"] == 1
    assert [s["season"] for s in sent["seasons"]] == [2026]
    assert body["games"] == WEEKS * TEAMS // 2
    assert body["leftOut"] == 0
    # Every pair's wins and losses mirror each other, and each team's games add up to ESPN's
    # own regular-season record.
    table = {team: [0, 0] for team in body["teams"]}
    for pair in body["pairs"]:
        games = pair["winsA"] + pair["winsB"] + pair["ties"]
        assert games >= 1
        table[pair["teamA"]][0] += pair["winsA"]
        table[pair["teamA"]][1] += pair["winsB"]
        table[pair["teamB"]][0] += pair["winsB"]
        table[pair["teamB"]][1] += pair["winsA"]
    assert sum(w for w, _ in table.values()) == sum(lost for _, lost in table.values())
    raw = json.loads(gzip.decompress((DIR.parent / "espn-league-fixture.json.gz").read_bytes()))
    league = next(r["body"] for r in raw["requests"] if r["path"] == "?view=mTeam")
    real = {
        t["id"]: [t["record"]["overall"]["wins"], t["record"]["overall"]["losses"]]
        for t in league["teams"]
    }
    assert table == real
    assert len(body["closest"]) == len(body["blowouts"]) == 5
    assert body["blowouts"][0]["margin"] >= body["closest"][-1]["margin"]


def test_the_real_league_gets_playoff_odds_by_week(api: TestClient) -> None:
    """The Playoff odds tab (PR 321), from the schedule the extension sends (PR 300)."""
    _post_both(api)
    answer = api.get(f"/api/v1/espn/leagues/{LEAGUE}/playoff-odds", params={"team": 1})
    assert answer.status_code == 200, answer.text
    odds = answer.json()
    assert _finite(odds)
    history = _snapshot("history")
    assert odds["playoffTeams"] == history["playoffTeams"] == 6
    assert odds["regularWeeks"] == history["regularWeeks"] == WEEKS
    assert odds["weeks"] == list(range(1, WEEKS + 1))
    assert odds["inSeason"] is False  # all 14 regular weeks are played in the capture
    assert odds["mine"] == 1
    assert sorted(t["team"] for t in odds["teams"]) == list(range(1, TEAMS + 1))
    for i in range(WEEKS):
        playoffs = [t["playoffs"][i] for t in odds["teams"]]
        titles = [t["title"][i] for t in odds["teams"]]
        assert all(0.0 <= p <= 1.0 for p in playoffs + titles)
        assert sum(playoffs) == pytest.approx(6, abs=0.01), i
        assert sum(titles) == pytest.approx(1, abs=0.01), i
    # After the last regular week the field is settled, and it is ESPN's own: the
    # capture's playoffSeed 1-6 are teams 8, 11, 2, 5, 1 and 12.
    settled = {t["team"]: t["playoffs"][-1] for t in odds["teams"]}
    assert sorted(settled.values()) == [0.0] * 6 + [1.0] * 6
    assert {team for team, p in settled.items() if p == 1.0} == {1, 2, 5, 8, 11, 12}
    assert 1 <= len(odds["swings"]) <= 3


def test_the_real_league_managers_and_lineup_regret_agree(api: TestClient) -> None:
    """Issue #814: the Managers tab's bench points and lineup accuracy are the Lineup
    regret tab's, team for team, over the same weeks."""
    _, card = _post_both(api)
    regret = {t["team"]: t for t in card["regret"]["teams"]}
    assert len(card["profiles"]) == TEAMS
    for profile in card["profiles"]:
        team = regret[profile["team"]]
        assert profile["benchPoints"] == pytest.approx(round(team["regret"], 1), abs=0.051)
        assert profile["weeks"] == len(team["weeks"])
        assert profile["lineupEfficiency"] == pytest.approx(team["actual"] / team["best"], abs=5e-4)
        # What each tab prints: the same whole percent.
        assert round(profile["lineupEfficiency"] * 100) == round(
            team["actual"] / team["best"] * 100
        )


def test_the_real_league_lineup_regret_matches_espn(api: TestClient) -> None:
    """The Lineup regret tab (PR 301) on the real league: each team's started points over
    the regular season are ESPN's own points-for, the best lineup never scores less, and
    every lost win is a real loss that the best lineup's score would have won."""
    _, card = _post_both(api)
    regret = card["regret"]
    assert regret is not None
    assert (regret["weeks"], regret["opponentsKnown"]) == (WEEKS, True)
    assert len(regret["teams"]) == TEAMS
    raw = json.loads(gzip.decompress((DIR.parent / "espn-league-fixture.json.gz").read_bytes()))
    league = next(r["body"] for r in raw["requests"] if r["path"] == "?view=mTeam")
    points_for = {t["id"]: t["record"]["overall"]["pointsFor"] for t in league["teams"]}
    games = {
        (g["week"], team): (own, other)
        for g in card["whatif"]["games"]
        for team, own, other in (
            (g["home"], g["homeScore"], g["awayScore"]),
            (g["away"], g["awayScore"], g["homeScore"]),
        )
    }
    lost_wins = 0
    for team in regret["teams"]:
        assert team["actual"] == pytest.approx(points_for[team["team"]], abs=0.15)
        assert len(team["weeks"]) == WEEKS
        assert team["regret"] == pytest.approx(team["best"] - team["actual"], abs=0.15)
        for week in team["weeks"]:
            assert week["best"] >= week["actual"] - 0.05
            own, other = games[(week["week"], team["team"])]
            assert week["actual"] == pytest.approx(own, abs=0.05)
            if week["lostWin"]:
                assert own < other < week["best"]
                lost_wins += 1
        assert team["winsLost"] == sum(w["lostWin"] for w in team["weeks"])
    assert lost_wins > 0  # some managers really did bench the win in this league
    # Most points left on the bench first; the costliest week names who sat and who started.
    totals = [t["regret"] for t in regret["teams"]]
    assert totals == sorted(totals, reverse=True)
    top = regret["blunders"][0]
    assert top["regret"] == max(w["regret"] for t in regret["teams"] for w in t["weeks"])
    assert top["benched"]
    assert top["started"]
    assert not any(n.split()[0].lstrip("-").isdigit() for n in top["benched"] + top["started"])


def test_the_real_league_luck_matches_espn_records(api: TestClient) -> None:
    """The Luck tab (PR 302) on the real league: each team's real record and points are
    ESPN's own, its all-play record covers every other team every week, expected wins come
    from that all-play record, and luck (real minus expected) adds up to zero."""
    _, card = _post_both(api)
    luck = card["luck"]
    assert luck is not None
    assert luck["weeks"] == list(range(1, WEEKS + 1))
    assert len(luck["teams"]) == TEAMS
    raw = json.loads(gzip.decompress((DIR.parent / "espn-league-fixture.json.gz").read_bytes()))
    league = next(r["body"] for r in raw["requests"] if r["path"] == "?view=mTeam")
    espn = {t["id"]: t["record"]["overall"] for t in league["teams"]}
    for team in luck["teams"]:
        record = espn[team["team"]]
        assert (team["wins"], team["losses"], team["ties"]) == (
            record["wins"],
            record["losses"],
            record["ties"],
        )
        assert team["pointsFor"] == pytest.approx(record["pointsFor"], abs=0.15)
        assert team["pointsAgainst"] == pytest.approx(record["pointsAgainst"], abs=0.15)
        all_play = team["allPlayWins"] + team["allPlayLosses"] + team["allPlayTies"]
        assert all_play == (TEAMS - 1) * WEEKS
        expected = (team["allPlayWins"] + team["allPlayTies"] / 2) / (TEAMS - 1)
        assert team["expectedWins"] == pytest.approx(expected, abs=0.01)
        real = team["wins"] + team["ties"] / 2
        assert team["luck"] == pytest.approx(real - team["expectedWins"], abs=0.01)
        assert len(team["byWeek"]) == WEEKS
        assert team["byWeek"][-1] == pytest.approx(team["luck"], abs=0.02)
    assert sum(t["luck"] for t in luck["teams"]) == pytest.approx(0, abs=0.05)
    assert sum(t["expectedWins"] for t in luck["teams"]) == pytest.approx(
        TEAMS * WEEKS / 2, abs=0.05
    )
    order = [t["luck"] for t in luck["teams"]]
    assert order == sorted(order, reverse=True)
    assert order[0] > 0 > order[-1]  # a real schedule helps someone and hurts someone


def test_the_real_league_gets_lineup_advice(api: TestClient) -> None:
    """Lineup tab (docs/LINEUP.md): the person's starters against this week's opponent."""
    _post_both(api)
    sent = _snapshot("waivers")
    response = api.get(f"/api/v1/espn/leagues/{LEAGUE}/lineup")
    assert response.status_code == 200, response.text
    body = response.json()
    assert _finite(body)
    assert body["week"] == sent["period"]
    assert body["startersKnown"] is True
    assert body["team"] == f"Team {sent['teamId']}"
    assert body["opponent"] == f"Team {sent['opponentTeamId']}"
    assert 0 <= body["oddsSet"] <= body["oddsBest"] + 0.01 <= 1.01
    assert any(seat["player"] for seat in body["best"])


def test_the_real_leagues_shared_draft_is_saved(tmp_path: Path) -> None:
    """What "Share past drafts" sends for the real league: its one finished season."""
    settings = Settings(
        environment="test",
        api_requests_per_minute=100_000,
        accounts_db=tmp_path / "accounts.sqlite3",
        admin_token=SecretStr("admin-token-for-the-share-test"),
        profile_exclusions_file=tmp_path / "exclusions",
        profile_salt_file=tmp_path / "salt",
    )
    sent = _snapshot("share")
    with TestClient(create_app(settings)) as client:
        made = client.post(
            "/api/v1/admin/accounts",
            json={"name": "caleb"},
            headers={"Authorization": "Bearer admin-token-for-the-share-test"},
        )
        caller = {"Authorization": f"Bearer {made.json()['key']}"}
        path = f"/api/v1/espn/leagues/{LEAGUE}/share"
        answer = client.post(path, json=sent, headers=caller)
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"shared": True, "seasons": [str(sent["season"])], "notes": []}


def test_the_real_league_gets_the_facts_of_a_finished_week(api: TestClient) -> None:
    """The week recap's facts (docs/STORY.md) on the real capture: scores and records are
    ESPN's own, the week still to come is not told, and every team is named."""
    _post_both(api)
    history = _snapshot("history")
    games = [g for g in history["games"] if not (g["homeScore"] == g["awayScore"] == 0)]
    newest = max(w["week"] for w in history["weeks"])
    unfinished = api.get(f"/api/v1/espn/leagues/{LEAGUE}/story", params={"week": newest + 1})
    assert unfinished.status_code == 409, unfinished.text
    for week in (newest - 1, newest):
        response = api.get(f"/api/v1/espn/leagues/{LEAGUE}/story", params={"week": week})
        assert response.status_code == 200, response.text
        story = response.json()
        assert _finite(story)
        assert story["week"] == week
        assert story["finishedWeeks"][-1] == newest
        mine = {
            (g["homeScore"], g["awayScore"], g["home"], g["away"])
            for g in games
            if g["week"] == week
        }
        got = {
            (
                *sorted((s["points"] for s in (g["first"], g["second"])), reverse=True),
                min(g["first"]["team"], g["second"]["team"]),
                max(g["first"]["team"], g["second"]["team"]),
            )
            for g in story["games"]
        }
        assert len(story["games"]) == len(mine) == TEAMS // 2
        assert {(max(a, b), min(a, b)) for a, b, _, _ in mine} == {(a, b) for a, b, _, _ in got}
        # The record after the week is ESPN's own count of the games played so far.
        wins: dict[int, int] = {t: 0 for t in range(1, TEAMS + 1)}
        for g in games:
            if g["week"] <= week and g["week"] <= history["regularWeeks"]:
                if g["homeScore"] > g["awayScore"]:
                    wins[g["home"]] += 1
                elif g["awayScore"] > g["homeScore"]:
                    wins[g["away"]] += 1
        for line in story["table"]:
            assert line["name"] == f"Team {line['team']}"
            assert line["record"]["wins"] == wins[line["team"]]
        for game in story["games"]:
            for side in (game["first"], game["second"]):
                assert side["name"] == f"Team {side['team']}"
                assert len(side["starters"]) > 0
                assert len(side["bench"]) > 0
                assert not any(p["name"].lstrip("-").isdigit() for p in side["starters"])
        assert {a["kind"] for a in story["awards"]} >= {"high_score", "low_score", "top_starter"}
        assert story["games"][0]["series"] is not None  # the rivalries upload came too
    assert api.get(f"/api/v1/espn/leagues/{LEAGUE}/story").json()["week"] == newest


# ------------------------------------------------- NFL teams on the past weeks (#1930)

PAST_WEEK_ROUTES = ("transactions", "draft-report", "story")


def _recorded_index() -> SleeperIndex:
    """Sleeper's players as recorded for this league (no ESPN numbers: matched by name)."""
    names = json.loads((DIR.parent / "sleeper-names.json").read_text(encoding="utf-8"))
    return SleeperIndex.from_payload(
        {
            pid: {"player_id": pid, "full_name": name, "position": position, "team": team}
            for pid, (name, position, team) in names.items()
        }
    )


def _past_weeks(monkeypatch: pytest.MonkeyPatch, index: SleeperIndex | None) -> dict[str, Any]:
    async def held(_: Any) -> SleeperIndex | None:
        return index

    monkeypatch.setattr("ontheclock.api.transactions._player_index", held)
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as client:
        _post_both(client)
        answers: dict[str, Any] = {}
        for route in PAST_WEEK_ROUTES:
            response = client.get(f"/api/v1/espn/leagues/{LEAGUE}/{route}")
            assert response.status_code == 200, (route, response.text)
            answers[route] = response.json()
    return answers


def _players(value: Any) -> list[dict[str, Any]]:
    """Every player listed anywhere in an answer."""
    if isinstance(value, list):
        return [p for v in value for p in _players(v)]
    if not isinstance(value, dict):
        return []
    own = [value] if "playerId" in value and "name" in value else []
    return own + [p for v in value.values() for p in _players(v)]


def _without_teams(value: Any) -> Any:
    if isinstance(value, list):
        return [_without_teams(v) for v in value]
    if not isinstance(value, dict):
        return value
    teams = ("team", "club", "nflTeam")
    return {
        k: _without_teams(v)
        for k, v in value.items()
        # A side's "team" is the fantasy team's number: only NFL letters are dropped.
        if not (k in teams and (v is None or isinstance(v, str))) and k != "readAt"
    }


def test_the_players_of_past_weeks_have_their_nfl_team(monkeypatch: pytest.MonkeyPatch) -> None:
    before = _past_weeks(monkeypatch, None)
    after = _past_weeks(monkeypatch, _recorded_index())
    listed = _players(after["transactions"])
    have = {p["playerId"]: p.get("team") for p in listed}
    defenses = [team for pid, team in have.items() if pid.startswith("-")]
    assert defenses
    assert all(defenses)
    # Of those still on a roster at the end. Players cut since are listed too, and many of
    # them are on no NFL team today.
    history = _snapshot("history")
    last = max(history["weeks"], key=lambda w: w["week"])
    rostered = {str(p) for team in last["teams"] for p in team["players"]} & set(have)
    share = sum(1 for pid in rostered if have[pid]) / len(rostered)
    assert len(rostered) > 100
    assert share >= 0.95, share
    assert all(p.get("team") is None for p in _players(before["transactions"]))
    assert any(p.get("club") for p in _players(after["draft-report"]))
    assert any(p.get("nflTeam") for p in _players(after["story"]))
    assert _without_teams(after) == _without_teams(before)
