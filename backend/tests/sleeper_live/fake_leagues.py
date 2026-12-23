"""A made-up Sleeper for the League pages check (tests/sleeper_live/leagues.py): two
8-team leagues of different kinds in week 9, answering every read the check and the
server make. Every name in it starts with ``Zzsecret``, so a test can prove that none
reaches the log."""

from __future__ import annotations

import re
from typing import Any

import httpx

from tests.sleeper_live.leagues import DOC_DRAFTS, DOC_LEAGUES

SEASON, WEEK, TEAMS = "2026", 9, 8
LEAGUES = ("880000000000000001", "880000000000000002")
NFL = ("KC", "BUF", "SF", "DAL")
STARTING = ("QB", "RB", "RB", "WR", "WR", "TE", "K", "DEF")
BENCH = ("RB", "WR")
FREE = 4
"""Free agents at each position."""


def user_id(n: int) -> str:
    return f"9900000000000000{n:02d}"


def _players() -> dict[str, tuple[str, str, float]]:
    """``id -> (position, NFL team, points a game)``."""
    players: dict[str, tuple[str, str, float]] = {}
    base = {"QB": 18.0, "RB": 12.0, "WR": 11.0, "TE": 8.0, "K": 7.0, "DEF": 7.0}
    for position, per_game in base.items():
        count = TEAMS * (STARTING + BENCH).count(position) + FREE
        for i in range(count):
            key = f"{position.lower()}{i:02d}"
            players[key] = (position, NFL[i % len(NFL)], per_game + (count - i) * 0.1)
    return players


PLAYERS = _players()


def roster_of(team: int) -> list[str]:
    taken: dict[str, int] = {}
    roster = []
    for position in STARTING + BENCH:
        per_team = (STARTING + BENCH).count(position)
        index = team * per_team + taken.get(position, 0)
        taken[position] = taken.get(position, 0) + 1
        roster.append(f"{position.lower()}{index:02d}")
    return roster


def _score(team: int, week: int) -> float:
    return round(90 + ((team * 7 + week * 3) % 11) * 4 + team, 2)


