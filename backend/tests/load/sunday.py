"""A Sunday morning in season, for the load test (issue #1108).

``python -m tests.load.run --sunday N``: N accounts, each with one Sleeper league of its
own (12 teams, made up), open Lineup and then Waivers within ``--window`` seconds (ten
minutes by default); half have phone alerts on. The fake Sleeper answers after a
realistic time and counts every call. The report holds the share of requests refused,
the slowest 10%, Sleeper calls per account, and when the last alert went out.

Nothing leaves the machine: the server is a process of its own (``sunday_serve``), the
push service and Sleeper are stand-ins on local ports.

With ``--stay S`` each page then stays open for S seconds and reads its lineup again, every
five minutes. With ``--live`` the games are on (:mod:`tests.load.sunday_live`): an open
page reads every half minute, as the site does then, and a third of the leagues are ESPN.
"""

from __future__ import annotations

import json
import random
import re
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from tests.chaos.fake_sleeper import FakeSleeper
from tests.conftest import SLEEPER_FIXTURES
from tests.espn_helpers import whole_list
from tests.espn_replay import load

SEASON = "2026"
WEEK = 16
"""The Sunday: week 16 of 2026 (27 December)."""
BRACKET = [
    {"r": 1, "m": 1, "t1": 4, "t2": 5, "w": 4, "l": 5},
    {"r": 1, "m": 2, "t1": 3, "t2": 6, "w": 3, "l": 6},
    {"r": 2, "m": 3, "t1": 1, "t2": 4, "t2_from": {"w": 1}, "w": None, "l": None},
    {"r": 2, "m": 4, "t1": 2, "t2": 3, "t2_from": {"w": 2}, "w": None, "l": None},
    {"r": 3, "m": 5, "t1": None, "t2": None, "t1_from": {"w": 3}, "t2_from": {"w": 4},
     "w": None, "l": None, "p": 1},
]  # fmt: skip
"""Every league's playoffs: week 16 is the semifinals."""
TEAMS = 12
LEAGUE_BASE = 1_190_000_000_000_000_000
USER_BASE = 770_000_000_000
ALERT_START = "2026-12-27T17:20:00+00:00"
"""What the alert loop's clock says when the run starts (Sunday 11:20 a.m. in Chicago):
the first kickoff is 40 minutes away, inside the window swaps are alerted in."""
FIRST_KICKOFF = "2026-12-27T18:00:00+00:00"
SLOTS = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"]
BENCH = 6
POOL_LIMITS = {"QB": 2, "RB": 5, "WR": 6, "TE": 2, "K": 1, "DEF": 1}

# 16 games of one NFL week, away @ home, by team codes in the player lists.
_TEAMS = [
    "ARI", "ATL", "BAL", "BUF", "CAR", "CHI", "CIN", "CLE", "DAL", "DEN", "DET", "GB",
    "HOU", "IND", "JAX", "KC", "LAC", "LAR", "LV", "MIA", "MIN", "NE", "NO", "NYG",
    "NYJ", "PHI", "PIT", "SEA", "SF", "TB", "TEN", "WAS",
]  # fmt: skip


def league_id(n: int) -> str:
    return str(LEAGUE_BASE + n * 10)


def user_id(n: int, team: int) -> str:
    return str(USER_BASE + n * 100 + team)


def username(n: int) -> str:
    return f"sunday{n}"


def scores_feed() -> list[dict[str, Any]]:
    """Sleeper's list of the week's games: the early slate, one afternoon, one night."""
    games = []
    for i in range(16):
        hour = "2026-12-27T18:00:00+00:00"
        if i == 14:
            hour = "2026-12-27T21:25:00+00:00"
        if i == 15:
            hour = "2026-12-28T01:20:00+00:00"
        games.append(
            {
                "game_id": f"2026{WEEK:02d}{i:02d}",
                "metadata": {
                    "away_team": _TEAMS[2 * i],
                    "home_team": _TEAMS[2 * i + 1],
                    "date_time": hour,
                },
            }
        )
    return games


