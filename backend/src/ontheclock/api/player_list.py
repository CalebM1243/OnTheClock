"""All players of one league in one list to sort and filter (issue #2008). Read-only and no
new advice: who has each player is the Waivers page's reading of the league, his points are
the games the player view shows (:mod:`ontheclock.waivers.player_list`).

* ``GET /api/v1/sleeper/leagues/{league_id}/players?user=``
* ``GET /api/v1/espn/leagues/{league_id}/players``

One league is worked out once, kept :data:`KEPT_SECONDS`, and filtered and sorted in
memory for each question after that."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from ontheclock.adapters.errors import AdapterError
from ontheclock.adapters.espn.mapping import defense_team
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api.espn_finished import EspnFinished, espn_finished
from ontheclock.api.listed import DEFENDER, UNKNOWN_PLAYER, listed_players, read_players
from ontheclock.api.meets import MeetsOut, meets_field, meets_of
from ontheclock.api.ownership import owned_now
from ontheclock.api.player import _sleeper_stats
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.swap import (
    FreePosition,
    SleeperLeagueId,
    SleeperUser,
    _espn_kept,
    _sleeper,
    get_swap_reads,
)
from ontheclock.api.trades import get_trades
from ontheclock.api.turns import turns_of
from ontheclock.api.waivers import (
    OMITTED,
    EspnLeagueId,
    Lines,
    _caller_key,
    _settled,
    get_waivers,
    league_place,
    shown_of,
)
from ontheclock.domain.enums import Position
from ontheclock.domain.models import DomainModel
from ontheclock.features import STAND_IN, feature_on
from ontheclock.league_copies import Kind, restored
from ontheclock.trades.sleeper import Finished
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.addable import Add
from ontheclock.waivers.espn_form import league_scoring_of
from ontheclock.waivers.espn_news import sleeper_id
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.player_list import (
    PAGE_SIZE,
    USE_SORTS,
    Listed,
    Over,
    Row,
    Show,
    Sort,
    Status,
    Who,
    chosen,
    first_week,
    played_totals,
    rows,
    with_last,
    with_use,
)
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.swap import Context
from ontheclock.waivers.swap_espn import kept_context
from ontheclock.waivers.swap_sleeper import SwapReads
from ontheclock.waivers.use_totals import StatRow, Use, use_totals

_log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["waivers"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

KEPT_SECONDS = 60.0
KEPT_LEAGUES = 8


class PlayerUseOut(DomainModel):
    """Sums over the weeks asked for (:class:`~ontheclock.waivers.use_totals.Use`). What
    the stats don't say is ``None``, not 0."""

    snaps: int | None
    """His share of his team's snaps in the games he played, 0 to 100."""
    touches: int | None
    targets: int | None
    carries: int | None
    near_goal: int | None
    catches: int | None
    yards: int | None
    touchdowns: int | None
    passes: int | None
    pass_yards: int | None
    pass_touchdowns: int | None
    interceptions: int | None


class PlayerRowOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None
    injury: str | None
    status: Status
    owner: str | None
    """The team that has him, when ``status`` is ``taken``."""
    addable: Add | None
    """For a free player: ``claim`` (on waivers) and ``no`` (locked today) as the Waivers
    page tells them."""
    games: int
    points: float | None
    per_game: float | None
    """Both ``None``: he has no games in the weeks asked for."""
    expected: float | None
    """Points expected this week, as the Waivers page shows them."""
    bye: int | None
    last: float | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Points in the latest week counted."""
    owned: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Percent of all Sleeper leagues that have him; ``started`` and ``change`` likewise."""
    started: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    change: int | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """Percent points of ``owned`` since the week before."""
    use: PlayerUseOut | None = None
    """Only with ``show=use`` or ``all``; ``None`` then too for a kicker, a defense, a position that
    isn't rated and anyone with no game on offense."""
    meets: MeetsOut | None = meets_field()
    """Whom he plays this week; a finished season has no week ahead."""


class PlayerListOut(DomainModel):
    week: int
    weeks: int
    """The weeks of the season whose points are counted; 0 before week 1 is over, when
    there is no list, and when ``scored`` is false."""
    scored: bool
    """False: this season's scores can't be read, so nobody's points are shown."""
    first_week: int
    """The first week the points count."""
    page: int
    total: int
    """How many players match, on all pages."""
    more: bool
    hidden: int
    """ESPN leagues: players left out because we can't tell who they are."""
    players: list[PlayerRowOut]
    over: str | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED
    )
    """The season is over, in the server's words: the whole season is counted, whatever
    weeks were asked for."""


