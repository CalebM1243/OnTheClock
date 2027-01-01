"""Writes what the real server answers for a made-up ESPN league, for the browser check of every
League page (clients/tests/e2e/espn-league.e2e.mjs, issue #1927).

    cd backend && uv run python -m tests.espn_e2e_league OUT.json

The league is made up here (teams, players and scores are invented) and goes through the
server's own endpoints, as the extension's reads do, with Sleeper answered by the fake of the
tests and the clock held in week 11 of 2026, on a Sunday with games on. The browser check runs
it each time, so the answers are never committed and never old.

It has what differs on ESPN: team numbers with a gap (1 to 13 without 7), team defenses
(negative numbers), a player on IR, one with no picture, and player numbers Sleeper doesn't
use.
"""

from __future__ import annotations

import csv
import json
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any

import httpx
import respx
import time_machine
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.mapping import PRO_TEAMS
from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.adapters.espn.schemas import EspnScoringItem
from ontheclock.adapters.sleeper import whole
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.config import Settings
from ontheclock.domain.draft_order import position_of_pick
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.lineups.espn_count import league_pay, row_points
from ontheclock.lineups.game_clock import GameClock
from ontheclock.lineups.live import OVER
from ontheclock.main import create_app
from ontheclock.nflverse.cache import sha256_of
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.rewind.data import build_pack
from ontheclock.rewind.service import InlineRunner, RewindService
from ontheclock.waivers import espn_whole
from ontheclock.waivers.matchup import Game, ScheduledGame, Venue, WeekLines
from tests.conftest import FakeSleeperAPI

LEAGUE = "24681357"
SEASON = 2026
WEEK = 11
REGULAR_WEEKS = 14
NOW = datetime(2026, 11, 22, 19, 40, tzinfo=UTC)
"""A Sunday early afternoon: the first games are on, the late ones to come."""
READ_AT = NOW - timedelta(minutes=50)
TEAM_IDS = [1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 13]
"""Twelve teams numbered with a gap, as a league that replaced a team has them."""
MINE = 4
TEAM_NAMES = [
    "Paper Lanterns",
    "Gravel Road Gang",
    "Night Shift",
    "Your Team",
    "Lighthouse Keepers",
    "The Longshot Society of Upper Creek",
    "Tin Whistle",
    "Cold Brew Crew",
    "Marble Run",
    "Harbor Fog",
    "Last Stop",
    "Quiet Thunder",
]
# ESPN's defaultPositionId.
QB, RB, WR, TE, K, DST = 1, 2, 3, 4, 5, 16
POSITIONS = {QB: Position.QB, RB: Position.RB, WR: Position.WR, TE: Position.TE, K: Position.K}
ROSTER = [QB, QB, RB, RB, RB, RB, RB, WR, WR, WR, WR, WR, TE, TE, K, DST]
STARTING = [(0, QB), (2, RB), (2, RB), (4, WR), (4, WR), (6, TE), (23, RB), (16, DST), (17, K)]
SLOTS = {"0": 1, "2": 2, "4": 2, "6": 1, "16": 1, "17": 1, "20": 7, "21": 1, "23": 1}
EXPECTED = {QB: 17.0, RB: 10.0, WR: 10.0, TE: 7.0, K: 8.0, DST: 7.0}
FIRST = [
    "Alden",
    "Bram",
    "Corwin",
    "Dario",
    "Emmett",
    "Fenn",
    "Garrick",
    "Hollis",
    "Ivo",
    "Jasper",
    "Keir",
    "Lazlo",
    "Merritt",
    "Niles",
    "Orrin",
    "Piers",
    "Quill",
    "Rowan",
    "Stellan",
    "Tobin",
    "Ulric",
    "Vance",
    "Wilder",
    "Xander",
    "Yancey",
    "Zeke",
]
LAST = [
    "Ashgrove",
    "Birchall",
    "Copeland",
    "Dunmore",
    "Eastwick",
    "Fairbanks",
    "Greaves",
    "Holloway",
    "Ingram",
    "Jessup",
    "Kettering",
    "Lockhart",
    "Marwood",
    "Northgate",
    "Oakes",
    "Pemberton",
    "Quimby",
    "Ravensworth",
    "Sutcliffe",
    "Thorne",
    "Underhill",
    "Vickers",
    "Whitlock",
    "Yardley",
    "Zeller",
]
PRO = sorted(PRO_TEAMS)
BYES = {13: (1, 2), 14: (3, 4)}
"""Week -> pro team numbers without a game."""
NO_PICTURE = "Zeke Nopicture"


def rng(*seed: object) -> random.Random:
    return random.Random("/".join(map(str, seed)))  # noqa: S311 - made-up scores


def player_name(n: int) -> str:
    return f"{FIRST[n % len(FIRST)]} {LAST[(n * 7 + n // len(FIRST)) % len(LAST)]}"


