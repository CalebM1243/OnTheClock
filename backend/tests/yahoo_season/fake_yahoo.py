"""A made-up Yahoo for the season pages, and the same leagues on a made-up Sleeper.

The two leagues are those of :mod:`tests.sleeper_live.fake_leagues`, here in the JSON
Yahoo's Fantasy API sends (docs/YAHOO_SEASON.md says where each shape was read). So a
Yahoo league must get the answers its Sleeper twin gets, on every route.

Every name starts with ``Zzsecret``; managers' nicknames, account ids and email addresses,
which must never leave the server, contain ``Zzprivate``. All of it is invented.
"""

from __future__ import annotations

import base64
import re
from collections import Counter
from collections.abc import Iterable
from typing import Any
from urllib.parse import parse_qs

import httpx

from tests.sleeper_live import fake_leagues as twin
from tests.sleeper_live.fake_leagues import STARTING, TEAMS, WEEK

GAME = "471"
LEAGUES = ("471.l.6288", "471.l.90210")
LEAGUE_IDS = ("471000006288", "471000090210")
"""The same, as our pages know them."""
NOT_MINE = "471.l.777"
CLIENT_ID, CLIENT_SECRET = "made-up-app", "made-up-app-secret"
API_URL, LOGIN_URL = "https://api.yahoo.test/fantasy/v2", "https://login.yahoo.test"
LAST = 17
DEFENSES = ("KC", "BUF", "SF", "DAL", "MIA", "NYJ", "DEN", "LAC", "PHI", "NYG", "DET", "CHI")
"""A defense's Sleeper id is its team, so each made-up one needs its own."""
_SPOT = {"SUPER_FLEX": "Q/W/R/T"}
_SCORING = (
    (4, "Passing Yards", "Pass Yds", 0.04),
    (9, "Rushing Yards", "Rush Yds", 0.1),
    (11, "Receptions", "Rec", 1),
    (12, "Receiving Yards", "Rec Yds", 0.1),
)
STRANGERS: dict[str, str] = {}
"""Players given a name Sleeper doesn't know (tests put them in)."""
YAHOO_IDS = {player: 40000 + i for i, player in enumerate(twin.PLAYERS)}


# ------------------------------------------------------------------- the Sleeper twin


def sleeper_id(player: str) -> str:
    return DEFENSES[int(player[3:])] if player.startswith("def") else player


def last_name(player: str) -> str:
    """``rb24`` as ``Rbcaec``: matching by name looks at letters only."""
    if player.startswith("def"):
        return sleeper_id(player)
    return re.sub(r"\d", lambda d: "abcdefghij"[int(d[0])] + "e", player).capitalize()


def nfl_team(player: str) -> str:
    return sleeper_id(player) if player.startswith("def") else twin.PLAYERS[player][1]


def _renamed(value: Any) -> Any:
    """``value`` with the made-up defenses under their teams' names."""
    if isinstance(value, dict):
        out = {_renamed(k): _renamed(v) for k, v in value.items()}
        if out.get("last_name") in twin.PLAYERS:
            out["last_name"] = last_name(out["last_name"])
        if out.get("position") == "DEF" and out.get("last_name") in DEFENSES:
            out["team"] = out["last_name"]
        return out
    if isinstance(value, list):
        return [_renamed(v) for v in value]
    if isinstance(value, str) and re.fullmatch(r"def\d\d", value):
        return sleeper_id(value)
    return value


def player_list() -> dict[str, Any]:
    """Sleeper's list of players, with enough strangers to pass for the real one."""
    known = {
        sleeper_id(p): {
            "first_name": "Zzsecret",
            "last_name": last_name(p),
            "position": position,
            "team": nfl_team(p),
            # Sleeper knows a few players' Yahoo ids: here one nobody has.
            **({"yahoo_id": YAHOO_IDS[p]} if p == "qb08" else {}),
        }
        for p, (position, _, _) in twin.PLAYERS.items()
    }
    others = {
        f"9{n:05d}": {"first_name": "Zzother", "last_name": f"n{n}", "position": "WR"}
        for n in range(2100)
    }
    return {**known, **others}