@dataclass(frozen=True)
class League:
    """One league worked out: everything a question about it is answered from."""

    week: int
    stats: SeasonStats | None
    players: tuple[Listed, ...]
    hidden: int = 0
    used: Sequence[Sequence[StatRow]] = ()
    """Week 1's stats rows first, for what each player was given to do."""
    sums: dict[int, dict[str, Use]] = field(default_factory=dict, compare=False)
    """By first week, what :meth:`use` has added up."""
    over: str | None = None
    meets: Mapping[str, MeetsOut] = field(default_factory=dict)
    """This week's game by club."""

    def use(self, first: int) -> dict[str, Use]:
        found = self.sums.get(first)
        if found is None:
            stats = self.stats
            positions = {
                p.stats_key: stats.positions.get(p.stats_key)
                for p in self.players
                if stats is not None and p.stats_key is not None
            }
            found = self.sums[first] = use_totals(self.used, first, positions)
        return found

    @property
    def scored(self) -> bool:
        """Whether there are games to add up."""
        stats = self.stats
        return stats is not None and any(
            stats.shown_points(week) for week in range(1, stats.weeks + 1)
        )


class Leagues:
    """The last few leagues worked out, each kept :data:`KEPT_SECONDS`."""

    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._kept: OrderedDict[tuple[object, ...], tuple[League, float]] = OrderedDict()

    def get(self, key: tuple[object, ...]) -> League | None:
        now = self._monotonic()
        for old in [k for k, (_, at) in self._kept.items() if now - at >= KEPT_SECONDS]:
            del self._kept[old]
        found = self._kept.get(key)
        return None if found is None else found[0]

    def put(self, key: tuple[object, ...], league: League) -> None:
        at = self._monotonic()
        self._kept[key] = (league, at)
        self._kept.move_to_end(key)
        while len(self._kept) > KEPT_LEAGUES:
            self._kept.popitem(last=False)
        # Let go in time also when nobody opens a list again. The timer holds no league:
        # one that made room for another goes at once.
        asyncio.get_running_loop().call_later(KEPT_SECONDS, self._let_go, key, at)

    def _let_go(self, key: tuple[object, ...], at: float) -> None:
        found = self._kept.get(key)
        if found is not None and found[1] == at:  # not one worked out since
            del self._kept[key]


def _leagues(request: Request) -> Leagues:
    leagues: Leagues | None = getattr(request.app.state, "player_lists", None)
    if leagues is None:
        leagues = request.app.state.player_lists = Leagues()
    return leagues


def _listed(
    context: Context,
    player_id: str,
    name: str,
    position: str | None,
    team: str | None,
    known: LivePlayer | None,
    stats_key: str | None,
    shown: Mapping[str, LivePlayer],
) -> Listed:
    status: Status = "free"
    owner = None
    if player_id in context.mine:
        status = "yours"
    elif (owner := context.owners.get(player_id)) is not None:
        status = "taken"
    expected = None
    if known is not None:
        number = shown_of(shown.get(player_id, known))
        expected = number.projected if number.counted is None else number.counted
    return Listed(
        player_id=player_id,
        name=name,
        position=position,
        team=team,
        injury=None if known is None else known.injury,
        status=status,
        owner=owner,
        addable=context.addable.get(player_id) if status == "free" else None,
        expected=expected,
        bye=None if known is None else known.bye_week,
        stats_key=stats_key,
    )


def _where(known: LivePlayer) -> str | None:
    return None if known.position is None else known.position.value


def _sleeper_league(
    context: Context,
    stats: SeasonStats | None,
    listed: Mapping[str, object],
    shown: Mapping[str, LivePlayer],
    used: Sequence[Sequence[StatRow]] = (),
) -> League:
    """Everyone the Waivers page knows, on a roster, or with a game this season."""
    played = {} if stats is None else played_totals(stats, 1)
    found = []
    for player_id in {*context.players, *played, *context.mine, *context.owners}:
        known = context.players.get(player_id)
        entry = listed.get(player_id)
        name = None if known is None or known.name in (player_id, DEFENDER) else known.name
        name = name or getattr(entry, "name", None)
        if known is not None:
            position, team = _where(known), known.team
        else:
            where = None if stats is None else stats.positions.get(player_id)
            where = where or getattr(entry, "position", None)
            position = None if where is None else where.value
            team = getattr(entry, "team", None)
        rostered = player_id in context.mine or player_id in context.owners
        # Without a club, a game or a roster spot, he is nobody anyone is looking for.
        if not rostered and (name is None or (team is None and player_id not in played)):
            continue
        name = name or UNKNOWN_PLAYER
        found.append(_listed(context, player_id, name, position, team, known, player_id, shown))
    return League(context.view.week, stats, tuple(found), used=used)


