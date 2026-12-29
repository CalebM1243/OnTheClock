"""A Sunday afternoon with the games on, for ``--sunday --live`` (issue #1929).

The kickoffs are set from the real clock at the start of the run, so nothing is shifted:
the early games began :data:`EARLY_AGO` before it, one is still to come 45 minutes after it
and one at night. The stand-in Sleeper then does what the real one does during games:

* the week's stats (about 300 KB) and every league's matchup points change every 30 s;
* the scores feed says which quarter each game is in.

With ``--visit`` (issue #2144) a person does not sit on This week: they open it, then two
or three other pages picked by the weights in :data:`VISIT_PAGES`, stay on the last and
leave. :mod:`tests.load.sunday_routes` says what each of those routes costs Sleeper.

A third of the accounts play in an ESPN league instead, stored as the extension sends it
and read :data:`ESPN_READ_AGO` before the run, so the server counts those scores itself.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from ontheclock.adapters.espn.mapping import DEFENSE_ID_BASE, PRO_TEAMS
from tests.load.sunday import (
    _TEAMS,
    BENCH,
    SEASON,
    TEAMS,
    WEEK,
    SundaySleeper,
    Template,
    _ask,
    _paths,
    _seen,
    address,
    league_id,
    username,
)

LIVE_SECONDS = 30.0
"""``LIVE_MS`` of clients/src/league/live-pace.ts: how often an open page reads its lineup
while the matchup is live (test_sunday_live.py compares the two)."""
USUAL_SECONDS = 300.0
"""``POLL_MS`` of clients/src/league/keep-current.tsx: the pace otherwise."""
CHANGE_SECONDS = 30.0
"""How often the stand-in's stats and points move."""
EARLY_AGO = timedelta(minutes=60)
ESPN_READ_AGO = timedelta(minutes=10)
ESPN_LEAGUE_BASE = 2_000_000
ESPN_EVERY = 3
"""Every third account plays in an ESPN league."""
STATS_ROWS = 1000
"""With the fields below, about 300 KB, as a real week's feed is."""
_EASTERN = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class Page:
    """A page a person may open after This week: how often it is picked, the routes it
    reads when opened (under the league; ``/...`` is a whole path) and those it reads
    again while it stays open in a live game."""

    weight: int
    reads: tuple[str, ...]
    again: tuple[str, ...] = ()


THIS_WEEK = ("lineup", "waivers", "pictures")
"""What This week reads when it opens (``pictures`` is Sleeper's only)."""
SLEEPER_ONLY = {"pictures"}
VISIT_PAGES: dict[str, Page] = {
    # The weights are a judgement, not a measurement: how likely each page is on a Sunday.
    "standings": Page(5, ("transactions", "lineup"), ("lineup",)),
    "nflGames": Page(5, ("/api/v1/nfl/games", "lineup", "lineup/matchup"),
                     ("/api/v1/nfl/games", "lineup")),
    "freeRows": Page(4, ("free?position=RB",)),
    "allPlayers": Page(4, ("players?page=1",)),
    "compare": Page(3, ("lineup/matchup",)),
    "moves": Page(3, ("transactions",)),
    "weekRecap": Page(3, ("story",)),
    "playoffOdds": Page(3, ("playoff-odds",)),
    "weeksAhead": Page(3, ("weeks-ahead",)),
    "power": Page(2, ("power", "strengths")),
    "rivalries": Page(1, ("rivalries",)),
    "history": Page(1, ("history",)),
    "leagueRules": Page(1, ("rules",)),
    "draftReport": Page(1, ("draft-report",)),
}  # fmt: skip
"""Guillotine's Who's left and the dynasty roster are not here: the made-up leagues are
neither."""


def pick_pages(rng: random.Random) -> list[str]:
    """Two or three different pages, by weight."""
    left = dict(VISIT_PAGES)
    out = []
    for _ in range(rng.choice((2, 3))):
        name = rng.choices(list(left), [p.weight for p in left.values()])[0]
        out.append(name)
        del left[name]
    return out


