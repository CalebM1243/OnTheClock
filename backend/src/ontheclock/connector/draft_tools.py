"""The connector's read-only tools for draft time (issue #2148): the Board, the person's
own list, their draft plan and their leaguemates' habits. Each calls the routes behind the
app's own pages and shortens the answer, as :mod:`ontheclock.connector.tools` does. No
tool sets a tag or changes the list."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from ontheclock.adapters.errors import AdapterError
from ontheclock.api.listed import listed_players
from ontheclock.connector.inproc import Answer, call_api
from ontheclock.connector.text import clean
from ontheclock.connector.tools import (
    MAX_TEXT,
    READ_ONLY,
    Context,
    LeagueArg,
    Picked,
    SleeperArg,
    _num,
    _problem,
    _rows,
    _with_league,
    fetch,
    package,
)
from ontheclock.domain.draft_order import pick_no_for
from ontheclock.domain.enums import DraftType

MAX_BOARD = 40
MAX_LIST = 80
LIKELY = 8
MAX_HABITS = 6
QUARTERBACK_SPOTS = ("QB", "SUPER_FLEX")


@dataclass
class Setup:
    """What a league's draft is, as far as it is known."""

    teams: int | None = None
    scoring: str | None = None
    pass_td: int | None = None
    te_premium: float | None = None
    slots: dict[str, int] = field(default_factory=dict)
    kind: str = "snake"
    date: int | None = None
    """Epoch milliseconds."""
    spot: int | None = None
    budget: int | None = None
    rounds: int | None = None
    reversal: int = 0
    draft_id: str | None = None
    drafting: bool = False
    drafted: bool = False
    dynasty: bool = False
    traded_picks: bool = False

    @property
    def superflex(self) -> bool:
        return sum(self.slots.get(s, 0) for s in QUARTERBACK_SPOTS) > 1


async def _ask(
    ctx: Context,
    picked: Picked,
    path: str,
    query: dict[str, str | int] | None = None,
    body: Any = None,
) -> Answer:
    method = "GET" if body is None else "POST"
    return await call_api(
        ctx.app, picked.account, method, f"/api/v1/{path}", query=query, body=body
    )


async def _must(ctx: Context, picked: Picked, path: str, **more: Any) -> Any:
    answer = await _ask(ctx, picked, path, **more)
    if answer.status != 200 or answer.data is None:
        raise ToolError(_problem(answer.status, answer.detail))
    return answer.data


async def _espn_setup(ctx: Context, picked: Picked) -> Setup | None:
    rows = _rows(await _must(ctx, picked, "practice/espn-leagues"))
    row = next((r for r in rows if r.get("leagueId") == picked.league_id), None)
    if row is None:
        return None
    slots: dict[str, int] = row.get("slots") or {}
    kind = str(row.get("draftType") or "snake")
    return Setup(
        teams=row.get("teams"),
        scoring=row.get("scoring"),
        pass_td=row.get("passTd"),
        te_premium=row.get("tePremium"),
        slots=slots,
        kind="auction" if kind == "auction" else "snake",
        date=row.get("draftDate"),
        spot=row.get("draftSlot"),
        budget=row.get("budget"),
        rounds=sum(slots.values()) or None,
        drafted=bool(row.get("drafted")),
    )


async def _sleeper_user_id(ctx: Context, username: str) -> str | None:
    try:
        return str((await ctx.app.state.sleeper_client.get_user(username)).user_id)
    except AdapterError:
        return None


