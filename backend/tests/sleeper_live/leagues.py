"""Every Sleeper League route of this commit's server, on real public leagues in season
(issue #610, docs/SLEEPER_MOCK_TEST.md).

    cd backend && uv run python -m tests.sleeper_live.leagues

Finds a few public leagues of different kinds (from the people in Sleeper's own
documentation examples), starts the server in this process, reading the real Sleeper,
and calls every League route in its OpenAPI document on each. Read-only, no account,
nothing from our live server. Ends green with "no season" outside weeks 1 to 17.

**The repository's logs are public, and these are strangers' leagues.** Nothing that
came from Sleeper is ever printed, except setting and roster slot names that look like
Sleeper's own field names. A league is "L1", "L2", ...; a problem is a fixed code, a
route and a number. The server's own logging and output are thrown away while it runs.

``OTC_SLEEPER_BREAK=field|stats|week`` breaks what Sleeper answers (a renamed field,
no weekly stats, a wrong week): the run must then fail.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import logging
import os
import re
import sys
import warnings
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import httpx
from pydantic import SecretStr

import ontheclock
import ontheclock.main as server
from ontheclock.adapters.ratelimit import Limiter
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.seasons import GUILLOTINE_TYPE, finished_week
from ontheclock.adapters.sleeper.weeks import NO_MATCHUPS, without_matchups
from ontheclock.config import Settings
from ontheclock.domain.enums import RosterSlot
from ontheclock.transactions.service import MAX_WEEK
from ontheclock.waivers.season_end import sleeper_over

API = "https://api.sleeper.app/v1"
TOKEN = "league-check-token-made-up"
BREAKS = ("field", "stats", "week")

DOC_DRAFTS = ("289646328508579840", "257270643320426496")
DOC_LEAGUES = ("289646328504385536",)
"""The finished 2018 draft and league Sleeper's own API documentation uses as examples."""

LAST_CHECKED_WEEK = 17
"""From this week on, finding no league still playing is no fault: they end in week 16 or
17 (docs/SLEEPER_MOCK_TEST.md)."""
MAX_CALLS = 450
"""Most real calls to Sleeper in one run; a usual run makes about 350."""
DISCOVERY_CALLS = 60
LEAGUES = 6
RUN_SECONDS = 900.0
ROUTE_SECONDS = 60.0
ROUTE_LIMITS = {
    "lineup": 35.0,
    "matchup": 35.0,
    "trade-analysis": 35.0,
    "trade-even": 35.0,
    "trade-ideas": 35.0,
    "trade-league": 35.0,
    "trade-three": 35.0,
    "waivers": 45.0,
}
MAY_REFUSE = frozenset(
    {"draft", "draft-report", "dynasty-roster", "keepers", "matchup", "playoff-odds",
     "power", "practice", "rivalries", "scouting", "season-preview", "transactions"}
)  # fmt: skip
"""History and draft routes may answer with their documented refusal (a league with no
finished draft, too few weeks played, not a dynasty league, no opponent this week). The
in-season pages may not: the league is."""
REFUSALS = frozenset({404, 409, 422})
NEEDS_MATCHUPS = frozenset({"history", "records"})
"""Pages made of games between two teams: a league with no matchups (guillotine, total
points) is refused in those words, and that is its right answer."""
HEALTHY_SHARE = 0.7
"""Of healthy starters whose team plays, the share that must have points."""

KINDS = (
    "standard",
    "superflex",
    "faab",
    "waiver order",
    "injured reserve",
    "team defense",
    "median game",
    "guillotine",
)

REQUIRED: Mapping[str, tuple[str, ...]] = {
    "state": ("season", "season_type", "week"),
    "league": ("league_id", "season", "status", "total_rosters", "roster_positions",
               "scoring_settings", "settings"),
    "league.settings": ("playoff_week_start", "playoff_teams", "waiver_type", "last_scored_leg"),
    "rosters": ("roster_id", "owner_id", "players", "starters", "settings"),
    "rosters.settings": ("wins", "losses", "ties", "fpts"),
    "users": ("user_id", "display_name"),
    "matchups": ("roster_id", "matchup_id", "points", "starters", "players"),
    "transactions": ("type", "status", "adds", "drops", "roster_ids", "leg"),
    "picks": ("pick_no", "round", "draft_slot", "player_id", "roster_id"),
    "rows": ("player_id", "stats", "player"),
    "rows.player": ("first_name", "last_name", "position", "team", "injury_status"),
}  # fmt: skip
"""The raw fields our models read, by kind of answer. One is missing when no object of
its kind, in any answer of the run, has it."""

_SETTING = re.compile(r"[a-z][a-z_]{1,39}")
_SLOT = re.compile(r"[A-Z][A-Z_]{1,19}")
_ID = re.compile(r"\d{1,25}")


# ------------------------------------------------------------------------------ report


