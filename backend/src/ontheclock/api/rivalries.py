"""Head-to-head rivalries of a league (docs/RIVALRIES.md). Read-only.

* ``POST /api/v1/espn/leagues/{league_id}/rivalries``: an ESPN league's games as the
  extension read them with the person's login; the result is kept (in memory) so the
  League page can show it (``GET`` the same path).
* ``GET /api/v1/{sleeper|espn}/leagues/{league_id}/history``: champions, all-time records
  and the best and worst season, from the same games.
* ``GET /api/v1/{sleeper|espn}/leagues/{league_id}/rivalries/{team}/games?with={rival}``:
  every meeting of two teams, from the same games.
* ``GET /api/v1/sleeper/leagues/{league_id}/rivalries``: regular-season records of every
  pair of teams over this season and the seasons before it, plus the closest games and
  biggest blowouts. Teams are this season's team numbers; the only names are the ones
  managers gave their teams (never a manager's own name), and no account ids.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request
from pydantic import Field

from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.weeks import NO_MATCHUPS
from ontheclock.api.espn import _body, _parse
from ontheclock.api.league_names import team_names_of_league
from ontheclock.api.look_back import ANY_SEASON, history_is_current
from ontheclock.api.my_team import MyUser, sleeper_my_team
from ontheclock.api.playoff_odds import get_champion_store_of
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.transactions import OMITTED_WHEN_OFF
from ontheclock.api.waivers import _caller_account, _caller_key, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.keep_seconds import SEASON_OVER_SECONDS
from ontheclock.league_copies import Apply, Copy, Kind, keep_copy, restored
from ontheclock.playoffodds.champions import Titled
from ontheclock.rivalry.compute import Game, Pair
from ontheclock.rivalry.espn import EspnRivalrySnapshot, espn_rivalries
from ontheclock.rivalry.history import Champion, History, Record, Run, history
from ontheclock.rivalry.service import LeagueRivalries, RivalriesNotReadyError, RivalryService
from ontheclock.rivalry.store import KEEP_SECONDS, KeptRivalries, RivalryStore
from ontheclock.usage.features import UPLOAD, Feature, counts_as, not_counted

router = APIRouter(
    prefix="/api/v1",
    tags=["rivalries"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class PairOut(DomainModel):
    team_a: int
    team_b: int
    """``team_a`` is the lower team number."""
    wins_a: int
    wins_b: int
    ties: int
    points_a: float
    points_b: float
    streak: int
    """Positive: ``team_a`` won that many in a row; negative: ``team_b`` did."""

    @classmethod
    def of(cls, pair: Pair) -> PairOut:
        return cls(
            team_a=pair.team_a, team_b=pair.team_b, wins_a=pair.wins_a, wins_b=pair.wins_b,
            ties=pair.ties, points_a=pair.points_a, points_b=pair.points_b, streak=pair.streak,
        )  # fmt: skip


class GameOut(DomainModel):
    season: int
    week: int
    team_a: int
    team_b: int
    points_a: float
    points_b: float
    margin: float

    @classmethod
    def of(cls, game: Game) -> GameOut:
        return cls(
            season=game.season, week=game.week, team_a=game.team_a, team_b=game.team_b,
            points_a=game.points_a, points_b=game.points_b, margin=round(game.margin, 2),
        )  # fmt: skip


class RivalriesOut(DomainModel):
    teams: list[int]
    """This season's team numbers."""
    pairs: list[PairOut]
    closest: list[GameOut]
    blowouts: list[GameOut]
    games: int
    seasons: int
    left_out: int
    """Games not counted because a team's manager is not in the league now."""
    my_team: int | None = None
    """The person's own team, when it is known."""
    team_names: dict[str, str] = Field(default_factory=dict)
    """Team number -> the name its manager gave the team. Teams without one are left out:
    show "Team N". Never a manager's own name."""
    read_at: datetime | None = None

    @classmethod
    def of(cls, value: LeagueRivalries, read_at: datetime | None = None) -> RivalriesOut:
        r = value.rivalries
        return cls(
            teams=list(value.teams),
            pairs=[PairOut.of(p) for p in r.pairs],
            closest=[GameOut.of(g) for g in r.closest],
            blowouts=[GameOut.of(g) for g in r.blowouts],
            games=r.games,
            seasons=r.seasons,
            left_out=value.left_out,
            my_team=value.my_team,
            team_names={str(k): v for k, v in value.team_names.items()},
            read_at=read_at,
        )