def make_players() -> tuple[dict[int, dict[str, Any]], dict[int, list[int]], list[int]]:
    """Everyone by ESPN number, each team's roster, and the free players."""
    players: dict[int, dict[str, Any]] = {}
    count = 0

    def add(position: int, pro: int, strength: float) -> int:
        nonlocal count
        count += 1
        if position == DST:
            pid = -16000 - pro
            name = f"{PRO_TEAMS[pro]} D/ST"
        else:
            pid = 90_000 + count
            name = player_name(count)
        mean = round(EXPECTED[position] * strength, 2)
        players[pid] = {"id": pid, "position": position, "pro": pro, "mean": mean, "name": name}
        return pid

    rosters: dict[int, list[int]] = {}
    for place, team in enumerate(TEAM_IDS):
        rosters[team] = []
        seen: dict[int, int] = {}
        for position in ROSTER:
            depth = seen[position] = seen.get(position, 0) + 1
            pro = PRO[(place + 32 - 1) % 32] if position == DST else PRO[(count * 5 + 3) % 32]
            strength = 1.5 - depth * 0.17 + rng(team, position, depth).random() * 0.35
            rosters[team].append(add(position, pro, strength))
    # My team has a player on IR besides its sixteen, and one with no picture.
    ir = add(WR, PRO[9], 1.1)
    players[ir]["injury"] = "INJURY_RESERVE"
    rosters[MINE].append(ir)
    players[rosters[MINE][11]]["name"] = NO_PICTURE
    players[rosters[MINE][3]]["injury"] = "QUESTIONABLE"
    free = [
        # The best free man of each position is worth a move: the Waivers page has some.
        add(
            position,
            PRO[(12 + n * 3) % 32] if position != DST else PRO[13 + n],
            1.9 if n == 0 else 0.9 - n * 0.06,
        )
        for position in (QB, RB, WR, TE, K, DST)
        for n in range(8)
    ]
    return players, rosters, free


def schedule() -> dict[int, list[tuple[int, int]]]:
    """Every week's games: a round robin of the twelve, then it starts over."""
    out: dict[int, list[tuple[int, int]]] = {}
    ring = list(TEAM_IDS)
    for week in range(1, REGULAR_WEEKS + 1):
        half = len(ring) // 2
        out[week] = [(ring[i], ring[-1 - i]) for i in range(half)]
        ring = [ring[0], ring[-1], *ring[1:-1]]
    return out


def scored(player: dict[str, Any], week: int) -> float:
    wobble = 0.35 + rng(player["id"], week).random() * 1.3
    return float(round(player["mean"] * wobble, 2))


def lineup_of(roster: list[int], players: dict[int, dict[str, Any]]) -> list[tuple[int, int]]:
    """(player, slot) of the best starters by their averages; IR players sit out."""
    left = sorted(
        (p for p in roster if players[p].get("injury") != "INJURY_RESERVE"),
        key=lambda p: -players[p]["mean"],
    )
    seats = []
    for slot, position in STARTING:
        flex = (RB, WR, TE) if slot == 23 else (position,)
        pid = next(p for p in left if players[p]["position"] in flex)
        left.remove(pid)
        seats.append((pid, slot))
    return seats


class Season:
    """The made-up season so far: every week's scores and every team's record."""

    def __init__(self) -> None:
        self.players, self.rosters, self.free = make_players()
        self.games = schedule()
        self.lineups = {t: lineup_of(r, self.players) for t, r in self.rosters.items()}
        self.results: list[dict[str, Any]] = []
        for week in range(1, WEEK):
            for home, away in self.games[week]:
                self.results.append(
                    {
                        "week": week,
                        "home": home,
                        "away": away,
                        "homeScore": self.score(home, week),
                        "awayScore": self.score(away, week),
                    }
                )

    def score(self, team: int, week: int) -> float:
        return round(sum(scored(self.players[p], week) for p, _ in self.lineups[team]), 2)

    def record(self, team: int) -> tuple[int, int, float]:
        wins = losses = 0
        points = 0.0
        for g in self.results:
            if team in (g["home"], g["away"]):
                mine, theirs = (g["homeScore"], g["awayScore"])
                if team == g["away"]:
                    mine, theirs = theirs, mine
                wins, losses = wins + (mine > theirs), losses + (mine < theirs)
                points += mine
        return wins, losses, round(points, 2)

    def opponent(self, team: int) -> int:
        return next(a if h == team else h for h, a in self.games[WEEK] if team in (h, a))


def kickoffs() -> dict[int, datetime]:
    """This week, by pro team number: Thursday's game is over, the early games are on, the
    late ones are still to come."""
    thursday = datetime(2026, 11, 20, 1, 15, tzinfo=UTC)
    early = datetime(2026, 11, 22, 18, 0, tzinfo=UTC)
    late = datetime(2026, 11, 22, 21, 25, tzinfo=UTC)
    return {pro: thursday if n < 2 else early if n < 18 else late for n, pro in enumerate(PRO)}


def opposite(pro: int) -> int:
    n = PRO.index(pro)
    return PRO[n ^ 1]


class Lines:
    """The NFL schedule the server reads: pairs of neighbouring pro team numbers."""

    def now(self) -> datetime:
        return NOW

    async def season_games(self, season: int) -> list[ScheduledGame]:
        """No schedule file: League rules says its weeks without their dates."""
        return []

    async def byes(self, season: int) -> dict[str, int]:
        return {PRO_TEAMS[p]: week for week, pros in BYES.items() for p in pros}

    async def pairs(self, season: int, week: int) -> list[tuple[str, str, datetime]]:
        """The week's games as ``(away, home, kickoff)``."""
        return [
            (
                PRO_TEAMS[PRO[n + 1]],
                PRO_TEAMS[PRO[n]],
                kickoffs()[PRO[n]] + timedelta(weeks=week - WEEK),
            )
            for n in range(0, 32, 2)
            if PRO[n] not in BYES.get(week, ())
        ]

    async def week(self, season: int, week: int) -> WeekLines:
        games = {}
        for pro in PRO:
            if pro in BYES.get(week, ()):
                continue
            home = PRO.index(pro) % 2 == 0
            games[PRO_TEAMS[pro]] = Game(
                -3 if home else 3,
                44,
                home,
                kickoffs()[pro] + timedelta(weeks=week - WEEK),
                Venue(PRO_TEAMS[pro if home else opposite(pro)]),
            )
        return WeekLines(games, NOW)


