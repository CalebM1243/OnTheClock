"""The connector's read-only league tools (all but ``my_leagues``).

Every tool picks one league (:func:`pick`), calls one or two routes that already exist
(:func:`~ontheclock.connector.inproc.call_api`, fixed list) and turns the answer into a
short summary: only the numbers and names a person asks about, no ids, photo addresses or
screen layout. What is returned is cut to :data:`MAX_TEXT` characters at a whole item,
saying what was left out. Names written by other people (leagues, teams, players) are
cleaned (:func:`~ontheclock.connector.text.clean`) and only appear in named data fields.
"""

from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import FastAPI
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from ontheclock.accounts import Account
from ontheclock.connector.inproc import Answer, call_api
from ontheclock.connector.store import valid_sleeper_name
from ontheclock.connector.text import clean

MAX_TEXT = 12_000
"""Characters of one answer (about 3,000 tokens: well under any client's limit)."""
MAX_MOVES = 20
ESPN_STALE_SECONDS = 3 * 3600.0
"""An ESPN read older than this is said to be old (the extension reads again every 30
minutes while ESPN is open, 15 on game days)."""
LINEUP_NOTES = 6
CAN_BE_ADDED = {"now": "now", "claim": "by a waiver claim", "no": "not today"}
"""The Waivers route's ``addable`` in words; anything else can't be told."""
LOOK_AGAIN = "Look again Sunday at noon Eastern: late news often changes the moves."
"""Said when the route gives a ``lookAgain`` (always the coming Sunday at
:data:`~ontheclock.waivers.addable.SUNDAY_LOOK`)."""
MAX_CHOICES = 8

LeagueArg = Annotated[
    str | None,
    Field(
        description=("The league's name or id. Not needed when the person has only one league."),
        max_length=80,
    ),
]
SleeperArg = Annotated[
    str | None,
    Field(
        description="A Sleeper username, if it is not saved in Handcuff already.",
        max_length=40,
    ),
]


@dataclass(frozen=True)
class Context:
    """What the tools need from the server."""

    app: FastAPI
    account: Callable[[], Account]
    leagues: Callable[[str | None], Awaitable[tuple[list[Any], list[str]]]]
    """Every league of the account (``LeagueOut``) and notes about ones that could not
    be read, given a Sleeper username."""
    sleeper_name: Callable[[Account, str | None], str | None]


@dataclass(frozen=True)
class Picked:
    platform: str
    league_id: str
    name: str | None
    read_at: str | None
    user: str | None
    account: Account


# ------------------------------------------------------------------ choosing


def _choice(league: Any) -> dict[str, Any]:
    return {
        "platform": league.platform,
        "name": league.name,
        "league_id": league.league_id,
        "teams": league.teams,
        "team_names": league.team_names[:4],
    }


async def pick(
    ctx: Context, league: str | None, sleeper_username: str | None
) -> Picked | dict[str, Any]:
    """The one league asked about, or ``{"choose_a_league": [...]}`` when it isn't clear
    which (several leagues and none named, or a name that fits more than one)."""
    account = ctx.account()
    leagues, notes = await ctx.leagues(sleeper_username)
    if not leagues:
        raise ToolError(" ".join(notes) or "No leagues were found.")
    chosen = list(leagues)
    asked = clean(league or "", 80).casefold()
    if asked:
        by_id = [x for x in leagues if x.league_id.casefold() == asked]
        by_name = [x for x in leagues if (x.name or "").casefold() == asked]
        by_part = [x for x in leagues if asked in (x.name or "").casefold()]
        by_team = [x for x in leagues if any(asked == t.casefold() for t in x.team_names)]
        chosen = by_id or by_name or by_part or by_team
        if not chosen:
            return {
                "message": "No league matches that. These are the leagues:",
                "choose_a_league": [_choice(x) for x in leagues],
            }
    if len(chosen) > 1:
        message = (
            "More than one league fits. Ask again with one of these league names or ids:"
            if asked
            else "There is more than one league. Ask again with one of these league names or ids:"
        )
        return {"message": message, "choose_a_league": [_choice(x) for x in chosen]}
    one = chosen[0]
    user = None
    if one.platform == "sleeper":
        user = ctx.sleeper_name(account, sleeper_username)
        if user is None or not valid_sleeper_name(user):
            raise ToolError(
                "This is a Sleeper league: give your Sleeper username (sleeper_username)."
            )
    return Picked(one.platform, one.league_id, one.name, one.last_read_at, user, account)


