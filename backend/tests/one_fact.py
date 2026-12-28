"""One made-up league, every route asked about it, and each fact as a page shows it
(issue #2176: the same fact reads the same on every page).

The league is the browser check's (:mod:`tests.espn_e2e_league`), served both as ESPN
reads and as Sleeper's own answers, with the clock held at one of :data:`MOMENTS`.

:func:`gather` asks the routes and :func:`disagreements` compares what they say. A new
route is one line in :data:`ROUTES`: every player in its answer (anything with a
``playerId``) has its name, position, team and injury word held against the other routes'.
A route that states a fact beyond those has a reader in :data:`READERS`.

Pages that differ on purpose, each held or left alone here:

- A projection: once his game is on, the Lineup page's ``projected`` is where his score is
  headed; its ``before`` is what every other page calls his projection (:func:`projection`).
- Trades counts the rest of the season (``rosPoints``), so it is not held against a week's
  projection.
- The playoff-odds page's games left (``ahead``) rate teams on the season so far, not on
  this week's lineups, so they are not held against "chance to win" this week.
- Power rankings' rank is not a place in the standings.
- The draft board is from before the season.

"Your leagues" and "This week" read the ``lineup`` and ``playoff-odds`` routes themselves,
and alerts are written from the ``lineup`` and ``waivers`` answers.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast

import pytest
import time_machine
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.mapping import PRO_TEAMS
from ontheclock.adapters.sleeper import whole
from ontheclock.config import Settings
from ontheclock.connector import tools
from ontheclock.connector.inproc import Answer
from ontheclock.domain.nfl import normalize_team
from ontheclock.lineups.game_clock import GameClock
from ontheclock.main import create_app
from ontheclock.sessions.espn_players import PlayerListLimits
from ontheclock.waivers import espn_whole
from tests import espn_e2e_league as league
from tests.conftest import FakeSleeperAPI

MOMENTS = {
    "before kickoff": datetime(2026, 11, 19, 12, 0, tzinfo=UTC),
    "during games": league.NOW,
    "after the last game": datetime(2026, 11, 24, 12, 0, tzinfo=UTC),
}
ME = "me_user"
SLEEPER_LEAGUE = "1180000000000000999"

# ----------------------------------------------------------------------------- the routes

ROUTES = (
    "lineup",
    "lineup/matchup",
    "waivers",
    "weeks-ahead",
    "trade-league",
    "playoff-odds",
    "power",
    "strengths",
    "story",
    "transactions",
    "followed",
    "players",
    "free",
    "rules",
)
"""Below the league. ``players/{id}`` is asked too, for every player in :func:`asked_about`."""


@dataclass(frozen=True)
class Said:
    fact: str
    about: str
    route: str
    value: str


def points(value: float) -> str:
    """As the pages print points (``toFixed(1)``)."""
    return f"{value:.1f}"


def chance(value: float) -> str:
    """As the pages print a chance (clients/src/league/lineup-words.tsx)."""
    if 0 < value < 0.01:
        return "under 1%"
    if 0.99 < value < 1:
        return "over 99%"
    return f"{int(value * 100 + 0.5)}%"


def record(wins: int, losses: int, ties: int = 0) -> str:
    return f"{wins}-{losses}" + (f"-{ties}" if ties else "")


Read = Iterator[tuple[str, str, str]]
"""(fact, about whom, as shown)."""


def walk(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        yield node
        for child in node.values():
            yield from walk(child)
    elif isinstance(node, list):
        for child in node:
            yield from walk(child)


def every_player(answer: Any) -> Read:
    for row in walk(answer):
        pid = row.get("playerId")
        if not isinstance(pid, str) or "position" not in row or "name" not in row:
            continue
        yield "name", pid, str(row["name"])
        yield "position", pid, str(row["position"])
        if isinstance(row.get("team"), str):
            yield "NFL team", pid, row["team"]
        if "injury" in row:
            yield "injury word", pid, str(row["injury"])


def projection(player: dict[str, Any]) -> Read:
    """A lineup row. Once his game is on, ``projected`` is where his score is headed and
    ``before`` is what every other page calls his projection."""
    pid = player["playerId"]
    if player.get("scored") is None:
        yield "projection", pid, points(player["projected"])
        return
    yield "points this week", pid, points(player["scored"])
    yield "projected finish", pid, points(player["projected"])
    if player.get("before") is not None:
        yield "projection", pid, points(player["before"])


def read_lineup(answer: dict[str, Any]) -> Read:
    for seat in answer["best"]:
        if seat["player"] is not None:
            yield from projection(seat["player"])
    mine = answer["teamId"]
    if answer["oddsSet"] is not None:
        yield "chance to win", mine, chance(answer["oddsSet"])
    around = answer.get("around")
    for game in [] if around is None else around["games"]:
        for side in (game["first"], game["second"]):
            if side.get("chance") is not None:
                yield "chance to win", side["teamId"], chance(side["chance"])
            if side.get("points") is not None:
                yield "team points this week", side["teamId"], points(side["points"])
            if side.get("projected") is not None:
                yield "team projected finish", side["teamId"], points(side["projected"])
    live = answer.get("live")
    if live is not None and live["points"] is not None:
        yield "team points this week", mine, points(live["points"])


def read_matchup(answer: dict[str, Any]) -> Read:
    for seat in answer["seats"]:
        for side in ("mine", "theirs"):
            if seat[side] is not None:
                yield from projection(seat[side])
    for side in ("mine", "theirs"):
        team = answer[side]
        for player in team["bench"]:
            yield from projection(player)
        if team["scored"] is not None:
            yield "team points this week", team["teamId"], points(team["scored"])
        if answer["current"] and team["shown"] == "set" and team["scored"] is not None:
            yield "team projected finish", team["teamId"], points(team["projected"])


def read_waivers(answer: dict[str, Any]) -> Read:
    for player in answer["roster"]:
        yield "projection", player["playerId"], points(player["projected"])
    for move in answer["moves"]:
        yield "projection", move["add"]["playerId"], points(move["add"]["projected"])
        yield "can be added", move["add"]["playerId"], str(move["addable"])


def read_weeks_ahead(answer: dict[str, Any]) -> Read:
    for week in answer["weeks"]:
        for pid in week["byes"]:
            yield "bye week", str(pid), str(week["week"])


def read_trade_league(answer: dict[str, Any]) -> Read:
    for team in answer["teams"]:
        if team["record"] is not None:
            yield "record", team["teamId"], team["record"]


def read_story(answer: dict[str, Any]) -> Read:
    for row in answer["table"]:
        team = str(row["team"])
        yield "record", team, record(**row["record"])
        yield "points for", team, points(row["pointsFor"])
        yield "place", team, str(row["rank"])


def read_transactions(answer: dict[str, Any]) -> Read:
    luck = answer.get("luck")
    for row in [] if luck is None else luck["teams"]:
        team = str(row["team"])
        yield "record", team, record(row["wins"], row["losses"], row["ties"])
        yield "points for", team, points(row["pointsFor"])


def read_odds(answer: dict[str, Any]) -> Read:
    for row in answer["teams"]:
        yield "playoff chance", str(row["team"]), chance(row["playoffs"][-1])


def read_followed(answer: dict[str, Any]) -> Read:
    for row in answer["players"]:
        player = row["player"]
        yield "projection", player["playerId"], points(player["projected"])
        yield "who has him", player["playerId"], str(row["status"])
        if row["addable"] is not None:
            yield "can be added", player["playerId"], str(row["addable"])


def read_players(answer: dict[str, Any]) -> Read:
    for row in answer["players"]:
        pid = row["playerId"]
        if row["expected"] is not None:
            yield "projection", pid, points(row["expected"])
        yield "who has him", pid, str(row["status"])
        if row["addable"] not in (None, "unknown"):
            yield "can be added", pid, str(row["addable"])
        if row["bye"] is not None:
            yield "bye week", pid, str(row["bye"])


def read_free(answer: dict[str, Any]) -> Read:
    for row in answer["players"]:
        yield "projection", row["player"]["playerId"], points(row["player"]["projected"])
        yield "can be added", row["player"]["playerId"], str(row["addable"])


def read_player_view(answer: dict[str, Any]) -> Read:
    pid = answer["playerId"]
    yield "who has him", pid, str(answer["status"])
    ahead = answer["ahead"]
    if ahead is not None:
        yield "projection", pid, points(ahead["player"]["projected"])
        if ahead["addable"] is not None:
            yield "can be added", pid, str(ahead["addable"])
    matchup = answer["matchup"]
    if matchup is not None and matchup["scored"] is not None:
        yield "points this week", pid, points(matchup["scored"])
    if answer["byeWeek"] is not None:
        yield "bye week", pid, str(answer["byeWeek"])


READERS: dict[str, Callable[[dict[str, Any]], Read]] = {
    "lineup": read_lineup,
    "lineup/matchup": read_matchup,
    "waivers": read_waivers,
    "weeks-ahead": read_weeks_ahead,
    "trade-league": read_trade_league,
    "story": read_story,
    "transactions": read_transactions,
    "playoff-odds": read_odds,
    "followed": read_followed,
    "players": read_players,
    "free": read_free,
    "players/": read_player_view,
}

# -------------------------------------------------------------------------- the connector

CONNECTOR = "connector "


def read_connector(name: str, answer: dict[str, Any], teams: dict[str, str]) -> Read:
    """What Claude is told. It names teams and players, so ``teams`` turns names back."""
    if name == "lineup_advice" and answer["win_chance_now"] is not None:
        yield "chance to win", teams[answer["team"]], chance(answer["win_chance_now"])
    if name == "league_rosters":
        for team in answer["teams"]:
            yield "record", teams[team["team"]], team["record"]
    if name == "season_outlook":
        for team in answer["teams"]:
            if team["playoff_chance"] is not None:
                yield "playoff chance", teams[team["team"]], chance(team["playoff_chance"])


def connector_answers(
    patch: pytest.MonkeyPatch, api: TestClient, platform: str, league_id: str, user: str | None
) -> dict[str, dict[str, Any]]:
    """The connector's tools, their calls answered by this test's own client."""

    async def call(app: object, account: object, method: str, path: str, **how: Any) -> Answer:
        response = api.request(method, path, params=how.get("query"), json=how.get("body"))
        return Answer(response.status_code, response.json())

    patch.setattr(tools, "call_api", call)
    picked = tools.Picked(platform, league_id, None, None, user, cast(Any, None))
    context = cast(Any, SimpleNamespace(app=None))

    async def ask() -> dict[str, dict[str, Any]]:
        return {
            "lineup_advice": await tools._lineup_advice(context, picked),
            "league_rosters": await tools._league_rosters(context, picked, None),
            "season_outlook": await tools._season_outlook(context, picked),
        }

    return asyncio.run(ask())


# ------------------------------------------------------------------------- the two leagues


def injured(season: league.Season, pid: int) -> str | None:
    """Sleeper's word for what ESPN's read says of him."""
    words = {"INJURY_RESERVE": "IR", "QUESTIONABLE": "Questionable"}
    return words.get(str(season.players[pid].get("injury")))


def sleeper_answers(fake: FakeSleeperAPI, season: league.Season) -> None:
    """The same league as Sleeper answers it."""
    key = {pid: league.sleeper_key(p) for pid, p in season.players.items()}
    owner = {t: f"owner{t}" for t in league.TEAM_IDS}
    scoring = {
        "pass_yd": 0.04, "pass_td": 4, "pass_int": -2, "rush_yd": 0.1, "rush_td": 6,
        "rec_yd": 0.1, "rec_td": 6, "rec": 1, "fum_lost": -2, "xpm": 1, "fgm": 3,
        "sack": 1, "int": 2, "fum_rec": 2, "def_td": 6,
    }  # fmt: skip
    seats = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "DEF", "K"]
    at = f"/league/{SLEEPER_LEAGUE}"
    info = {
        "league_id": SLEEPER_LEAGUE,
        "name": "Sunday Made-Up League",
        "season": str(league.SEASON),
        "status": "in_season",
        "total_rosters": len(league.TEAM_IDS),
        "roster_positions": seats + ["BN"] * 7,
        "scoring_settings": scoring,
        "settings": {
            "playoff_teams": 6,
            "playoff_week_start": league.REGULAR_WEEKS + 1,
            "reserve_slots": 1,
            "waiver_budget": 100,
            "waiver_type": 2,
        },
    }
    rosters = []
    for place, team in enumerate(league.TEAM_IDS):
        wins, losses, scored = season.record(team)
        players = [key[p] for p in season.rosters[team]]
        rosters.append(
            {
                "roster_id": team,
                "owner_id": owner[team],
                "players": players,
                "starters": [key[p] for p, _ in season.lineups[team]],
                "reserve": [key[p] for p in season.rosters[team] if injured(season, p) == "IR"],
                "settings": {
                    "wins": wins,
                    "losses": losses,
                    "ties": 0,
                    "fpts": int(scored),
                    "fpts_decimal": round(scored % 1 * 100),
                    "waiver_budget_used": place * 3,
                    "waiver_position": place + 1,
                },
            }
        )
    users = [
        {
            "user_id": owner[team],
            "display_name": f"Manager {team}",
            "metadata": {"team_name": league.TEAM_NAMES[place]},
        }
        for place, team in enumerate(league.TEAM_IDS)
    ]
    mine = owner[league.MINE]
    everyone = {}
    for pid, p in season.players.items():
        first, _, last = p["name"].partition(" ")
        label = "DEF" if p["position"] == league.DST else league.POSITIONS[p["position"]].value
        everyone[key[pid]] = {
            "player_id": key[pid], "first_name": first, "last_name": last,
            "full_name": p["name"], "position": label, "fantasy_positions": [label],
            "team": PRO_TEAMS[p["pro"]], "injury_status": injured(season, pid),
            "status": "Active", "active": True,
        }  # fmt: skip
    fake.responses.update(
        {
            "/players/nfl": everyone,
            at: info,
            f"{at}/rosters": rosters,
            f"{at}/users": users,
            f"{at}/traded_picks": [],
            f"{at}/winners_bracket": [],
            f"{at}/losers_bracket": [],
            f"{at}/drafts": [],
            f"/user/{ME}": {"user_id": mine, "username": ME},
            f"/user/{mine}/leagues/nfl/{league.SEASON}": [info],
        }
    )
    for week in range(1, 19):
        fake.responses[f"{at}/transactions/{week}"] = []

    def entries(week: int) -> list[dict[str, Any]]:
        now = league.NOW
        kicked = league.kickoffs()
        out = []
        for number, (home, away) in enumerate(season.games.get(week, ()), 1):
            for team in (home, away):
                played = {
                    pid: league.scored(season.players[pid], week)
                    if week < league.WEEK
                    or (week == league.WEEK and kicked[season.players[pid]["pro"]] <= now)
                    else 0.0
                    for pid in season.rosters[team]
                }
                starters = [p for p, _ in season.lineups[team]]
                out.append(
                    {
                        "matchup_id": number,
                        "roster_id": team,
                        "players": [key[p] for p in season.rosters[team]],
                        "starters": [key[p] for p in starters],
                        "players_points": {key[p]: v for p, v in played.items()},
                        "starters_points": [played[p] for p in starters],
                        "points": round(sum(played[p] for p in starters), 2),
                    }
                )
        return out

    for week in range(1, league.REGULAR_WEEKS + 1):
        fake.responses[f"{at}/matchups/{week}"] = entries(week)
    fake.responses["/players/nfl/trending/add"] = []


def asked_about(season: league.Season) -> list[int]:
    """My roster, some of my opponent's and a few free players: whose player view is
    asked for (each is a request of its own)."""
    theirs = season.rosters[season.opponent(league.MINE)]
    return [*season.rosters[league.MINE], *theirs[::4], *season.free[::16]]


def gather(
    patch: pytest.MonkeyPatch, fake: FakeSleeperAPI, platform: str, moment: str
) -> dict[str, Any]:
    """Every route's answer (and every connector tool's) at that moment, by route."""
    now = MOMENTS[moment]
    patch.setattr(league, "NOW", now)
    patch.setattr(league, "READ_AT", now - timedelta(minutes=50))
    # A made-up week has a few hundred players: the checks for a short answer stand down.
    patch.setattr(espn_whole, "MIN_TEAMS", 99)
    patch.setattr(whole, "MIN_PROJECTED", 0)
    patch.setattr(whole, "MIN_INJURED", 0)
    # As a server runs: the tests' defaults switch these off (tests/conftest.py).
    for setting in ("ESPN_INJURY_NEWS", "ESPN_PROJECTION_AVERAGE", "ESPN_WAIVER_FORM"):
        patch.delenv(f"ONTHECLOCK_{setting}", raising=False)
    # Team codes as Sleeper's real answers spell them (the made-up one has ESPN's).
    patch.setattr(league, "PRO_TEAMS", {n: normalize_team(t) for n, t in PRO_TEAMS.items()})
    season = league.Season()
    league.mock_stats(fake, season)
    if platform == "sleeper":
        rows = league.projections(season)
        by_key = {league.sleeper_key(p): pid for pid, p in season.players.items()}
        for row in rows:
            word = injured(season, by_key[row["player_id"]])
            if word is not None:
                row["player"]["injury_status"] = word
        patch.setattr(league, "projections", lambda _: rows)
        league.mock_stats(fake, season)
        sleeper_answers(fake, season)
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    app.state.game_lines = league.Lines()
    app.state.game_clock = GameClock(league.clock_feed, lambda: now)
    key = str if platform == "espn" else lambda pid: league.sleeper_key(season.players[int(pid)])
    lid = league.LEAGUE if platform == "espn" else SLEEPER_LEAGUE
    base = f"/api/v1/{platform}/leagues/{lid}"
    query = {} if platform == "espn" else {"user": ME}
    found: dict[str, Any] = {}
    with TestClient(app) as api:
        if platform == "sleeper":
            app.state.advice.players.limits = PlayerListLimits(min_players=0)
        if platform == "espn":
            app.state.advice = SimpleNamespace(players=league.Index(season))
            with time_machine.travel(league.READ_AT, tick=False):
                for name, snapshot in (
                    ("waivers", league.waivers_snapshot(season)),
                    ("transactions", league.history_snapshot(season)),
                    ("rivalries", league.rivalries_snapshot(season)),
                ):
                    sent = api.post(f"{base}/{name}", json=snapshot)
                    assert sent.status_code == 200, f"{name}: {sent.text}"
        with time_machine.travel(now, tick=False):
            for pid in asked_about(season)[::3]:
                put = api.put(f"{base}/followed/{key(pid)}", params=query)
                assert put.status_code == 204, put.text
            for name in ROUTES:
                response = api.get(f"{base}/{name}", params=query)
                assert response.status_code == 200, f"{name}: {response.text}"
                found[name] = response.json()
            for pid in asked_about(season):
                response = api.get(f"{base}/players/{key(pid)}", params=query)
                assert response.status_code == 200, f"{pid}: {response.text}"
                found[f"players/{key(pid)}"] = response.json()
            for name, answer in connector_answers(
                patch, api, platform, lid, query.get("user")
            ).items():
                found[CONNECTOR + name] = answer
    return found


def said(found: dict[str, Any]) -> list[Said]:
    teams = {t["label"]: t["teamId"] for t in found["trade-league"]["teams"]}
    out: list[Said] = []
    for route, answer in found.items():
        if route.startswith(CONNECTOR):
            reads = [read_connector(route.removeprefix(CONNECTOR), answer, teams)]
        else:
            reader = READERS.get("players/" if route.startswith("players/") else route)
            reads = [every_player(answer), *([] if reader is None else [reader(answer)])]
        out += [Said(fact, about, route, value) for read in reads for fact, about, value in read]
    return out


def disagreements(statements: list[Said]) -> list[str]:
    """Each fact two routes tell differently, naming both routes and both values."""
    told: dict[tuple[str, str], list[Said]] = defaultdict(list)
    for one in statements:
        told[one.fact, one.about].append(one)
    out = []
    for (fact, about), ones in sorted(told.items()):
        first = ones[0]
        other = next((o for o in ones if o.value != first.value), None)
        if other is not None:
            out.append(
                f"{fact} of {about}: {first.route} says {first.value!r}, "
                f"{other.route} says {other.value!r}"
            )
    return out