class Template:
    """One made-up league's data; each account's league is this with its own ids."""

    def __init__(self) -> None:
        folder = SLEEPER_FIXTURES / "mock_real_10x15"
        rows = json.loads((folder / "projections_2026.json").read_text())
        players = load("sleeper_players.json")
        self.players = players
        self.rows = [r for r in rows if r.get("player_id") in players]
        position = {r["player_id"]: r["player"]["position"] for r in self.rows}
        self.position = position
        self.season_points = {r["player_id"]: r["stats"].get("pts_std") or 0.0 for r in self.rows}
        board = sorted(self.rows, key=lambda r: r["stats"].get("adp_std") or 999)
        rosters: list[list[str]] = [[] for _ in range(TEAMS)]
        taken: set[str] = set()
        for n in range(TEAMS * 15):
            round_no, i = divmod(n, TEAMS)
            team = i if round_no % 2 == 0 else TEAMS - 1 - i
            have = [position[p] for p in rosters[team]]
            for r in board:
                p = r["player_id"]
                if p in taken or have.count(position[p]) >= POOL_LIMITS.get(position[p], 0):
                    continue
                taken.add(p)
                rosters[team].append(p)
                break
        self.rosters = rosters
        self.taken = taken
        rng = random.Random(7)  # noqa: S311
        self.week_points: dict[tuple[str, int], float] = {}
        for r in self.rows:
            for week in range(1, WEEK):
                self.week_points[(r["player_id"], week)] = round(
                    max(0.0, rng.gauss((r["stats"].get("pts_std") or 0) / 17, 5)), 2
                )

    def starters(self, team: int) -> list[str]:
        # The account's own team (the first) starts its worst players: better ones sit on
        # the bench, so Lineup has swaps to show and the alert has something to say.
        sign = 1 if team == 0 else -1
        pool = sorted(self.rosters[team], key=lambda p: sign * self.season_points[p])
        out: list[str] = []
        for slot in SLOTS:
            for p in pool:
                ok = self.position[p] == slot or (
                    slot == "FLEX" and self.position[p] in ("RB", "WR", "TE")
                )
                if p not in out and ok:
                    out.append(p)
                    break
            else:
                out.append("0")
        return out

    def rosters_json(self, n: int) -> list[dict[str, Any]]:
        return [
            {
                "roster_id": t + 1,
                "owner_id": user_id(n, t + 1),
                "league_id": league_id(n),
                "co_owners": None,
                "players": self.rosters[t],
                "starters": self.starters(t),
                "reserve": None,
                "settings": {
                    "wins": 7,
                    "losses": 7,
                    "ties": 0,
                    "fpts": 1500 + t,
                    "fpts_decimal": 0,
                    "fpts_against": 1490 + t,
                    "fpts_against_decimal": 0,
                    "waiver_budget_used": t,
                    "waiver_position": t + 1,
                    "total_moves": 0,
                },
            }
            for t in range(TEAMS)
        ]

    def matchups_json(self, week: int) -> list[dict[str, Any]]:
        out = []
        rot = list(range(1, TEAMS))
        k = (week - 1) % (TEAMS - 1)
        order = [0, *(rot[k:] + rot[:k])]
        for m in range(TEAMS // 2):
            for t in (order[m], order[TEAMS - 1 - m]):
                starters = self.starters(t)
                done = week < WEEK
                points = [self.week_points.get((p, week), 0.0) if done else 0.0 for p in starters]
                out.append(
                    {
                        "roster_id": t + 1,
                        "matchup_id": m + 1,
                        "points": round(sum(points), 2),
                        "custom_points": None,
                        "starters": starters,
                        "players": self.rosters[t],
                        "players_points": {
                            p: (self.week_points.get((p, week), 0.0) if done else 0.0)
                            for p in self.rosters[t]
                        },
                        "starters_points": points,
                    }
                )
        return out

    def league_json(self, n: int) -> dict[str, Any]:
        return {
            "league_id": league_id(n),
            "name": f"Sunday League {n}",
            "season": SEASON,
            "status": "in_season",
            "sport": "nfl",
            "total_rosters": TEAMS,
            "draft_id": league_id(n) + "9",
            "previous_league_id": "0",
            "roster_positions": [*SLOTS, *["BN"] * BENCH],
            "scoring_settings": {"rec": 1.0, "pass_yd": 0.04, "pass_td": 4, "pass_int": -1,
                                 "rush_yd": 0.1, "rush_td": 6, "rec_yd": 0.1, "rec_td": 6,
                                 "fum_lost": -2, "fgm": 3, "xpm": 1, "sack": 1, "int": 2,
                                 "fum_rec": 2, "def_td": 6},
            "settings": {
                "type": 0,
                "best_ball": 0,
                "num_teams": TEAMS,
                "waiver_type": 2,
                "waiver_budget": 100,
                "waiver_day_of_week": 2,
                "playoff_week_start": 15,
                "playoff_teams": 6,
                "trade_deadline": 11,
                "last_scored_leg": WEEK - 1,
                "leg": WEEK,
                "reserve_slots": 1,
            },
        }  # fmt: skip

    def users_json(self, n: int) -> list[dict[str, Any]]:
        return [
            {
                "user_id": user_id(n, t),
                "username": username(n) if t == 1 else f"mgr{n}x{t}",
                "display_name": f"Manager {t}",
                "metadata": {"team_name": f"Team {t}"},
            }
            for t in range(1, TEAMS + 1)
        ]

    def draft_json(self, n: int) -> dict[str, Any]:
        return {
            "draft_id": league_id(n) + "9",
            "league_id": league_id(n),
            "type": "snake",
            "status": "complete",
            "season": SEASON,
            "sport": "nfl",
            "start_time": 1_756_600_000_000,
            "settings": {"teams": TEAMS, "rounds": 15, "slots_qb": 1, "slots_rb": 2,
                         "slots_wr": 2, "slots_te": 1, "slots_flex": 1, "slots_k": 1,
                         "slots_def": 1, "slots_bn": BENCH},
            "metadata": {"scoring_type": "ppr", "name": "Sunday draft"},
            "draft_order": {user_id(n, t): t for t in range(1, TEAMS + 1)},
            "slot_to_roster_id": {str(t): t for t in range(1, TEAMS + 1)},
        }  # fmt: skip

    def picks_json(self, n: int) -> list[dict[str, Any]]:
        out = []
        for i in range(15 * TEAMS):
            round_no, slot = divmod(i, TEAMS)
            team = slot if round_no % 2 == 0 else TEAMS - 1 - slot
            p = self.rosters[team][round_no]
            info = self.players[p]
            out.append(
                {
                    "draft_id": league_id(n) + "9",
                    "pick_no": i + 1,
                    "round": round_no + 1,
                    "draft_slot": team + 1,
                    "roster_id": team + 1,
                    "picked_by": user_id(n, team + 1),
                    "player_id": p,
                    "is_keeper": None,
                    "metadata": {
                        "first_name": info.get("first_name", ""),
                        "last_name": info.get("last_name", ""),
                        "position": self.position[p],
                        "team": info.get("team"),
                        "amount": "",
                    },
                }
            )
        return out

    def week_rows(self, week: int, projected: bool) -> list[dict[str, Any]]:
        out = []
        for r in self.rows:
            p = r["player_id"]
            points = r["stats"].get("pts_std") or 0
            if projected:
                stats = {"pts_std": round(points / 17, 2), "pts_ppr": round(points / 17, 2)}
            elif week < WEEK:
                stats = {"pts_std": self.week_points[(p, week)], "gp": 1}
            else:
                continue
            out.append({**r, "week": week, "stats": stats})
        return out


_USER_DRAFTS = re.compile(r"^/user/(\d+)/drafts/nfl/(\d{4})$")
_USER_LEAGUES = re.compile(r"^/user/(\d+)/leagues/nfl/(\d{4})$")
_LEAGUE = re.compile(
    r"^/league/(\d+)(?:/(users|rosters|drafts|traded_picks|winners_bracket|matchups/\d+"
    r"|transactions/\d+))?$"
)
_DRAFT = re.compile(r"^/draft/(\d+)(?:/(picks|traded_picks))?$")


def _account_of(raw: int) -> int:
    return (raw - LEAGUE_BASE) // 10


class SundaySleeper(FakeSleeper):
    """A Sleeper that answers after a realistic time, serves a league per account and
    counts every call by account (and by kind of call)."""

    def __init__(self, accounts: int, *, latency: float = 0.06, seed: int = 11) -> None:
        super().__init__()
        self.template = Template()
        self.accounts = accounts
        self.latency = latency
        self._rng = random.Random(seed)  # noqa: S311
        self.by_account: Counter[int] = Counter()
        self.by_kind: Counter[str] = Counter()
        self.unknown: Counter[str] = Counter()
        self.times: list[float] = []
        """When each call came."""
        self._cache: dict[str, bytes] = {}
        t = self.template
        self.responses["/state/nfl"] = {
            "season": SEASON,
            "league_season": SEASON,
            "season_type": "regular",
            "week": WEEK,
            "leg": WEEK,
            "display_week": WEEK,
            "previous_season": "2025",
        }
        self.responses["/players/nfl"] = whole_list(t.players)
        self.responses["/players/nfl/trending/add"] = []
        self.projections[SEASON] = t.rows
        # Owned percent, asked with the free players: the real list has a few hundred.
        shares = {r["player_id"]: {"owned": 40.0, "started": 20.0} for r in t.rows[:700]}
        for week in range(1, WEEK + 1):
            self.responses[f"/players/nfl/research/regular/{SEASON}/{week}"] = shares

    def __enter__(self) -> SundaySleeper:
        super().__enter__()
        return self

    def _answer(self, path: str) -> tuple[int, bytes]:
        with self._lock:
            self.calls += 1
            self.times.append(time.monotonic())
            delay = max(0.01, self._rng.lognormvariate(0, 0.5) * self.latency)
        time.sleep(delay)
        clean = path.split("?")[0].rstrip("/")
        body = self._route(clean)
        if body is not None:
            return 200, body
        key = clean.removeprefix("/v1")
        with self._lock:
            if key in self.responses:
                return 200, json.dumps(self.responses[key]).encode()
            if re.fullmatch(r"/(projections|stats)/nfl/\d{4}", key):
                return 200, json.dumps(self.projections.get(key[-4:], [])).encode()
            self.unknown[re.sub(r"\d{6,}", "N", clean)] += 1
        return 200, b"null"

    def _count(self, account: int | None, kind: str) -> None:
        with self._lock:
            self.by_kind[kind] += 1
            if account is not None and 0 <= account < self.accounts:
                self.by_account[account] += 1

    def _route(self, path: str) -> bytes | None:
        t = self.template
        if path.startswith("/v1"):
            path = path[3:]
            m = _USER_LEAGUES.match(path)
            if m:
                n = int(m[1]) // 100 - USER_BASE // 100
                self._count(n, "user leagues")
                return json.dumps([t.league_json(n)] if 0 <= n < self.accounts else []).encode()
            m = _USER_DRAFTS.match(path)
            if m:
                n = int(m[1]) // 100 - USER_BASE // 100
                self._count(n, "user drafts")
                return self._league_part(n, "drafts") if 0 <= n < self.accounts else b"[]"
            m = re.match(r"^/user/([A-Za-z0-9_]+)$", path)
            if m:
                key = m[1]
                found: int | None = None
                if key.startswith("sunday") and key[6:].isdigit():
                    found = int(key[6:])
                elif key.isdigit():
                    found = int(key) // 100 - USER_BASE // 100
                self._count(found, "user")
                if found is None or not 0 <= found < self.accounts:
                    return b"null"
                return json.dumps(t.users_json(found)[0] | {"username": username(found)}).encode()
            m = _LEAGUE.match(path)
            if m:
                n = _account_of(int(m[1]))
                if not 0 <= n < self.accounts:
                    return b"null"
                what = m[2] or "league"
                self._count(n, what.split("/")[0])
                return self._league_part(n, what)
            m = _DRAFT.match(path)
            if m:
                n = _account_of(int(m[1]) // 10)
                if not 0 <= n < self.accounts:
                    return b"null"
                self._count(n, "draft " + (m[2] or ""))
                if m[2] == "picks":
                    return json.dumps(t.picks_json(n)).encode()
                if m[2] == "traded_picks":
                    return b"[]"
                return json.dumps(t.draft_json(n)).encode()
            if path in ("/state/nfl",) or path.startswith("/players/nfl"):
                self._count(None, path.split("?")[0].strip("/").replace("/", " ")[:24])
            return None
        m = re.match(r"^/(projections|stats)/nfl/(\d{4})(?:/(\d+))?$", path)
        if m:
            self._count(None, f"{m[1]} {'week' if m[3] else 'season'}")
            if m[3] is not None:
                return json.dumps(t.week_rows(int(m[3]), m[1] == "projections")).encode()
            return None
        m = re.match(r"^/scores/nfl/regular/(\d{4})/(\d+)$", path)
        if m:
            self._count(None, "scores")
            return json.dumps(scores_feed()).encode()
        if path == "/lines/available":
            self._count(None, "lines")
            return b"[]"
        return None

    def _league_part(self, n: int, what: str) -> bytes:
        t = self.template
        if what == "league":
            return json.dumps(t.league_json(n)).encode()
        if what == "users":
            return json.dumps(t.users_json(n)).encode()
        if what == "rosters":
            return json.dumps(t.rosters_json(n)).encode()
        if what == "drafts":
            return json.dumps([t.draft_json(n)]).encode()
        if what == "winners_bracket":
            return json.dumps(BRACKET).encode()
        if what == "traded_picks":
            return b"[]"
        kind, _, week = what.partition("/")
        if kind == "matchups":
            return json.dumps(t.matchups_json(int(week))).encode()
        return b"[]"  # no transactions: the league is quiet


class PushService:
    """Stands in for the browsers' push services: takes every message, notes when."""

    def __init__(self) -> None:
        self.arrivals: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(length)
                with outer._lock:
                    outer.arrivals.setdefault(self.path, []).append(time.monotonic())
                self.send_response(201)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_: object) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    def __enter__(self) -> PushService:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()
        self._server.server_close()


# ------------------------------------------------------------------ the run
ALERT_KEYS = {
    "p256dh": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",  # noqa: E501
    "auth": "BTBZMqHH6r4Tts7J_aSIgg",
}  # a made-up phone's keys (the stand-in push service never opens a message)


IMAGE_MEMORY = {
    "MALLOC_ARENA_MAX": "2",
    "MALLOC_TRIM_THRESHOLD_": "131072",
    "MALLOC_MMAP_THRESHOLD_": "131072",
}
"""How the image has glibc hand freed memory back (backend/Dockerfile; the test compares
the two). Without these the server's peak is far above what it is where it runs."""


def address(n: int) -> str:
    return f"10.20.{n // 250}.{n % 250 + 1}"


async def _ask(
    http: Any, n: int, headers: dict[str, str], path: str, step: str, t0: float
) -> tuple[dict[str, Any], Any]:
    """One read: what to note of it, and the answer's body when it was a good one."""
    began = time.monotonic()
    body = None
    try:
        answer = await http.get(path, headers=headers, timeout=60)
        code, note = answer.status_code, ""
        if code == 200:
            body = answer.json()
        else:
            note = answer.text[:140]
    except Exception as exc:  # a timeout or a dropped connection is a refusal too
        code, note = 0, type(exc).__name__
    row = {
        "account": n,
        "step": step,
        "code": code,
        "seconds": time.monotonic() - began,
        "at": began - t0,
        "note": note,
    }
    return row, body


def _paths(n: int, espn: bool) -> dict[str, str]:
    if espn:
        base = "/api/v1/espn/leagues"
        league = f"{base}/{2_000_000 + n}"
        return {"leagues": base, "lineup": f"{league}/lineup", "waivers": f"{league}/waivers"}
    league, who = f"/api/v1/sleeper/leagues/{league_id(n)}", username(n)
    return {
        "leagues": f"/api/v1/sleeper/users/{who}/leagues",
        "lineup": f"{league}/lineup?user={who}",
        "waivers": f"{league}/waivers?user={who}",
    }


def _seen(row: dict[str, Any], body: Any) -> None:
    """What of the live pieces a lineup answer held."""
    live = body.get("live") if isinstance(body, dict) else None
    if not isinstance(live, dict):
        return
    row["counted"] = "countedSince" in live
    row["minutes"] = "minutesLeft" in live
    seats = body.get("best") or []
    row["lines"] = any((s.get("player") or {}).get("line") for s in seats)


async def _person(
    http: Any,
    n: int,
    key: str,
    start_in: float,
    t0: float,
    out: list[dict[str, Any]],
    *,
    stay: float = 0.0,
    pace: float = 300.0,
    espn: bool = False,
    this_week: bool = False,
) -> None:
    """One account opens Lineup, then Waivers (what a person does on a Sunday), and then,
    with ``stay``, leaves a page open that reads its lineup again every ``pace`` seconds.
    ``this_week``: the second page is This week, which asks for both at once."""
    import asyncio

    await asyncio.sleep(start_in)
    headers = {"Authorization": f"Bearer {key}", "X-Real-IP": address(n)}
    paths = _paths(n, espn)
    opened = time.monotonic()

    async def ask(name: str, step: str | None = None) -> tuple[dict[str, Any], Any]:
        row, body = await _ask(http, n, headers, paths[name], step or name, t0)
        if name == "lineup":
            _seen(row, body)
        out.append(row)
        return row, body

    await ask("leagues")
    first, _ = await ask("lineup")
    if first["code"] != 200:
        return  # the page would show its error; the person does not go on
    if not this_week:
        await ask("waivers")
    else:
        rows: list[dict[str, Any]] = []
        both = [_ask(http, n, headers, paths[x], x, t0) for x in ("lineup", "waivers")]
        for row, _ in await asyncio.gather(*both):
            rows.append(row)
        worst = next((r for r in rows if r["code"] != 200), rows[0])
        out.append({**worst, "step": "thisWeek", "seconds": max(r["seconds"] for r in rows)})
    while time.monotonic() + pace < opened + stay:
        await asyncio.sleep(pace)
        await ask("lineup", "again")


def _spread(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"p50": None, "p90": None, "p95": None, "max": None, "slowest10mean": None}
    ordered = sorted(values)
    p95 = ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))]
    top = ordered[int(0.9 * len(ordered)) :] or ordered[-1:]
    return {
        "p50": round(ordered[len(ordered) // 2], 2),
        "p90": round(ordered[min(len(ordered) - 1, int(0.9 * len(ordered)))], 2),
        "p95": round(p95, 2),
        "max": round(ordered[-1], 2),
        "slowest10mean": round(sum(top) / len(top), 2),
    }


def _busiest_minute(times: list[float]) -> int:
    """The most calls in any 60 seconds."""
    most, first = 0, 0
    for i, at in enumerate(times):
        while at - times[first] >= 60.0:
            first += 1
        most = max(most, i - first + 1)
    return most


async def run_sunday(args: Any) -> dict[str, Any]:
    import asyncio
    import contextlib
    import shutil
    import signal
    import sys
    from datetime import UTC, datetime
    from pathlib import Path
    from tempfile import TemporaryDirectory

    import httpx

    from tests.chaos.harness import Server
    from tests.load import sunday_live
    from tests.load.run import Usage
    from tests.load.sunday_serve import ADMIN_TOKEN

    accounts = int(args.sunday)
    visit = bool(getattr(args, "visit", False))
    live = args.live or visit
    alerted = accounts // 2
    started = datetime.now(UTC)
    pace = args.pace or (sunday_live.LIVE_SECONDS if live else sunday_live.USUAL_SECONDS)
    espn = {n for n in range(accounts) if live and sunday_live.plays_espn(n)}
    stand_in = sunday_live.LiveSleeper(accounts, started) if live else SundaySleeper(accounts)
    with TemporaryDirectory() as tmp_dir, stand_in as fake, PushService() as push:
        tmp = Path(tmp_dir)
        (tmp / "data").mkdir()
        (tmp / "models").mkdir()
        env = {
            **IMAGE_MEMORY,
            "ONTHECLOCK_CLIENT_IP_HEADER": "X-Real-IP",
            "ONTHECLOCK_SUNDAY_DATA": str(tmp / "data"),
            "ONTHECLOCK_SUNDAY_PUSH": str(push.port),
            "ONTHECLOCK_ADVICE_WORKERS": str(args.advice_workers),
            "ONTHECLOCK_MAX_ADVISED_DRAFTS": str(args.max_advised),
        }
        if live:
            env["ONTHECLOCK_SUNDAY_LIVE"] = started.isoformat()
        if args.cpus:
            env["OTC_CHAOS_SERVER_CPUS"] = args.cpus
        server = Server(
            f"http://127.0.0.1:{fake.port}",
            tmp / "models",
            tmp / "server.log",
            env=env,
            module="tests.load.sunday_serve",
        )
        server.start()
        assert server.process is not None
        usage = Usage(server.process.pid)
        stop = asyncio.Event()
        watcher = asyncio.create_task(usage.watch(stop))
        try:
            base = f"http://127.0.0.1:{server.port}"
            async with httpx.AsyncClient(base_url=base, timeout=60) as http:
                keys: dict[int, str] = {}
                admin = {"Authorization": f"Bearer {ADMIN_TOKEN}", "X-Real-IP": "10.9.9.9"}
                for n in range(accounts):
                    made = await http.post(
                        "/api/v1/admin/accounts", json={"name": username(n)}, headers=admin
                    )
                    made.raise_for_status()
                    keys[n] = made.json()["key"]
                setup_problems: list[str] = []
                reads = sunday_live.espn_reads(fake.template, visit) if espn else []
                for n in sorted(espn):
                    headers = {"Authorization": f"Bearer {keys[n]}", "X-Real-IP": address(n)}
                    for what, upload in reads:
                        sent = await http.post(
                            f"/api/v1/espn/leagues/{sunday_live.espn_league_id(n)}/{what}",
                            json=upload,
                            headers=headers,
                        )
                        if sent.status_code != 200:
                            setup_problems.append(
                                f"espn {what}: {sent.status_code} {sent.text[:100]}"
                            )
                for n in range(alerted):
                    headers = {"Authorization": f"Bearer {keys[n]}", "X-Real-IP": address(n)}
                    device = {"endpoint": f"http://127.0.0.1:{push.port}/{n}", "keys": ALERT_KEYS}
                    one = await http.post("/api/v1/alerts/devices", json=device, headers=headers)
                    two = await http.post(
                        "/api/v1/alerts/all",
                        json={
                            "on": True,
                            "waivers": True,
                            "username": username(n),
                            "timeZone": "America/Chicago",
                        },
                        headers=headers,
                    )
                    for step, answer in (("device", one), ("all", two)):
                        if answer.status_code != 200:
                            setup_problems.append(
                                f"{step}: {answer.status_code} {answer.text[:100]}"
                            )
                setup_calls = fake.calls
                fake.by_account.clear()
                fake.by_kind.clear()
                fake.times.clear()
                cpu_before, t0 = usage.cpu_seconds(), time.monotonic()
                rng = random.Random(5)  # noqa: S311
                results: list[dict[str, Any]] = []
                people = sunday_live.visit_person if visit else _person
                extra: dict[str, Any] = {} if visit else {"this_week": live}
                await asyncio.gather(
                    *(
                        people(
                            http,
                            n,
                            keys[n],
                            rng.uniform(0, args.window),
                            t0,
                            results,
                            stay=args.stay,
                            pace=pace,
                            espn=n in espn,
                            **extra,
                        )
                        for n in range(accounts)
                    )
                )
                pages_done = time.monotonic() - t0
                # The alert loop checks 30 s after the start and every 5 minutes: wait
                # for the checks that fall in the first window to have run and sent.
                until = t0 + max(args.window, 0) + args.alert_wait
                while time.monotonic() < until:  # noqa: ASYNC110
                    await asyncio.sleep(2)
                elapsed = time.monotonic() - t0
                cpu = (usage.cpu_seconds() - cpu_before) / elapsed
                health = (await http.get("/healthz")).json()
        finally:
            stop.set()
            watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher
            server.stop(signal.SIGKILL)
            if args.server_log is not None:
                shutil.copyfile(tmp / "server.log", args.server_log)
            lines = [
                ln for ln in server.tail().splitlines() if " ERROR " in ln or "nfl games:" in ln
            ]
            if lines:
                print("server errors (last):", *lines[-5:], sep="\n  ", file=sys.stderr)
        arrivals = sorted(t for times in push.arrivals.values() for t in times)
        pages = [r for r in results if r["step"] != "leagues"]
        refused = [r for r in pages if r["code"] != 200]
        by_account = [fake.by_account[n] for n in range(accounts)]
        lineups = [r for r in pages if r["code"] == 200 and r["account"] in espn]
        return {
            "sunday": accounts,
            "live": live,
            "visit": visit,
            "staySeconds": args.stay,
            "paceSeconds": pace if args.stay else None,
            "espnAccounts": len(espn),
            "withAlerts": alerted,
            "windowSeconds": args.window,
            "cpus": args.cpus,
            "pagesFinishedAfter": round(pages_done, 1),
            "requests": len(results),
            "pageRequests": len(pages),
            "refused": len(refused),
            "refusedShare": round(len(refused) / max(1, len(pages)), 3),
            "accountsWithARefusal": len({r["account"] for r in refused}),
            "refusedBy": dict(Counter(f"{r['code']} {r['step']}" for r in refused).most_common()),
            "refusalNotes": sorted(
                {f"{r['code']} {r.get('route', r['step'])} {r['note'][:80]}" for r in refused}
            )[:5],
            "seconds": {
                step: _spread(
                    [r["seconds"] for r in pages if r["step"] == step and r["code"] == 200]
                )
                for step in (
                    ("thisWeek", *sunday_live.VISIT_PAGES, "again")
                    if visit
                    else ("lineup", "thisWeek", "again")
                    if live
                    else ("lineup", "waivers", "again")
                )
            },
            "answersWith": {
                "statLines": sum(1 for r in pages if r.get("lines")),
                "minutesLeft": sum(1 for r in pages if r.get("minutes")),
                "espnCounted": sum(1 for r in lineups if r.get("counted")),
                "espnLineups": sum(1 for r in lineups if "counted" in r),
            },
            "callsPerMinute": {
                "mean": round(len(fake.times) * 60 / elapsed),
                "busiest": _busiest_minute(sorted(fake.times)),
            },
            "sleeperCallsSetup": setup_calls,
            "sleeperCalls": sum(by_account),
            "sleeperCallsPerAccount": {
                "mean": round(sum(by_account) / max(1, accounts), 1),
                "max": max(by_account, default=0),
            },
            "sleeperCallsByKind": dict(fake.by_kind.most_common(12)),
            "unknownPaths": dict(fake.unknown.most_common(8)),
            "statsBytes": getattr(fake, "stats_bytes", None),
            "alertsSent": len(arrivals),
            "alertAccountsReached": len(push.arrivals),
            "lastAlertAfterStart": None if not arrivals else round(arrivals[-1] - t0, 1),
            "firstAlertAfterStart": None if not arrivals else round(arrivals[0] - t0, 1),
            "setupProblems": setup_problems[:3],
            "cpuCores": round(cpu, 2),
            "peakMemoryMb": round(usage.peak_rss_mb),
            "health": health.get("health"),
            "alerts": health.get("alerts"),
        }