async def _sleeper_setup(ctx: Context, picked: Picked) -> Setup | None:
    user = picked.user or ""
    leagues = _rows(await _must(ctx, picked, f"sleeper/users/{user}/leagues"))
    row = next((r for r in leagues if r.get("leagueId") == picked.league_id), {})
    answer = await _ask(ctx, picked, f"sleeper/leagues/{picked.league_id}/draft")
    if answer.status == 404:
        return None
    if answer.status != 200 or not isinstance(answer.data, dict):
        raise ToolError(_problem(answer.status, answer.detail))
    d = answer.data
    settings, scoring = d.get("settings") or {}, d.get("scoring") or {}
    mine = await _sleeper_user_id(ctx, user)
    me = next((m for m in _rows(d.get("managers")) if mine and m.get("userId") == mine), None)
    spot = None
    if me is not None:
        order = d.get("slotToManagerId") or {}
        spot = next((int(s) for s, m in order.items() if m == me.get("platformId")), None)
    kind = str(settings.get("draftType") or "snake")
    reception = {0.0: "std", 0.5: "half", 1.0: "ppr"}
    return Setup(
        teams=settings.get("teams"),
        scoring=reception.get(scoring.get("pointsPerReception", -1.0)),
        pass_td=int(scoring.get("passingTdPoints") or 4),
        te_premium=scoring.get("teReceptionBonus"),
        slots=(d.get("roster") or {}).get("slots") or {},
        kind="auction" if kind == "auction" else kind,
        date=row.get("draftStart"),
        spot=spot,
        budget=settings.get("auctionBudget"),
        rounds=settings.get("rounds"),
        reversal=settings.get("reversalRound") or 0,
        draft_id=d.get("draftId"),
        drafting=d.get("status") in ("drafting", "paused"),
        drafted=d.get("status") == "complete",
        dynasty=d.get("leagueKind") == "dynasty",
        traded_picks=bool(d.get("tradedPicks")),
    )


async def _setup(ctx: Context, picked: Picked) -> Setup | None:
    reader = _espn_setup if picked.platform == "espn" else _sleeper_setup
    return await reader(ctx, picked)


def _board_query(setup: Setup | None) -> tuple[dict[str, str | int], list[str]]:
    """The Board's format for this league, and what had to be assumed."""
    if setup is None:
        return {}, [
            "This league's draft settings aren't known, so this is the Board for 12 teams, "
            "PPR, one quarterback."
        ]
    notes = []
    query: dict[str, str | int] = {
        "scoring": setup.scoring or "ppr",
        "superflex": "true" if setup.superflex else "false",
    }
    if setup.scoring is None:
        notes.append("The league's points a catch aren't 0, 0.5 or 1 or weren't read: PPR used.")
    if setup.teams and 4 <= setup.teams <= 20:
        query["teams"] = setup.teams
    if setup.pass_td in (4, 6):
        query["pass_td"] = setup.pass_td
    if setup.te_premium:
        query["te_premium"] = str(setup.te_premium)
    if setup.slots:
        query["slots"] = ",".join(s for s, n in setup.slots.items() for _ in range(n))
    return query, notes


def _season_notes(board: dict[str, Any]) -> list[str]:
    if board.get("standsInFor"):
        return [
            f"The {board['standsInFor']} projections aren't out: these numbers are the "
            f"{board.get('season')} season's."
        ]
    return []


async def _tags(ctx: Context, picked: Picked) -> dict[str, dict[str, Any]]:
    return {n["playerId"]: n for n in _rows(await _must(ctx, picked, "board/notes"))}


def _mine(note: dict[str, Any] | None) -> dict[str, str]:
    """The person's own tag and note, when they set any."""
    out = {}
    if note and note.get("tag"):
        out["tag"] = clean(note["tag"], 20)
    if note and note.get("note"):
        out["note"] = clean(note["note"], 300)
    return out


def _board_row(p: dict[str, Any], note: dict[str, Any] | None) -> dict[str, Any]:
    row = {
        "name": clean(p.get("name", "")),
        "position": p.get("position"),
        "team": p.get("team"),
        "value_rank": p.get("valueRank"),
        "tier": p.get("overallTier"),
        "position_tier": p.get("positionTier"),
        "average_pick": _num(p.get("adp")),
        "picks_later_than_value": _num(p.get("adpGap")),
        "projected_points": _num(p.get("points")),
        "injury": clean(p["injury"], 20) if p.get("injury") else None,
        **_mine(note),
    }
    return {k: v for k, v in row.items() if v is not None}


