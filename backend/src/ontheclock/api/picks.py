"""``GET`` and ``PUT /api/v1/picks/{season}/{week}`` (issue #2232): pick the winners.

``GET /api/v1/picks`` answers for the week being played. A week's games come from the
schedule file (kickoffs, lines, results), with the scores feed laid over the regular
season's for games under way or just over. A pick can change until kickoff, by this
server's clock. No money and no odds: only who is favored, and by how many points."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request
from pydantic import Field

from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.sleeper.seasons import obj
from ontheclock.api.lineup import game_clock_of
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_account, _caller_key, get_game_lines
from ontheclock.domain.models import DomainModel
from ontheclock.features import GAME_CLOCK, feature_on
from ontheclock.lineups.nfl_games import NflGame
from ontheclock.picks import Decided, PickLimitError, PickStore, Tally, WeekPicks, tally
from ontheclock.usage.features import PICKS, not_counted
from ontheclock.waivers.matchup import ScheduledGame
from ontheclock.waivers.service import opener_near

_LOG = logging.getLogger(__name__)

REGULAR_WEEKS = 18
LAST_WEEK = 22
_STATE_SECONDS = 3.0
Season = Annotated[int, Path(ge=2000, le=2100)]
Week = Annotated[int, Path(ge=1, le=LAST_WEEK)]
Club = Annotated[str, Field(pattern=r"^[A-Z]{2,3}$")]
GameId = Annotated[str, Field(pattern=r"^[A-Z]{2,3}@[A-Z]{2,3}$")]
State = Literal["before", "on", "over", "postponed", "canceled"]

router = APIRouter(
    prefix="/api/v1/picks",
    tags=["picks"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class PickGame(DomainModel):
    id: str
    """``"KC@BUF"``: away, then home."""
    away: str
    home: str
    kickoff: datetime
    state: State
    open: bool
    """The pick may still change."""
    favorite: str | None
    by: float | None
    """Points the favorite is favored by."""
    away_score: int | None
    home_score: int | None
    away_record: str | None
    home_record: str | None
    winner: str | None
    """The club that won, ``"tie"``, or ``None`` while there is no result."""
    pick: str | None
    sure: bool
    """The person's one game this week that counts double."""


class TallyOut(DomainModel):
    right: int
    of: int
    points: int
    favorite_right: int


class PicksOut(DomainModel):
    season: int
    week: int
    weeks: list[int]
    """The weeks that have games, oldest first."""
    games: list[PickGame]
    """By kickoff."""
    this_week: TallyOut
    season_tally: TallyOut
    longest_run: int
    now: datetime


class PickIn(DomainModel):
    game: GameId
    side: Club | None
    """``None`` takes the pick back."""


class PicksIn(DomainModel):
    """Changes only: what is not named stays as it is."""

    picks: list[PickIn] = Field(default_factory=list, max_length=32)
    sure: GameId | None = None
    """The game to count double; sent with ``setSure``."""
    set_sure: bool = False


def get_picks_of(app: FastAPI) -> PickStore:
    store: PickStore | None = getattr(app.state, "picks", None)
    if store is None:
        store = app.state.picks = PickStore(None)
    return store


def _now(request: Request) -> datetime:
    return get_game_lines(request).now().astimezone(UTC)


async def _playing(request: Request) -> tuple[int, int]:
    """The season and the week being played (the playoffs from week 19)."""
    try:
        client = request.app.state.sleeper_client
        state = obj(await asyncio.wait_for(client.get_raw_nfl_state(), _STATE_SECONDS))
        season = int(str(state.get("season")))
    except Exception as error:  # the feed is someone else's: any failure is the same here
        _LOG.warning("picks: the current week couldn't be read: %s", type(error).__name__)
        raise HTTPException(503, "Couldn't read this week's games. Try again.") from None
    week, kind = state.get("week"), state.get("season_type")
    number = week if isinstance(week, int) else 0
    if kind == "post":
        return season, min(LAST_WEEK, REGULAR_WEEKS + max(1, number))
    if kind == "regular" and 1 <= number <= REGULAR_WEEKS:
        return season, number
    if kind == "pre" and opener_near(state, datetime.now(UTC)):
        return season, 1
    if kind == "off":
        return season, LAST_WEEK
    return season, 1


async def _schedule(request: Request, season: int, week: int) -> list[ScheduledGame]:
    """The season's games; without the file, the asked week's kickoffs alone."""
    lines = get_game_lines(request)
    games = await lines.season_games(season)
    if games:
        return games
    return [
        ScheduledGame(week, away, home, at, None, None)
        for away, home, at in await lines.pairs(season, week)
    ]


async def _to_show(request: Request) -> tuple[int, int]:
    """:func:`_playing`, or the nearest week that has games: the last one played while
    the next round isn't set, the season before until the new schedule is out, and its
    first week from then on."""
    season, week = await _playing(request)
    lines = get_game_lines(request)
    games = await lines.season_games(season)
    if any(g.week == week for g in games):
        return season, week
    started = [g.week for g in games if g.kickoff <= lines.now()]
    if started:
        return season, max(started)
    if games:
        return season, min(g.week for g in games)
    before = await lines.season_games(season - 1)
    return (season - 1, max(g.week for g in before)) if before else (season, week)


async def _live(request: Request, season: int, week: int) -> dict[str, NflGame]:
    """The scores feed's games of a regular week, by game."""
    if week > REGULAR_WEEKS or not feature_on(request, GAME_CLOCK):
        return {}
    read = await game_clock_of(request.app).games(season, week)
    return {} if read is None else {f"{g.away}@{g.home}": g for g in read[1]}