def _finished_league(
    finished: Finished,
    stats: SeasonStats | None,
    listed: Mapping[str, SleeperPlayer],
    used: Sequence[Sequence[StatRow]] = (),
) -> League:
    """A finished league: everyone on a roster at the end or with a game in the season."""
    played = {} if stats is None else played_totals(stats, 1)
    mine = {p for team in finished.teams if team.mine for p in team.players}
    owners = {p: team.label for team in finished.teams if not team.mine for p in team.players}
    found = []
    for player_id in {*played, *mine, *owners}:
        entry = listed.get(player_id)
        name, team = getattr(entry, "name", None), getattr(entry, "team", None)
        rostered = player_id in mine or player_id in owners
        if not rostered and (name is None or (team is None and player_id not in played)):
            continue
        where = None if stats is None else stats.positions.get(player_id)
        where = where or getattr(entry, "position", None)
        status: Status = "free"
        if player_id in mine:
            status = "yours"
        elif player_id in owners:
            status = "taken"
        found.append(
            Listed(
                player_id=player_id,
                name=name or (player_id if where == Position.DEF else UNKNOWN_PLAYER),
                position=None if where is None else where.value,
                team=team,
                injury=None,
                status=status,
                owner=owners.get(player_id),
                addable=None,
                expected=None,
                bye=None,
                stats_key=player_id,
            )
        )
    return League(finished.final_week, stats, tuple(found), used=used, over=finished.over)


async def _looked_back(
    request: Request, service: WaiverService, league_id: str, finished: Finished
) -> League:
    season, stats, *_ = await _sleeper_stats(service, league_id)
    used: Sequence[Sequence[StatRow]] = ()
    if season is not None and stats is not None:
        used = service.held_rows(str(season), stats.weeks + 1)
    known = await read_players(request.app)
    return await turns_of(request.app).run(
        _caller_key(request), _finished_league, finished, stats, known, used
    )


def _finished_espn_league(back: EspnFinished, used: Sequence[Sequence[StatRow]] = ()) -> League:
    """A finished ESPN league: everyone its read names, on the team he ended with."""
    teams = back.finished.teams
    mine = {p for team in teams if team.mine for p in team.players}
    owners = {p: team.label for team in teams if not team.mine for p in team.players}
    found = []
    hidden = 0
    for player_id in {*back.players, *mine, *owners}:
        entry, key = back.players.get(player_id), back.keys.get(player_id)
        rostered = player_id in mine or player_id in owners
        if key is None and back.matched and not rostered:
            hidden += 1
            continue
        status: Status = "free"
        if player_id in mine:
            status = "yours"
        elif player_id in owners:
            status = "taken"
        found.append(
            Listed(
                player_id=player_id,
                name=UNKNOWN_PLAYER if entry is None else entry.name,
                position=None if entry is None or entry.position is None else entry.position.value,
                team=None if entry is None else entry.team,
                injury=None,
                status=status,
                owner=owners.get(player_id),
                addable=None,
                expected=None,
                bye=None,
                stats_key=key,
            )
        )
    finished = back.finished
    return League(finished.final_week, back.stats, tuple(found), hidden, used, over=finished.over)


async def _espn_looked_back(request: Request, service: WaiverService, back: EspnFinished) -> League:
    used: Sequence[Sequence[StatRow]] = ()
    if back.stats is not None:
        used = service.held_rows(str(back.season), back.stats.weeks + 1)
    return await turns_of(request.app).run(_caller_key(request), _finished_espn_league, back, used)


@dataclass(frozen=True)
class _Espn:
    """What an ESPN league's list is made from, read before its turn on a thread."""

    keys: Mapping[str, str | None] | None
    """By ESPN id, the id Sleeper knows him by; ``None``: no sure match. All of it
    ``None`` when Sleeper's players can't be read, so nobody can be matched."""
    stats: SeasonStats | None
    used: Sequence[Sequence[StatRow]] = ()