def _opponent(team: int, week: int) -> int:
    others = [(t, TEAMS - 1 - t) for t in range(TEAMS // 2)]
    shift = [0, *[1 + (i + week) % (TEAMS - 1) for i in range(TEAMS - 1)]]
    for a, b in others:
        if shift[a] == team:
            return shift[b]
        if shift[b] == team:
            return shift[a]
    raise AssertionError("every team plays")


def matchups(week: int) -> list[dict[str, Any]]:
    out = []
    pairs: dict[frozenset[int], int] = {}
    for team in range(TEAMS):
        pair = frozenset({team, _opponent(team, week)})
        number = pairs.setdefault(pair, len(pairs) + 1)
        roster = roster_of(team)
        played = week < WEEK
        out.append(
            {
                "roster_id": team + 1,
                "matchup_id": number,
                "points": _score(team, week) if played else 0,
                "starters": roster[: len(STARTING)],
                "players": roster,
                "players_points": {p: (PLAYERS[p][2] if played else 0) for p in roster},
                "starters_points": [
                    PLAYERS[p][2] if played else 0 for p in roster[: len(STARTING)]
                ],
            }
        )
    return out


def rosters(league_id: str) -> list[dict[str, Any]]:
    out = []
    for team in range(TEAMS):
        wins = losses = ties = 0
        points = 0.0
        for week in range(1, WEEK):
            mine, theirs = _score(team, week), _score(_opponent(team, week), week)
            wins += mine > theirs
            losses += mine < theirs
            ties += mine == theirs
            points += mine
        cents = round(points * 100)
        out.append(
            {
                "roster_id": team + 1,
                "owner_id": user_id(team + 1),
                "league_id": league_id,
                "co_owners": None,
                "players": roster_of(team),
                "starters": roster_of(team)[: len(STARTING)],
                "reserve": None,
                "settings": {
                    "wins": wins,
                    "losses": losses,
                    "ties": ties,
                    "fpts": cents // 100,
                    "fpts_decimal": cents % 100,
                    "waiver_budget_used": 0,
                    "waiver_position": team + 1,
                },
            }
        )
    return out


def league(league_id: str) -> dict[str, Any]:
    second = league_id == LEAGUES[1]
    positions = [*STARTING, *["SUPER_FLEX"] * second, *["BN"] * 3]
    return {
        "league_id": league_id,
        "name": "Zzsecret League",
        "season": SEASON,
        "status": "in_season",
        "sport": "nfl",
        "total_rosters": TEAMS,
        "draft_id": f"77{league_id}",
        "previous_league_id": None,
        "roster_positions": positions,
        "scoring_settings": {"rec": 1.0, "pass_yd": 0.04, "rush_yd": 0.1, "rec_yd": 0.1},
        "settings": {
            "type": 0,
            "best_ball": 0,
            "num_teams": TEAMS,
            "waiver_type": 0 if second else 2,
            "waiver_budget": 100,
            "waiver_day_of_week": 2,
            "playoff_week_start": 15,
            "playoff_teams": 4,
            "last_scored_leg": WEEK - 1,
            "leg": WEEK,
            "reserve_slots": 0 if second else 1,
        },
    }


def users() -> list[dict[str, Any]]:
    return [
        {
            "user_id": user_id(n),
            "username": f"zzsecretuser{n}",
            "display_name": f"Zzsecret Manager {n}",
            "metadata": {"team_name": f"Zzsecret Team {n}"},
        }
        for n in range(1, TEAMS + 1)
    ]


def draft(league_id: str) -> dict[str, Any]:
    return {
        "draft_id": f"77{league_id}",
        "league_id": league_id,
        "type": "snake",
        "status": "complete",
        "season": SEASON,
        "sport": "nfl",
        "start_time": 1_756_600_000_000,
        "settings": {"teams": TEAMS, "rounds": len(STARTING + BENCH)},
        "metadata": {"scoring_type": "ppr", "name": "Zzsecret Draft"},
        "draft_order": {user_id(n): n for n in range(1, TEAMS + 1)},
        "slot_to_roster_id": {str(n): n for n in range(1, TEAMS + 1)},
    }


def picks(league_id: str) -> list[dict[str, Any]]:
    out = []
    for n in range(TEAMS * len(STARTING + BENCH)):
        round_, index = divmod(n, TEAMS)
        team = index if round_ % 2 == 0 else TEAMS - 1 - index
        player = roster_of(team)[round_]
        position, nfl, _ = PLAYERS[player]
        out.append(
            {
                "draft_id": f"77{league_id}",
                "pick_no": n + 1,
                "round": round_ + 1,
                "draft_slot": team + 1,
                "roster_id": team + 1,
                "picked_by": user_id(team + 1),
                "player_id": player,
                "is_keeper": None,
                "metadata": {
                    "first_name": "Zzsecret",
                    "last_name": player,
                    "position": position,
                    "team": nfl,
                },
            }
        )
    return out


def rows(week: int, *, season_total: bool = False) -> list[dict[str, Any]]:
    games = 17 if season_total else 1
    out = []
    for player, (position, nfl, per_game) in PLAYERS.items():
        points = round(per_game * games, 2)
        row: dict[str, Any] = {
            "player_id": player,
            "team": nfl,
            "season": SEASON,
            "updated_at": 1_797_000_000_000,
            "stats": {"pts_std": points, "pts_half_ppr": points, "pts_ppr": points, "gp": games},
            "player": {
                "first_name": "Zzsecret",
                "last_name": player,
                "position": position,
                "team": nfl,
                "injury_status": None,
            },
        }
        if week:
            row["week"] = week
        out.append(row)
    return out


def transactions(week: int) -> list[dict[str, Any]]:
    player = f"rb{TEAMS * 3 + week % FREE:02d}"
    return [
        {
            "transaction_id": f"5500000000000000{week:02d}",
            "type": "free_agent",
            "status": "complete",
            "leg": week,
            "roster_ids": [1],
            "adds": {player: 1},
            "drops": None,
            "creator": user_id(1),
            "created": 1_757_000_000_000 + week * 604_800_000,
            "status_updated": 1_757_000_000_000 + week * 604_800_000,
        }
    ]


def answer(path: str) -> Any:
    """Sleeper's answer to ``/v1`` + ``path`` (``None``: "not found")."""
    if path == "/state/nfl":
        return {"season": SEASON, "season_type": "regular", "week": WEEK, "leg": WEEK}
    if path.removeprefix("/draft/") in DOC_DRAFTS:
        return {"draft_order": {user_id(1): 1, user_id(2): 2}}
    if path in [f"/league/{i}/users" for i in (*LEAGUES, *DOC_LEAGUES)]:
        return users()
    if match := re.fullmatch(r"/user/(\w+)", path):
        return next((u for u in users() if match[1] in (u["user_id"], u["username"])), None)
    if re.fullmatch(rf"/user/\d+/leagues/nfl/{SEASON}", path):
        return [league(i) for i in LEAGUES]
    if re.fullmatch(r"/user/\d+/(leagues|drafts)/nfl/\d+", path):
        return []
    if match := re.fullmatch(r"/league/(\d+)(/.*)?", path):
        league_id, rest = match[1], match[2] or ""
        if league_id not in LEAGUES:
            return None
        if rest == "":
            return league(league_id)
        if rest == "/rosters":
            return rosters(league_id)
        if rest == "/drafts":
            return [draft(league_id)]
        if week := re.fullmatch(r"/(matchups|transactions)/(\d+)", rest):
            number = int(week[2])
            if number > WEEK:
                return []
            return matchups(number) if week[1] == "matchups" else transactions(number)
        return []
    if match := re.fullmatch(r"/draft/77(\d+)(/picks|/traded_picks)?", path):
        if match[2] == "/picks":
            return picks(match[1])
        return [] if match[2] else draft(match[1])
    if path.startswith("/players/nfl/trending/"):
        return [{"player_id": f"rb{TEAMS * 3 + i:02d}", "count": 100 - i} for i in range(FREE)]
    return None


def handle(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if match := re.fullmatch(r"/(projections|stats)/nfl/(\d{4})(?:/(\d+))?", path):
        week = int(match[3] or 0)
        if match[2] != SEASON or (match[1] == "stats" and week >= WEEK):
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=rows(week, season_total=week == 0))
    data = answer(path.removeprefix("/v1"))
    if data is None:
        return httpx.Response(200, content=b"null")
    return httpx.Response(200, json=data)


def sleeper() -> httpx.MockTransport:
    return httpx.MockTransport(handle)