def route_path(n: int, espn: bool, route: str) -> str | None:
    """The request for ``route`` in account ``n``'s league; ``None`` where ESPN has none."""
    if route.startswith("/"):
        return route
    if espn:
        if route in SLEEPER_ONLY:
            return None
        return f"/api/v1/espn/leagues/{espn_league_id(n)}/{route}"
    who = f"{'&' if '?' in route else '?'}user={username(n)}"
    return f"/api/v1/sleeper/leagues/{league_id(n)}/{route}{who}"


async def visit_person(
    http: Any,
    n: int,
    key: str,
    start_in: float,
    t0: float,
    out: list[dict[str, Any]],
    *,
    stay: float,
    pace: float = LIVE_SECONDS,
    espn: bool = False,
) -> None:
    """One visit: the league list, This week, two or three other pages, a stay on the
    last one, gone. One row in ``out`` for each page opened and each read again."""
    await asyncio.sleep(start_in)
    headers = {"Authorization": f"Bearer {key}", "X-Real-IP": address(n)}
    rng = random.Random(1000 + n)  # noqa: S311
    opened = time.monotonic()

    async def page(step: str, routes: tuple[str, ...]) -> int:
        asked = [(r, route_path(n, espn, r)) for r in routes]
        got = await asyncio.gather(
            *(_ask(http, n, headers, path, step, t0) for _, path in asked if path is not None)
        )
        names = [r for r, path in asked if path is not None]
        for name, (row, body) in zip(names, got, strict=True):
            if name == "lineup":
                _seen(row, body)
        rows = [row for row, _ in got]
        worst = next((r for r in rows if r["code"] != 200), rows[0])
        whole = {**worst, "seconds": max(r["seconds"] for r in rows)}
        for row in rows:
            whole.update({k: row[k] for k in ("counted", "minutes", "lines") if k in row})
        if worst["code"] != 200:
            whole["route"] = names[rows.index(worst)]
        out.append(whole)
        return int(worst["code"])

    first, _ = await _ask(http, n, headers, _paths(n, espn)["leagues"], "leagues", t0)
    out.append(first)
    if await page("thisWeek", THIS_WEEK) != 200:
        return
    pages = pick_pages(rng)
    # A person reads a page before going on; a short test run doesn't wait as long.
    reading = min(1.0, stay / 600)
    for name in pages:
        await asyncio.sleep(rng.uniform(10, 40) * reading)
        await page(name, VISIT_PAGES[name].reads)
    again = VISIT_PAGES[pages[-1]].again
    while time.monotonic() + pace < opened + stay:
        await asyncio.sleep(pace)
        if again:
            await page("again", again)


def plays_espn(n: int) -> bool:
    return n % ESPN_EVERY == ESPN_EVERY - 1


def espn_league_id(n: int) -> str:
    return str(ESPN_LEAGUE_BASE + n)


def kickoffs(start: datetime) -> list[tuple[str, str, datetime]]:
    """``(away, home, kickoff)`` of the 16 games for a run that starts at ``start``."""
    early = (start - EARLY_AGO).replace(second=0, microsecond=0)
    later = {14: timedelta(hours=1, minutes=45), 15: timedelta(hours=7)}
    return [
        (_TEAMS[2 * i], _TEAMS[2 * i + 1], early + later.get(i, timedelta(0))) for i in range(16)
    ]


def schedule_with(original: bytes, start: datetime) -> bytes:
    """The schedule file with this week's games replaced by :func:`kickoffs`."""
    rows = list(csv.DictReader(io.StringIO(original.decode("utf-8"))))
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(r for r in rows if not (r["season"] == SEASON and r["week"] == str(WEEK)))
    for away, home, kickoff in kickoffs(start):
        local = kickoff.astimezone(_EASTERN)
        writer.writerow(
            {
                "game_id": f"{SEASON}_{WEEK}_{away}_{home}",
                "season": SEASON,
                "game_type": "REG",
                "week": WEEK,
                "gameday": local.strftime("%Y-%m-%d"),
                "gametime": local.strftime("%H:%M"),
                "away_team": away,
                "home_team": home,
                "location": "Home",
            }
        )
    return out.getvalue().encode("utf-8")


