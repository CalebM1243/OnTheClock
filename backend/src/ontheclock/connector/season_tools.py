"""Four more read-only tools (issue #2113): this week's matchup, the standings, the free
agents and the weeks ahead. Each calls the route behind the app's own page and shortens
the answer, as :mod:`ontheclock.connector.tools` does. Off season, before the draft or
with nothing to show, the answer is the route's plain sentence, not an error."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from ontheclock.connector.text import clean
from ontheclock.connector.tools import (
    CAN_BE_ADDED,
    LINEUP_NOTES,
    READ_ONLY,
    Context,
    LeagueArg,
    Picked,
    SleeperArg,
    _names,
    _num,
    _rows,
    _with_league,
    fetch,
    package,
    player,
    still_playing,
)

MAX_FREE = 25
NOTHING_YET = (404, 409)
"""Refusals that only mean there is nothing to show now."""
SORTS = {"points": "points", "points_per_game": "per_game", "this_week": "ahead"}


async def _read(
    ctx: Context, picked: Picked, tail: str, asked: dict[str, str] | None = None
) -> tuple[dict[str, Any], None] | tuple[None, dict[str, Any]]:
    """The route's answer, or the reply to give when there is nothing to show."""
    answer, problem = await fetch(ctx, picked, tail, required=False, asked=asked)
    if problem is None:
        return answer.data, None
    if answer.status in NOTHING_YET:
        return None, package(picked, None, {"message": problem})
    raise ToolError(problem)


def _seat(seat: dict[str, Any]) -> dict[str, Any]:
    p = seat.get("player")
    if not isinstance(p, dict):
        return {"slot": clean(seat.get("slot", ""), 20), "name": None}
    return {
        "slot": clean(seat.get("slot", ""), 20),
        **player(p, expected=_num(p.get("projected")), scored=_num(p.get("scored"))),
    }


async def _matchup(ctx: Context, picked: Picked) -> dict[str, Any]:
    d, reply = await _read(ctx, picked, "lineup")
    if d is None:
        return reply or {}
    live: dict[str, Any] = d["live"] if isinstance(d.get("live"), dict) else {}
    survive: dict[str, Any] = d["survive"] if isinstance(d.get("survive"), dict) else {}
    opponent = clean(d.get("opponent") or "") or None
    data: dict[str, Any] = {
        "team": clean(d.get("team", "")),
        "opponent": opponent,
        "score": _num(live.get("points")),
        "opponent_score": _num(live.get("opponentPoints")),
        "expected": _num(d.get("pointsSet")),
        "opponent_expected": _num(d.get("opponentPoints")),
        "win_chance": _num(d.get("oddsSet")),
        "chance_to_survive_the_week": _num(survive.get("chanceSet")),
        "week_over": bool(live.get("ended")) if live else None,
        # ``setSeats`` is left out when the lineup as set is the best one.
        "my_lineup": [_seat(s) for s in _rows(d.get("setSeats") or d.get("best"))],
        "still_to_play": _names(live.get("leftNames")) if live else None,
        "opponent_still_to_play": _names(live.get("opponentLeftNames")) if live else None,
    }
    notes = [clean(n, 300) for n in (d.get("notes") or [])[:LINEUP_NOTES]]
    if opponent is None:
        notes.append("There is no head-to-head matchup this week.")
    if not live:
        notes.append("No scores yet: the numbers are what is expected.")
    if d.get("noOdds"):
        notes.append(str(d["noOdds"]))
    lists = ("my_lineup", "still_to_play", "opponent_still_to_play")
    return package(picked, d.get("week"), data, lists, notes)


def _share(team: dict[str, Any]) -> float:
    wins, losses, ties = (_num(team.get(k)) or 0 for k in ("wins", "losses", "ties"))
    games = wins + losses + ties
    return 0.0 if games == 0 else (wins + ties / 2) / games


async def _standings(ctx: Context, picked: Picked) -> dict[str, Any]:
    d, reply = await _read(ctx, picked, "transactions")
    if d is None:
        return reply or {}
    luck = d.get("luck")
    rows = _rows(luck.get("teams")) if isinstance(luck, dict) else []
    if not rows:
        return package(picked, None, {"message": "There are no standings yet."})
    odds, why_not = await fetch(ctx, picked, "playoff-odds", required=False)
    found = odds.data if why_not is None and isinstance(odds.data, dict) else {}
    spots = found.get("playoffTeams")
    chances = {
        row.get("team"): _num(row["playoffs"][-1])
        for row in _rows(found.get("teams"))
        if isinstance(row.get("playoffs"), list) and row["playoffs"]
    }
    names: dict[str, Any] = d["teamNames"] if isinstance(d.get("teamNames"), dict) else {}
    # The Standings page's order: best record, then most points for.
    rows.sort(key=lambda t: (-_share(t), -(_num(t.get("pointsFor")) or 0), t.get("team", 0)))
    teams = [
        {
            "place": place,
            "team": clean(names.get(str(t.get("team")), f"Team {t.get('team')}")),
            "mine": d.get("mine") is not None and t.get("team") == d.get("mine"),
            "wins": t.get("wins"),
            "losses": t.get("losses"),
            "ties": t.get("ties"),
            "points_for": _num(t.get("pointsFor")),
            "points_against": _num(t.get("pointsAgainst")),
            "in_a_playoff_place": place <= spots if isinstance(spots, int) else None,
            "playoff_chance": chances.get(t.get("team")),
        }
        for place, t in enumerate(rows, start=1)
    ]
    weeks = [w for w in (luck or {}).get("weeks") or [] if isinstance(w, int)]
    notes = [f"Playoff places and chances: {why_not}"] if why_not else []
    after = max(weeks) if weeks else None
    if after is not None:
        notes.insert(0, f"The standings are after week {after}.")
    data = {"playoff_teams": spots if isinstance(spots, int) else None, "teams": teams}
    return package(picked, after, data, ("teams",), notes)