@dataclass
class Report:
    """What may be printed: built only from our own words, numbers and league labels."""

    kinds: dict[str, tuple[str, ...]] = field(default_factory=dict)
    passed: Counter[str] = field(default_factory=Counter)
    tried: Counter[str] = field(default_factory=Counter)
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    calls: int = 0
    no_season: bool = False

    def problem(
        self, code: str, *, league: str = "run", route: str = "-", detail: str = ""
    ) -> None:
        self._add(self.problems, code, league, route, detail)

    def note(self, code: str, *, league: str = "run", route: str = "-", detail: str = "") -> None:
        self._add(self.notes, code, league, route, detail)

    def _add(self, lines: list[str], code: str, league: str, route: str, detail: str) -> None:
        line = f"{league} [{route}] {code}{': ' + detail if detail else ''}"
        if re.search(r"\d{6,}", line):
            line = f"{league} [{route}] {code}: (withheld)"
        if line not in lines:
            lines.append(line)

    def text(self) -> str:
        if self.no_season:
            return "no season: nothing to check"
        out = ["| League | Kind | Routes passed |", "|---|---|---|"]
        for label, kinds in self.kinds.items():
            out.append(
                f"| {label} | {', '.join(kinds)} | {self.passed[label]}/{self.tried[label]} |"
            )
        found = {k for kinds in self.kinds.values() for k in kinds}
        missing = [k for k in KINDS if k not in found]
        out.append("")
        out.append(f"Kinds not found: {', '.join(missing) or 'none'}. Sleeper calls: {self.calls}.")
        out += [f"FAIL {line}" for line in self.problems]
        out += [f"note {line}" for line in self.notes]
        out.append("result: failed" if self.problems else "result: ok")
        return "\n".join(out)


# ----------------------------------------------------------------------------- Sleeper


class CallBudgetError(httpx.HTTPError):
    pass


class Recorder(httpx.AsyncBaseTransport):
    """Between the server and Sleeper: each address is read once a run (so six leagues
    share the projections), calls are counted and capped, answers kept for the checks.
    ``breakage`` changes answers on the way through; past seasons are cut off for every
    league but ``history``, which bounds the calls."""

    def __init__(
        self, inner: httpx.AsyncBaseTransport, *, breakage: str = "", cap: int = MAX_CALLS
    ) -> None:
        self.inner = inner
        self.breakage = breakage
        self.cap = cap
        self.calls = 0
        self.answers: dict[str, tuple[int, Any]] = {}
        self.history: set[str] = set()
        self.keep_history = 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url.copy_remove_param("_"))
        if request.method != "GET":
            raise CallBudgetError("the check only reads")
        kept = self.answers.get(url)
        if kept is None:
            if self.calls >= self.cap:
                raise CallBudgetError("call budget reached")
            self.calls += 1
            response = await self.inner.handle_async_request(request)
            try:
                body = await response.aread()
            finally:
                await response.aclose()
            try:
                data = json.loads(body)
            except ValueError:
                data = None
            kept = (response.status_code, data)
            if response.status_code != 200:
                return httpx.Response(response.status_code)
            self.answers[url] = kept
        status, data = kept
        return httpx.Response(status, json=self.changed(request.url.path, data))

    def changed(self, path: str, data: Any) -> Any:
        path = path.removeprefix("/v1")
        match = re.fullmatch(r"/league/(\d+)", path)
        if match and isinstance(data, dict) and match[1] not in self.history:
            data = {**data, "previous_league_id": None}
        if self.breakage == "field" and path.endswith("/rosters") and isinstance(data, list):
            data = [
                {("player_list" if k == "players" else k): v for k, v in r.items()}
                for r in data
                if isinstance(r, dict)
            ]
        if self.breakage == "stats" and re.fullmatch(r"/stats/nfl/\d{4}/\d+", path):
            data = []
        if self.breakage == "week" and path == "/state/nfl" and isinstance(data, dict):
            week = data.get("week")
            if isinstance(week, int):
                data = {**data, "week": week - 3 if week > 3 else week + 3}
        return data

    def seen(self, pattern: str) -> Iterator[tuple[re.Match[str], Any]]:
        """Answers whose path matches, as the server got them."""
        for url, (_, data) in list(self.answers.items()):
            path = httpx.URL(url).path
            match = re.fullmatch(pattern, path.removeprefix("/v1"))
            if match:
                yield match, self.changed(path, data)