def _wanted(
    p: dict[str, Any], position: str | None, first: int | None, last: int | None, tier: int | None
) -> bool:
    if position is not None and p.get("position") != position:
        return False
    if tier is not None and p.get("overallTier") != tier:
        return False
    if first is None and last is None:
        return True
    # A range of picks is by average pick: what the room does.
    adp = p.get("adp")
    return adp is not None and (first or 1) <= adp <= (last or 10_000)


async def _draft_board(
    ctx: Context,
    picked: Picked,
    position: str | None,
    first: int | None,
    last: int | None,
    tier: int | None,
    limit: int,
) -> dict[str, Any]:
    setup = await _setup(ctx, picked)
    query, notes = _board_query(setup)
    board = await _must(ctx, picked, "board", query=query)
    tags = await _tags(ctx, picked)
    found = [p for p in _rows(board.get("players")) if _wanted(p, position, first, last, tier)]
    players = [_board_row(p, tags.get(p.get("playerId", ""))) for p in found[:limit]]
    if len(found) > limit:
        notes.append(f"{len(found)} players fit; the first {limit} by value are listed.")
    if not found:
        notes.append("No player on the Board fits.")
    data = {
        "format": {
            "teams": board.get("teams"),
            "points_a_catch": _num(board.get("ppr")),
            "superflex": board.get("superflex"),
        },
        "players": players,
    }
    return package(picked, None, data, ("players",), [*_season_notes(board), *notes])


async def _my_list(ctx: Context, account: Any) -> dict[str, Any]:
    """The list in its order, then the players with a tag or note that aren't on it."""
    one = Picked("sleeper", "", None, None, None, account)
    tags = await _tags(ctx, one)
    order = (await _must(ctx, one, "board/notes/order")).get("players") or []
    names = listed_players(ctx.app)
    ids = [*order, *(i for i in tags if i not in set(order))]
    rows = []
    for place, player_id in enumerate(ids, start=1):
        held = names.get(player_id.removeprefix("sleeper:"))
        row: dict[str, Any] = {
            "place": place if place <= len(order) else None,
            "name": clean(held.name) if held else "A player Sleeper's list doesn't name",
        }
        if held and held.position:
            row["position"] = held.position.value
        if held and held.team:
            row["team"] = held.team
        rows.append(row | _mine(tags.get(player_id)))
    result: dict[str, Any] = {"players": rows[:MAX_LIST]}
    notes = [] if rows else ["The list is empty, and no player has a tag or a note."]
    if len(rows) > MAX_LIST:
        notes.append(f"{len(rows) - MAX_LIST} more players are on the list and not shown.")
    result["notes"] = notes
    # Not a league's answer, so it is cut here, at a whole player.
    while len(str(result)) > MAX_TEXT and result["players"]:
        result["players"].pop()
        result["left_out"] = f"{len(rows) - len(result['players'])} more not shown (too long)"
    return result


def _picks(setup: Setup) -> list[dict[str, int]]:
    if setup.spot is None or not setup.teams or not setup.rounds or setup.kind == "auction":
        return []
    kind = DraftType.LINEAR if setup.kind == "linear" else DraftType.SNAKE
    return [
        {
            "round": r,
            "pick": pick_no_for(
                r, setup.spot, teams=setup.teams, draft_type=kind, reversal_round=setup.reversal
            ),
        }
        for r in range(1, setup.rounds + 1)
    ]


def _when(ms: int | None) -> str | None:
    if not ms:
        return None
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%A %d %B %Y, %H:%M UTC")


def _sheet_body(setup: Setup) -> dict[str, Any]:
    body: dict[str, Any] = {
        "platform": "espn",
        "teams": setup.teams,
        "scoring": setup.scoring or "ppr",
        "passTd": setup.pass_td if setup.pass_td in (4, 6) else 4,
        "tePremium": setup.te_premium or 0.0,
        "auction": setup.kind == "auction",
        "slot": setup.spot or 1,
        "slots": setup.slots or None,
    }
    if setup.budget:
        body["budget"] = setup.budget
    return body