def _espn_league(context: Context, read: _Espn) -> League:
    found = []
    hidden = 0
    for player_id, known in context.players.items():
        key = None
        if read.keys is not None:
            key = read.keys.get(player_id)
            if key is None:
                hidden += 1
                continue
        found.append(
            _listed(context, player_id, known.name, _where(known), known.team, known, key, {})
        )
    return League(context.view.week, read.stats, tuple(found), hidden, read.used)


async def _espn_read(request: Request, service: WaiverService, kept: Kept) -> _Espn:
    """Who each ESPN player is, and the season's games in this league's scoring. Both are
    extras, as on the player view: without them the list has no points."""
    snapshot = kept.snapshot
    advice = getattr(request.app.state, "advice", None)
    if snapshot is None or advice is None:
        return _Espn(None, None)
    try:
        index = await advice.players.index()
    except (AdapterError, ValueError) as exc:
        _log.warning("an ESPN league's players could not be matched (%s)", type(exc).__name__)
        index = None
    if index is None:
        return _Espn(None, None)
    keys = {str(p.id): defense_team(p.id) or sleeper_id(p, index) for p in snapshot.players}
    scoring = league_scoring_of(snapshot)
    stats = None
    used: Sequence[Sequence[StatRow]] = ()
    try:
        state = await service.nfl_week()
        # As the player view: a week ahead of the NFL's would empty the store the
        # Sleeper pages use.
        current = state is not None and state[0] == str(snapshot.season)
        if scoring is not None and state is not None and current and snapshot.period <= state[1]:
            stats = await service.season_stats(state[0], state[1], scoring)
            if stats is not None:
                used = service.held_rows(state[0], stats.weeks + 1)
    except (AdapterError, ValueError) as exc:
        _log.warning("an ESPN league's games could not be read (%s)", type(exc).__name__)
    return _Espn(keys, stats, used)


@dataclass(frozen=True)
class Question:
    position: FreePosition | None = None
    who: Who = "all"
    over: Over = "season"
    sort: Sort = "points"
    page: Annotated[int, Query(ge=1, le=1000)] = 1
    show: Show = "points"
    reverse: bool = False
    """The column's usual direction turned round."""


Asked = Annotated[Question, Depends()]


def _row(row: Row, show: Show, meets: Mapping[str, MeetsOut]) -> PlayerRowOut:
    use = None
    if show != "points" and row.use is not None:
        use = PlayerUseOut(**asdict(row.use))
    return PlayerRowOut(
        player_id=row.player.player_id,
        name=row.player.name,
        position=row.player.position,
        team=row.player.team,
        injury=row.player.injury,
        status=row.player.status,
        owner=row.player.owner,
        addable=row.player.addable,
        games=row.games,
        points=row.points,
        per_game=row.per_game,
        expected=row.player.expected,
        bye=row.player.bye,
        last=row.last,
        owned=row.player.owned,
        started=row.player.started,
        change=row.player.change,
        use=use,
        meets=meets.get(row.player.team or ""),
    )


def _answer(league: League, asked: Question) -> PlayerListOut:
    stats = league.stats if league.scored else None
    if stats is None and league.week <= 1:
        # Week 1 isn't over: there is nothing to sort by yet.
        return PlayerListOut(
            week=league.week,
            weeks=0,
            scored=True,
            first_week=1,
            page=1,
            total=0,
            more=False,
            hidden=0,
            players=[],
        )
    weeks = 0 if stats is None else stats.weeks
    first = first_week(weeks, "season" if league.over else asked.over)
    every = rows(league.players, {} if stats is None else played_totals(stats, first))
    if stats is not None and stats.weeks:
        every = with_last(every, played_totals(stats, stats.weeks))
    if asked.show != "points" or asked.sort in USE_SORTS:
        every = with_use(every, {} if stats is None else league.use(first))
    found = chosen(
        every, position=asked.position, who=asked.who, sort=asked.sort, reverse=asked.reverse
    )
    page = asked.page
    start = (page - 1) * PAGE_SIZE
    return PlayerListOut(
        week=league.week,
        weeks=weeks,
        scored=stats is not None,
        first_week=first,
        page=page,
        total=len(found),
        more=start + PAGE_SIZE < len(found),
        hidden=league.hidden,
        players=[_row(row, asked.show, league.meets) for row in found[start : start + PAGE_SIZE]],
        over=league.over,
    )