# ----------------------------------------------------------------- the routes


def _problem(status: int, detail: str | None) -> str:
    if detail:
        return clean(detail, 300)
    return {
        404: "Handcuff has nothing for that yet.",
        409: "That isn't available for this league right now.",
        422: "That league's data could not be used.",
        429: "Handcuff was asked too often. Wait a minute and ask again.",
    }.get(status, "Handcuff could not answer that right now. Try again in a moment.")


async def fetch(
    ctx: Context,
    picked: Picked,
    tail: str,
    *,
    required: bool = True,
    asked: dict[str, str] | None = None,
) -> tuple[Answer, str | None]:
    """One route of the league. A refusal is a tool error (when ``required``) or comes
    back with a plain sentence for the caller to word. ``asked``: the route's own query
    (a named player), sent with the Sleeper username."""
    path = f"/api/v1/{picked.platform}/leagues/{picked.league_id}/{tail}"
    query: dict[str, str | int] = dict(asked or {})
    if picked.user is not None:
        query["user"] = picked.user
    answer = await call_api(ctx.app, picked.account, "GET", path, query=query)
    if answer.status == 200 and answer.data is not None:
        return answer, None
    problem = _problem(answer.status, answer.detail)
    if required:
        raise ToolError(problem)
    return answer, problem


def now() -> float:
    """The time (a function so a test can set it)."""
    return time.time()


