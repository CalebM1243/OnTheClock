"""A damaged ESPN upload leaves every League page of that league answering (issue #2348).

The league is the made-up one of the browser checks. Each upload is sent again with one
part gone, empty, of the wrong kind or (a list) twice as long: every part, and every part
of the first entry of each list. It may be refused; taken in, no page may then fail.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
import time_machine
from fastapi.testclient import TestClient

from ontheclock.adapters.ratelimit import RateLimiter
from ontheclock.adapters.sleeper import whole
from ontheclock.api import playoff_odds
from ontheclock.config import Settings
from ontheclock.lineups.game_clock import GameClock
from ontheclock.main import create_app
from ontheclock.waivers import espn_whole
from tests import espn_e2e_league as made_up
from tests.conftest import FakeSleeperAPI


async def _at_once(limiter: RateLimiter) -> None:
    return None


PAGES = (
    "lineup",
    "lineup/matchup",
    "weeks-ahead",
    "story",
    "power",
    "strengths",
    "rivalries",
    "transactions",
    "draft-report",
    "trade-league",
    "rules",
    "playoff-odds",
    "waivers",
    "trade-offers",
    "free",
    "drops",
    "swap",
    "player",
)


def _small(season: made_up.Season) -> list[tuple[str, dict[str, Any]]]:
    """The made-up league cut to four teams: the same parts, a third of the work a page."""
    mine = made_up.MINE
    pairs = [(mine, season.opponent(mine))]
    others = [t for t in made_up.TEAM_IDS if t not in pairs[0]][:2]
    pairs.append((others[0], others[1]))
    teams = {t for pair in pairs for t in pair}
    held = {p for t in teams for p in season.rosters[t]}
    free = [p for p in season.players if not any(p in r for r in season.rosters.values())]
    held |= set(free[:12])
    scored = {g["home"]: g["homeScore"] for g in season.results if g["week"] == 1}
    scored |= {g["away"]: g["awayScore"] for g in season.results if g["week"] == 1}
    games = [
        {"week": week, "home": a, "away": b, "homeScore": scored[a], "awayScore": scored[b]}
        for week in range(1, made_up.WEEK)
        for a, b in pairs
    ]

    waivers = made_up.waivers_snapshot(season)
    waivers["teams"] = [t for t in waivers["teams"] if t["id"] in teams]
    waivers["players"] = [p for p in waivers["players"] if p["id"] in held]
    waivers |= {"games": pairs, "playoffTeams": 2}

    history = made_up.history_snapshot(season)
    history["weeks"] = [
        week | {"teams": [t for t in week["teams"] if t["id"] in teams]}
        for week in history["weeks"]
    ]
    history["moves"] = [
        m for m in history["moves"] if all(side["team"] in teams for side in m["sides"])
    ]
    history["players"] = [p for p in history["players"] if p["id"] in held]
    history["draft"] = [p for p in history["draft"] if p["team"] in teams]
    history["pairings"] = [
        {"week": p["week"], "home": a, "away": b}
        for p, (a, b) in zip(history["pairings"], pairs * len(history["pairings"]), strict=False)
    ]
    history["teams"] = [t for t in history["teams"] if t["id"] in teams]
    history |= {"games": games, "playoffTeams": 2, "playoffRoundWeeks": [1]}

    rivalries = {
        "teams": sorted(teams),
        "myTeam": mine,
        "seasons": [{"season": made_up.SEASON, "games": games}],
        "leftOut": 0,
    }
    return [("waivers", waivers), ("transactions", history), ("rivalries", rivalries)]


def _parts(value: Any, path: tuple[str | int, ...] = ()) -> Iterator[tuple[str | int, ...]]:
    """Where each part of an upload is: every field, and every field of the first of a list."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield (*path, key)
            yield from _parts(inner, (*path, key))
    elif isinstance(value, list) and value:
        yield from _parts(value[0], (*path, 0))


def _damaged(good: Any, where: tuple[str | int, ...], how: str) -> Any:
    """The upload with that one part damaged, or ``None`` when that damage can't be done."""
    part = good
    for step in where:
        part = part[step]
    if how == "twice as long" and not isinstance(part, list):
        return None
    upload = copy.deepcopy(good)
    holder = upload
    for step in where[:-1]:
        holder = holder[step]
    if how == "gone":
        del holder[where[-1]]
    elif how == "empty":
        kept = isinstance(part, (dict, list, str, int, float))
        holder[where[-1]] = type(part)() if kept else None
    elif how == "wrong kind":
        holder[where[-1]] = 7 if isinstance(part, (str, dict, list)) else "seven"
    else:
        holder[where[-1]] = part + part
    return upload


# A few hundred uploads, each followed by every page. A CI core with coverage on takes
# several times what a laptop does.
@pytest.mark.timeout(300)
@pytest.mark.parametrize("how", ["gone", "empty", "wrong kind", "twice as long"])
def test_a_damaged_espn_upload_leaves_every_league_page_answering(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    for module, floor in ((espn_whole, "MIN_TEAMS"), (whole, "MIN_PROJECTED")):
        monkeypatch.setattr(module, floor, 0 if floor != "MIN_TEAMS" else 99)
    monkeypatch.setattr(whole, "MIN_INJURED", 0)
    monkeypatch.setattr(RateLimiter, "acquire", _at_once)
    # A few simulated seasons run the same code as hundreds, and each upload runs them.
    monkeypatch.setattr(playoff_odds, "ESPN_SIMULATIONS", 4)
    season = made_up.Season()
    made_up.mock_stats(fake_sleeper, season)
    app = create_app(Settings(environment="test", api_requests_per_minute=1_000_000))
    app.state.game_lines = made_up.Lines()
    app.state.game_clock = GameClock(made_up.clock_feed, lambda: made_up.NOW)
    route = f"/api/v1/espn/leagues/{made_up.LEAGUE}"
    mine = str(made_up.MINE)
    a_player = str(season.rosters[made_up.MINE][0])
    queries = {
        "trade-offers": {"team": mine},
        "drops": {"add": a_player},
        "swap": {"add": a_player},
        "player": {"name": season.players[int(a_player)]["name"]},
    }
    failed: dict[str, str] = {}
    accepted = 0
    with (
        TestClient(app, raise_server_exceptions=False) as api,
        time_machine.travel(made_up.NOW, tick=False),
    ):
        app.state.advice = SimpleNamespace(players=made_up.Index(season))
        uploads = _small(season)
        for name, good in uploads:
            assert api.post(f"{route}/{name}", json=good).status_code == 200
        # The league is whole enough that every page has something to read.
        for page in PAGES:
            assert api.get(f"{route}/{page}", params=queries.get(page)).status_code == 200, page
        for name, good in uploads:
            for where in _parts(good):
                upload = _damaged(good, where, how)
                if upload is None:
                    continue
                what = f"{name}: {'.'.join(map(str, where))} {how}"
                status = api.post(f"{route}/{name}", json=upload).status_code
                if status >= 500:
                    failed[what] = f"upload: {status}"
                if status != 200:
                    continue
                accepted += 1
                for page in PAGES:
                    status = api.get(f"{route}/{page}", params=queries.get(page)).status_code
                    if status >= 500 and status != 503:
                        failed.setdefault(f"{page} after {name} {how}", what)
            assert api.post(f"{route}/{name}", json=good).status_code == 200
    assert not failed, "\n".join(f"{k}: {v}" for k, v in failed.items())
    assert accepted > 0  # or no page was read