async def clock_feed(season: int, week: int) -> object:
    """The live scores: what the game clock says of the games on and over."""
    rows = []
    for n in range(0, 32, 2):
        home, away = PRO[n], PRO[n + 1]
        kickoff = kickoffs()[home]
        if week != WEEK or kickoff > NOW:
            continue
        over = NOW - kickoff > timedelta(hours=4)
        rows.append(
            {
                "metadata": {
                    "home_team": PRO_TEAMS[home],
                    "away_team": PRO_TEAMS[away],
                    "home_score": 13 + n % 9,
                    "away_score": 7 + n % 11,
                    "is_over": over,
                    "is_in_progress": not over,
                    "quarter_num": 2,
                    "time_remaining": "07:42",
                }
            }
        )
    return rows


def sleeper_row(player: dict[str, Any], week: int) -> dict[str, Any]:
    """His week as Sleeper's stats have it, near what he scored on ESPN."""
    points = scored(player, week)
    position = player["position"]
    stats: dict[str, float] = {"gp": 1.0, "gms_active": 1.0}
    if position == QB:
        stats |= {"pass_yd": round(points * 14), "pass_td": float(int(points // 9))}
    elif position == K:
        stats |= {"fgm": float(int(points // 3)), "fga": float(int(points // 3) + 1)}
    elif position == DST:
        stats |= {"sack": 2.0, "int": 1.0, "pts_allow": 17.0, "yds_allow": 310.0}
    elif position == RB:
        stats |= {"rush_att": 12.0, "rush_yd": round(points * 6), "rec": 2.0, "rec_yd": 14.0}
    else:
        stats |= {"rec": float(int(points // 3)), "rec_tgt": 8.0, "rec_yd": round(points * 6)}
    stats["pts_ppr"] = stats["pts_std"] = points
    if position in (RB, WR, TE):
        stats |= {"off_snp": snaps(player, week), "tm_off_snp": 64.0}
    key = sleeper_key(player)
    team = PRO_TEAMS[player["pro"]]
    label = "DEF" if position == DST else POSITIONS[position].value
    return {
        "player_id": key,
        "team": team,
        "stats": stats,
        "player": {"position": label, "team": team},
        "updated_at": int(NOW.timestamp() * 1000),
    }


def snaps(player: dict[str, Any], week: int) -> float:
    """About two thirds of his team's plays. Some play much more, or much less, in the
    last two weeks: "Playing time" lists them."""
    change = {0: 22.0, 1: -22.0}.get(player["id"] % 9, 0.0) if week >= WEEK - 2 else 0.0
    return float(40 + player["id"] % 5 + change)


def sleeper_key(player: dict[str, Any]) -> str:
    return PRO_TEAMS[player["pro"]] if player["position"] == DST else f"s{player['id']}"


class Index:
    """Sleeper's players, so that ESPN's are matched to them by name and position."""

    def __init__(self, season: Season) -> None:
        self.found = SleeperIndex(
            [
                SleeperPlayer(
                    sleeper_key(p),
                    p["name"],
                    POSITIONS[p["position"]],
                    PRO_TEAMS[p["pro"]],
                    p["id"],
                )
                for p in season.players.values()
                if p["position"] != DST
            ]
        )

    def index_now(self) -> SleeperIndex:
        return self.found

    async def index(self, *, again: bool = False) -> SleeperIndex:
        return self.found

    def positions(self) -> Any:
        return self.found.players

    def depth(self) -> dict[str, Any]:
        return {}

    def conditions(self) -> dict[str, Any]:
        return {}

    async def close(self) -> None:
        return None


def projections(season: Season) -> list[dict[str, Any]]:
    """Sleeper's projections for this week and the season, which the injury news comes with."""
    rows = []
    for p in season.players.values():
        row = sleeper_row(p, WEEK)
        first, _, last = p["name"].partition(" ")
        row["player"] |= {"first_name": first, "last_name": last}
        row["stats"] = {"pts_std": p["mean"], "pts_ppr": p["mean"]}
        rows.append(row)
    return rows


def mock_stats(fake: FakeSleeperAPI, season: Season) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        week = int(request.url.path.rsplit("/", 1)[1])
        rows = [
            sleeper_row(p, week)
            for p in season.players.values()
            if week < WEEK or (week == WEEK and kickoffs()[p["pro"]] <= NOW)
        ]
        return httpx.Response(200, json=rows)

    fake.router.get(url__regex=r".*/stats/nfl/.*").mock(side_effect=answer)
    fake.router.get(url__regex=r".*/projections/.*").mock(
        return_value=httpx.Response(200, json=projections(season))
    )
    # Owned and started percent: the better he is, the more Sleeper leagues have him.
    shares = {
        sleeper_key(p): {"owned": min(99.0, 6.0 * p["mean"]), "started": min(99.0, 3.0 * p["mean"])}
        for p in season.players.values()
    }
    fake.router.get(url__regex=r".*/research/regular/.*").mock(
        return_value=httpx.Response(200, json=shares)
    )
    # ESPN's own public projections: none, so the values of the extension's read stand.
    fake.router.get(url__regex=r".*espn\.com/.*").mock(return_value=httpx.Response(404))
    fake.responses["/state/nfl"] = {
        "season": str(SEASON),
        "season_type": "regular",
        "week": WEEK,
    }


# ------------------------------------------------------------------- the extension's reads


def scoring_items() -> list[dict[str, Any]]:
    """Full PPR, four points a passing touchdown: statId and points."""
    pays = {3: 0.04, 4: 4, 20: -2, 24: 0.1, 25: 6, 42: 0.1, 43: 6, 53: 1, 72: -2, 80: 3, 99: 1}
    pays |= {95: 2, 96: 2, 89: 5, 90: 4, 91: 3, 92: 1}
    return [{"statId": stat, "points": points} for stat, points in pays.items()]


def espn_points(player: dict[str, Any]) -> float:
    """ESPN's points for him at the read. A finished game's are exactly what his stats pay
    in the league's scoring, or the server finds its own count off and leaves it out
    (#2052); a game still on has about half so far."""
    if READ_AT - kickoffs()[player["pro"]] < OVER:
        return round(scored(player, WEEK) * 0.5, 2)
    items = [EspnScoringItem.model_validate(item) for item in scoring_items()]
    pay = league_pay(SimpleNamespace(scoring_items=items))  # type: ignore[arg-type]
    assert pay is not None
    points = row_points(sleeper_row(player, WEEK), pay, defense=player["position"] == DST)
    assert points is not None
    return points


def snapshot_player(season: Season, pid: int) -> dict[str, Any]:
    p = season.players[pid]
    now_week = kickoffs()[p["pro"]] <= NOW
    projected = round(p["mean"] * (0.9 + rng(pid, "p").random() * 0.2), 2)
    left = REGULAR_WEEKS + 3 - WEEK + 1
    free = pid in season.free
    return {
        "id": pid,
        "fullName": p["name"],
        "defaultPositionId": p["position"],
        "proTeamId": p["pro"],
        "injuryStatus": p.get("injury", "ACTIVE"),
        "projected": 0 if p.get("injury") == "INJURY_RESERVE" else projected,
        "seasonProjected": round(projected * left, 2),
        "seasonPerGame": projected,
        **({"actual": espn_points(p)} if now_week else {}),
        **({"status": "WAIVERS" if pid % 4 == 0 else "FREEAGENT"} if free else {}),
        **({"rosterLocked": now_week} if pid in season.rosters[MINE] else {}),
    }


def waivers_snapshot(season: Season) -> dict[str, Any]:
    teams = []
    for place, team in enumerate(TEAM_IDS):
        wins, losses, points = season.record(team)
        roster = season.rosters[team]
        teams.append(
            {
                "id": team,
                "name": TEAM_NAMES[place],
                "players": roster,
                "reserve": [
                    p for p in roster if season.players[p].get("injury") == "INJURY_RESERVE"
                ],
                "starters": [p for p, _ in season.lineups[team]],
                "wins": wins,
                "losses": losses,
                "ties": 0,
                "pointsFor": points,
                "faabSpent": place * 3,
                "waiverRank": place + 1,
                "eliminatedInWeek": 0,
            }
        )
    everyone = [p for r in season.rosters.values() for p in r] + season.free
    return {
        "season": SEASON,
        "name": "Sunday Made-Up League",
        "keeperCount": 0,
        "period": WEEK,
        "teamId": MINE,
        "lineupSlotCounts": SLOTS,
        "faabBudget": 100,
        "faabSpent": 9,
        "teams": teams,
        "players": [snapshot_player(season, p) for p in everyone],
        "regularWeeks": REGULAR_WEEKS,
        "playoffTeams": 6,
        "matchupWeeks": 1,
        "opponentTeamId": season.opponent(MINE),
        "games": season.games[WEEK],
        "finalScoringPeriod": 17,
        "firstScoringPeriod": 1,
        "scoringType": "H2H_POINTS",
        "scoringItems": scoring_items(),
        "leagueType": 3,
        "drafted": True,
        "tradeDeadline": int(datetime(2026, 12, 2, 17, 0, tzinfo=UTC).timestamp() * 1000),
        "actuals": True,
        "lineup": [
            {
                "playerId": p,
                "slotId": slot,
                "locked": kickoffs()[season.players[p]["pro"]] <= NOW,
            }
            for p, slot in season.lineups[MINE]
        ],
    }


def moves(season: Season) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for week in range(1, WEEK):
        r = rng("moves", week)
        team = TEAM_IDS[r.randrange(12)]
        kind = "waiver" if week % 2 else "free_agent"
        gets = season.free[r.randrange(len(season.free))]
        gives = season.rosters[team][r.randrange(2, 14)]
        out.append(
            {
                "kind": kind,
                "week": week,
                "sides": [{"team": team, "gets": [gets], "gives": [gives]}],
            }
        )
    for week, a, b, slot in ((3, 4, 8, 4), (6, 13, 2, 8), (8, 4, 11, 9)):
        give, get = season.rosters[b][slot], season.rosters[a][slot]
        out.append(
            {
                "kind": "trade",
                "week": week,
                "sides": [
                    {"team": a, "gets": [get], "gives": [give]},
                    {"team": b, "gets": [give], "gives": [get]},
                ],
            }
        )
    return out


def held(season: Season, team: int, week: int) -> dict[int, int]:
    """Who stood in for whom on ``team`` in ``week``: a trade made later had not happened
    yet, so each player it brought was still the one it took away."""
    before: dict[int, int] = {}
    for move in moves(season):
        if move["kind"] == "trade" and week < move["week"]:
            for side in move["sides"]:
                if side["team"] == team:
                    before[side["gets"][0]] = side["gives"][0]
    return before


def team_week(season: Season, team: int, week: int) -> dict[str, Any]:
    then = held(season, team, week)
    roster = [then.get(p, p) for p in season.rosters[team]]
    return {
        "id": team,
        "players": roster,
        "starters": [then.get(p, p) for p, _ in season.lineups[team]],
        "points": {str(p): scored(season.players[p], week) for p in roster},
    }


def history_snapshot(season: Season) -> dict[str, Any]:
    weeks = [
        {"week": week, "teams": [team_week(season, team, week) for team in TEAM_IDS]}
        for week in range(1, WEEK)
    ]
    picks: list[dict[str, int]] = []
    for round_ in range(16):
        order = TEAM_IDS if round_ % 2 == 0 else TEAM_IDS[::-1]
        for team in order:
            picks.append(
                {
                    "pick": len(picks) + 1,
                    "round": round_ + 1,
                    "team": team,
                    "player": season.rosters[team][(round_ * 5) % 16],
                }
            )
    return {
        "season": SEASON,
        "lineupSlotCounts": SLOTS,
        "weeks": weeks,
        "moves": moves(season),
        "players": [
            {"id": p["id"], "fullName": p["name"], "defaultPositionId": p["position"]}
            for p in season.players.values()
        ],
        "draft": picks,
        "draftAuction": False,
        "keeperCount": 0,
        "games": season.results,
        "pairings": [
            {"week": week, "home": home, "away": away}
            for week in range(WEEK, REGULAR_WEEKS + 1)
            for home, away in season.games[week]
        ],
        "playoffReseed": False,
        "playoffRoundWeeks": [1, 1, 1],
        "regularWeeks": REGULAR_WEEKS,
        "playoffTeams": 6,
        "finalScoringPeriod": 17,
        "teams": [{"id": t, "name": n} for t, n in zip(TEAM_IDS, TEAM_NAMES, strict=True)],
        "leagueName": "Sunday Made-Up League",
        "teamId": MINE,
    }


BRACKETS = {
    # name: (league number, regular matchups, playoff teams, weeks in each round, weeks played)
    "playoffs": ("24681358", 14, 6, (1, 1, 1), 15),
    "two-week-playoffs": ("24681359", 13, 4, (2, 2), 14),
}
"""Leagues in their playoffs, for the bracket on the Playoff odds page: one of one-week
rounds with its first round over, and one of two-week rounds half way through a round."""


def bracket_snapshot(
    season: Season, regular: int, field: int, round_weeks: tuple[int, ...], finished: int
) -> dict[str, Any]:
    """The history of a league whose playoffs have started. Six teams: seeds 3 to 6 and 4
    to 5 play while 1 and 2 rest; four teams: 1 to 4 and 2 to 3."""
    games = []
    for week in range(1, regular + 1):
        for home, away in season.games[week]:
            scores = season.score(home, week), season.score(away, week)
            games.append(
                {"week": week, "home": home, "away": away}
                | dict(zip(("homeScore", "awayScore"), scores, strict=True))
            )
    wins = dict.fromkeys(TEAM_IDS, 0)
    points = dict.fromkeys(TEAM_IDS, 0.0)
    for week in range(1, regular + 1):
        for home, away in season.games[week]:
            ours, theirs = season.score(home, week), season.score(away, week)
            points[home] += ours
            points[away] += theirs
            wins[home if ours > theirs else away] += 1
    seeds = sorted(TEAM_IDS, key=lambda t: (-wins[t], -points[t]))[:field]
    pairs = [(seeds[2], seeds[5]), (seeds[3], seeds[4])] if field == 6 else []
    pairs = pairs or [(seeds[0], seeds[3]), (seeds[1], seeds[2])]
    bracket = []
    matchup = regular + 1
    week = regular + 1
    for round_, length in enumerate(round_weeks):
        span = range(week, week + length)
        if week > finished:
            break
        winners = []
        for home, away in pairs:
            totals = [
                round(sum(season.score(t, w) for w in span if w <= finished), 2)
                for t in (home, away)
            ]
            over = span[-1] <= finished
            winner = "UNDECIDED" if not over else "HOME" if totals[0] > totals[1] else "AWAY"
            winners.append(home if totals[0] > totals[1] else away)
            bracket.append({"week": matchup, "home": home, "away": away, "winner": winner})
            games.append(
                {"week": matchup, "home": home, "away": away}
                | {"homeScore": totals[0], "awayScore": totals[1]}
            )
        if span[-1] > finished:
            break
        if field == 6 and round_ == 0:
            pairs = [(seeds[0], winners[1]), (seeds[1], winners[0])]
        else:
            pairs = [(winners[0], winners[1])]
        matchup, week = matchup + 1, week + length
    snapshot = history_snapshot(season) | {
        "weeks": [
            {"week": w, "teams": [team_week(season, t, w) for t in TEAM_IDS]}
            for w in range(1, finished + 1)
        ],
        "games": games,
        "pairings": [],
        "bracket": bracket,
        "playoffRoundWeeks": list(round_weeks),
        "regularWeeks": regular,
        "playoffTeams": field,
    }
    if max(round_weeks) > 1:
        lengths = (1,) * regular + round_weeks
        starts = [sum(lengths[:i]) + 1 for i in range(len(lengths))]
        snapshot["matchupWeeks"] = {
            str(i + 1): list(range(first, first + n))
            for i, (first, n) in enumerate(zip(starts, lengths, strict=True))
        }
    return snapshot


def brackets(api: TestClient, season: Season) -> dict[str, Any]:
    """The playoff odds of each league in BRACKETS, under its name."""
    out: dict[str, Any] = {}
    for name, (league, regular, field, round_weeks, finished) in BRACKETS.items():
        snapshot = bracket_snapshot(season, regular, field, round_weeks, finished)
        sent = api.post(f"/api/v1/espn/leagues/{league}/transactions", json=snapshot)
        assert sent.status_code == 200, f"{name}: {sent.text}"
        response = api.get(f"/api/v1/espn/leagues/{league}/playoff-odds", params={"team": MINE})
        assert response.status_code == 200, f"{name}: {response.text}"
        out[name] = response.json()
    return out


def last_season() -> list[dict[str, Any]]:
    """Every regular-season game of the year before, with scores of its own."""
    return [
        {"week": week, "home": home, "away": away}
        | {"homeScore": score("home", week, home), "awayScore": score("away", week, away)}
        for week, games in schedule().items()
        for home, away in games
    ]


def score(side: str, week: int, team: int) -> float:
    return round(80 + rng("last", side, week, team).random() * 80, 2)


def rivalries_snapshot(season: Season) -> dict[str, Any]:
    return {
        "teams": TEAM_IDS,
        "myTeam": MINE,
        # A season before this one, or League history has nothing to show.
        "seasons": [
            {"season": SEASON - 1, "games": last_season()},
            {"season": SEASON, "games": season.results},
        ],
        "leftOut": 0,
    }


# ------------------------------------------------------------------------------ answers


def keep(out: dict[str, Any], api: TestClient, what: str, **params: Any) -> Any:
    """The answer of one GET under the league, filed as the browser check looks it up:
    the path below the league, then its query."""
    response = api.get(f"/api/v1/espn/leagues/{LEAGUE}/{what}", params=params)
    assert response.status_code == 200, f"{what} {params}: {response.status_code} {response.text}"
    query = "&".join(f"{k}={v}" for k, v in params.items())
    out[f"{what}?{query}" if query else what] = response.json()
    return response.json()


def answers(api: TestClient, season: Season) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in (
        "lineup",
        "lineup/matchup",
        "weeks-ahead",
        "story",
        "power",
        "strengths",
        "rivalries",
        "transactions",
        "activity",
        "history",
        "awards",
    ):
        keep(out, api, name)
    # "Your chance over the week" on This week, opened.
    keep(out, api, "chance-line", week=WEEK)
    # "All players": as it opens, and what the check chooses after that.
    for over, page, extra in (
        ("4", 1, {}),
        ("4", 2, {}),
        ("season", 1, {}),
        ("season", 1, {"position": "DEF"}),
        ("season", 1, {"position": "DEF", "who": "free"}),
    ):
        keep(out, api, "players", **extra, over=over, sort="points", page=page)
        # A wide screen asks for what each was given to do as well.
        keep(out, api, "players", **extra, over=over, sort="points", show="all", page=page)
    # The top row of "All players" is opened too, whoever has him.
    top_listed = out["players?over=4&sort=points&page=1"]["players"][0]["playerId"]
    for name in ("draft-report", "trade-league"):
        keep(out, api, name)
    ideas = api.post(f"/api/v1/espn/leagues/{LEAGUE}/trade-ideas", json={"team": str(MINE)})
    assert ideas.status_code == 200, ideas.text
    out["trade-ideas"] = ideas.json()
    keep(out, api, "rules")
    keep(out, api, "playoff-odds")
    keep(out, api, "playoff-odds", team=MINE)
    waivers = keep(out, api, "waivers")
    keep(out, api, "trade-offers", team=MINE)
    # Every free player a page lists offers the other drops; the first under each position
    # may be opened.
    adds = {m["add"]["playerId"] for m in waivers["moves"] + waivers["streams"]}
    listed_free = set(adds)
    for position in (None, "QB", "RB", "WR", "TE", "K", "DEF"):
        listed = keep(out, api, "free", **({} if position is None else {"position": position}))
        listed_free |= {p["player"]["playerId"] for p in listed["players"]}
        adds |= {p["player"]["playerId"] for p in listed["players"][:3]}
    for add in sorted(listed_free):
        keep(out, api, "drops", add=add)
    # "Players you follow": two free players and one on another team.
    theirs = str(season.rosters[season.opponent(MINE)][0])
    following = [*sorted(listed_free)[:2], theirs]
    for pid in following:
        followed = api.put(f"/api/v1/espn/leagues/{LEAGUE}/followed/{pid}")
        assert followed.status_code == 204, followed.text
    keep(out, api, "followed")
    adds |= set(following[:2])
    # A row on Waivers that is opened reads that player, whichever free player he is.
    for pid in sorted({str(p) for p in season.rosters[MINE]} | adds | listed_free | {top_listed}):
        keep(out, api, f"players/{pid}")
    keep(out, api, f"players/{theirs}")
    # A free player's view also asks what he would change.
    for add in sorted(adds):
        keep(out, api, "swap", add=add)
    # "Compare with another player" asks by name.
    keep(out, api, "player", name=season.players[season.rosters[MINE][2]]["name"])
    teams = {t["teamId"]: t for t in out["trade-league"]["teams"]}
    other = str(season.opponent(MINE))
    trade = {
        "teamA": str(MINE),
        "teamB": other,
        "aGives": [teams[str(MINE)]["players"][0]["playerId"]],
        "bGives": [teams[other]["players"][0]["playerId"]],
    }
    response = api.post(f"/api/v1/espn/leagues/{LEAGUE}/trade-analysis", json=trade)
    assert response.status_code == 200, response.text
    out["trade-analysis"] = response.json()
    # Who is still to play comes in an order that changes from run to run: kept by name.
    for key in ("leftNames", "opponentLeftNames"):
        out["lineup"]["live"][key].sort(key=lambda p: p["name"])
    return out


BESIDE = (
    f"/api/v1/espn/leagues/{LEAGUE}/scouting",
    f"/api/v1/espn/leagues/{LEAGUE}/past-drafts",
    "/api/v1/espn/feeds/mine",
    "/api/v1/board/notes/order",
    "/api/v1/handcuffs",
    "/api/v1/strategies",
    "/api/v1/problems/about",
    "/api/v1/access",
    "/api/v1/yahoo/account",
    "/api/v1/imports",
    "/api/v1/sleeper/career",
    "/api/v1/espn/career",
    "/api/v1/corrections?scoring=ppr",
    "/api/v1/grade",
    "/api/v1/time-out?part=hamstring&position=ALL",
    "/api/v1/club-changes",
    "/api/v1/near-goal",
    "/api/v1/offenses",
    "/api/v1/trade-chart?scoring=ppr",
    f"/api/v1/espn/leagues/{LEAGUE}/steady?position=RB",
    "/api/v1/rankings?scoring=ppr&te_premium=0&position=FLEX&span=week",
    f"/api/v1/espn/leagues/{LEAGUE}/week-leaders",
    f"/api/v1/espn/leagues/{LEAGUE}/streamers?position=DEF",
    "/api/v1/today",
    "/api/v1/stats/players",
)
"""What the pages beside League ask that this server can say (espn-pages.e2e.mjs, #2264)."""


def ask_beside(api: TestClient, path: str) -> dict[str, Any]:
    """The server's answer as it is: the scouting report of a league whose past drafts it
    never got is a 404 with the reason, and the page is checked on saying it."""
    response = api.get(path)
    assert response.status_code < 500, f"{path}: {response.status_code} {response.text}"
    return {"status": response.status_code, "body": response.json()}


# ------------------------------------------- the files the server keeps, and a finished season


def table(root: Path, name: str, season: int | None, rows: list[dict[str, Any]]) -> None:
    """One of nflverse's files as the server keeps it, with its line in the manifest."""
    file = f"{name}_{season}.csv" if season else f"{name}.csv"
    path = root / name / file
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    manifest = root / "manifest.json"
    found = json.loads(manifest.read_text()) if manifest.exists() else {}
    found[f"{name}/{season}" if season else name] = {
        "table": name,
        "season": season,
        "file": file,
        "url": "made up",
        "fetched_at": NOW.isoformat(),
        "sha256": sha256_of(path),
        "bytes": path.stat().st_size,
        "rows": len(rows),
    }
    manifest.write_text(json.dumps(found))


def touchdown_files(root: Path, season: Season) -> None:
    """Every back's and catcher's chances and touchdowns, week by week."""
    ids, rows = [], []
    for p in season.players.values():
        if p["position"] not in (RB, WR, TE):
            continue
        gsis = f"00-{p['id']}"
        ids.append(
            {"gsis_id": gsis, "sleeper_id": sleeper_key(p), "fantasypros_id": "", "pfr_id": ""}
        )
        for week in range(1, WEEK):
            points = scored(p, week)
            chances = 6 if p["position"] == RB else 8
            expected = round(chances * 0.06, 2)
            touchdown = int(rng("td", p["id"], week).random() < (p["id"] % 4) * 0.2)
            kind, other = ("rush", "rec") if p["position"] == RB else ("rec", "rush")
            row: dict[str, Any] = {
                "season": SEASON,
                "week": week,
                "player_id": gsis,
                "full_name": p["name"],
                "position": POSITIONS[p["position"]].value,
                "posteam": PRO_TEAMS[p["pro"]],
                "total_fantasy_points_exp": points,
            }
            for k, n in ((kind, chances), (other, 0)):
                row |= {
                    f"{k}_attempt": n,
                    f"{k}_touchdown": touchdown if n else 0,
                    f"{k}_touchdown_exp": expected if n else 0,
                    f"{k}_fantasy_points": points if n else 0,
                    f"{k}_fantasy_points_exp": round(points * 0.9, 2) if n else 0,
                }
            rows.append(row)
    table(root, "player_ids", None, ids)
    table(root, "ep_weekly", SEASON, rows)


def draft_positions(root: Path, season: Season) -> None:
    """The draft positions of that summer: thirty-two drafts in the order of the
    projections."""
    ranked = sorted(season.players.values(), key=lambda p: (-p["mean"], p["id"]))
    drafts = []
    for n in range(32):
        order = list(ranked)
        order[n % 20], order[n % 20 + 1] = order[n % 20 + 1], order[n % 20]
        drafts.append(
            CorpusDraft(
                platform="sleeper",
                draft_hash=f"adp{n}",
                league_hash=f"l{n}",
                season=str(SEASON),
                start_week=f"{SEASON}-W35",
                draft_type=DraftType.SNAKE,
                league_kind=LeagueKind.REDRAFT,
                teams=12,
                rounds=16,
                roster_slots={RosterSlot.QB: 1, RosterSlot.RB: 2, RosterSlot.WR: 2},
                scoring_type="ppr",
                ppr=1.0,
                position_limits={},
                auction_budget=None,
                team_managers={slot: f"h{slot}" for slot in range(1, 13)},
                picks=tuple(
                    CorpusPick(
                        pick_no=k,
                        round=(k - 1) // 12 + 1,
                        team=position_of_pick(k, teams=12, draft_type=DraftType.SNAKE).slot,
                        player_id=sleeper_key(p),
                        name=p["name"],
                        position=Position.DEF if p["position"] == DST else POSITIONS[p["position"]],
                    )
                    for k, p in enumerate(order[:192], start=1)
                ),
            )
        )
    build_pack(drafts, str(SEASON), root / str(SEASON) / "pack")


def season_rows(season: Season) -> list[dict[str, Any]]:
    """Sleeper's season projections as a rewind reads them: with draft positions."""
    ranked = sorted(season.players.values(), key=lambda p: (-p["mean"], p["id"]))
    rows = []
    for place, p in enumerate(ranked, start=1):
        row = sleeper_row(p, WEEK)
        first, _, last = p["name"].partition(" ")
        row["player"] |= {"first_name": first, "last_name": last}
        total = round(p["mean"] * 17, 2)
        row["stats"] = {"pts_std": total, "pts_ppr": total, "adp_ppr": float(place), "gp": 17.0}
        rows.append(row)
    return rows


def season_totals(season: Season) -> list[dict[str, Any]]:
    rows = []
    for p in season.players.values():
        row = sleeper_row(p, 1)
        total = round(sum(scored(p, week) for week in range(1, 18)), 2)
        row["stats"] = {"pts_std": total, "pts_ppr": total, "gp": 17.0}
        rows.append(row)
    return rows


def finished_season(api: TestClient, fake: FakeSleeperAPI, season: Season) -> dict[str, Any]:
    """The same league once its season is over: its draft replayed, and the best team it
    could have drafted."""

    def answer(request: httpx.Request) -> httpx.Response:
        last = int(request.url.path.rsplit("/", 1)[1])
        if last == SEASON:
            return httpx.Response(200, json=season_totals(season))
        return httpx.Response(200, json=[sleeper_row(p, last) for p in season.players.values()])

    # The same patterns as mock_stats's, so these take their place.
    fake.router.get(url__regex=r".*/stats/nfl/.*").mock(side_effect=answer)
    fake.router.get(url__regex=r".*/projections/.*").mock(
        return_value=httpx.Response(200, json=season_rows(season))
    )
    fake.responses["/state/nfl"] = {"season": str(SEASON + 1), "season_type": "off", "week": 0}
    out: dict[str, Any] = {}
    for path in (
        "rewind",
        "rewind/espn/drafts",
        f"rewind/espn/{LEAGUE}/{SEASON}",
        f"rewind/espn/{LEAGUE}/{SEASON}/hindsight",
    ):
        response = api.get(f"/api/v1/{path}")
        assert response.status_code == 200, f"{path}: {response.status_code} {response.text}"
        out[path] = response.json()
    return out


def nfl_pages(api: TestClient) -> dict[str, Any]:
    """ "Touchdown luck" and "Playing time", and who in the league has each player."""
    out: dict[str, Any] = {}
    for path in (
        "touchdown-luck?position=all&weeks=season",
        "nfl/roles",
    ):
        response = api.get(f"/api/v1/{path}")
        assert response.status_code == 200, f"{path}: {response.status_code} {response.text}"
        out[path] = response.json()
    return out


def build() -> dict[str, Any]:
    season = Season()
    # A made-up week has a few hundred players: the checks for a short answer stand down,
    # as they do in the tests (tests/conftest.py).
    real = espn_whole.MIN_TEAMS, whole.MIN_PROJECTED, whole.MIN_INJURED
    espn_whole.MIN_TEAMS, whole.MIN_PROJECTED, whole.MIN_INJURED = 99, 0, 0
    try:
        with respx.mock(assert_all_called=False) as router, TemporaryDirectory() as kept:
            fake = FakeSleeperAPI(router)
            mock_stats(fake, season)
            own, rewind = Path(kept, "own"), Path(kept, "rewind")
            touchdown_files(own, season)
            draft_positions(rewind, season)
            app = create_app(
                Settings(
                    environment="test",
                    api_requests_per_minute=100_000,
                    own_week_dir=own,
                    rewind_dir=rewind,
                    # No page here asks for a whole-draft plan, and a server that offers
                    # them compiles the planner as it starts: 15 s of one processor on a
                    # fresh checkout, which took the test of this file over its limit.
                    planner_seconds=0,
                )
            )
            app.state.game_lines = Lines()
            app.state.game_clock = GameClock(clock_feed, lambda: NOW)
            with TestClient(app) as api:
                app.state.advice = SimpleNamespace(players=Index(season))
                app.state.sleeper_players = Index(season)
                # Its own client: the app's keeps what week it is for a minute of real time.
                app.state.rewind = RewindService(SleeperClient(), rewind, InlineRunner())
                with time_machine.travel(READ_AT, tick=False):
                    for name, snapshot in (
                        ("waivers", waivers_snapshot(season)),
                        ("transactions", history_snapshot(season)),
                        ("rivalries", rivalries_snapshot(season)),
                    ):
                        sent = api.post(f"/api/v1/espn/leagues/{LEAGUE}/{name}", json=snapshot)
                        assert sent.status_code == 200, f"{name}: {sent.text}"
                with time_machine.travel(NOW, tick=False):
                    found = answers(api, season)
                    listed = api.get("/api/v1/espn/leagues").json()
                    practice = api.get("/api/v1/practice/espn-leagues")
                    found_nfl = nfl_pages(api)
                    table = found_nfl["touchdown-luck?position=all&weeks=season"]
                    ids = ",".join(row["playerId"] for row in table["more"] + table["fewer"])
                    # Who has each of them, filed under the path alone: any order of ids.
                    owners = api.get(f"/api/v1/espn/leagues/{LEAGUE}/owners", params={"ids": ids})
                    assert owners.status_code == 200, owners.text
                    found["owners"] = owners.json()
                    beside = {path: ask_beside(api, path) for path in BESIDE}
                    # Last: these add leagues of their own to the server's list.
                    playoffs = brackets(api, season)
                with time_machine.travel(datetime(2027, 1, 12, 18, tzinfo=UTC), tick=False):
                    found_nfl |= finished_season(api, fake, season)
    finally:
        espn_whole.MIN_TEAMS, whole.MIN_PROJECTED, whole.MIN_INJURED = real
    return {
        "leagueId": LEAGUE,
        "now": NOW.isoformat().replace("+00:00", "Z"),
        "myTeam": MINE,
        "noPicture": str(next(p for p, v in season.players.items() if v["name"] == NO_PICTURE)),
        "leagues": listed,
        "practiceLeagues": practice.json() if practice.status_code == 200 else [],
        "answers": found,
        "nfl": found_nfl,
        "playoffs": playoffs,
        "beside": beside,
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m tests.espn_e2e_league OUT.json")
    out = Path(sys.argv[1])
    data = build()
    out.write_text(json.dumps(data, separators=(",", ":"), sort_keys=True) + "\n", "utf-8")
    print(f"{out}: {len(data['answers'])} answers, {out.stat().st_size / 1024:.0f} KB")