def freshness(picked: Picked) -> list[str]:
    """ESPN answers come from what the browser extension last read."""
    if picked.platform != "espn":
        return []
    if not picked.read_at:
        return ["ESPN's data for this league has no read time."]
    try:
        read = datetime.fromisoformat(picked.read_at)
    except ValueError:
        return []
    if read.tzinfo is None:
        read = read.replace(tzinfo=UTC)
    age = now() - read.timestamp()
    if age > ESPN_STALE_SECONDS:
        hours = int(age // 3600)
        return [
            f"ESPN's data was last read {hours} hours ago, so it may be out of date: "
            "open the league on ESPN in Chrome with the Handcuff extension to refresh it."
        ]
    return []


# ------------------------------------------------------------------ the answer


def package(
    picked: Picked,
    week: object,
    data: dict[str, Any],
    lists: tuple[str, ...] = (),
    notes: list[str] | None = None,
) -> dict[str, Any]:
    """The answer: league, week, the summary, and notes, cut to :data:`MAX_TEXT`
    characters at a whole item of one of ``lists`` (the longest first)."""
    result: dict[str, Any] = {
        "league": {"platform": picked.platform, "name": picked.name},
        "week": week if isinstance(week, int) else None,
        **data,
    }
    if picked.platform == "espn":
        result["espn_read_at"] = picked.read_at
    result["notes"] = [clean(n, 300) for n in [*freshness(picked), *(notes or [])]][:8]
    left: dict[str, int] = {}
    while len(json.dumps(result, ensure_ascii=False)) > MAX_TEXT:
        longest = max(
            (k for k in lists if result.get(k)),
            key=lambda k: len(json.dumps(result[k], ensure_ascii=False)),
            default=None,
        )
        if longest is None:
            break
        result[longest] = result[longest][:-1]
        left[longest] = left.get(longest, 0) + 1
        result["left_out"] = {k: f"{n} more not shown (answer too long)" for k, n in left.items()}
    return result


def player(p: Any, **extra: Any) -> dict[str, Any]:
    """A player by name, position, team and injury (no ids or photos)."""
    if not isinstance(p, dict):
        return {}
    out: dict[str, Any] = {"name": clean(p.get("name", ""))}
    for key in ("position", "team", "injury"):
        if p.get(key):
            out[key] = clean(p[key], 20)
    out.update({k: v for k, v in extra.items() if v is not None})
    return out


def _names(players: object) -> list[str]:
    return (
        [clean(p.get("name", "")) for p in players if isinstance(p, dict)]
        if isinstance(players, list)
        else []
    )


def _rows(value: object) -> list[dict[str, Any]]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _num(value: object) -> float | int | None:
    return value if isinstance(value, int | float) and not isinstance(value, bool) else None


def _swap(swap: Any) -> dict[str, Any]:
    if not isinstance(swap, dict):
        return {}
    return {
        k: v
        for k, v in {
            "start": player(swap.get("start")) or None,
            "sit": player(swap.get("sit")) or None,
            "points_change": _num(swap.get("pointsChange")),
            "win_chance_change": _num(swap.get("oddsChange")),
        }.items()
        if v is not None
    }


# --------------------------------------------------------------------- tools

READ_ONLY = {"read_only_hint": True, "open_world_hint": False, "destructive_hint": False}


async def _with_league(
    ctx: Context,
    league: str | None,
    sleeper_username: str | None,
    work: Callable[[Picked], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    picked = await pick(ctx, league, sleeper_username)
    return picked if isinstance(picked, dict) else await work(picked)


async def _lineup_advice(ctx: Context, picked: Picked) -> dict[str, Any]:
    answer, _ = await fetch(ctx, picked, "lineup")
    d: dict[str, Any] = answer.data
    live = d.get("live") if isinstance(d.get("live"), dict) else None
    data: dict[str, Any] = {
        "team": clean(d.get("team", "")),
        "opponent": clean(d.get("opponent") or "") or None,
        "lineup_is_fine": bool(d.get("fine")),
        "points_now": _num(d.get("pointsSet")),
        "points_if_changed": _num(d.get("pointsBest")),
        "opponent_points": _num(d.get("opponentPoints")),
        "win_chance_now": _num(d.get("oddsSet")),
        "win_chance_if_changed": _num(d.get("oddsBest")),
        "changes": [_swap(x) for x in _rows(d.get("changes"))],
        "empty_or_weak_spots": [
            {
                "slot": clean(h.get("slot", ""), 20),
                "player": player(h.get("player")) or None,
                "reason": clean(h.get("reason", ""), 200),
                "fix": _swap(h.get("fix")) or None,
            }
            for h in _rows(d.get("holes"))
        ],
        "close_calls": [_swap(x) for x in _rows(d.get("closeCalls"))],
        "projections_at": d.get("projectionsAt"),
    }
    if live is not None:
        data["live"] = {
            "points": _num(live.get("points")),
            "opponent_points": _num(live.get("opponentPoints")),
            "players_left": _num(live.get("left")),
            "opponent_players_left": _num(live.get("opponentLeft")),
            "week_over": bool(live.get("ended")),
        }
    notes = [clean(n, 300) for n in (d.get("notes") or [])[:LINEUP_NOTES]]
    if d.get("noOdds"):
        notes.append(str(d["noOdds"]))
    return package(
        picked, d.get("week"), data, ("changes", "empty_or_weak_spots", "close_calls"), notes
    )


async def _waiver_advice(ctx: Context, picked: Picked) -> dict[str, Any]:
    answer, _ = await fetch(ctx, picked, "waivers")
    d: dict[str, Any] = answer.data
    data: dict[str, Any] = {
        "moves": [
            {
                "add": player(m.get("add"), projected=_num((m.get("add") or {}).get("projected"))),
                "drop": player(m.get("drop")) or None,
                "points_gained": _num(m.get("gain")),
                "bid": m.get("bid"),
                "can_be_added": CAN_BE_ADDED.get(str(m.get("addable"))),
            }
            for m in _rows(d.get("moves"))
        ],
        "alerts": [
            {
                "kind": clean(a.get("kind", ""), 30),
                "player": player(a.get("player")),
                "action": clean(a.get("action", ""), 200),
                "points_at_stake": _num(a.get("pointsAtStake")),
            }
            for a in _rows(d.get("alerts"))
        ],
        "most_added": [
            {
                "player": player(t.get("player")),
                "added_by": _num(t.get("adds")),
                "points_gained": _num(t.get("gain")),
                "worth_a_claim": bool(t.get("worthClaim")),
            }
            for t in _rows(d.get("trending"))[:8]
        ],
        "budget_left": d.get("budgetLeft"),
        "projections_at": d.get("projectionsAt"),
    }
    notes = [LOOK_AGAIN] if d.get("lookAgain") else []
    if d.get("addsOff"):
        notes.append("This league has pickups switched off, so nobody can be added now.")
    elif not data["moves"]:
        notes.append("No waiver move improves the lineup right now.")
    return package(picked, d.get("week"), data, ("moves", "alerts", "most_added"), notes)


def still_playing(rosters: Any) -> None:
    """A finished league's rosters and player list still answer, to look back at: a tool
    that would read them as a league being played says it is over instead."""
    if rosters.get("over"):
        raise ToolError(clean(rosters["over"]))


async def _league_rosters(ctx: Context, picked: Picked, team: Any) -> dict[str, Any]:
    answer, _ = await fetch(ctx, picked, "trade-league")
    d: dict[str, Any] = answer.data
    still_playing(d)
    rows = _rows(d.get("teams"))
    if team:
        rows = [t for t in rows if clean(t.get("label", "")).casefold() == team.casefold()] or [
            t for t in rows if team.casefold() in clean(t.get("label", "")).casefold()
        ]
        if not rows:
            raise ToolError("No team in that league has that name.")
        if len(rows) > 1:
            return {
                "message": "More than one team fits. Ask again with one of these names:",
                "choose_a_team": [clean(t.get("label", "")) for t in rows],
            }
    shown = 10_000 if team else 10
    while True:
        teams = [
            {
                "team": clean(t.get("label", "")),
                "mine": bool(t.get("mine")),
                "record": clean(t.get("record", ""), 20) or None,
                "players": [
                    player(p, rest_of_season_points=_num(p.get("rosPoints")))
                    for p in sorted(
                        _rows(t.get("players")),
                        key=lambda p: -(_num(p.get("rosPoints")) or 0),
                    )[:shown]
                ],
                "players_in_all": len(_rows(t.get("players"))),
            }
            for t in rows
        ]
        data = {
            "teams": teams,
            "trade_deadline_week": d.get("deadlineWeek"),
            "trades_close_at": d.get("deadlineAt"),  # ESPN and Yahoo give a day, not a week
        }
        result = package(picked, d.get("week"), data)
        if team or shown <= 1 or len(json.dumps(result, ensure_ascii=False)) <= MAX_TEXT:
            break
        shown = shown - 2 if shown > 4 else shown - 1
    extra = [] if team else [f"Each team shows its best {shown} players by projected points."]
    if d.get("tradesOff"):
        extra.append("This league has trades switched off now.")
    return package(picked, d.get("week"), data, ("teams",), extra)


async def _check_trade(
    ctx: Context, picked: Picked, give: Any, get: Any, other_team: Any
) -> dict[str, Any]:
    if not give and not get:
        raise ToolError("Name at least one player to give or to get.")
    base, _ = await fetch(ctx, picked, "trade-league")
    still_playing(base.data)
    teams = _rows(base.data.get("teams"))
    mine = [t for t in teams if t.get("mine")]
    if len(mine) != 1:
        raise ToolError("Handcuff could not tell which team is the person's in this league.")
    others = [t for t in teams if not t.get("mine")]
    if other_team:
        wanted = other_team.casefold()
        others = [t for t in others if clean(t.get("label", "")).casefold() == wanted] or [
            t for t in others if wanted in clean(t.get("label", "")).casefold()
        ]
        if not others:
            raise ToolError("No other team in that league has that name.")
    gave = _match(give, [mine[0]])
    got = _match(get, others)
    if isinstance(gave, str):
        raise ToolError(gave)
    if isinstance(got, str):
        raise ToolError(got)
    if isinstance(gave, dict) or isinstance(got, dict):
        return gave if isinstance(gave, dict) else got  # an unclear name: the choices
    partners = {t["teamId"] for _, t in got}
    if len(partners) > 1:
        return {
            "message": "Those players are on different teams. Name one team to trade with.",
            "choose_a_team": [clean(t.get("label", "")) for t in others if t["teamId"] in partners],
        }
    partner = got[0][1] if got else others[0]
    if not got and len(others) != 1:
        raise ToolError("Name the other team (other_team) when you only give players.")
    body = {
        "teamA": mine[0]["teamId"],
        "teamB": partner["teamId"],
        "aGives": [p["playerId"] for p, _ in gave],
        "bGives": [p["playerId"] for p, _ in got],
    }
    path = f"/api/v1/{picked.platform}/leagues/{picked.league_id}/trade-analysis"
    query: dict[str, str | int] = {} if picked.user is None else {"user": picked.user}
    answer = await call_api(ctx.app, picked.account, "POST", path, query=query, body=body)
    if answer.status != 200 or not isinstance(answer.data, dict):
        raise ToolError(_problem(answer.status, answer.detail))
    d = answer.data
    confidence: dict[str, Any] = d["confidence"] if isinstance(d.get("confidence"), dict) else {}
    # The route names the favoured side by its team id; the sides carry labels.
    favoured = next(
        (
            clean(side.get("label", ""))
            for side in _rows(d.get("sides"))
            if side.get("teamId") == confidence.get("favoured")
        ),
        None,
    )
    data: dict[str, Any] = {
        "sides": [
            {
                "team": clean(side.get("label", "")),
                "gives": [_traded(p) for p in _rows(side.get("gives"))],
                "gets": [_traded(p) for p in _rows(side.get("gets"))],
                "must_drop": [_traded(p) for p in _rows(side.get("dropped"))],
                "rest_of_season_points_change": _num(side.get("pointsDelta")),
                "weekly_lineup_points_change": _num(side.get("lineupDelta")),
                "overall_value": _num(side.get("value")),
            }
            for side in _rows(d.get("sides"))
        ],
        "favours": favoured,
        "gap": _num(confidence.get("gap")),
        "how_often_such_trades_went_that_way": _num(confidence.get("rate")),
    }
    return package(picked, d.get("week"), data, ("sides",))


async def _season_outlook(ctx: Context, picked: Picked) -> dict[str, Any]:
    power, _ = await fetch(ctx, picked, "power")
    odds, why_not = await fetch(ctx, picked, "playoff-odds", required=False)
    names: dict[str, str] = {}
    mine: int | None = None
    odds_by_team: dict[int, tuple[float | None, float | None]] = {}
    if odds.status == 200 and isinstance(odds.data, dict):
        names = (
            {str(k): clean(v) for k, v in (odds.data.get("teamNames") or {}).items()}
            if isinstance(odds.data.get("teamNames"), dict)
            else {}
        )
        mine = odds.data.get("mine") if isinstance(odds.data.get("mine"), int) else None
        for row in _rows(odds.data.get("teams")):
            playoffs, title = row.get("playoffs"), row.get("title")
            odds_by_team[row.get("team", -1)] = (
                _num(playoffs[-1]) if isinstance(playoffs, list) and playoffs else None,
                _num(title[-1]) if isinstance(title, list) and title else None,
            )
    teams = []
    for t in _rows(power.data.get("teams")):
        chance = odds_by_team.get(t.get("team", -1), (None, None))
        teams.append(
            {
                "rank": t.get("rank"),
                "team": clean(t.get("name") or names.get(str(t.get("team")), "")),
                "mine": mine is not None and t.get("team") == mine,
                "rating": _num(t.get("rating")),
                "average_points": _num(t.get("averagePoints")),
                "recent_points": _num(t.get("recentPoints")),
                "playoff_chance": chance[0],
                "title_chance": chance[1],
                "summary": clean(t.get("blurb", ""), 160) or None,
            }
        )
    notes = [f"Playoff odds: {why_not}"] if why_not else []
    return package(picked, power.data.get("week"), {"teams": teams}, ("teams",), notes)


async def _opponents(ctx: Context, picked: Picked) -> dict[str, Any]:
    scouting, why_scouting = await fetch(ctx, picked, "scouting", required=False)
    rivalries, why_rivalries = await fetch(ctx, picked, "rivalries", required=False)
    if scouting.status != 200 and rivalries.status != 200:
        raise ToolError(why_scouting or "Nothing is known about the other managers yet.")
    managers = []
    if scouting.status == 200 and isinstance(scouting.data, dict):
        for m in _rows(scouting.data.get("leaguemates")):
            managers.append(
                {
                    "team": clean(m.get("teamName", "")),
                    "seasons_read": m.get("seasons"),
                    "how_sure": clean(m.get("confidenceText", ""), 160) or None,
                    "habits": [clean(h.get("text", ""), 200) for h in _rows(m.get("habits"))[:4]],
                }
            )
    records = []
    if rivalries.status == 200 and isinstance(rivalries.data, dict):
        me = rivalries.data.get("myTeam")
        names = rivalries.data.get("teamNames")
        teams_named: dict[str, Any] = names if isinstance(names, dict) else {}

        def label(n: object) -> str:
            return clean(teams_named.get(str(n), f"Team {n}"))

        for pair in _rows(rivalries.data.get("pairs")):
            if me not in (pair.get("teamA"), pair.get("teamB")):
                continue
            mine_is_a = pair.get("teamA") == me
            other = pair.get("teamB") if mine_is_a else pair.get("teamA")
            records.append(
                {
                    "against": label(other),
                    "my_wins": pair.get("winsA" if mine_is_a else "winsB"),
                    "their_wins": pair.get("winsB" if mine_is_a else "winsA"),
                    "ties": pair.get("ties"),
                }
            )
    notes = [n for n in (why_scouting, why_rivalries) if n]
    return package(
        picked,
        None,
        {"managers": managers, "my_record_against": records},
        ("managers", "my_record_against"),
        notes,
    )


async def _recent_moves(ctx: Context, picked: Picked, days: Any) -> dict[str, Any]:
    answer, _ = await fetch(ctx, picked, "transactions")
    d: dict[str, Any] = answer.data
    names: dict[str, Any] = d["teamNames"] if isinstance(d.get("teamNames"), dict) else {}
    moves = _rows(d.get("moves"))
    weeks: list[int] = [m["week"] for m in moves if isinstance(m.get("week"), int)]
    latest: int | None = max(weeks) if weeks else None
    back = (days + 6) // 7
    kept = [
        m
        for m in moves
        if latest is None or not isinstance(m.get("week"), int) or m["week"] > latest - back
    ]
    kept.sort(key=lambda m: -(m["week"] if isinstance(m.get("week"), int) else 0))
    total = len(kept)
    out = [
        {
            "kind": clean(m.get("kind", ""), 20),
            "week": m.get("week"),
            "sides": [
                {
                    "team": clean(names.get(str(s.get("team")), f"Team {s.get('team')}")),
                    "gets": [clean(x) for x in (s.get("gets") or [])[:8]],
                    "gives": [clean(x) for x in (s.get("gives") or [])[:8]],
                    "points_gained_since": _num(s.get("gain")),
                }
                for s in _rows(m.get("sides"))
            ],
        }
        for m in kept[:MAX_MOVES]
    ]
    notes = []
    if total > MAX_MOVES:
        notes.append(f"{total - MAX_MOVES} older moves in that time are not shown.")
    if not out:
        notes.append("No trades or pickups in that time.")
    return package(picked, latest, {"moves": out}, ("moves",), notes)


def _choices(answer: Answer) -> list[dict[str, Any]] | None:
    """The players a name fits, from a route's 422 (``None``: it is not that answer)."""
    detail = answer.data.get("detail") if isinstance(answer.data, dict) else None
    rows = detail.get("choices") if isinstance(detail, dict) else None
    if answer.status != 422 or not isinstance(rows, list):
        return None
    return [player(r) for r in rows[:MAX_CHOICES] if isinstance(r, dict) and r.get("name")]


async def _named(
    ctx: Context, picked: Picked, tail: str, asked: dict[str, str]
) -> tuple[Answer | None, dict[str, Any] | None]:
    """A route that takes player names: its answer, or (a name that fits several players)
    the ``choose_a_player`` reply to give back instead."""
    answer, problem = await fetch(ctx, picked, tail, required=False, asked=asked)
    if problem is None:
        return answer, None
    choices = _choices(answer)
    if choices is None:
        raise ToolError(problem)
    return None, {
        "message": "A name fits more than one player. Ask again with the full name, "
        "or with the team and position, of one of these:",
        "choose_a_player": choices,
    }


def _weeks(rows: object) -> list[dict[str, Any]]:
    return [
        {"week": r.get("week"), "points": _num(r.get("points"))}
        for r in _rows(rows)
        if isinstance(r.get("week"), int)
    ]


async def _compare_swap(ctx: Context, picked: Picked, add: str, drop: str | None) -> dict[str, Any]:
    asked = {"add": clean(add, 80)}
    if drop:
        asked["drop"] = clean(drop, 80)
    answer, choose = await _named(ctx, picked, "swap", asked)
    if choose is not None or answer is None:
        return choose or {}
    d: dict[str, Any] = answer.data
    added = d.get("add")
    data: dict[str, Any] = {
        "allowed": bool(d.get("allowed")),
        "reasons": [clean(r, 300) for r in d.get("reasons") or []][:4],
        "add": player(added, projected=_num((added or {}).get("projected"))),
        "drop": player(d.get("drop")) or None,
        "drop_was_picked_for_you": bool(d.get("dropChosen")),
        "points_gained": _num(d.get("gain")),
        "points_gained_this_week": _num(d.get("gainThisWeek")),
        "weeks_counted": _num(d.get("weeks")),
        "worth_a_move": d.get("clearsFloor") if isinstance(d.get("clearsFloor"), bool) else None,
        "nobody_has_him": bool(d.get("free")),
        "owned_by": clean(d.get("owner") or "", 60) or None,
        "can_be_added": d.get("addable"),
        "best_drop": player(d.get("bestDrop"), points_gained=_num(d.get("bestDropGain"))) or None,
        "goes_to_injured_reserve": player(d.get("toIr")) or None,
        "over_the_position_limit_by": _num(d.get("overLimit")),
        "this_week_numbers_from": clean(d.get("thisWeekSource") or "", 200) or None,
        "later_weeks_numbers_from": clean(d.get("laterWeeksSource") or "", 200) or None,
        "projections_at": d.get("projectionsAt"),
    }
    notes = [clean(n, 300) for n in d.get("notes") or []][:5]
    return package(picked, d.get("week"), data, ("reasons",), notes)


async def _player_outlook(ctx: Context, picked: Picked, name: str) -> dict[str, Any]:
    answer, choose = await _named(ctx, picked, "player", {"name": clean(name, 80)})
    if choose is not None or answer is None:
        return choose or {}
    d: dict[str, Any] = answer.data
    who = d.get("player")
    data: dict[str, Any] = {
        "player": player(who, projected_this_week=_num((who or {}).get("projected"))),
        "status": d.get("status") if d.get("status") in ("yours", "free", "taken") else None,
        "in_injured_reserve_or_taxi": bool(d.get("inReserve")),
        "owned_by": clean(d.get("owner") or "", 60) or None,
        "can_be_added": d.get("addable"),
        "expected_points_by_week": _weeks(d.get("weeks")),
        "this_week_numbers_from": clean(d.get("thisWeekSource") or "", 200) or None,
        "later_weeks_numbers_from": clean(d.get("laterWeeksSource") or "", 200) or None,
        "projections_at": d.get("projectionsAt"),
    }
    notes = [clean(n, 300) for n in d.get("notes") or []][:5]
    return package(picked, d.get("week"), data, ("expected_points_by_week",), notes)


def register(server: MCPServer, ctx: Context) -> None:
    def note(title: str) -> ToolAnnotations:
        return ToolAnnotations(title=title, **READ_ONLY)

    @server.tool(
        name="lineup_advice",
        title="Lineup advice",
        description=(
            "This week's lineup check for one league: the starters' projected points and "
            "win chance (a fraction of 1), and any change that would raise them."
        ),
        annotations=note("Lineup advice"),
    )
    async def lineup_advice(
        league: LeagueArg = None, sleeper_username: SleeperArg = None
    ) -> dict[str, Any]:
        return await _with_league(ctx, league, sleeper_username, lambda p: _lineup_advice(ctx, p))

    @server.tool(
        name="waiver_advice",
        title="Waiver advice",
        description=(
            "Free agents worth adding for one league, with who to drop, the points each "
            "move gains and any bid, plus injury alerts and the most added players."
        ),
        annotations=note("Waiver advice"),
    )
    async def waiver_advice(
        league: LeagueArg = None, sleeper_username: SleeperArg = None
    ) -> dict[str, Any]:
        return await _with_league(ctx, league, sleeper_username, lambda p: _waiver_advice(ctx, p))

    @server.tool(
        name="league_rosters",
        title="League rosters",
        description=(
            "The teams of one league and their best players with position, NFL team, injury "
            "and rest-of-season projected points, marking the person's own team; name one "
            "team to see all its players."
        ),
        annotations=note("League rosters"),
    )
    async def league_rosters(
        league: LeagueArg = None,
        team: Annotated[
            str | None, Field(description="One team's name, to see all its players.", max_length=60)
        ] = None,
        sleeper_username: SleeperArg = None,
    ) -> dict[str, Any]:
        return await _with_league(
            ctx, league, sleeper_username, lambda p: _league_rosters(ctx, p, team)
        )

    @server.tool(
        name="check_trade",
        title="Check a trade",
        description=(
            "Weighs a trade between the person's team and another team in one league, by "
            "player names: what each side gains in rest-of-season points and in its weekly "
            "lineup, and which side the numbers favour."
        ),
        annotations=note("Check a trade"),
    )
    async def check_trade(
        give: Annotated[
            list[Annotated[str, Field(max_length=60)]],
            Field(description="Names of players the person would give.", max_length=10),
        ],
        get: Annotated[
            list[Annotated[str, Field(max_length=60)]],
            Field(description="Names of players the person would get.", max_length=10),
        ],
        other_team: Annotated[
            str | None,
            Field(
                description="The other team's name, if the players are not unique.", max_length=60
            ),
        ] = None,
        league: LeagueArg = None,
        sleeper_username: SleeperArg = None,
    ) -> dict[str, Any]:
        return await _with_league(
            ctx, league, sleeper_username, lambda p: _check_trade(ctx, p, give, get, other_team)
        )

    @server.tool(
        name="season_outlook",
        title="Season outlook",
        description=(
            "Where each team stands in one league: power rankings with ratings, and the "
            "chances (fractions of 1) of making the playoffs and winning the title."
        ),
        annotations=note("Season outlook"),
    )
    async def season_outlook(
        league: LeagueArg = None, sleeper_username: SleeperArg = None
    ) -> dict[str, Any]:
        return await _with_league(ctx, league, sleeper_username, lambda p: _season_outlook(ctx, p))

    @server.tool(
        name="opponents",
        title="Opponents",
        description=(
            "What the other managers in one league are like: their drafting habits where "
            "known, and the person's head-to-head record against each."
        ),
        annotations=note("Opponents"),
    )
    async def opponents(
        league: LeagueArg = None, sleeper_username: SleeperArg = None
    ) -> dict[str, Any]:
        return await _with_league(ctx, league, sleeper_username, lambda p: _opponents(ctx, p))

    @server.tool(
        name="recent_moves",
        title="Recent moves",
        description=(
            "The latest trades and waiver pickups in one league, with which side came out "
            "ahead (the last 14 days by default, at most 20 moves)."
        ),
        annotations=note("Recent moves"),
    )
    async def recent_moves(
        league: LeagueArg = None,
        days: Annotated[int, Field(ge=1, le=120, description="How far back to look.")] = 14,
        sleeper_username: SleeperArg = None,
    ) -> dict[str, Any]:
        return await _with_league(
            ctx, league, sleeper_username, lambda p: _recent_moves(ctx, p, days)
        )

    @server.tool(
        name="compare_swap",
        title="Compare a swap",
        description=(
            "What adding one named free agent (and dropping one named player) is worth to the "
            "person's team in one league: points gained this week and over the coming weeks, "
            "whether the league allows it, who has him, and the better player to drop."
        ),
        annotations=note("Compare a swap"),
    )
    async def compare_swap(
        add: Annotated[str, Field(description="The player to add, by name.", max_length=80)],
        drop: Annotated[
            str | None,
            Field(
                description="The player to drop, by name; left out, the best one to drop is used.",
                max_length=80,
            ),
        ] = None,
        league: LeagueArg = None,
        sleeper_username: SleeperArg = None,
    ) -> dict[str, Any]:
        return await _with_league(
            ctx, league, sleeper_username, lambda p: _compare_swap(ctx, p, add, drop)
        )

    @server.tool(
        name="player_outlook",
        title="Player outlook",
        description=(
            "One named player in one league: his position, team and injury, who has him or "
            "whether he is free, and the points he is expected to score this week and in the "
            "weeks after, with where each number comes from."
        ),
        annotations=note("Player outlook"),
    )
    async def player_outlook(
        name: Annotated[str, Field(description="The player's name.", max_length=80)],
        league: LeagueArg = None,
        sleeper_username: SleeperArg = None,
    ) -> dict[str, Any]:
        return await _with_league(
            ctx, league, sleeper_username, lambda p: _player_outlook(ctx, p, name)
        )


def _traded(p: dict[str, Any]) -> dict[str, Any]:
    return player(p, rest_of_season_points=_num(p.get("rosPoints")))


def _match(names: list[str], teams: list[dict[str, Any]]) -> Any:
    """Each name matched, case and accents aside, to a player on ``teams``: a list of
    ``(player, team)``, or a sentence (a name nobody has), or a dict of the choices (a
    name that fits two players)."""
    found: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for raw in names:
        wanted = _fold(raw)
        if not wanted:
            return "A player name was empty."
        every = [(p, t) for t in teams for p in _rows(t.get("players"))]
        exact = [(p, t) for p, t in every if _fold(p.get("name", "")) == wanted]
        part = [(p, t) for p, t in every if wanted in _fold(p.get("name", ""))]
        hits = exact or part
        if not hits:
            return f"No player named {clean(raw, 60)!r} is on that roster."
        if len(hits) > 1:
            return {
                "message": (
                    f"More than one player fits {clean(raw, 60)!r}. Ask again with the full name:"
                ),
                "choose_a_player": [
                    player(p, fantasy_team=clean(t.get("label", ""))) for p, t in hits[:6]
                ],
            }
        found.append(hits[0])
    return found


def _fold(text: object) -> str:
    import unicodedata

    plain = unicodedata.normalize("NFKD", clean(text, 80)).encode("ascii", "ignore").decode()
    return "".join(ch for ch in plain.casefold() if ch.isalnum() or ch == " ").strip()