def _favorite(game: ScheduledGame) -> tuple[str | None, float | None]:
    if game.spread is None or game.spread == 0:
        return None, None
    return (game.home if game.spread > 0 else game.away), abs(game.spread)


def _winner(game: ScheduledGame, live: NflGame | None) -> str | None:
    margin = game.result
    if live is not None and live.state == "over" and None not in (live.away_score, live.home_score):
        margin = (live.home_score or 0) - (live.away_score or 0)
    if margin is None:
        return None
    return game.home if margin > 0 else game.away if margin < 0 else "tie"


def _game(game: ScheduledGame, live: NflGame | None, picks: WeekPicks, now: datetime) -> PickGame:
    key = f"{game.away}@{game.home}"
    kickoff = (live.kickoff if live is not None else None) or game.kickoff
    winner = _winner(game, live)
    state: State = "over" if winner is not None else "before"
    if live is not None:
        state = live.state
    favorite, by = _favorite(game)
    started = now >= kickoff or state in ("on", "over") or winner is not None
    return PickGame(
        id=key,
        away=game.away,
        home=game.home,
        kickoff=kickoff,
        state=state,
        open=not started and state != "canceled",
        favorite=favorite,
        by=by,
        away_score=None if live is None else live.away_score,
        home_score=None if live is None else live.home_score,
        away_record=None if live is None else live.away_record,
        home_record=None if live is None else live.home_record,
        winner=winner,
        pick=picks.sides.get(key),
        sure=picks.sure == key,
    )


def _decided(games: Sequence[PickGame]) -> list[Decided]:
    return [
        Decided(g.id, None if g.winner == "tie" else g.winner, g.favorite)
        for g in games
        if g.winner is not None
    ]


def _out(count: Tally) -> TallyOut:
    return TallyOut.model_validate(count, from_attributes=True)


async def _answer(request: Request, season: int, week: int) -> PicksOut:
    schedule = await _schedule(request, season, week)
    weeks = sorted({g.week for g in schedule})
    if week not in weeks:
        raise HTTPException(404, "There are no games for that week yet.")
    account = _caller_key(request)
    kept = await asyncio.to_thread(get_picks_of(request.app).season, account, season)
    now = _now(request)
    by_week: dict[int, list[PickGame]] = {}
    for number in sorted({week, *kept} & set(weeks)):
        live = await _live(request, season, number) if number == week else {}
        by_week[number] = sorted(
            (
                _game(g, live.get(f"{g.away}@{g.home}"), kept.get(number, WeekPicks({})), now)
                for g in schedule
                if g.week == number
            ),
            key=lambda g: (g.kickoff, g.id),
        )
    counted = [(kept[n], _decided(games)) for n, games in by_week.items() if n in kept]
    over_season, run = tally(counted)
    this_week, _ = tally([(kept.get(week, WeekPicks({})), _decided(by_week[week]))])
    return PicksOut(
        season=season,
        week=week,
        weeks=weeks,
        games=by_week[week],
        this_week=_out(this_week),
        season_tally=_out(over_season),
        longest_run=run,
        now=now,
    )


def _changed(body: PicksIn, games: dict[str, PickGame]) -> list[str]:
    """The games the changes touch; refuses a club that isn't in its game."""
    for one in body.picks:
        game = games.get(one.game)
        if game is None or (one.side is not None and one.side not in (game.away, game.home)):
            raise HTTPException(422, "That game or team isn't in this week.")
    if body.set_sure and body.sure is not None and body.sure not in games:
        raise HTTPException(422, "That game isn't in this week.")
    touched = [one.game for one in body.picks]
    if body.set_sure and body.sure is not None:
        touched.append(body.sure)
    return touched


def _apply(body: PicksIn, kept: WeekPicks) -> WeekPicks:
    sides = dict(kept.sides)
    for one in body.picks:
        if one.side is None:
            sides.pop(one.game, None)
        else:
            sides[one.game] = one.side
    sure = body.sure if body.set_sure else kept.sure
    return WeekPicks(sides, sure if sure in sides else None)


@router.get("", response_model=PicksOut)
@not_counted(PICKS)
async def current_picks(request: Request) -> PicksOut:
    """The week being played: its games, your picks and your record."""
    season, week = await _to_show(request)
    return await _answer(request, season, week)


@router.get("/{season}/{week}", response_model=PicksOut)
@not_counted(PICKS)
async def week_picks(request: Request, season: Season, week: Week) -> PicksOut:
    """A week's games, your picks and your record."""
    return await _answer(request, season, week)


@router.put("/{season}/{week}", response_model=PicksOut)
@not_counted(PICKS)
async def change_picks(request: Request, season: Season, week: Week, body: PicksIn) -> PicksOut:
    """Change picks of games that haven't started. Nothing is changed when any of them
    has."""
    now_season, _ = await _playing(request)
    if season != now_season:
        raise HTTPException(409, "That season is over.")
    before = await _answer(request, season, week)
    games = {g.id: g for g in before.games}
    touched = _changed(body, games)
    # Moving the sure pick takes it away from a game too.
    held = next((g.id for g in before.games if g.sure), None)
    if body.set_sure and held is not None and held != body.sure:
        touched.append(held)
    if any(not games[game].open for game in touched):
        raise HTTPException(409, "This game has started.")
    try:
        await asyncio.to_thread(
            get_picks_of(request.app).change,
            _caller_key(request),
            season,
            week,
            lambda kept: _apply(body, kept),
        )
    except PickLimitError as exc:
        raise HTTPException(409, str(exc)) from exc
    # A request let in just before the account was deleted must not leave a row.
    await forget_if_deleted(request.app, _caller_account(request))
    return await _answer(request, season, week)