async def _free_agents(
    ctx: Context, picked: Picked, position: str | None, sort: str, limit: int
) -> dict[str, Any]:
    asked = {"who": "free", "sort": SORTS[sort]}
    if position:
        asked["position"] = position
    d, reply = await _read(ctx, picked, "players", asked)
    if d is None:
        return reply or {}
    still_playing(d)  # a finished league has no free agents to add
    found = _rows(d.get("players"))
    players = [
        player(
            p,
            bye_week=p.get("bye"),
            games=p.get("games"),
            points=_num(p.get("points")),
            points_per_game=_num(p.get("perGame")),
            expected_this_week=_num(p.get("expected")),
            can_be_added=CAN_BE_ADDED.get(str(p.get("addable"))),
        )
        for p in found[:limit]
    ]
    notes = []
    if not d.get("scored", True):
        notes.append("This season's scores can't be read now, so no points are shown.")
    elif not players and d.get("week") == 1:
        notes.append("Week 1 isn't over, so there is no list to sort yet.")
    elif not players:
        notes.append("No free player matches that.")
    if d.get("hidden"):
        notes.append(f"{d['hidden']} players are left out because we can't tell who they are.")
    data = {"players": players, "free_players_in_all": d.get("total")}
    return package(picked, d.get("week"), data, ("players",), notes)


async def _weeks_ahead(ctx: Context, picked: Picked) -> dict[str, Any]:
    d, reply = await _read(ctx, picked, "weeks-ahead")
    if d is None:
        return reply or {}
    weeks = [
        {
            "week": w.get("week"),
            "expected_points": _num(w.get("points")),
            "on_bye": _names(w.get("byes")),
            "open_spots": [clean(s, 20) for s in w.get("open") or []],
        }
        for w in _rows(d.get("weeks"))
    ]
    notes = []
    if d.get("out"):
        notes.append(clean(d["out"], 300))
    elif not weeks:
        notes.append("There are no weeks left to plan.")
    if not d.get("byesKnown", True):
        notes.append("The schedule couldn't be read, so byes are not known.")
    return package(picked, d.get("week"), {"weeks": weeks}, ("weeks",), notes)


def register(server: MCPServer, ctx: Context) -> None:
    def note(title: str) -> ToolAnnotations:
        return ToolAnnotations(title=title, **READ_ONLY)

    @server.tool(
        name="matchup",
        title="This week's matchup",
        description=(
            "This week's score in one league: who the person plays, both totals so far and "
            "expected, their own lineup with each player's points, who has still to play and "
            "the chance to win (for start or sit changes use lineup_advice)."
        ),
        annotations=note("This week's matchup"),
    )
    async def matchup(
        league: LeagueArg = None, sleeper_username: SleeperArg = None
    ) -> dict[str, Any]:
        return await _with_league(ctx, league, sleeper_username, lambda p: _matchup(ctx, p))

    @server.tool(
        name="standings",
        title="Standings",
        description=(
            "The league table of one league: each team's place, wins, losses, points for and "
            "against, and playoff chance (for power ratings and title chances use "
            "season_outlook)."
        ),
        annotations=note("Standings"),
    )
    async def standings(
        league: LeagueArg = None, sleeper_username: SleeperArg = None
    ) -> dict[str, Any]:
        return await _with_league(ctx, league, sleeper_username, lambda p: _standings(ctx, p))

    @server.tool(
        name="free_agents",
        title="Free agents",
        description=(
            "Lists the players nobody in one league has, by position, sorted by points, points "
            "a game or this week's expected points, with injury, bye and whether each can be "
            "added now (for who to pick up and whom to drop use waiver_advice)."
        ),
        annotations=note("Free agents"),
    )
    async def free_agents(
        position: Annotated[
            Literal["QB", "RB", "WR", "TE", "K", "DEF"] | None,
            Field(description="Only this position; left out, every position."),
        ] = None,
        sort: Annotated[
            Literal["points", "points_per_game", "this_week"],
            Field(description="Season points, points a game, or expected this week."),
        ] = "points",
        limit: Annotated[int, Field(ge=1, le=MAX_FREE, description="How many to list.")] = 10,
        league: LeagueArg = None,
        sleeper_username: SleeperArg = None,
    ) -> dict[str, Any]:
        return await _with_league(
            ctx,
            league,
            sleeper_username,
            lambda p: _free_agents(ctx, p, position, sort, limit),
        )

    @server.tool(
        name="weeks_ahead",
        title="Weeks ahead",
        description=(
            "The person's own team in every week left in one league: expected points, which "
            "players are on a bye and which starting spots nobody can fill."
        ),
        annotations=note("Weeks ahead"),
    )
    async def weeks_ahead(
        league: LeagueArg = None, sleeper_username: SleeperArg = None
    ) -> dict[str, Any]:
        return await _with_league(ctx, league, sleeper_username, lambda p: _weeks_ahead(ctx, p))