def sleeper_answer(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path.endswith("/players/nfl"):
        return httpx.Response(200, json=player_list())
    ahead = re.fullmatch(r"/v1/league/(\d+)/matchups/(\d+)", path)
    if ahead and WEEK < int(ahead[2]) < 15 and ahead[1] in twin.LEAGUES:
        return httpx.Response(200, json=_renamed(twin.matchups(int(ahead[2]))))
    answer = _renamed(twin.handle(request).json())
    if path.endswith(f"/league/{twin.LEAGUES[1]}/rosters"):
        for entry in answer:  # Sleeper marks the empty flex spot too
            entry["starters"] = [*entry["starters"], "0"]
    return httpx.Response(200, json=answer)


# ----------------------------------------------------------------------- Yahoo's JSON


def _numbered(name: str, items: Iterable[Any]) -> Any:
    """A list as Yahoo sends one: an object with ``"0"``, ``"1"``... and a count."""
    entries = {str(i): {name: item} for i, item in enumerate(items)}
    return {**entries, "count": len(entries)} if entries else []


def _content(**inside: Any) -> dict[str, Any]:
    return {
        "fantasy_content": {
            "xml:lang": "en-US",
            "yahoo:uri": "/fantasy/v2/made-up",
            **inside,
            "time": "12.3ms",
            "copyright": "Made up",
            "refresh_rate": "60",
        }
    }


def league_head(key: str) -> dict[str, Any]:
    return {
        "league_key": key,
        "league_id": key.rsplit(".", 1)[1],
        "name": "Zzsecret League",
        "url": "https://football.fantasysports.yahoo.com/f1/made-up",
        "logo_url": False,
        "password": "Zzprivate-password",
        "draft_status": "postdraft",
        "num_teams": TEAMS,
        "edit_key": str(WEEK),
        "scoring_type": "head",
        "league_type": "private",
        "renew": "",
        "renewed": "",
        "current_week": WEEK,
        "start_week": "1",
        "start_date": "2025-09-11",
        "end_week": str(LAST),
        "end_date": "2026-01-05",
        "game_code": "nfl",
        "season": twin.SEASON,
    }


def settings(key: str) -> list[Any]:
    second = key == LEAGUES[1]
    spots = Counter([*STARTING, *["SUPER_FLEX"] * second, *["BN"] * 3])
    if not second:
        spots["IR"] = 1
    return [
        {
            "draft_type": "live",
            "is_auction_draft": "0",
            "scoring_type": "head",
            "uses_playoff": "1",
            "has_playoff_consolation_games": True,
            "playoff_start_week": "15",
            "uses_playoff_reseeding": 0,
            "num_playoff_teams": "4",
            "has_multiweek_championship": 0,
            "waiver_type": "R" if second else "FR",
            "waiver_rule": "gametime",
            "uses_faab": "0" if second else "1",
            "draft_time": "1756600000",
            "trade_reject_time": "2",
            "roster_positions": [
                {
                    "roster_position": {
                        "position": _SPOT.get(spot, spot),
                        "count": count,
                        "is_starting_position": int(spot not in ("BN", "IR")),
                    }
                }
                for spot, count in spots.items()
            ],
            "stat_categories": {
                "stats": [
                    {
                        "stat": {
                            "stat_id": number,
                            "enabled": "1",
                            "name": name,
                            "display_name": short,
                            "sort_order": "1",
                            "stat_position_types": [{"stat_position_type": {"position_type": "O"}}],
                        }
                    }
                    for number, name, short, _ in _SCORING
                ]
            },
            "stat_modifiers": {
                "stats": [
                    {"stat": {"stat_id": number, "value": str(value)}}
                    for number, _, _, value in _SCORING
                ]
            },
        },
        {"pickem_enabled": "1"},
    ]


def team_head(key: str, team: int) -> list[Any]:
    mine = team == 0
    return [
        {"team_key": f"{key}.t.{team + 1}"},
        {"team_id": str(team + 1)},
        {"name": f"Zzsecret Team {team + 1}"},
        {"is_owned_by_current_login": 1} if mine else [],
        {"url": "https://football.fantasysports.yahoo.com/f1/made-up"},
        {"team_logos": [{"team_logo": {"size": "large", "url": "https://example.test/x"}}]},
        [],
        {"waiver_priority": team + 1},
        {"faab_balance": "100"} if key == LEAGUES[0] else [],
        {"number_of_moves": "3"},
        {"number_of_trades": 0},
        {
            "managers": [
                {
                    "manager": {
                        "manager_id": str(team + 1),
                        "nickname": f"Zzprivate Nick {team + 1}",
                        "guid": f"ZZPRIVATEGUID{team + 1}",
                        **({"is_current_login": "1"} if mine else {}),
                        "email": f"zzprivate{team + 1}@example.test",
                        "image_url": "https://example.test/face",
                    }
                }
            ]
        },
    ]


def player_head(player: str) -> list[Any]:
    position = twin.PLAYERS[player][0]
    number = YAHOO_IDS[player]
    full = nfl_team(player) if position == "DEF" else f"Zzsecret {last_name(player)}"
    full = STRANGERS.get(player, full)
    return [
        {"player_key": f"{GAME}.p.{number}"},
        {"player_id": str(number)},
        {"name": {"full": full, "first": "Zzsecret", "last": last_name(player)}},
        {"editorial_team_abbr": nfl_team(player).title()},  # Yahoo writes "Buf"
        {"display_position": position},
        {"headshot": {"url": "https://example.test/x", "size": "small"}, "image_url": "x"},
        {"is_undroppable": "0"},
        {"position_type": "DT" if position == "DEF" else position if position == "K" else "O"},
        {"eligible_positions": [{"position": position}]},
        [],
    ]


def roster(team: int, week: int, *, stats: bool) -> dict[str, Any]:
    players = []
    for i, player in enumerate(twin.roster_of(team)):
        spot = STARTING[i] if i < len(STARTING) else "BN"
        entry: list[Any] = [
            player_head(player),
            {
                "selected_position": [
                    {"coverage_type": "week", "week": str(week)},
                    {"position": spot},
                    {"is_flex": 0},
                ]
            },
        ]
        if stats:
            scored = twin.PLAYERS[player][2] if week < WEEK else 0
            entry += [
                {"player_stats": {"0": {"coverage_type": "week", "week": str(week)}, "stats": []}},
                {"player_points": {"0": {"coverage_type": "week"}, "total": f"{scored:.2f}"}},
            ]
        players.append(entry)
    return {
        "coverage_type": "week",
        "week": str(week),
        "is_editable": 0,
        "0": {"players": _numbered("player", players)},
    }


def _against(team: int) -> float:
    weeks = range(1, WEEK)
    return sum(twin._score(twin._opponent(team, week), week) for week in weeks)


def standings(key: str) -> list[Any]:
    teams = []
    for entry in twin.rosters("0"):
        team, record = entry["roster_id"] - 1, entry["settings"]
        teams.append(
            [
                team_head(key, team),
                {"team_points": {"coverage_type": "season", "total": "0"}},
                {
                    "team_standings": {
                        "rank": team + 1,
                        "outcome_totals": {
                            name: str(record[name]) for name in ("wins", "losses", "ties")
                        },
                        "points_for": f"{record['fpts']}.{record['fpts_decimal']:02d}",
                        "points_against": f"{_against(team):.2f}",
                    }
                },
            ]
        )
    return [{"teams": _numbered("team", teams)}]


def scoreboard(key: str, week: int, *, until: int = 15) -> dict[str, Any]:
    """The games of a week before ``until``, when the playoffs start."""
    games: dict[int, list[Any]] = {}
    for entry in twin.matchups(week) if week < until else []:
        games.setdefault(entry["matchup_id"], []).append(
            [
                team_head(key, entry["roster_id"] - 1),
                {
                    "team_points": {"coverage_type": "week", "total": f"{entry['points']:.2f}"},
                    "team_projected_points": {"coverage_type": "week", "total": "101.10"},
                },
            ]
        )
    return {
        "week": str(week),
        "0": {
            "matchups": _numbered(
                "matchup",
                [
                    {"week": str(week), "status": "x", "0": {"teams": _numbered("team", sides)}}
                    for _, sides in sorted(games.items())
                ],
            )
        },
    }


def transactions(key: str) -> Any:
    made: list[Any] = []
    for week in range(WEEK, 0, -1):
        for move in twin.transactions(week):
            ((player, team),) = move["adds"].items()
            made.append(
                [
                    {
                        "transaction_key": f"{key}.tr.{week}",
                        "transaction_id": move["transaction_id"],
                        "type": "add",
                        "status": "successful",
                        "timestamp": str(move["created"] // 1000),
                    },
                    {
                        "players": _numbered(
                            "player",
                            [
                                [
                                    player_head(player)[:5],
                                    {
                                        "transaction_data": [
                                            {
                                                "type": "add",
                                                "source_type": "freeagents",
                                                "destination_type": "team",
                                                "destination_team_key": f"{key}.t.{team}",
                                            }
                                        ]
                                    },
                                ]
                            ],
                        )
                    },
                ]
            )
    return _numbered("transaction", made)


def draft_results(key: str) -> Any:
    return _numbered(
        "draft_result",
        [
            {
                "pick": pick["pick_no"],
                "round": pick["round"],
                "team_key": f"{key}.t.{pick['roster_id']}",
                "player_key": f"{GAME}.p.{YAHOO_IDS[pick['player_id']]}",
            }
            for pick in twin.picks("0")
        ],
    )


class FakeYahoo:
    """Yahoo's sign-in and Fantasy API. ``calls`` counts every Fantasy path asked for;
    ``answers`` are given in place of the usual ones, one each."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.token_calls: list[dict[str, str]] = []
        self.answers: list[httpx.Response] = []
        self.token_answers: list[httpx.Response] = []
        self.refresh_tokens = {"Zzprivate-refresh-0"}
        self.access_tokens: set[str] = set()
        self.methods: set[str] = set()
        self.owned: dict[str, str] | None = None
        """What Yahoo says of a player nobody has, by our id (``freeagents`` when he isn't
        in it). ``None``: Yahoo refuses the question."""
        self._made = 0

    # ---- sign-in

    def token(self, request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.token_calls.append(form)
        if self.token_answers:
            return self.token_answers.pop(0)
        app = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
        if request.headers.get("Authorization") != f"Basic {app}":
            return httpx.Response(401, json={"error": "invalid_client"})
        if form["grant_type"] == "refresh_token":
            if form["refresh_token"] not in self.refresh_tokens:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.refresh_tokens.discard(form["refresh_token"])  # Yahoo may hand out a new one
        elif form["grant_type"] != "authorization_code" or form.get("code") != "made-up-code":
            return httpx.Response(400, json={"error": "invalid_grant"})
        self._made += 1
        refresh, access = f"Zzprivate-refresh-{self._made}", f"Zzprivate-access-{self._made}"
        self.refresh_tokens.add(refresh)
        self.access_tokens.add(access)
        return httpx.Response(
            200,
            json={
                "access_token": access,
                "refresh_token": refresh,
                "expires_in": 3600,
                "token_type": "bearer",
            },
        )

    def revoke(self) -> None:
        """The person takes the permission back at Yahoo."""
        self.refresh_tokens.clear()
        self.access_tokens.clear()

    # ---- the Fantasy API

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.split("/fantasy/v2", 1)[-1]
        self.calls.append(path)
        self.methods.add(request.method)
        if self.answers:
            return self.answers.pop(0)
        if request.headers.get("Authorization", "").removeprefix("Bearer ") not in (
            self.access_tokens
        ):
            return _refusal(401, 'OAuth oauth_problem="token_expired"')
        assert request.url.params["format"] == "json"
        inside = self.answer(path)
        if inside is None:
            return _refusal(400, "Invalid resource")
        return httpx.Response(200, json=_content(**inside))

    def answer(self, path: str) -> dict[str, Any] | None:
        if path == "/users;use_login=1/games;game_codes=nfl/leagues":
            return {"users": self.my_leagues()}
        found = re.fullmatch(r"/league/(\d+\.l\.\d+)/(.+)", path)
        if found is None or found[1] not in LEAGUES:
            return None
        key, rest = found[1], found[2]
        part = self.part(key, rest)
        return None if part is None else {"league": [league_head(key), part]}

    def part(self, key: str, rest: str) -> dict[str, Any] | None:
        if rest == "settings":
            return {"settings": settings(key)}
        if rest == "standings":
            return {"standings": standings(key)}
        if rest == "teams/roster":
            return self.rosters(key, WEEK, stats=False)
        if week := re.fullmatch(
            r"teams/roster;week=(\d+)/players/stats;type=week;week=(\d+)", rest
        ):
            assert week[1] == week[2]
            return self.rosters(key, int(week[1]), stats=True)
        if week := re.fullmatch(r"scoreboard;week=(\d+)", rest):
            return {"scoreboard": scoreboard(key, int(week[1]))}
        if rest == "transactions":
            return {"transactions": transactions(key)}
        if rest == "draftresults":
            return {"draft_results": draft_results(key)}
        if keys := re.fullmatch(r"players;player_keys=([\d.p,]+)(/ownership)?", rest):
            if keys[2] and self.owned is None:
                return None
            wanted = keys[1].split(",")
            assert len(wanted) <= 25
            by_key = {f"{GAME}.p.{number}": player for player, number in YAHOO_IDS.items()}
            told = [
                [player_head(by_key[k]), *([self.ownership(by_key[k])] if keys[2] else [])]
                for k in wanted
            ]
            return {"players": _numbered("player", told)}
        return None

    def ownership(self, player: str) -> dict[str, Any]:
        said = (self.owned or {}).get(player, "freeagents")
        on = {"waiver_date": "2025-11-04"} if said == "waivers" else {}
        return {"ownership": {"ownership_type": said, **on}}

    @staticmethod
    def rosters(key: str, week: int, *, stats: bool) -> dict[str, Any]:
        return {
            "teams": _numbered(
                "team",
                [
                    [team_head(key, team), {"roster": roster(team, week, stats=stats)}]
                    for team in range(TEAMS)
                ],
            )
        }

    @staticmethod
    def my_leagues() -> Any:
        def game(number: str, season: str, leagues: list[Any]) -> list[Any]:
            head = {"game_key": number, "code": "nfl", "season": season}
            return [head, {"leagues": _numbered("league", [[entry] for entry in leagues])}]

        old = {**league_head("461.l.5"), "season": "2025", "is_finished": 1}
        return _numbered(
            "user",
            [
                [
                    {"guid": "ZZPRIVATEGUID1"},
                    {
                        "games": _numbered(
                            "game",
                            [
                                game("461", "2025", [old]),
                                game(GAME, twin.SEASON, [league_head(k) for k in LEAGUES]),
                            ],
                        )
                    },
                ]
            ],
        )

    # ---- as transports

    def route(self, request: httpx.Request) -> httpx.Response:
        return self.token(request) if "/oauth2/" in request.url.path else self.handle(request)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.route)


def _refusal(status: int, said: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"xml:lang": "en-us", "description": said}})


def not_in_this_league() -> httpx.Response:
    return _refusal(
        403, "You are not allowed to view this page because you are not in this league."
    )