async def _sheet(ctx: Context, picked: Picked, setup: Setup) -> tuple[Any, str | None]:
    """The cheat sheet's answer, or the plain sentence why there is none now."""
    if picked.platform == "espn":
        answer = await _ask(ctx, picked, "sheet", body=_sheet_body(setup))
    else:
        path = f"sleeper/drafts/{setup.draft_id}/sheet"
        answer = await _ask(ctx, picked, path, query={"slot": setup.spot or 1})
    if answer.status == 200 and isinstance(answer.data, dict):
        return answer.data, None
    if answer.status in (429, 503):
        return None, "The server is busy working out drafts. Ask again in a minute."
    return None, _problem(answer.status, answer.detail)


def _likely(report: dict[str, Any], picks: list[dict[str, int]]) -> list[dict[str, Any]]:
    """The likeliest to be there at each of the next three picks, best average pick first."""
    out = []
    for key, number in (
        ("pNext", report.get("nextPickNo")),
        ("pFollowing", report.get("followingPickNo")),
        ("pAfter", report.get("afterPickNo")),
    ):
        if not isinstance(number, int):
            continue
        there = [p for p in _rows(report.get("players")) if (p.get(key) or 0) >= 0.5]
        out.append(
            {
                "pick": number,
                "round": next((x["round"] for x in picks if x["pick"] == number), None),
                "likely_there": [
                    {
                        "name": clean(p.get("name", "")),
                        "position": p.get("position"),
                        "average_pick": round(p["adp"], 1) if p.get("adp") else None,
                        "chance_still_there": round(p[key], 2),
                    }
                    for p in there[:LIKELY]
                ],
            }
        )
    return out


def _prices(sheet: dict[str, Any]) -> list[dict[str, Any]]:
    priced = [p for p in _rows(sheet.get("board")) if p.get("price") is not None]
    priced.sort(key=lambda p: -p["price"])
    return [
        {
            "name": clean(p.get("name", "")),
            "position": p.get("position"),
            "likely_price": p.get("price"),
            "bid_up_to": p.get("bidUpTo"),
        }
        for p in priced[:MAX_BOARD]
    ]


def _known(setup: Setup) -> dict[str, Any]:
    return {
        "draft_type": setup.kind,
        "draft_date": _when(setup.date),
        "teams": setup.teams,
        "my_spot": setup.spot if setup.kind != "auction" else None,
        "my_picks": _picks(setup),
        "budget": setup.budget if setup.kind == "auction" else None,
    }


def _why_no_odds(setup: Setup) -> str | None:
    """Why no calculation is made, if none is."""
    if setup.drafted:
        return "This league has already drafted."
    if setup.drafting:
        return "The draft is under way: the app's draft page follows it live."
    if setup.dynasty:
        return (
            "This is a dynasty league: the plan here is for redraft, so only what is set is said."
        )
    if setup.spot is None and setup.kind != "auction":
        return "The draft order isn't set, so who will be there at each pick can't be said yet."
    if not setup.teams:
        return "The league's size isn't known."
    return None


async def _draft_plan(ctx: Context, picked: Picked) -> dict[str, Any]:
    setup = await _setup(ctx, picked)
    if setup is None:
        return package(picked, None, {"message": _no_setup(picked)})
    data = _known(setup)
    notes = []
    if setup.traded_picks:
        notes.append("Traded picks aren't counted in the pick numbers.")
    why = _why_no_odds(setup)
    hubs = (getattr(ctx.app.state, n, None) for n in ("draft_hub", "espn_hub", "yahoo_hub"))
    if why is None and any(hub is not None and hub.any_drafting for hub in hubs):
        why = "A live draft is running on the server, so no plan is worked out right now."
    if why is None:
        sheet, why = await _sheet(ctx, picked, setup)
        if sheet is not None:
            report = sheet.get("availability")
            if setup.kind == "auction":
                data["prices"] = _prices(sheet)
            elif isinstance(report, dict):
                data["next_picks"] = _likely(report, data["my_picks"])
            else:
                why = sheet.get("noOddsBecause")
    if why:
        notes.append(str(why))
    lists = ("prices", "my_picks")
    return package(picked, None, data, lists, notes)


def _no_setup(picked: Picked) -> str:
    if picked.platform == "espn":
        return (
            "This league's draft settings haven't been read: open the league's page on ESPN "
            "in Chrome with the Handcuff extension."
        )
    return "Sleeper has no draft for this league yet."


