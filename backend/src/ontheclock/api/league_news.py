"""``GET /api/v1/league-news?platform=&league=&week=`` (issue #3046): what a week of
NFL news did to one league, off-season. The rows are picked by :mod:`ontheclock.league_news`
from the changes the server already keeps; who drafted and had each player is read from the
league. A Sleeper league is read from Sleeper and nothing about it is kept; an ESPN one is
read from the caller's own copy of its last season (:mod:`ontheclock.api.last_season`).

``week``: how many weeks back, 0 for the seven days up to today.
"""

from __future__ import annotations

import asyncio
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Final, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request

from ontheclock import league_news
from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.espn.mapping import map_roster, map_scoring
from ontheclock.adapters.espn.players import PlayerResolver, SleeperIndex, catalog_from
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.history import MAX_DRAFTS
from ontheclock.adapters.sleeper.schemas import SleeperLeague
from ontheclock.adapters.sleeper.team_names import read_team_names
from ontheclock.api import last_season
from ontheclock.api.listed import listed_players
from ontheclock.api.my_team import MyUser, sleeper_my_team
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.story import sleeper_words
from ontheclock.api.waivers import league_place
from ontheclock.domain.models import DomainModel
from ontheclock.draft_class import plain_name
from ontheclock.practice.last_season import LastSeason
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
    state: Literal["ok", "in_season", "no_draft", "no_copy"]
    """``in_season``: the league is playing. ``no_draft``: nothing to say whose anybody is.
    ``no_copy``: no finished season of this ESPN league is kept for the account."""
    start: str
    end: str
    weeks: int
    """How many weeks can be stepped back through."""
    rows: list[LeagueNewsRow]


_Without = Literal["in_season", "no_draft", "no_copy"]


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
    """Player id to (team, round), from the longest finished draft of the league that has
    picks: one set up and never held is "complete" too."""
    done = [d for d in await client.get_league_drafts(league_id) if d.status == "complete"]
    done.sort(key=lambda d: d.settings.rounds, reverse=True)
    for draft in done[:MAX_DRAFTS]:
        if picks := await client.get_draft_picks(draft.draft_id):
            return {p.player_id: (p.roster_id, p.round) for p in picks if p.roster_id is not None}
    return {}


async def _names(client: SleeperClient, played: str, of: str, raw: Any) -> Mapping[int, str]:
    """Team names as they are now, with last season's for a team not yet in the new league."""
    names = dict(await read_team_names(client, of, raw))
    if of != played:
        before = await read_team_names(client, played, (await _rosters(client, played))[0])
        names = {**before, **names}
    return names


async def _read_league(
    client: SleeperClient, league: SleeperLeague, user: str | None
) -> _League | _Without:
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


def espn_holders(last: LastSeason, index: SleeperIndex) -> dict[str, league_news.Held]:
    """Whose each player is at the end of the kept season, by Sleeper's id. A player no
    Sleeper id is found for is left out."""
    resolver = PlayerResolver(index, catalog_from(last.players))

    def known(espn_id: int) -> str | None:
        key = resolver.resolve(espn_id).player_key
        return key.removeprefix("sleeper:") if key.startswith("sleeper:") else None

    drafted = {
        player: (pick.team_id, pick.round_id)
        for pick in last.league.draft_detail.picks
        if pick.player_id is not None
        and pick.team_id is not None
        and pick.round_id is not None
        and (player := known(pick.player_id)) is not None
    }
    rosters = {
        team: [player for p in players if (player := known(p)) is not None]
        for team, players in last.rosters.items()
    }
    return league_news.held_by(drafted, rosters)


def _espn_list(last: LastSeason) -> str:
    """:func:`adp_list` for a kept ESPN league."""
    try:
        if map_roster(last.league).is_superflex:
            return "adp_2qb"
        catch = map_scoring(last.league.settings.scoring_settings.scoring_items)[0]
    except (UnexpectedPayloadError, ValueError):
        return "adp_ppr"
    per = catch.points_per_reception
    return "adp_ppr" if per >= 1 else "adp_half_ppr" if per > 0 else "adp_std"


async def _read_espn(who: last_season.Who, league_id: str) -> _League | _Without:
    last = await last_season.saved(who, league_id)
    if last is None:
        return "no_copy"
    drafts = getattr(who.app.state, "practice_drafts", None)
    now = None if drafts is None else drafts.espn_leagues.get(who.client, league_id)
    if now is not None and now.season > last.season and now.league.draft_detail.drafted:
        return "in_season"
    players = getattr(who.app.state, "sleeper_players", None)
    index = None if players is None else await players.index()
    if index is None:
        raise HTTPException(status_code=503, detail="The player list isn't loaded yet.")
    holders = await asyncio.to_thread(espn_holders, last, index)
    if not holders:
        return "no_draft"
    newer = now is not None and now.season > last.season
    teams = [*last.league.teams, *(now.league.teams if now is not None and newer else [])]
    return _League(
        holders=holders,
        names={team.id: team.display_name for team in teams if team.display_name},
        mine=last.team_id,
        teams=len(last.league.teams),
        scoring=_espn_list(last),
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


async def _told(app: FastAPI, found: _League | _Without, end: date) -> LeagueNewsOut:
    dates = {"start": (end - timedelta(days=6)).isoformat(), "end": end.isoformat()}
    if isinstance(found, str):
        return LeagueNewsOut(state=found, weeks=WEEKS, rows=[], **dates)
    rows = await asyncio.to_thread(_answer, app, found, end)
    return LeagueNewsOut(state="ok", weeks=WEEKS, rows=rows, **dates)


def _end(week: int) -> date:
    return datetime.now(UTC).date() - timedelta(days=7 * week)


async def read_week(app: FastAPI, league_id: str, user: str | None, week: int = 0) -> LeagueNewsOut:
    """A Sleeper league's answer, also for the weekly phone message. Raises as a Sleeper
    read does."""
    client: SleeperClient = app.state.sleeper_client
    found = await _read_league(client, await client.get_league(league_id), user)
    return await _told(app, found, _end(week))


async def read_espn_week(app: FastAPI, account_id: int, league_id: str) -> LeagueNewsOut:
    """This week's answer for an account's kept ESPN league, for the weekly phone message.
    Raises when the player list isn't loaded yet."""
    who = last_season.Who.account(app, account_id)
    return await _told(app, await _read_espn(who, league_id), _end(0))


@router.get("/league-news", response_model=LeagueNewsOut, dependencies=[Depends(league_place)])
@counts_as(Feature.REPORT_CARDS)
async def news_of_league(
    request: Request,
    platform: Annotated[Literal["sleeper", "espn"], Query()],
    league: Annotated[str, Query(pattern=r"^\d{1,25}$")],
    week: Annotated[int, Query(ge=0, lt=WEEKS)] = 0,
    user: MyUser = None,
) -> LeagueNewsOut:
    if platform == "espn":
        found = await _read_espn(last_season.Who.asking(request), league)
        return await _told(request.app, found, _end(week))
    with sleeper_words():
        return await read_week(request.app, league, user, week)
