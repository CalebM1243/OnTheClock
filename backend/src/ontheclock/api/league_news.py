"""``GET /api/v1/league-news?platform=sleeper&league=&week=`` (issue #3046): what a week of
NFL news did to one league, off-season. The rows are picked by :mod:`ontheclock.league_news`
from the changes the server already keeps; who drafted and had each player is read from the
league. Nothing about the league is kept. ESPN waits for the winter copy (#3044).

``week``: how many weeks back, 0 for the seven days up to today.
"""

from __future__ import annotations

import asyncio
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Final, Literal

from fastapi import APIRouter, Depends, FastAPI, Query, Request

from ontheclock import league_news
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.schemas import SleeperLeague
from ontheclock.adapters.sleeper.team_names import read_team_names
from ontheclock.api.listed import listed_players
from ontheclock.api.my_team import MyUser, sleeper_my_team
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.story import sleeper_words
from ontheclock.api.waivers import league_place
from ontheclock.domain.models import DomainModel
from ontheclock.draft_class import plain_name
from ontheclock.usage.features import Feature, counts_as

WEEKS: Final = 40
_KEEPER: Final = 1
_DYNASTY: Final = 2
_NEW: Final = ("pre_draft", "drafting")

router = APIRouter(
    prefix="/api/v1",
    tags=["league news"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class LeagueNewsRow(DomainModel):
    player_id: str
    """Sleeper's id."""
    name: str
    position: str
    club: str | None
    kind: league_news.Kind
    before: str | None
    after: str | None
    day: str
    team: str
    """The league team that has him, or had him last."""
    mine: bool
    round: int | None
    """The round he was drafted in; ``None``: undrafted, or a dynasty league."""
    drafted_by: str | None
    """Set when another team than ``team`` drafted him."""
    beside: str | None
    """For a rookie: the league's player at his position on that club."""


class LeagueNewsOut(DomainModel):
    state: Literal["ok", "in_season", "no_draft"]
    """``in_season``: the league is playing. ``no_draft``: nothing to say whose anybody is."""
    start: str
    end: str
    weeks: int
    """How many weeks can be stepped back through."""
    rows: list[LeagueNewsRow]


@dataclass(frozen=True)
class _League:
    holders: Mapping[str, league_news.Held]
    names: Mapping[int, str]
    mine: int | None
    teams: int
    scoring: str
    """The average pick list that fits the league."""


def adp_list(league: SleeperLeague) -> str:
    if "SUPER_FLEX" in league.roster_positions:
        return "adp_2qb"
    catch = league.scoring_settings.get("rec", 0.0)
    return "adp_ppr" if catch >= 1 else "adp_half_ppr" if catch > 0 else "adp_std"


async def _rosters(client: SleeperClient, league_id: str) -> tuple[Any, dict[int, list[str]]]:
    raw = await client.get_raw(f"/league/{league_id}/rosters")
    held = {
        int(r["roster_id"]): [p for p in r.get("players") or [] if isinstance(p, str)]
        for r in (raw if isinstance(raw, list) else [])
        if isinstance(r, dict) and isinstance(r.get("roster_id"), int)
    }
    return raw, held


async def _drafted(client: SleeperClient, league_id: str) -> dict[str, tuple[int, int]]:
    """Player id to (team, round), from the longest finished draft of the league."""
    done = [d for d in await client.get_league_drafts(league_id) if d.status == "complete"]
    if not done:
        return {}
    draft = max(done, key=lambda d: d.settings.rounds)
    picks = await client.get_draft_picks(draft.draft_id)
    return {p.player_id: (p.roster_id, p.round) for p in picks if p.roster_id is not None}


async def _names(client: SleeperClient, played: str, of: str, raw: Any) -> Mapping[int, str]:
    """Team names as they are now, with last season's for a team not yet in the new league."""
    names = dict(await read_team_names(client, of, raw))
    if of != played:
        before = await read_team_names(client, played, (await _rosters(client, played))[0])
        names = {**before, **names}
    return names


async def _read_league(
    client: SleeperClient, league: SleeperLeague, user: str | None
) -> _League | Literal["in_season", "no_draft"]:
    """The draft and final rosters of the season last played, seen from the league asked
    about. A keeper or dynasty league already renewed has today's rosters."""
    if league.status == "complete":
        played = league.league_id
    elif league.status in _NEW:
        if league.previous_league_id in (None, "0"):
            return "no_draft"
        played = str(league.previous_league_id)
    else:
        return "in_season"
    keeps = league.settings.type in (_KEEPER, _DYNASTY)
    raw, rosters = await _rosters(client, played)
    of = played
    if keeps and played != league.league_id:
        new_raw, new = await _rosters(client, league.league_id)
        if any(new.values()):
            raw, rosters, of = new_raw, new, league.league_id
    drafted = await _drafted(client, played)
    if league.settings.type == _DYNASTY:
        # Its last draft is of rookies: a round from it would mislead.
        drafted = {}
    holders = league_news.held_by(drafted, rosters)
    if not holders:
        return "no_draft"
    return _League(
        holders=holders,
        names=await _names(client, played, of, raw),
        mine=await sleeper_my_team(client, of, user),
        teams=league.total_rosters or len(rosters),
        scoring=adp_list(league),
    )


def _averages(app: FastAPI, season: int, field: str, day: date) -> league_news.Averages | None:
    held = getattr(app.state, "early_picks", None)
    copy = None if held is None else held.by(str(season), field, day)
    if copy is None:
        return None
    places = {key.removeprefix("sleeper:"): at for key, at in copy.places.items()}
    return league_news.Averages(copy.day, places)


def _rows_of(app: FastAPI, name: str) -> Collection[Any]:
    held = getattr(app.state, name, None)
    return [] if held is None else held.rows()


def _rookies(app: FastAPI, year: int) -> set[str]:
    """This year's NFL draft picks, as Sleeper's ids."""
    keeper = getattr(app.state, "draft_class", None)
    classes = None if keeper is None else keeper.classes
    if classes is None:
        return set()
    picked = {(plain_name(r.player.name), r.player.position) for r in classes.year(year)}
    return {
        player_id
        for player_id, p in listed_players(app).items()
        if p.position is not None and (plain_name(p.name), p.position.value) in picked
    }


def _saved(app: FastAPI, end: date, field: str) -> league_news.Saved:
    return league_news.Saved(
        clubs=_rows_of(app, "club_changes"),
        depth=_rows_of(app, "depth_changes"),
        injuries=_rows_of(app, "injury_changes"),
        now=_averages(app, end.year, field, end),
        before=_averages(app, end.year, field, end - timedelta(days=7)),
        rookies=_rookies(app, end.year),
    )


def _out(row: league_news.Row, league: _League) -> LeagueNewsRow:
    def named(team: int) -> str:
        return league.names.get(team) or f"Team {team}"

    held = row.held
    return LeagueNewsRow(
        player_id=row.player_id,
        name=row.name,
        position=row.position,
        club=row.club,
        kind=row.kind,
        before=row.before,
        after=row.after,
        day=row.day,
        team=named(held.team),
        mine=held.team == league.mine,
        round=held.round,
        drafted_by=None if held.drafted_by is None else named(held.drafted_by),
        beside=row.beside,
    )


def _answer(app: FastAPI, league: _League, end: date) -> list[LeagueNewsRow]:
    rows = league_news.week_of_news(
        _saved(app, end, league.scoring),
        league.holders,
        listed_players(app),
        end=end,
        mine=league.mine,
        round_size=league.teams,
    )
    return [_out(row, league) for row in rows]


async def read_week(app: FastAPI, league_id: str, user: str | None, week: int = 0) -> LeagueNewsOut:
    """The page's answer, also for the weekly phone message. Raises as a Sleeper read does."""
    end = datetime.now(UTC).date() - timedelta(days=7 * week)
    client: SleeperClient = app.state.sleeper_client
    found = await _read_league(client, await client.get_league(league_id), user)
    dates = {"start": (end - timedelta(days=6)).isoformat(), "end": end.isoformat()}
    if isinstance(found, str):
        return LeagueNewsOut(state=found, weeks=WEEKS, rows=[], **dates)
    rows = await asyncio.to_thread(_answer, app, found, end)
    return LeagueNewsOut(state="ok", weeks=WEEKS, rows=rows, **dates)


@router.get("/league-news", response_model=LeagueNewsOut, dependencies=[Depends(league_place)])
@counts_as(Feature.REPORT_CARDS)
async def news_of_league(
    request: Request,
    platform: Annotated[Literal["sleeper"], Query()],
    league: Annotated[str, Query(pattern=r"^\d{1,25}$")],
    week: Annotated[int, Query(ge=0, lt=WEEKS)] = 0,
    user: MyUser = None,
) -> LeagueNewsOut:
    with sleeper_words():
        return await read_week(request.app, league, user, week)