class RecordOut(DomainModel):
    team: int
    wins: int
    losses: int
    ties: int
    points_per_game: float
    seasons: int
    season: int | None = None
    """Set for a one-season record."""

    @classmethod
    def of(cls, record: Record | None) -> RecordOut | None:
        if record is None:
            return None
        return cls(
            team=record.team, wins=record.wins, losses=record.losses, ties=record.ties,
            points_per_game=record.points_per_game, seasons=record.seasons,
            season=record.season,
        )  # fmt: skip


class RunOut(DomainModel):
    team: int
    season: int
    games: int

    @classmethod
    def of(cls, run: Run | None) -> RunOut | None:
        return None if run is None else cls(team=run.team, season=run.season, games=run.games)


class ChampionOut(DomainModel):
    season: int
    team: int | None = None
    """This season's number of the winner; ``None``: not known, or ``former``."""
    former: bool = False
    """A manager who has left the league (never named)."""
    name: str | None = Field(
        default=None, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    """ESPN only: the team's name that season."""

    @classmethod
    def of(cls, champion: Champion) -> ChampionOut:
        return cls(season=champion.season, team=champion.team, former=champion.former)

    @classmethod
    def named(cls, champion: Titled) -> ChampionOut:
        """An ESPN champion, with the name the team had that season."""
        return cls(season=champion.season, team=champion.team, name=champion.name or None)


class HistoryOut(DomainModel):
    champions: list[ChampionOut]
    """Finished seasons, newest first. For ESPN, only the seasons written down here."""
    records: list[RecordOut]
    best: RecordOut | None = None
    worst: RecordOut | None = None
    winning_run: RunOut | None = None
    losing_run: RunOut | None = None
    first_season: int | None = None
    last_season: int | None = None
    my_team: int | None = None
    team_names: dict[str, str] = Field(default_factory=dict)

    @classmethod
    def of(cls, value: LeagueRivalries, mine: int | None) -> HistoryOut:
        found: History = history(value.games)
        return cls(
            champions=[ChampionOut.of(c) for c in value.champions],
            records=[out for r in found.records if (out := RecordOut.of(r)) is not None],
            best=RecordOut.of(found.best),
            worst=RecordOut.of(found.worst),
            winning_run=RunOut.of(found.winning_run),
            losing_run=RunOut.of(found.losing_run),
            first_season=found.first_season,
            last_season=found.last_season,
            my_team=mine if mine in value.teams else None,
            team_names={str(k): v for k, v in value.team_names.items()},
        )


class MeetingOut(DomainModel):
    season: int
    week: int
    points: float
    """The team asked about."""
    rival_points: float


class RivalGamesOut(DomainModel):
    games: list[MeetingOut]
    """Every meeting read, newest first (regular season only)."""
    seasons: int
    """How many seasons were read."""

    @classmethod
    def of(cls, value: LeagueRivalries, team: int, rival: int) -> RivalGamesOut:
        found = [
            MeetingOut(
                season=g.season,
                week=g.week,
                points=g.points_a if g.team_a == team else g.points_b,
                rival_points=g.points_b if g.team_a == team else g.points_a,
            )
            for g in value.games
            if {g.team_a, g.team_b} == {team, rival} and team != rival
        ]
        found.sort(key=lambda m: (-m.season, -m.week))
        return cls(games=found, seasons=value.seasons_read)


TeamNumber = Annotated[int, Path(ge=0, le=1000)]
RivalNumber = Annotated[int, Query(alias="with", ge=0, le=1000)]


def get_service(request: Request) -> RivalryService:
    service: RivalryService | None = getattr(request.app.state, "rivalries", None)
    if service is None:
        service = RivalryService(request.app.state.sleeper_client)
        request.app.state.rivalries = service
    return service


@router.get(
    "/sleeper/leagues/{league_id}/rivalries",
    response_model=RivalriesOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.RIVALRIES)
async def sleeper_rivalries(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[RivalryService, Depends(get_service)],
    request: Request,
    user: MyUser = None,
) -> RivalriesOut:
    value = await sleeper_read(service, league_id)
    out = RivalriesOut.of(value)
    mine = await sleeper_mine(request, league_id, user)
    return out.model_copy(update={"my_team": mine if mine in out.teams else None})


@router.get(
    "/sleeper/leagues/{league_id}/rivalries/{team}/games",
    response_model=RivalGamesOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.RIVALRIES)
async def sleeper_rival_games(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[RivalryService, Depends(get_service)],
    team: TeamNumber,
    rival: RivalNumber,
) -> RivalGamesOut:
    return RivalGamesOut.of(await sleeper_read(service, league_id), team, rival)


@router.get(
    "/sleeper/leagues/{league_id}/history",
    response_model=HistoryOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.RIVALRIES)
async def sleeper_history(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[RivalryService, Depends(get_service)],
    request: Request,
    user: MyUser = None,
) -> HistoryOut:
    value = await sleeper_read(service, league_id, never="there is no league history")
    return HistoryOut.of(value, await sleeper_mine(request, league_id, user))


@contextmanager
def _sleeper_errors(never: str | None = None) -> Iterator[None]:
    try:
        yield
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RivalriesNotReadyError as exc:
        said = str(exc)
        if never is not None and said.startswith(NO_MATCHUPS):
            said = f"{NO_MATCHUPS}, so {never}."
        raise HTTPException(status_code=409, detail=said) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


async def sleeper_read(
    service: RivalryService, league_id: str, *, never: str | None = None
) -> LeagueRivalries:
    """``never``: what a page other than Rivalries says of a league whose teams don't play
    each other, after "Teams in this league don't play each other, so"."""
    with _sleeper_errors(never):
        return await service.report(league_id)


async def sleeper_mine(request: Request, league_id: str, user: str | None) -> int | None:
    with _sleeper_errors():
        return await sleeper_my_team(request.app.state.sleeper_client, league_id, user)


MAX_SNAPSHOT_BYTES = 300_000
EspnLeagueId = Annotated[str, Path(pattern=r"^\d{1,12}$")]


def get_rivalry_store_of(app: FastAPI) -> RivalryStore:
    store: RivalryStore | None = getattr(app.state, "espn_rivalries", None)
    if store is None:
        store = RivalryStore()
        app.state.espn_rivalries = store
    return store


def get_rivalry_store(request: Request) -> RivalryStore:
    return get_rivalry_store_of(request.app)


def named(request: Request, league_id: str, value: LeagueRivalries) -> LeagueRivalries:
    """The rivalries with ESPN's team names from the person's other reads of this league
    (issue #812); as they were when there are none."""
    if value.team_names:
        return value
    names = team_names_of_league(request.app, _caller_key(request), league_id)
    return replace(value, team_names={t: n for t, n in names.items() if t in value.teams})


def _history_kept_for_months(request: Request, league_id: str, season: int) -> bool:
    """Whether the history kept for this league and season lives for months (issue #975):
    the games are kept as long as it is."""
    from ontheclock.api.powerrank import get_store_of

    kept = get_store_of(request.app).get(_caller_key(request), league_id)
    return kept is not None and kept.season == season and kept.keep > KEEP_SECONDS


@router.post(
    "/espn/leagues/{league_id}/rivalries",
    response_model=RivalriesOut,
    # After a restart the saved reads are back first: the history's length of life is
    # then known, and an older season is seen as older.
    dependencies=[restored(Kind.RIVALRIES, Kind.HISTORY)],
)
@not_counted(UPLOAD)
async def espn_rivalries_from_games(
    request: Request,
    league_id: EspnLeagueId,
    store: Annotated[RivalryStore, Depends(get_rivalry_store)],
) -> RivalriesOut:
    raw = await _body(request, MAX_SNAPSHOT_BYTES)
    snapshot = _parse(EspnRivalrySnapshot, raw)
    try:
        value = espn_rivalries(snapshot)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    newer = store.get(_caller_key(request), league_id)
    if newer is not None and newer.value.latest_season > value.latest_season:
        # Last season's page changes nothing (#1267).
        return RivalriesOut.of(named(request, league_id, newer.value), newer.read_at)
    read_at = datetime.now(UTC)
    long = _history_kept_for_months(request, league_id, max(s.season for s in snapshot.seasons))
    store.put(
        _caller_key(request),
        league_id,
        value,
        read_at,
        keep=SEASON_OVER_SECONDS if long else KEEP_SECONDS,
    )
    kind = Kind.RIVALRIES_OVER if long else Kind.RIVALRIES
    await keep_copy(request, league_id, kind, raw, read_at)
    await forget_if_deleted(request.app, _caller_account(request))
    return RivalriesOut.of(named(request, league_id, value), read_at)


@router.get(
    "/espn/leagues/{league_id}/rivalries",
    response_model=RivalriesOut,
    dependencies=[restored(Kind.RIVALRIES, Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.RIVALRIES)
def espn_rivalries_kept(
    request: Request,
    league_id: EspnLeagueId,
    store: Annotated[RivalryStore, Depends(get_rivalry_store)],
) -> RivalriesOut:
    kept = espn_kept(request, league_id, store)
    return RivalriesOut.of(named(request, league_id, kept.value), kept.read_at)


@router.get(
    "/espn/leagues/{league_id}/rivalries/{team}/games",
    response_model=RivalGamesOut,
    dependencies=[restored(Kind.RIVALRIES, Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.RIVALRIES)
def espn_rival_games(
    request: Request,
    league_id: EspnLeagueId,
    store: Annotated[RivalryStore, Depends(get_rivalry_store)],
    team: TeamNumber,
    rival: RivalNumber,
) -> RivalGamesOut:
    return RivalGamesOut.of(espn_kept(request, league_id, store).value, team, rival)


@router.get(
    "/espn/leagues/{league_id}/history",
    response_model=HistoryOut,
    dependencies=[restored(Kind.RIVALRIES, Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.RIVALRIES)
def espn_history_kept(
    request: Request,
    league_id: EspnLeagueId,
    store: Annotated[RivalryStore, Depends(get_rivalry_store)],
) -> HistoryOut:
    value = named(request, league_id, espn_kept(request, league_id, store).value)
    out = HistoryOut.of(value, value.my_team)
    kept = get_champion_store_of(request.app).of_league(_caller_key(request), league_id)
    return out.model_copy(update={"champions": [ChampionOut.named(one) for one in kept]})


def espn_kept(request: Request, league_id: str, store: RivalryStore) -> KeptRivalries:
    kept = store.get(_caller_key(request), league_id)
    # A value that doesn't say its season (0) is as kept before.
    season = None if kept is None else kept.value.latest_season or ANY_SEASON
    if not history_is_current(request, league_id, season):
        kept = None
    if kept is None:
        raise HTTPException(
            status_code=404,
            detail="No ESPN read of this league's games yet: open it on ESPN with the extension.",
        )
    return kept


async def restore_rivalries(app: FastAPI, caller: str, copy: Copy, age: float) -> Apply:
    value = espn_rivalries(EspnRivalrySnapshot.model_validate_json(copy.payload))
    keep = SEASON_OVER_SECONDS if copy.kind is Kind.RIVALRIES_OVER else KEEP_SECONDS
    return lambda: get_rivalry_store_of(app).put(
        caller, copy.league_id, value, copy.read_at, age=age, keep=keep
    )