class LiveSleeper(SundaySleeper):
    """A :class:`~tests.load.sunday.SundaySleeper` with the games on."""

    def __init__(
        self,
        accounts: int,
        start: datetime,
        *,
        now: Callable[[], float] = time.time,
        **kwargs: Any,
    ) -> None:
        super().__init__(accounts, **kwargs)
        self.start = start
        self._time = now
        self._made: dict[tuple[str, int, int], bytes] = {}
        self.stats_bytes = 0

    def __enter__(self) -> LiveSleeper:
        super().__enter__()
        return self

    def _tick(self) -> int:
        return int(self._time() // CHANGE_SECONDS)

    def _so_far(self, player_id: str) -> float:
        """A starter's points so far: they move at every tick."""
        return round(sum(map(ord, player_id)) % 90 / 10 + (self._tick() % 100) / 10, 2)

    def _playing(self) -> set[str]:
        now = datetime.fromtimestamp(self._time(), UTC)
        return {t for away, home, at in kickoffs(self.start) if at <= now for t in (away, home)}

    def _kept(self, key: tuple[str, int, int], make: Callable[[], Any]) -> bytes:
        with self._lock:
            body = self._made.get(key)
            if body is None:
                body = self._made[key] = json.dumps(make()).encode()
                for old in [k for k in self._made if k[2] < key[2] - 1]:
                    del self._made[old]
            return body

    def scores(self) -> list[dict[str, Any]]:
        now = datetime.fromtimestamp(self._time(), UTC)
        games = []
        for i, (away, home, at) in enumerate(kickoffs(self.start)):
            data: dict[str, Any] = {
                "away_team": away,
                "home_team": home,
                "date_time": at.isoformat(),
                "is_in_progress": False,
                "is_over": False,
            }
            if at <= now:
                # The game clock runs at half speed, so nothing ends during a run.
                left = max(1, int(3600 - (now - at).total_seconds() / 2))
                quarter = 4 - (left - 1) // 900
                seconds = (left - 1) % 900 + 1
                data |= {
                    "is_in_progress": True,
                    "quarter": str(quarter),
                    "quarter_num": quarter,
                    "time_remaining": f"{seconds // 60:02d}:{seconds % 60:02d}",
                    "away_score": (i + self._tick()) % 30,
                    "home_score": (2 * i + self._tick() // 2) % 30,
                }
            games.append({"game_id": f"{SEASON}{WEEK:02d}{i:02d}", "metadata": data})
        return games

    def stats_week(self) -> list[dict[str, Any]]:
        tick = self._tick()
        playing = self._playing()
        teams = {p: (self.template.players[p].get("team") or "") for p in self.template.position}
        ids = [p for p, team in teams.items() if team in playing]
        defences = [t for t in sorted(playing) if t not in ids]
        rows = []
        for i, player_id in enumerate([*ids, *defences]):
            n = i + tick
            rows.append(self._stats_row(player_id, n))
        rows += [self._stats_row(f"filler{n}", n + tick) for n in range(STATS_ROWS - len(rows))]
        return rows

    def _stats_row(self, player_id: str, n: int) -> dict[str, Any]:
        return {
            "player_id": player_id,
            "season": SEASON,
            "week": WEEK,
            "season_type": "regular",
            "sport": "nfl",
            "category": "stat",
            "stats": {
                "rec": n % 9,
                "rec_yd": n % 120,
                "rec_td": n % 2,
                "rush_att": n % 20,
                "rush_yd": n % 90,
                "pass_yd": n % 300,
                "pass_td": n % 3,
                "fgm": n % 3,
                "xpm": n % 4,
                "sack": n % 4,
                "pts_allow": n % 28,
                "yds_allow": 100 + n % 250,
                "gp": 1,
            },
        }

    def week_matchups(self, week: int) -> list[dict[str, Any]]:
        out = self.template.matchups_json(week)
        playing = self._playing()
        for row in out:
            points = {
                p: (
                    self._so_far(p)
                    if (self.template.players[p].get("team") or "") in playing
                    else 0.0
                )
                for p in row["players"]
            }
            starters = [points.get(p, 0.0) for p in row["starters"]]
            row |= {
                "players_points": points,
                "starters_points": starters,
                "points": round(sum(starters), 2),
            }
        return out

    def _route(self, path: str) -> bytes | None:
        if path == f"/stats/nfl/{SEASON}/{WEEK}":
            self._count(None, "stats week")
            body = self._kept(("stats", 0, self._tick()), self.stats_week)
            self.stats_bytes = len(body)
            return body
        if path == f"/scores/nfl/regular/{SEASON}/{WEEK}":
            self._count(None, "scores")
            return json.dumps(self.scores()).encode()
        return super()._route(path)

    def _league_part(self, n: int, what: str) -> bytes:
        if what == f"matchups/{WEEK}":
            # Every league's matchups are the same but for their ids, which they don't name.
            return self._kept(("matchups", 0, self._tick()), lambda: self.week_matchups(WEEK))
        return super()._league_part(n, what)


_POSITION_ID = {"QB": 1, "RB": 2, "WR": 3, "TE": 4, "K": 5, "DEF": 16}
_PRO_ID = {team: n for n, team in PRO_TEAMS.items()} | {"WAS": 28}
_SLOT_COUNTS = {"0": 1, "2": 2, "4": 2, "6": 1, "23": 1, "17": 1, "16": 1, "20": BENCH}
_SCORING = [
    {"statId": 3, "points": 0.04},
    {"statId": 4, "points": 4},
    {"statId": 20, "points": -2},
    {"statId": 24, "points": 0.1},
    {"statId": 25, "points": 6},
    {"statId": 42, "points": 0.1},
    {"statId": 43, "points": 6},
    {"statId": 53, "points": 1},
    {"statId": 72, "points": -2},
    {"statId": 74, "points": 3},
    {"statId": 86, "points": 1},
    {"statId": 99, "points": 0, "pointsOverrides": {"16": 1}},
    {"statId": 89, "points": 0, "pointsOverrides": {"16": 5}},
    {"statId": 91, "points": 0, "pointsOverrides": {"16": 3}},
    {"statId": 123, "points": 0, "pointsOverrides": {"16": -1}},
    {"statId": 129, "points": 0, "pointsOverrides": {"16": 3}},
]


def _espn_ids(template: Template) -> tuple[dict[str, int], list[str]]:
    """ESPN's number for each player of the made-up league (rostered and 50 free), and
    those players in the order they are sent."""
    ids: dict[str, int] = {}
    wanted = [p for roster in template.rosters for p in roster]
    free = [
        p for p, at in template.position.items() if p not in template.taken and at in _POSITION_ID
    ][:50]
    for n, player_id in enumerate([*wanted, *free]):
        info = template.players[player_id]
        if template.position[player_id] == "DEF":
            ids[player_id] = DEFENSE_ID_BASE - _PRO_ID.get(info.get("team") or "", 0)
        else:
            ids[player_id] = int(info.get("espn_id") or 9_000_000 + n)
    return ids, [*wanted, *free]


def espn_upload(template: Template) -> dict[str, Any]:
    """One 12-team ESPN league as the extension sends it, the first team the person's."""
    ids, sent = _espn_ids(template)
    players = []
    for player_id in sent:
        info = template.players[player_id]
        position = template.position[player_id]
        pro = _PRO_ID.get(info.get("team") or "", 0)
        season = template.season_points[player_id]
        players.append(
            {
                "id": ids[player_id],
                "fullName": info.get("full_name")
                or f"{info.get('first_name', '')} {info.get('last_name', '')}".strip(),
                "defaultPositionId": _POSITION_ID[position],
                "proTeamId": pro,
                "injuryStatus": "ACTIVE",
                "projected": round(season / 17, 2),
                "actual": 0,
                "seasonProjected": round(season / 17 * 2, 2),
            }
        )
    teams = []
    for t, roster in enumerate(template.rosters):
        starters = [ids[p] for p in template.starters(t) if p in ids]
        teams.append({"id": t + 1, "players": [ids[p] for p in roster], "starters": starters})
    return {
        "season": int(SEASON),
        "period": WEEK,
        "teamId": 1,
        "opponentTeamId": TEAMS,
        "lineupSlotCounts": _SLOT_COUNTS,
        "faabBudget": 100,
        "faabSpent": 10,
        "scoringItems": _SCORING,
        "actuals": True,
        "regularWeeks": 14,
        "playoffTeams": 6,
        "teams": teams,
        "players": players,
    }


def _results(template: Template) -> list[dict[str, Any]]:
    """Every finished week's games, scored as the stand-in's matchups are."""
    games = []
    for week in range(1, WEEK):
        pairs: dict[int, list[dict[str, Any]]] = {}
        for row in template.matchups_json(week):
            pairs.setdefault(row["matchup_id"], []).append(row)
        for home, away in pairs.values():
            games.append(
                {
                    "week": week,
                    "home": home["roster_id"],
                    "away": away["roster_id"],
                    "homeScore": home["points"],
                    "awayScore": away["points"],
                }
            )
    return games


def espn_games(template: Template) -> dict[str, Any]:
    """The league's past games, as the extension sends them for Rivalries."""
    return {
        "teams": list(range(1, TEAMS + 1)),
        "myTeam": 1,
        "seasons": [{"season": int(SEASON), "games": _results(template)}],
        "leftOut": 0,
    }


def espn_history(template: Template) -> dict[str, Any]:
    """The league's season so far, as the extension sends it for Trades and pickups,
    Playoff odds, the Week recap and the rest: nobody made a move."""
    ids, sent = _espn_ids(template)
    weeks = []
    for week in range(1, WEEK):
        teams = [
            {
                "id": t + 1,
                "players": [ids[p] for p in roster],
                "starters": [ids[p] for p in template.starters(t) if p in ids],
                "points": {str(ids[p]): template.week_points.get((p, week), 0.0) for p in roster},
            }
            for t, roster in enumerate(template.rosters)
        ]
        weeks.append({"week": week, "teams": teams})
    picks = []
    for i in range(15 * TEAMS):
        round_no, slot = divmod(i, TEAMS)
        team = slot if round_no % 2 == 0 else TEAMS - 1 - slot
        picks.append(
            {
                "pick": i + 1,
                "round": round_no + 1,
                "team": team + 1,
                "player": ids[template.rosters[team][round_no]],
            }
        )
    players = []
    for player_id in sent:
        info = template.players[player_id]
        players.append(
            {
                "id": ids[player_id],
                "fullName": info.get("full_name")
                or f"{info.get('first_name', '')} {info.get('last_name', '')}".strip(),
                "defaultPositionId": _POSITION_ID[template.position[player_id]],
            }
        )
    return {
        "season": int(SEASON),
        "lineupSlotCounts": _SLOT_COUNTS,
        "weeks": weeks,
        "moves": [],
        "players": players,
        "draft": picks,
        "draftAuction": False,
        "keeperCount": 0,
        "games": _results(template),
        "pairings": [],
        "playoffReseed": False,
        "playoffRoundWeeks": [1, 1, 1],
        "regularWeeks": 14,
        "playoffTeams": 6,
        "finalScoringPeriod": 17,
        "teams": [{"id": t, "name": f"Team {t}"} for t in range(1, TEAMS + 1)],
        "leagueName": "Sunday Made-Up League",
        "teamId": 1,
    }


def espn_reads(template: Template, visit: bool) -> list[tuple[str, dict[str, Any]]]:
    """What the extension has sent of an ESPN league before the run, with the route under
    the league each goes to. A visit opens pages that need the season and the past games."""
    reads = [("waivers", espn_upload(template))]
    if visit:
        reads += [("transactions", espn_history(template)), ("rivalries", espn_games(template))]
    return reads