def _dicts(value: object) -> list[dict[str, Any]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _ids(value: object) -> list[str]:
    return [str(v) for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _int(value: object) -> int:
    return value if isinstance(value, int) else 0


# --------------------------------------------------------------------------- discovery


@dataclass
class League:
    league_id: str
    user_id: str
    kinds: tuple[str, ...]
    raw: dict[str, Any]


def kinds_of(league: Mapping[str, Any]) -> tuple[str, ...]:
    positions = _ids(league.get("roster_positions"))
    settings = _dict(league.get("settings"))
    superflex = "SUPER_FLEX" in positions or positions.count("QB") > 1
    kinds = ["superflex" if superflex else "standard"]
    kinds.append("faab" if settings.get("waiver_type") == 2 else "waiver order")
    if _int(settings.get("reserve_slots")) > 0:
        kinds.append("injured reserve")
    if "DEF" in positions:
        kinds.append("team defense")
    if settings.get("league_average_match") == 1:
        kinds.append("median game")
    if settings.get("type") == 3:
        kinds.append("guillotine")
    return tuple(kinds)


def finished(league: Mapping[str, Any], week: int | None) -> bool:
    """Whether the server itself says this league's season is behind ``week`` (it answers
    409 on the lineup, waiver and trade routes then, issue #813). The server's own rule,
    not a copy: a guillotine league and one with no playoffs play on."""
    settings = {
        k: float(v)
        for k, v in _dict(league.get("settings")).items()
        if isinstance(v, int | float) and not isinstance(v, bool)
    }
    if week is None or settings.get("type") == GUILLOTINE_TYPE:
        return False
    return sleeper_over(settings, week, _int(league.get("total_rosters"))) is not None


def usable(league: Mapping[str, Any], season: str, week: int | None = None) -> bool:
    settings = _dict(league.get("settings"))
    positions = _ids(league.get("roster_positions"))
    return (
        not finished(league, week)
        and league.get("season") == season
        and league.get("status") in ("in_season", "post_season")
        and league.get("sport", "nfl") == "nfl"
        and 8 <= _int(league.get("total_rosters")) <= 18
        and settings.get("best_ball") != 1
        and "QB" in positions
        and _ID.fullmatch(str(league.get("league_id"))) is not None
    )


def pick(candidates: Sequence[League], count: int = LEAGUES) -> list[League]:
    """``count`` leagues covering as many kinds as possible."""
    chosen: list[League] = []
    have: set[str] = set()
    rest = list(candidates)
    while rest and len(chosen) < count:
        best = max(rest, key=lambda c: (len(set(c.kinds) - have), "median game" in c.kinds))
        rest.remove(best)
        chosen.append(best)
        have |= set(best.kinds)
    return chosen


async def discover(
    read: Callable[[str], Any],
    recorder: Recorder,
    season: str,
    seeds: Sequence[str],
    week: int | None = None,
) -> list[League]:
    queue: list[str] = []
    known: set[str] = set()

    def visit(users: object) -> None:
        for user in users if isinstance(users, list) else []:
            if isinstance(user, str) and _ID.fullmatch(user) and user not in known:
                known.add(user)
                queue.append(user)

    async def members(league_id: str) -> None:
        visit([u.get("user_id") for u in _dicts(await read(f"/league/{league_id}/users"))])

    visit(list(seeds))
    for draft in DOC_DRAFTS:
        visit(list(_dict(_dict(await read(f"/draft/{draft}")).get("draft_order"))))
    for league_id in DOC_LEAGUES:
        await members(league_id)
    candidates: dict[str, League] = {}
    start = recorder.calls
    at = 0
    previous = str(int(season) - 1)
    while at < len(queue) and recorder.calls - start < DISCOVERY_CALLS:
        user = queue[at]
        at += 1
        leagues = _dicts(await read(f"/user/{user}/leagues/nfl/{season}"))
        current = [lg for lg in leagues if usable(lg, season, week)]
        for league in current[:4]:
            league_id = str(league["league_id"])
            candidates.setdefault(league_id, League(league_id, user, kinds_of(league), league))
        kinds = {k for c in candidates.values() for k in c.kinds}
        if len(candidates) >= LEAGUES and kinds >= set(KINDS):
            break
        # Widen the net through people: today's leaguemates, or last season's.
        if current and len(queue) - at < 20:
            await members(str(current[-1]["league_id"]))
        elif not current and len(queue) - at < 5:
            old = _dicts(await read(f"/user/{user}/leagues/nfl/{previous}"))
            if old and _ID.fullmatch(str(old[0].get("league_id"))):
                await members(str(old[0]["league_id"]))
    return pick(list(candidates.values()))


# ------------------------------------------------------------------------------ checks


def route_name(path: str) -> str:
    if path.startswith("/api/v1/keepers/"):
        return "keepers"
    if path.startswith("/api/v1/practice/"):
        return "practice"
    return path.rsplit("/", 1)[-1]


def league_routes(openapi: Mapping[str, Any]) -> list[tuple[str, str, str, bool]]:
    """``(name, method, path, takes a user)`` for every Sleeper League route."""
    routes = []
    for path, operations in openapi["paths"].items():
        if "{league_id}" not in path or "/espn" in path or "/yahoo/" in path:
            continue
        if path.endswith("/trade-offers") or "/trade-offers/" in path:
            continue  # kept per signed-in account (issue #780), not a read of the league
        if path.endswith("/recaps"):
            continue  # makes a shared link for a signed-in account (#2151), not a page read
        if "{player_id}" in path:
            continue  # a question about one player, not a page read
        for method, operation in operations.items():
            parameters = operation.get("parameters", [])
            if any(
                p.get("required") and p["in"] == "query" and p["name"] != "user" for p in parameters
            ):
                continue  # a question about named players (swap, player), not a page read
            user = any(p["name"] == "user" for p in parameters)
            routes.append((route_name(path), method, path, user))
    # The trade checks take their players from the trade league.
    checks = ("trade-analysis", "trade-even", "trade-three")
    return sorted(routes, key=lambda r: r[0] in checks)


def players_in(value: object) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        if "playerId" in value:
            yield value
        for inner in value.values():
            yield from players_in(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from players_in(inner)


class Tally:
    """Healthy starters and the rest: how many had points, over all leagues."""

    def __init__(self) -> None:
        self.have: Counter[str] = Counter()
        self.of: Counter[str] = Counter()

    def add(self, what: str, ok: bool) -> None:
        self.of[what] += 1
        self.have[what] += ok

    def check(self, report: Report) -> None:
        for what, of in sorted(self.of.items()):
            if of >= 8 and self.have[what] < HEALTHY_SHARE * of:
                report.problem("points-missing", detail=f"{what}: {self.have[what]} of {of}")


@dataclass
class Context:
    report: Report
    tally: Tally
    label: str
    league: League
    week: int
    playing: frozenset[str]
    rosters: list[dict[str, Any]]
    scores: Mapping[int, Mapping[int, float]] = field(default_factory=dict)
    """Week -> roster number -> points, as Sleeper's matchups give them."""
    custom_scores: int = 0
    """Matchup rows where the commissioner set the score (``custom_points``)."""
    uneven_rows: int = 0
    """Matchup rows whose points are not the sum of their starters' points."""
    trade: dict[str, Any] = field(default_factory=dict)
    analysis: dict[str, Any] | None = None

    def bad(self, code: str, route: str, detail: str = "") -> None:
        self.report.problem(code, league=self.label, route=route, detail=detail)

    @property
    def mine(self) -> dict[str, Any]:
        owner = self.league.user_id
        for roster in self.rosters:
            if owner == roster.get("owner_id") or owner in _ids(roster.get("co_owners")):
                return roster
        return {}

    def healthy(self, player: Mapping[str, Any]) -> bool:
        return not player.get("injury") and player.get("team") in self.playing

    # ---- one check per route

    def waivers(self, body: dict[str, Any]) -> None:
        self.week_is(body, "waivers")
        mine = set(_ids(self.mine.get("players")))
        rostered = {p for r in self.rosters for p in _ids(r.get("players"))}
        roster = {str(p.get("playerId")): p for p in _dicts(body.get("roster"))}
        starters = set(_ids(self.mine.get("starters"))) - {"0"}
        unknown = [s for s in _ids(body.get("starters")) if s != "0" and s not in mine]
        if unknown:
            self.bad("unknown-starter", "waivers", str(len(unknown)))
        for player_id in starters:
            player = roster.get(player_id)
            if player is not None and self.healthy(player):
                self.tally.add("this week, waivers", player.get("projected", 0) > 0)
                self.tally.add("later weeks, waivers", player.get("perGame", 0) > 0)
        moves = _dicts(body.get("moves"))
        moves += [a["replacement"] for a in _dicts(body.get("alerts")) if a.get("replacement")]
        adds = [m.get("add") for m in moves + _dicts(body.get("streams"))]
        adds += [t.get("player") for t in _dicts(body.get("trending"))]
        drops = [m.get("drop") for m in moves + _dicts(body.get("streams"))]
        drops += [m.get("drop") for m in _dicts(body.get("trending"))]
        drops += [m.get("drop") for m in _dicts(body.get("irReturns"))]
        taken = sum(1 for p in adds if p and p.get("playerId") in rostered)
        if taken:
            self.bad("add-not-free", "waivers", str(taken))
        gone = sum(1 for p in drops if p and p.get("playerId") not in mine)
        if gone:
            self.bad("drop-not-on-roster", "waivers", str(gone))

    def lineup(self, body: dict[str, Any]) -> None:
        self.week_is(body, "lineup")
        seats = _dicts(body.get("best"))
        used = [s["player"] for s in seats if s.get("player")]
        used += [h["player"] for h in _dicts(body.get("holes")) if h.get("player")]
        unknown = [
            p for p in used if p.get("position") is None and p.get("name") == p.get("playerId")
        ]
        if unknown:
            self.bad("unknown-starter", "lineup", str(len(unknown)))
        if seats and not body.get("pointsBest", 0) > 0:
            self.bad("no-points", "lineup")
        for player in used:
            if self.healthy(player):
                self.tally.add("this week, lineup", player.get("projected", 0) > 0)

    def trade_league(self, body: dict[str, Any]) -> None:
        self.week_is(body, "trade-league")
        self.trade = body
        teams = {str(t.get("teamId")): t for t in _dicts(body.get("teams"))}
        if len(teams) != len(self.rosters):
            self.bad("team-count", "trade-league", f"{len(teams)} of {len(self.rosters)}")
        records = players = 0
        for roster in self.rosters:
            team = teams.get(str(roster.get("roster_id")))
            if team is None:
                continue
            settings = _dict(roster.get("settings"))
            ties = _int(settings.get("ties")) / 2
            want = f"{_number(_int(settings.get('wins')) + ties)}-" + _number(
                _int(settings.get("losses")) + ties
            )
            records += team.get("record") != want
            listed = _dicts(team.get("players"))
            players += {str(p.get("playerId")) for p in listed} != set(_ids(roster.get("players")))
            away = set(team.get("reserve") or [])
            for player in listed:
                if player.get("playerId") not in away and self.healthy(player):
                    self.tally.add("later weeks, trade league", player.get("rosPoints", 0) > 0)
        if records:
            self.bad("records-differ", "trade-league", f"{records} of {len(teams)} teams")
        if players:
            self.bad("rosters-differ", "trade-league", f"{players} of {len(teams)} teams")

    def trade_request(self) -> dict[str, Any] | None:
        sides = []
        for team in _dicts(self.trade.get("teams")):
            away = set(team.get("reserve") or [])
            players = [p for p in _dicts(team.get("players")) if p.get("playerId") not in away]
            if players:
                sides.append((str(team.get("teamId")), str(players[0].get("playerId"))))
            if len(sides) == 2:
                (a, gives), (b, gets) = sides
                return {"teamA": a, "teamB": b, "aGives": [gives], "bGives": [gets]}
        return None

    def three_request(self) -> dict[str, Any] | None:
        """One player from each of three teams to the next, or ``None`` without three."""
        sides: list[tuple[str, str]] = []
        for team in _dicts(self.trade.get("teams")):
            away = set(team.get("reserve") or [])
            players = [p for p in _dicts(team.get("players")) if p.get("playerId") not in away]
            if players and len(sides) < 3:
                sides.append((str(team.get("teamId")), str(players[0].get("playerId"))))
        if len(sides) < 3:
            return None
        return {
            "sides": [
                {"team": team, "gives": [{"player": player, "to": sides[(i + 1) % 3][0]}]}
                for i, (team, player) in enumerate(sides)
            ]
        }

    def trade_analysis(self, body: dict[str, Any]) -> None:
        self.week_is(body, "trade-analysis")
        sent = self.analysis or {}
        sides = _dicts(body.get("sides"))
        gave = [[p.get("playerId") for p in _dicts(s.get("gives"))] for s in sides]
        if gave != [sent.get("aGives"), sent.get("bGives")]:
            self.bad("players-differ", "trade-analysis")

    def trade_ideas(self, body: dict[str, Any]) -> None:
        self.week_is(body, "trade-ideas")
        squads = {str(r.get("roster_id")): set(_ids(r.get("players"))) for r in self.rosters}
        mine = set(_ids(self.mine.get("players")))
        wrong = 0
        for idea in _dicts(body.get("ideas")):
            theirs = squads.get(str(idea.get("teamId")), set())
            gives = {p.get("playerId") for p in _dicts(idea.get("gives"))}
            gets = {p.get("playerId") for p in _dicts(idea.get("gets"))}
            wrong += not (gives <= mine and gets <= theirs)
        if wrong:
            self.bad("players-differ", "trade-ideas", str(wrong))

    def transactions(self, body: dict[str, Any]) -> None:
        luck = body.get("luck")
        if not luck:
            if self.week > 3:
                self.report.note("no-luck-table", league=self.label, route="transactions")
            return
        rows = {t.get("team"): t for t in _dicts(luck.get("teams"))}
        records = points = 0
        for roster in self.rosters:
            row = rows.get(roster.get("roster_id"))
            settings = _dict(roster.get("settings"))
            if row is None:
                records += 1
                continue
            records += any(row.get(k) != _int(settings.get(k)) for k in ("wins", "losses", "ties"))
            sleeper = _int(settings.get("fpts")) + _int(settings.get("fpts_decimal")) / 100
            points += abs(row.get("pointsFor", 0) - sleeper) > 1.0
        if not (records or points):
            return
        ours = self.explain_differences(_ints(luck.get("weeks")), bool(luck.get("medianGame")))
        for code, count in (("records-differ", records), ("points-differ", points)):
            if not count:
                continue
            detail = f"{count} of {len(self.rosters)} teams"
            if ours:
                self.bad(code, "transactions", detail)
            else:
                self.report.note(code, league=self.label, route="transactions", detail=detail)

    def games(self) -> str:
        played = [
            sum(_int(_dict(r.get("settings")).get(k)) for k in ("wins", "losses", "ties"))
            for r in self.rosters
        ]
        return f"{min(played)}-{max(played)}" if played else "no"

    def explain_differences(self, weeks: Sequence[int], median: bool) -> bool:
        """Numbers only: the weeks our table counted, what the league's settings say,
        and the run of weeks whose matchup points add up to Sleeper's totals.

        ``False``: the difference is between Sleeper's own numbers. Every scored week
        was read, and no run of them adds up to its season totals for even half the
        teams, so no table made from its matchups could."""
        settings = _dict(self.league.raw.get("settings"))
        said = ", ".join(
            f"{name} {_int(settings.get(name))}"
            for name in ("start_week", "playoff_week_start", "last_scored_leg", "divisions")
        )
        ours = f"weeks {weeks[0]}-{weeks[-1]} ({len(weeks)})" if weeks else "no weeks"
        totals = {}
        for roster in self.rosters:
            sleeper = _dict(roster.get("settings"))
            cents = _int(sleeper.get("fpts_decimal")) / 100
            totals[_int(roster.get("roster_id"))] = _int(sleeper.get("fpts")) + cents
        best = (0, 0, 0)
        for first in sorted(self.scores):
            for last in sorted(w for w in self.scores if w >= first):
                agree = sum(
                    abs(sum(self.scores[w].get(t, 0) for w in range(first, last + 1)
                            if w in self.scores) - total) <= 1.0
                    for t, total in totals.items()
                )  # fmt: skip
                best = max(best, (agree, first, last))
        span = weeks or sorted(self.scores)
        gaps = [
            total - sum(self.scores.get(w, {}).get(t, 0) for w in span)
            for t, total in totals.items()
        ]
        if gaps:
            said += (
                f"; Sleeper's total less ours is {min(gaps):.0f} to {max(gaps):.0f}"
                f"; {self.custom_scores} scores set by hand"
                f"; {self.uneven_rows} matchup rows are not their starters' sum"
                f"; Sleeper counts {self.games()} games a team"
            )
        self.report.note(
            "records",
            league=self.label,
            route="transactions",
            detail=f"ours {ours}, median {'yes' if median else 'no'}; {said}; matchup points "
            f"of weeks {best[1]}-{best[2]} give Sleeper's total for {best[0]} teams",
        )
        scored = _int(settings.get("last_scored_leg"))
        read_all = scored > 0 and set(range(1, scored + 1)) <= set(self.scores)
        return not read_all or 2 * best[0] >= len(totals)

    def playoff_odds(self, body: dict[str, Any]) -> None:
        teams = _dicts(body.get("teams"))
        if len(teams) != len(self.rosters):
            self.bad("team-count", "playoff-odds", f"{len(teams)} of {len(self.rosters)}")
        latest = [t["playoffs"][-1] for t in teams if t.get("playoffs")]
        if any(not 0 <= v <= 1 for t in teams for v in t.get("playoffs") or []):
            self.bad("odds-out-of-range", "playoff-odds")
        if latest and abs(sum(latest) - body.get("playoffTeams", 0)) > 0.6:
            self.bad("odds-do-not-add-up", "playoff-odds")

    def power(self, body: dict[str, Any]) -> None:
        count = len(_dicts(body.get("teams")))
        if count != len(self.rosters):
            self.bad("team-count", "power", f"{count} of {len(self.rosters)}")

    def rivalries(self, body: dict[str, Any]) -> None:
        if self.week > 1 and not body.get("games"):
            self.bad("no-games", "rivalries")

    def draft_report(self, body: dict[str, Any]) -> None:
        if not body.get("picks"):
            self.bad("no-picks", "draft-report")

    def week_is(self, body: Mapping[str, Any], route: str) -> None:
        if body.get("week") != self.week:
            self.bad("wrong-week", route, f"week {_int(body.get('week'))}, expected {self.week}")


def _ints(value: object) -> list[int]:
    return [v for v in value if isinstance(v, int)] if isinstance(value, list) else []


def finished_matchups(recorder: Recorder, league: League) -> dict[int, list[dict[str, Any]]]:
    """Week -> its matchup rows, for the weeks the report card counts. It reads the coming
    week too (the recap's next week), whose points are none or only part of the week's."""
    states = [_dict(data) for _, data in recorder.seen(r"/state/nfl")]
    through = finished_week(league.raw, states[-1], max_week=MAX_WEEK) if states else 0
    rows = {
        int(match[1]): _dicts(data)
        for match, data in recorder.seen(rf"/league/{league.league_id}/matchups/(\d+)")
    }
    return {week: rows[week] for week in rows if week <= through}


def no_matchups(response: httpx.Response, recorder: Recorder, league: League) -> bool:
    """A 409 saying the teams don't play each other, borne out by the weeks Sleeper sent."""
    if response.status_code != 409:
        return False
    said = str(_dict(response.json()).get("detail"))
    return said.startswith(NO_MATCHUPS) and without_matchups(
        finished_matchups(recorder, league).values()
    )


def weekly_scores(played: Mapping[int, list[dict[str, Any]]]) -> dict[int, dict[int, float]]:
    return {
        week: {
            _int(m.get("roster_id")): m["points"]
            for m in rows
            if isinstance(m.get("points"), int | float)
        }
        for week, rows in played.items()
    }


def uneven(row: Mapping[str, Any]) -> bool:
    parts = row.get("starters_points")
    if not isinstance(parts, list) or not isinstance(row.get("points"), int | float):
        return False
    total = sum(float(p) for p in parts if isinstance(p, int | float))
    return abs(total - float(row["points"])) > 0.05


def _number(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:.1f}"


def check_fields(report: Report, recorder: Recorder) -> None:
    objects: dict[str, list[dict[str, Any]]] = {kind: [] for kind in REQUIRED}
    for _, data in recorder.seen(r"/state/nfl"):
        objects["state"].append(_dict(data))
    for _, data in recorder.seen(r"/league/\d+"):
        objects["league"].append(_dict(data))
        objects["league.settings"].append(_dict(_dict(data).get("settings")))
    for kind, pattern in (
        ("rosters", r"/league/\d+/rosters"),
        ("users", r"/league/\d+/users"),
        ("matchups", r"/league/\d+/matchups/\d+"),
        ("transactions", r"/league/\d+/transactions/\d+"),
        ("picks", r"/draft/\d+/picks"),
        ("rows", r"/(?:projections|stats)/nfl/\d{4}(?:/\d+)?"),
    ):
        for _, data in recorder.seen(pattern):
            objects[kind] += _dicts(data)
    objects["rosters.settings"] = [_dict(r.get("settings")) for r in objects["rosters"]]
    objects["rows.player"] = [_dict(r.get("player")) for r in objects["rows"]]
    for kind, names in REQUIRED.items():
        if not objects[kind]:
            report.note("nothing-read", detail=kind)
            continue
        for name in names:
            if not any(name in obj for obj in objects[kind]):
                report.problem("missing-field", detail=f"{kind}.{name}")


def check_weekly_stats(report: Report, recorder: Recorder, week: int) -> None:
    read = {int(m[1]): data for m, data in recorder.seen(r"/stats/nfl/\d{4}/(\d+)")}
    if week > 1 and not read:
        report.problem("weekly-stats-not-read")
    for number, data in sorted(read.items()):
        if number < week and not data:
            report.problem("weekly-stats-empty", detail=f"week {number}")


def check_names(report: Report, leagues: Sequence[League]) -> None:
    """Roster slots we don't know (a failure) and settings nothing of ours names."""
    source = "".join(
        p.read_text(encoding="utf-8") for p in Path(ontheclock.__file__).parent.rglob("*.py")
    )
    known = {slot.value for slot in RosterSlot} | {"IR", "TAXI"}
    unread: dict[str, set[str]] = {"settings": set(), "scoring_settings": set()}
    for index, league in enumerate(leagues, 1):
        for slot in set(_ids(league.raw.get("roster_positions"))) - known:
            report.problem(
                "unknown-slot",
                league=f"L{index}",
                detail=slot if _SLOT.fullmatch(slot) else "(unreadable)",
            )
        for block, names in unread.items():
            for name in _dict(league.raw.get(block)):
                if _SETTING.fullmatch(name) and not re.search(rf"\b{name}\b", source):
                    names.add(name)
    for block, names in unread.items():
        if names:
            report.note(f"{block} nothing of ours names", detail=", ".join(sorted(names)))


# --------------------------------------------------------------------------------- run


class _Sink(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        pass


@contextlib.contextmanager
def silenced() -> Iterator[None]:
    """Nothing the server or a library writes may reach the public log."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    root.handlers = [_Sink()]
    try:
        with (
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
            warnings.catch_warnings(),
        ):
            warnings.simplefilter("ignore")
            yield
    finally:
        root.handlers, root.level = handlers, level


@contextlib.contextmanager
def sleeper_through(recorder: Recorder, *, paced: bool) -> Iterator[None]:
    """Every Sleeper client the server makes reads through ``recorder``, waiting its
    turn as usual unless not ``paced`` (a made-up Sleeper)."""
    original = server._sleeper_client

    def client(
        settings: Settings, limit: Limiter, kind: type[SleeperClient] = SleeperClient
    ) -> SleeperClient:
        return kind(
            base_url=settings.sleeper_base_url,
            projections_url=settings.sleeper_projections_url,
            backoff_seconds=settings.sleeper_retry_backoff_seconds,
            http=httpx.AsyncClient(transport=recorder, timeout=settings.sleeper_timeout_seconds),
            limiter=limit if paced else None,
        )

    server._sleeper_client = client
    try:
        yield
    finally:
        server._sleeper_client = original


def failure(exc: BaseException) -> str:
    """The kind of error and where in our code: never its message."""
    trace, where = exc.__traceback__, "?"
    while trace is not None:
        path = Path(trace.tb_frame.f_code.co_filename)
        if "ontheclock" in path.parts or path.name == Path(__file__).name:
            where = f"{path.name} line {trace.tb_lineno}"
        trace = trace.tb_next
    return f"{type(exc).__name__} in {where}"


async def check(report: Report, recorder: Recorder, seeds: Sequence[str], paced: bool) -> None:
    async with httpx.AsyncClient(transport=recorder, timeout=20.0) as sleeper:

        async def read(path: str) -> Any:
            response = await sleeper.get(f"{API}{path}")
            return response.json() if response.status_code == 200 else None

        state = _dict(await read("/state/nfl"))
        season, week = str(state.get("season")), state.get("week")
        if (
            state.get("season_type") != "regular"
            or not isinstance(week, int)
            or not 1 <= week <= 17
        ):
            report.no_season = True
            return
        if not re.fullmatch(r"20\d{2}", season):
            report.problem("no-season-year")
            return
        leagues = await discover(read, recorder, season, seeds, week)
        if not leagues:
            if week >= LAST_CHECKED_WEEK:  # the last weeks: the leagues found may all be over
                report.note("no-league-still-playing", detail=f"week {week}")
                return
            report.problem("no-leagues-found")
            return
        # One league keeps its past seasons, for the tabs that read them.
        deep = next((lg for lg in leagues if lg.raw.get("previous_league_id")), leagues[0])
        recorder.history = {deep.league_id}
        check_names(report, leagues)
        await check_leagues(report, recorder, read, leagues, season, week, paced)
        check_weekly_stats(report, recorder, week)
        check_fields(report, recorder)


async def check_leagues(
    report: Report,
    recorder: Recorder,
    read: Callable[[str], Any],
    leagues: Sequence[League],
    season: str,
    week: int,
    paced: bool,
) -> None:
    settings = Settings(
        environment="test",
        api_token=SecretStr(TOKEN),
        api_requests_per_minute=100_000,
        advice_projections="sleeper",
        prediction_workers=1,
        log_level="WARNING",
    )
    tally = Tally()
    with sleeper_through(recorder, paced=paced):
        app = server.create_app(settings)
        routes = league_routes(app.openapi())
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=transport,
                base_url="http://check",
                headers={"Authorization": f"Bearer {TOKEN}"},
            ) as api,
        ):
            for index, league in enumerate(leagues, 1):
                label = f"L{index}"
                report.kinds[label] = league.kinds
                rosters = _dicts(await read(f"/league/{league.league_id}/rosters"))
                if "guillotine" in league.kinds:
                    note_guillotine(report, label, league, rosters)
                league = with_players(league, rosters)
                # The week the league itself says it is in: the server's (from
                # Sleeper's state) must be it or the one being played now.
                scored = _dict(league.raw.get("settings")).get("last_scored_leg")
                expected = week
                if isinstance(scored, int) and scored > 0 and week not in (scored, scored + 1):
                    expected = scored + 1
                    report.problem(
                        "wrong-week",
                        league=label,
                        route="state",
                        detail=f"week {week}, the league has scored week {scored}",
                    )
                context = Context(report, tally, label, league, expected, frozenset(), rosters)
                await check_league(context, api, routes, recorder, season, week)
    tally.check(report)


def with_players(league: League, rosters: Sequence[Mapping[str, Any]]) -> League:
    """The league seen by someone who still has players: a guillotine league's
    eliminated teams have none, and their pages have nothing to check."""
    for roster in rosters:
        owners = [roster.get("owner_id"), *_ids(roster.get("co_owners"))]
        if league.user_id in owners and _ids(roster.get("players")):
            return league
    for roster in rosters:
        owner = str(roster.get("owner_id"))
        if _ids(roster.get("players")) and _ID.fullmatch(owner):
            return replace(league, user_id=owner)
    return league


def note_guillotine(report: Report, label: str, league: League, rosters: Sequence[Any]) -> None:
    """What a real guillotine league says about who was chopped: field names and
    numbers, to settle what our reader assumes."""
    settings = _dict(league.raw.get("settings"))
    teams = [_dict(r.get("settings")) for r in _dicts(rosters)]
    names = sorted({k for t in teams for k in t if _SETTING.fullmatch(k)})
    out = [t["eliminated"] for t in teams if isinstance(t.get("eliminated"), int)]
    empty = sum(not _ids(r.get("players")) for r in _dicts(rosters))
    said = (
        f"type {_int(settings.get('type'))}, last_chopped_leg "
        f"{_int(settings.get('last_chopped_leg'))}, last_scored_leg "
        f"{_int(settings.get('last_scored_leg'))}; eliminated set on {len(out)} of "
        f"{len(teams)} teams"
    )
    if out:
        said += f" (weeks {min(out)}-{max(out)}, {len(set(out))} different)"
    report.note(
        "guillotine",
        league=label,
        detail=f"{said}; {empty} teams have no players; roster settings: {', '.join(names)}",
    )


async def check_league(
    context: Context,
    api: httpx.AsyncClient,
    routes: Sequence[tuple[str, str, str, bool]],
    recorder: Recorder,
    season: str,
    week: int,
) -> None:
    report, label = context.report, context.label
    for name, method, path, takes_user in routes:
        url = path.replace("{league_id}", context.league.league_id)
        if "{" in url:
            context.bad("route-not-exercised", name)
            continue
        params = {"user": context.league.user_id} if takes_user else {}
        # An empty setup is a whole one: saving it is checked as reading is (issue #2207).
        body: dict[str, Any] | None = {} if (method, name) == ("put", "prizes") else None
        if method == "post":
            if name == "trade-analysis":
                body = context.analysis = context.trade_request()
            elif name == "trade-even":
                asked = context.trade_request()
                body = None if asked is None else {**asked, "team": asked["teamA"]}
            elif name == "trade-three":
                body = context.three_request()
                if body is None:
                    continue  # a league of two teams has no three-team trade
            elif name == "trade-ideas":
                number = context.mine.get("roster_id")
                body = None if number is None else {"team": str(number)}
            else:
                context.bad("route-not-exercised", name)
                continue
            if body is None:
                context.bad("no-trade-to-try", name)
                continue
        report.tried[label] += 1
        limit = ROUTE_LIMITS.get(name, ROUTE_SECONDS)
        try:
            response = await asyncio.wait_for(
                api.request(method.upper(), url, params=params, json=body), limit
            )
        except TimeoutError:
            context.bad("too-slow", name, f"over {limit:.0f} s")
            continue
        status = response.status_code
        if status in REFUSALS and name in MAY_REFUSE:
            report.note("refused", league=label, route=name, detail=str(status))
            report.passed[label] += 1
            continue
        if name in NEEDS_MATCHUPS and no_matchups(response, recorder, context.league):
            report.note("no-matchups", league=label, route=name, detail=str(status))
            report.passed[label] += 1
            continue
        if status != 200:
            context.bad("status", name, str(status))
            continue
        if not context.playing:
            context.playing = playing_teams(recorder, season, week)
        before = len(report.problems)
        if name == "transactions":
            played = finished_matchups(recorder, context.league)
            context.scores = weekly_scores(played)
            rows = [m for week_rows in played.values() for m in week_rows]
            context.custom_scores = sum(m.get("custom_points") is not None for m in rows)
            context.uneven_rows = sum(map(uneven, rows))
        checker = getattr(context, name.replace("-", "_"), None)
        try:
            answer = response.json()
            if checker is not None and isinstance(answer, dict):
                checker(answer)
        except Exception as exc:  # an answer of the wrong shape is a finding, not a crash
            context.bad("unreadable-answer", name, failure(exc))
        report.passed[label] += len(report.problems) == before
    await check_user_leagues(context, api)


async def check_user_leagues(context: Context, api: httpx.AsyncClient) -> None:
    """The League page's list of a user's leagues (``/sleeper/users/{username}/leagues``):
    the league being checked is one of the user's, and no entry is longer than promised."""
    url = f"/api/v1/sleeper/users/{context.league.user_id}/leagues"
    try:
        response = await asyncio.wait_for(api.get(url), ROUTE_SECONDS)
    except TimeoutError:
        context.bad("too-slow", "user-leagues", f"over {ROUTE_SECONDS:.0f} s")
        return
    if response.status_code != 200:
        context.bad("status", "user-leagues", str(response.status_code))
        return
    try:
        listed = _dicts(response.json())
        ids = {entry["leagueId"] for entry in listed}
        names = [entry["name"] for entry in listed]
        ok = (
            context.league.league_id in ids
            and len(listed) <= 50
            and all(isinstance(n, str) and 0 < len(n) <= 100 for n in names)
        )
    except Exception as exc:  # an answer of the wrong shape is a finding, not a crash
        context.bad("unreadable-answer", "user-leagues", failure(exc))
        return
    if not ok:
        context.bad("wrong-answer", "user-leagues", "the league is missing or a name is too long")


def playing_teams(recorder: Recorder, season: str, week: int) -> frozenset[str]:
    """The NFL teams with a row in this week's projections."""
    teams: set[str] = set()
    for _, data in recorder.seen(rf"/projections/nfl/{season}/{week}"):
        for row in _dicts(data):
            team = row.get("team") or _dict(row.get("player")).get("team")
            if isinstance(team, str):
                teams.add(team)
    return frozenset(teams)


async def run(
    inner: httpx.AsyncBaseTransport,
    *,
    breakage: str = "",
    seeds: Sequence[str] = (),
    paced: bool = True,
) -> Report:
    report = Report()
    recorder = Recorder(inner, breakage=breakage)
    with silenced():
        try:
            await asyncio.wait_for(check(report, recorder, seeds, paced), RUN_SECONDS)
        except Exception as exc:  # its message could name a league: only its kind is kept
            report.problem("check-broke", detail=failure(exc))
    report.calls = recorder.calls
    if recorder.calls >= recorder.cap:
        report.problem("call-budget-reached", detail=str(recorder.cap))
    return report


def main() -> int:
    breakage = os.environ.get("OTC_SLEEPER_BREAK", "")
    if breakage and breakage not in BREAKS:
        raise SystemExit(f"OTC_SLEEPER_BREAK is one of {', '.join(BREAKS)}")
    seeds = [s for s in os.environ.get("OTC_SLEEPER_SEED_USERS", "").split(",") if s]
    report = asyncio.run(run(httpx.AsyncHTTPTransport(), breakage=breakage, seeds=seeds))
    text = report.text()
    sys.stdout.write(text + "\n")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as out:
            out.write(f"## Sleeper League pages\n\n{text}\n")
    return 1 if report.problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