async def _leaguemates(ctx: Context, picked: Picked) -> dict[str, Any]:
    answer, problem = await fetch(ctx, picked, "scouting", required=False)
    if problem is not None:
        if answer.status in (404, 409, 410):
            return package(picked, None, {"message": problem})
        raise ToolError(problem)
    d = answer.data
    managers = [
        {
            "team": clean(m.get("teamName", "")),
            "draft_spot": m.get("teamSlot"),
            "past_drafts": m.get("seasons"),
            "how_sure": m.get("confidence"),
            "habits": [clean(h.get("text", ""), 200) for h in _rows(m.get("habits"))[:MAX_HABITS]],
        }
        for m in _rows(d.get("leaguemates"))
    ]
    data = {"seasons_read": d.get("seasonsRead"), "managers": managers}
    notes = [clean(n, 300) for n in (d.get("notes") or [])[:4]]
    if not managers:
        notes.append("There is no past draft of this league to read habits from.")
    return package(picked, None, data, ("managers",), notes)


def register(server: MCPServer, ctx: Context) -> None:
    def note(title: str) -> ToolAnnotations:
        return ToolAnnotations(title=title, **READ_ONLY)

    @server.tool(
        name="draft_board",
        title="Draft Board",
        description=(
            "For a draft question: players in one league's scoring and size with value rank, "
            "tier, average pick, projected points, injury and the person's own tag and note, "
            "by position, range of picks or tier (who is a bargain, who to take around a "
            "pick; not for who is on a roster, which is league_rosters, or one player this "
            "season, which is player_outlook)."
        ),
        annotations=note("Draft Board"),
    )
    async def draft_board(
        position: Annotated[
            Literal["QB", "RB", "WR", "TE", "K", "DEF"] | None,
            Field(description="Only this position."),
        ] = None,
        from_pick: Annotated[
            int | None, Field(ge=1, le=500, description="Average pick at least this.")
        ] = None,
        to_pick: Annotated[
            int | None, Field(ge=1, le=500, description="Average pick at most this.")
        ] = None,
        tier: Annotated[int | None, Field(ge=1, le=40, description="Only this tier.")] = None,
        limit: Annotated[int, Field(ge=1, le=MAX_BOARD, description="How many to list.")] = 20,
        league: LeagueArg = None,
        sleeper_username: SleeperArg = None,
    ) -> dict[str, Any]:
        return await _with_league(
            ctx,
            league,
            sleeper_username,
            lambda p: _draft_board(ctx, p, position, from_pick, to_pick, tier, limit),
        )

    @server.tool(
        name="my_draft_list",
        title="My draft list",
        description=(
            "The person's own draft list in their order, with the tags (target, avoid, "
            "sleeper, watch) and notes they wrote, with no league needed."
        ),
        annotations=note("My draft list"),
    )
    async def my_draft_list() -> dict[str, Any]:
        return await _my_list(ctx, ctx.account())

    @server.tool(
        name="draft_plan",
        title="Draft plan",
        description=(
            "One league's coming draft: date, type, the person's spot and pick numbers, and "
            "who is likely still there at their next picks (in an auction: likely prices; "
            "takes some seconds)."
        ),
        annotations=note("Draft plan"),
    )
    async def draft_plan(
        league: LeagueArg = None, sleeper_username: SleeperArg = None
    ) -> dict[str, Any]:
        return await _with_league(ctx, league, sleeper_username, lambda p: _draft_plan(ctx, p))

    @server.tool(
        name="leaguemates_drafting",
        title="How leaguemates draft",
        description=(
            "What each manager in one league tends to do in its drafts, from past seasons "
            "(for this season's trades and waivers use season_outlook)."
        ),
        annotations=note("How leaguemates draft"),
    )
    async def leaguemates_drafting(
        league: LeagueArg = None, sleeper_username: SleeperArg = None
    ) -> dict[str, Any]:
        return await _with_league(ctx, league, sleeper_username, lambda p: _leaguemates(ctx, p))