async def _answered(request: Request, league: League, asked: Question) -> PlayerListOut:
    return await turns_of(request.app).run(_caller_key(request), _answer, league, asked)


async def _sleeper_now(
    request: Request,
    league_id: str,
    user: str,
    service: WaiverService,
    lines: Lines,
    reads: SwapReads,
) -> League:
    """A league still being played, as the Waivers page sees it."""
    owner = feature_on(request, STAND_IN)
    context = await _sleeper(request, league_id, user, service, lines, reads)
    season, stats, _ = await _sleeper_stats(service, league_id)
    shown = await service.shown_numbers(
        league_id, season, context.view.week, lines=lines, owner=owner
    )
    listed = listed_players(request.app)
    used: Sequence[Sequence[StatRow]] = ()
    if season is not None and stats is not None:
        used = service.held_rows(str(season), stats.weeks + 1)
    league = await turns_of(request.app).run(
        _caller_key(request), _sleeper_league, context, stats, listed, shown, used
    )
    if context.season is None:
        return league
    games = await lines.week(context.season, context.view.week)
    return await _beside(request, service, league, meets_of(games))


async def _beside(
    request: Request, service: WaiverService, league: League, meets: Mapping[str, MeetsOut]
) -> League:
    """``league`` with this week's opponent, and how many Sleeper leagues have and start
    each, on every player who has them."""
    keys = [p.stats_key for p in league.players if p.stats_key is not None]
    owned = await owned_now(request.app, service, keys, change=True)
    players = []
    for player in league.players:
        game = meets.get(player.team or "")
        share = owned.get(player.stats_key or "")
        players.append(
            replace(
                player,
                opponent=None if game is None else game.opponent,
                owned=None if share is None else share.owned,
                started=None if share is None else share.started,
                change=None if share is None else share.change,
            )
        )
    return replace(league, players=tuple(players), meets=meets)


@router.get(
    "/sleeper/leagues/{league_id}/players",
    response_model=PlayerListOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WAIVERS)
async def sleeper_player_list(
    request: Request,
    league_id: SleeperLeagueId,
    user: SleeperUser,
    asked: Asked,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
    reads: Annotated[SwapReads, Depends(get_swap_reads)],
) -> PlayerListOut:
    """Every player in this Sleeper league, fifty a page."""
    owner = feature_on(request, STAND_IN)
    key = (_caller_key(request), "sleeper", league_id, user.casefold(), owner)
    leagues = _leagues(request)
    league = leagues.get(key)
    if league is None:
        try:
            league = await _sleeper_now(request, league_id, user, service, lines, reads)
        except HTTPException as refused:
            if refused.status_code != 409:
                raise
            finished = await get_trades(request).finished(league_id, user)
            if finished is None:
                raise
            league = await _looked_back(request, service, league_id, finished)
        if league.scored:  # a failed read is tried again at the next question
            leagues.put(key, league)
    return await _answered(request, league, asked)


@router.get(
    "/espn/leagues/{league_id}/players",
    response_model=PlayerListOut,
    dependencies=[restored(Kind.WAIVERS, Kind.HISTORY, Kind.RULES)],
)
@counts_as(Feature.WAIVERS)
async def espn_player_list(
    request: Request,
    league_id: EspnLeagueId,
    asked: Asked,
    service: Annotated[WaiverService, Depends(get_waivers)],
    lines: Lines,
) -> PlayerListOut:
    """As :func:`sleeper_player_list`, for a league the extension read on ESPN."""
    try:
        kept, snapshot = await _espn_kept(request, league_id)
    except HTTPException as refused:
        if refused.status_code != 409:
            raise
        back = await espn_finished(request, league_id, service)
        if back is None:
            raise
        return await _answered(request, await _espn_looked_back(request, service, back), asked)
    key = (_caller_key(request), "espn", league_id, kept.read_at, kept.checked)
    leagues = _leagues(request)
    league = leagues.get(key)
    if league is None:
        games = await lines.week(kept.season, kept.period)
        byes = await lines.byes(kept.season)
        read = await _espn_read(request, service, kept)
        settled = await _settled(snapshot, lines)
        turns = turns_of(request.app)
        caller = _caller_key(request)
        context = await turns.run(caller, kept_context, kept, games, lines.now(), byes, settled)
        league = await turns.run(caller, _espn_league, context, read)
        league = await _beside(request, service, league, meets_of(games))
        if league.scored:  # a failed read is tried again at the next question
            leagues.put(key, league)
    return await _answered(request, league, asked)
