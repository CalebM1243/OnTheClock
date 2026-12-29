"""Playoff and title odds week by week (docs/PLAYOFF_ODDS.md). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/playoff-odds``: a Sleeper league, read by
  the server.
* ``GET /api/v1/espn/leagues/{league_id}/playoff-odds``: an ESPN league, worked out when
  the extension last sent the league's history (with its games) and kept in memory.

The odds after each played week use only what was known after that week.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import asdict, replace
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request
from pydantic import Field
from pydantic.config import JsonDict

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.league_names import own_team
from ontheclock.api.lineup import games_told, get_lineups
from ontheclock.api.look_back import history_is_current
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.waivers import _caller_key, get_game_lines, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.keep_seconds import WEEK_SECONDS
from ontheclock.league_copies import Kind, restored
from ontheclock.lineups.live import live_week
from ontheclock.lineups.sleeper import LineupService
from ontheclock.playoffodds.champions import ChampionStore, Titled
from ontheclock.playoffodds.convert import NotASeasonError
from ontheclock.playoffodds.espn import EspnGame, EspnPairing, espn_games
from ontheclock.playoffodds.espn_bracket import EspnBracketGame, field_from_espn
from ontheclock.playoffodds.espn_title import (
    EspnTitleInputs,
    KeptLines,
    espn_bracket,
    get_lines_store_of,
)
from ontheclock.playoffodds.lineup_basis import TeamLine, team_line
from ontheclock.playoffodds.service import (
    LineRead,
    OddsNotReadyError,
    OddsReport,
    OddsService,
    report_of_games,
)
from ontheclock.playoffodds.store import KeptOdds, OddsStore
from ontheclock.playoffodds.title import BracketReport, seed_order
from ontheclock.playoffodds.weekly import SeasonGames
from ontheclock.transactions.espn import team_names
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.matchup import GameLines

log = logging.getLogger(__name__)
ESPN_SIMULATIONS = 300
ESPN_DEFAULT_REGULAR_WEEKS = 14
TWO_WEEK_ODDS = "Playoff odds are not worked out for leagues with two-week matchups."

_OMITTED: JsonDict = {"x-omitted": True}
"""As ``api.transactions.OMITTED_WHEN_OFF``, which imports this module."""

router = APIRouter(
    prefix="/api/v1",
    tags=["playoff-odds"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class OddsTeamOut(DomainModel):
    team: int
    playoffs: list[float]
    """Chance of making the playoffs after each week in ``weeks``."""
    title: list[float]
    """Chance of winning the title after each week in ``weeks``."""
    places: list[float] = Field(default_factory=list)
    """Chance of ending the regular season 1st, 2nd and so on (by the playoff seeding), as
    of the last week in ``weeks``. Empty when not worked out."""


class OddsSwingOut(DomainModel):
    team: int
    week: int
    change: float
    """Playoff odds after ``week`` minus after the week before (a fraction)."""


class OddsGameOut(DomainModel):
    week: int
    team: int
    opponent: int
    chance: float
    """Chance that ``team`` wins this game (a fraction)."""


class BracketTeamOut(DomainModel):
    team: int
    title: float
    """Chance of winning the title from here (1 for the champion, 0 once out)."""
    state: Literal["in", "out", "champion"]
    out_round: str | None = None
    """The round the team lost in; ``None`` for a team that never made the bracket."""
    opponent: int | None = None
    """This round's opponent; ``None`` for a bye."""
    win_this: float | None = None
    """Chance to win this round's game."""
    projected: float | None = None
    """Points expected this round (a two-week round: both weeks)."""
    holes: list[str] = Field(default_factory=list)
    """Empty or ruled-out spots in the lineup (``basis`` ``lineup`` only)."""
    title_if_filled: float | None = None
    """The title chance with every hole filled from the bench, when a team still in has one."""


class BracketSideOut(DomainModel):
    team: int | None = None
    """``None``: not known yet."""
    seed: int | None = None
    points: float | None = None
    """Points scored in this round so far."""
    chance: float | None = None
    """Chance to win this game, while it is open in the round being played."""
    either: list[int] = Field(default_factory=list)
    """For an unknown side: the two teams whose winner it will be, when known."""


class BracketGameOut(DomainModel):
    a: BracketSideOut
    b: BracketSideOut | None = None
    """``None``: a bye."""
    winner: int | None = None


class BracketRoundOut(DomainModel):
    name: str
    weeks: list[int]
    games: list[BracketGameOut]
    """In bracket order: games ``2k`` and ``2k + 1`` feed game ``k`` of the next round."""
    weeks_played: int = 0
    current: bool = False


class BracketOut(DomainModel):
    """Who is still in once the playoffs have started, and each team's chance at the title
    from where the bracket stands (``weeks``, ``playoffs`` and ``title`` above keep their
    meaning: the chances after each regular-season week)."""

    round: str
    """``quarterfinals``, ``semifinals``, ``final``, ``done`` or ``round N``."""
    week: int | None = None
    """The league week of the round being played (its first week not yet played)."""
    basis: Literal["points", "lineup"]
    """Where the points expected come from: ``points`` (average so far) or ``lineup`` (the
    lineup as set, on the site's numbers)."""
    read_at: datetime
    teams: list[BracketTeamOut]
    two_week: bool = False
    note: str | None = None
    """Why the numbers are what they are, when that isn't the usual."""
    caveats: list[str] = Field(default_factory=list)
    rounds: list[BracketRoundOut] = Field(default_factory=list)
    """The bracket to draw, first round first."""
    reseed: bool = False
    """The best seed left plays the worst each round: later pairings aren't fixed."""

    @classmethod
    def of(cls, report: BracketReport) -> BracketOut:
        return cls(
            round=report.round,
            week=report.week,
            basis=report.basis,  # type: ignore[arg-type]
            read_at=report.read_at,
            teams=[
                BracketTeamOut(
                    team=t.team,
                    title=t.title,
                    state=t.state,  # type: ignore[arg-type]
                    out_round=t.out_round,
                    opponent=t.opponent,
                    win_this=t.win_this,
                    projected=t.projected,
                    holes=list(t.holes),
                    title_if_filled=t.title_if_filled,
                )
                for t in report.teams
            ],
            two_week=report.two_week,
            note=report.note,
            caveats=list(report.caveats),
            rounds=[BracketRoundOut.model_validate(asdict(r)) for r in report.rounds],
            reseed=report.reseed,
        )


class PlayoffOdds(DomainModel):
    weeks: list[int]
    teams: list[OddsTeamOut]
    playoff_teams: int
    regular_weeks: int
    in_season: bool
    swings: list[OddsSwingOut]
    mine: int | None
    """The named user's team, when found in the league."""
    team_names: dict[str, str] = Field(default_factory=dict)
    """Team number -> the name its manager gave the team. Teams without one are left out:
    show "Team N". Never a manager's own name."""
    read_at: datetime
    bracket: BracketOut | None = None
    """Once the playoffs have started: who is still in and the chance of each at the title."""
    ahead: list[OddsGameOut] = Field(default_factory=list)
    """Each team's regular-season games still to play. A bye has no entry, and a week whose
    pairings aren't known has none at all."""
    median_game: bool = False
    """Each week also holds a game against the league's median score (not in ``ahead``)."""
    own_order: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=_OMITTED)
    """The league has divisions, so its table is not only wins then points scored."""
    best_ball: bool = Field(default=False, exclude_if=lambda v: not v, json_schema_extra=_OMITTED)

    @classmethod
    def of(cls, report: OddsReport, mine: int | None) -> PlayoffOdds:
        return cls(
            weeks=list(report.weeks),
            teams=[
                OddsTeamOut(
                    team=t.team,
                    playoffs=list(t.playoffs),
                    title=list(t.title),
                    places=list(t.places),
                )
                for t in report.teams
            ],
            playoff_teams=report.playoff_teams,
            regular_weeks=report.regular_weeks,
            in_season=report.in_season,
            swings=[OddsSwingOut(team=t, week=w, change=c) for t, w, c in report.swings],
            mine=mine,
            team_names={str(k): v for k, v in report.team_names.items()},
            read_at=report.read_at,
            bracket=None if report.bracket is None else BracketOut.of(report.bracket),
            ahead=[
                OddsGameOut(
                    week=g.week, team=g.team, opponent=g.opponent, chance=round(g.chance, 2)
                )
                for g in report.ahead
            ],
            median_game=report.median_game,
            own_order=report.own_order,
            best_ball=report.best_ball,
        )


def _lines_of(lineups: LineupService, lines: GameLines, app: FastAPI | None = None) -> LineRead:
    """How the odds read every team's roster: the Lineup tab's own reading, games already
    played included. ``app``: whose read of the scores feed says which games are over;
    without it they are judged by their kickoffs. Holds the services only (they live as
    long as the app, a request must not)."""

    async def read(league_id: str) -> tuple[int, Mapping[int, TeamLine], str | None]:
        weeks = await lineups.team_weeks(league_id)
        first = next(iter(weeks.values()), None)
        if first is None:
            return 0, {}, None
        try:
            games = await lines.week(first.season, first.week)
        except Exception:
            games = None  # no schedule: the lineups count as before kickoff
        now = lines.now()
        if app is not None:
            games = await games_told(app, games, first, now)

        def work() -> tuple[dict[int, TeamLine], str | None]:
            made, note = {}, None
            for team, week in weeks.items():
                live = live_week(week, games, now)
                made[team] = team_line(live)
                if live.live is not None and live.live.note is not None:
                    note = (
                        "We couldn't read some games' scores, "
                        "so the chances are from before kickoff."
                    )
            return made, note

        made, note = await asyncio.to_thread(work)
        return first.week, made, note

    return read


def get_service(request: Request) -> OddsService:
    service: OddsService | None = getattr(request.app.state, "playoff_odds", None)
    if service is None:
        service = OddsService(
            request.app.state.sleeper_client,
            lines=_lines_of(get_lineups(request), get_game_lines(request), request.app),
        )
        request.app.state.playoff_odds = service
    return service


@router.get(
    "/sleeper/leagues/{league_id}/playoff-odds",
    response_model=PlayoffOdds,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.PLAYOFF_ODDS)
async def sleeper_playoff_odds(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[OddsService, Depends(get_service)],
    user: Annotated[
        str | None,
        Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username, to find your team"),
    ] = None,
) -> PlayoffOdds:
    try:
        report, mine = await service.report(league_id, user)
        return PlayoffOdds.of(report, mine)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OddsNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


# ---------------------------------------------------------------------------- ESPN


def get_odds_store_of(app: FastAPI) -> OddsStore:
    store: OddsStore | None = getattr(app.state, "espn_playoff_odds", None)
    if store is None:
        store = OddsStore()
        app.state.espn_playoff_odds = store
    return store


def get_odds_store(request: Request) -> OddsStore:
    return get_odds_store_of(request.app)


def espn_report(snapshot: Any, now: datetime) -> OddsReport | None:
    """The weekly odds of an ESPN history snapshot, or ``None`` when it carries no games
    (an extension from before the schedule read) or can't make a season. ``snapshot``:
    the history the extension sent (``games``, ``weeks``, ``regular_weeks``,
    ``playoff_teams``, and ``pairings`` when the extension is new enough)."""
    return espn_report_and_inputs(snapshot, now)[0]


def espn_report_and_inputs(
    snapshot: Any, now: datetime
) -> tuple[OddsReport | None, EspnTitleInputs | None]:
    """:func:`espn_report` and, once the playoffs have started, what the title odds need
    to be worked out again when the lineups are read (kept beside the report)."""
    if _long_regular_matchups(snapshot):
        return _no_numbers(snapshot, now), None
    raw_games: Sequence[Any] = getattr(snapshot, "games", None) or ()
    if not raw_games:
        return None, None
    finished = max((w.week for w in snapshot.weeks), default=0)
    try:
        season_games, done, ids = _espn_games(snapshot, raw_games, finished)
        report = report_of_games(season_games, done, ids, start=1, sims=ESPN_SIMULATIONS, now=now)
        inputs = None
        if not report.in_season:
            inputs = EspnTitleInputs(
                season=int(getattr(snapshot, "season", 0)),
                games=season_games,
                ids=tuple(ids),
                done=done,
                listed=_listed(snapshot),
                reseed=bool(getattr(snapshot, "playoff_reseed", None)),
                round_weeks=tuple(getattr(snapshot, "playoff_round_weeks", None) or ()),
                finished=finished,
                week_scores=_week_scores(snapshot),
            )
            report = replace(report, bracket=espn_bracket(inputs, now))
        divided = {t.division for t in getattr(snapshot, "teams", ()) if hasattr(t, "division")}
        own_order = len(divided - {None}) >= 2
        return replace(report, team_names=team_names(snapshot), own_order=own_order), inputs
    except (NotASeasonError, OddsNotReadyError, ValueError) as exc:
        log.info("ESPN history makes no playoff odds: %s", exc)
        return None, None


def _espn_games(
    snapshot: Any, raw_games: Sequence[Any], finished: int
) -> tuple[SeasonGames, int, list[int]]:
    """The history's schedule as :func:`espn_games` reads it."""
    games = [EspnGame(g.week, g.home, g.away, g.home_score, g.away_score) for g in raw_games]
    ahead: Sequence[Any] = getattr(snapshot, "pairings", None) or ()
    pairings = [EspnPairing(p.week, p.home, p.away) for p in ahead]
    teams = {t.id for w in snapshot.weeks for t in w.teams}
    regular = getattr(snapshot, "regular_weeks", None) or ESPN_DEFAULT_REGULAR_WEEKS
    return espn_games(
        games,
        teams=sorted(teams),
        finished=finished,
        regular_weeks=regular,
        playoff_teams=getattr(snapshot, "playoff_teams", None),
        pairings=pairings,
        median_game=bool(getattr(snapshot, "median_game", False)),
        divisions={
            t.id: t.division
            for t in getattr(snapshot, "teams", ())
            if getattr(t, "division", None) is not None
        },
        reseed=bool(getattr(snapshot, "playoff_reseed", None)),
        round_weeks=tuple(getattr(snapshot, "playoff_round_weeks", None) or ()),
    )


def _listed(snapshot: Any) -> tuple[EspnBracketGame, ...]:
    return tuple(
        EspnBracketGame(g.week, g.home, g.away, g.winner)
        for g in getattr(snapshot, "bracket", None) or ()
    )


def espn_champion(snapshot: Any) -> Titled | None:
    """The champion of this history: ESPN's own winner of the final, with the name the team
    had that season. ``None`` while the final is not decided (the higher score never counts),
    without playoffs, or for a bracket that makes no sense."""
    raw_games: Sequence[Any] = getattr(snapshot, "games", None) or ()
    listed = _listed(snapshot)
    season = int(getattr(snapshot, "season", 0))
    if not raw_games or not listed or not season:
        return None
    finished = max((w.week for w in snapshot.weeks), default=0)
    try:
        games, _done, ids = _espn_games(snapshot, raw_games, finished)
        champion = field_from_espn(
            listed,
            seeded=seed_order(games, ids),
            playoff_teams=games.fmt.playoff_teams,
            regular_weeks=games.fmt.regular_weeks,
            reseed=bool(getattr(snapshot, "playoff_reseed", None)),
        ).champion
    except (NotASeasonError, OddsNotReadyError, ValueError) as exc:
        log.info("ESPN history names no champion: %s", exc)
        return None
    if champion is None:
        return None
    return Titled(season, champion, team_names(snapshot).get(champion, ""))


def _long_regular_matchups(snapshot: Any) -> bool:
    """Whether a regular-season matchup lasts more than a week: the simulation only plays
    one-week ones (long playoff rounds it does follow)."""
    spans: Mapping[int, Sequence[int]] = getattr(snapshot, "matchup_weeks", None) or {}
    regular = getattr(snapshot, "regular_weeks", None) or ESPN_DEFAULT_REGULAR_WEEKS
    return any(len(spans.get(matchup, ())) > 1 for matchup in range(1, regular + 1))


def _no_numbers(snapshot: Any, now: datetime) -> OddsReport:
    """A report with no weeks: kept so the page can say why there are no odds."""
    return OddsReport(
        weeks=(),
        teams=(),
        playoff_teams=getattr(snapshot, "playoff_teams", None) or 0,
        regular_weeks=getattr(snapshot, "regular_weeks", None) or ESPN_DEFAULT_REGULAR_WEEKS,
        in_season=True,
        swings=(),
        read_at=now,
    )


def _week_scores(snapshot: Any) -> dict[tuple[int, int], float]:
    """(team, scoring week) -> what the team's starters scored, from the history's weeks."""
    return {
        (t.id, w.week): sum(float(t.points.get(str(p), 0.0)) for p in t.starters)
        for w in getattr(snapshot, "weeks", ())
        for t in w.teams
        if hasattr(t, "starters") and hasattr(t, "points")
    }


def get_champion_store_of(app: FastAPI) -> ChampionStore:
    store: ChampionStore | None = getattr(app.state, "champions", None)
    if store is None:
        store = app.state.champions = ChampionStore(None)
    return store


def keep_espn_odds(
    app: FastAPI,
    caller: str,
    league_id: str,
    season: int,
    report: OddsReport | None,
    age: float = 0.0,
    keep: float = WEEK_SECONDS,
    inputs: EspnTitleInputs | None = None,
) -> None:
    """Keep the odds worked out from a history the extension just sent."""
    if report is not None:
        get_odds_store_of(app).put(
            caller, league_id, season, report, age=age, keep=keep, inputs=inputs
        )


@router.get(
    "/espn/leagues/{league_id}/playoff-odds",
    response_model=PlayoffOdds,
    dependencies=[restored(Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.PLAYOFF_ODDS)
def espn_playoff_odds(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,12}$")],
    store: Annotated[OddsStore, Depends(get_odds_store)],
    team: Annotated[int | None, Query(ge=0, le=1000, description="your ESPN team id")] = None,
) -> PlayoffOdds:
    kept = store.get(_caller_key(request), league_id)
    if not history_is_current(request, league_id, None if kept is None else kept.season):
        kept = None
    if kept is None:
        raise HTTPException(
            status_code=404,
            detail="No ESPN schedule read for this league yet: open it on ESPN with the extension.",
        )
    if not kept.report.weeks:
        raise HTTPException(status_code=409, detail=TWO_WEEK_ODDS)
    caller = _caller_key(request)
    # ``?team=`` wins; else the person's team from their waivers read of this league.
    wanted = team if team is not None else own_team(request.app, caller, league_id)
    mine = (
        wanted if wanted is not None and any(t.team == wanted for t in kept.report.teams) else None
    )
    report = kept.report
    if kept.inputs is not None and report.bracket is not None:
        lines = get_lines_store_of(request.app).get(caller, league_id)
        report = replace(report, bracket=_title_odds(kept, lines, report.bracket))
    return PlayoffOdds.of(report, mine)


def _title_odds(kept: KeptOdds, lines: KeptLines | None, first: BracketReport) -> BracketReport:
    """The league's title odds on the lineups last read, worked out again only when the
    history or the lineups have been renewed since (the answer is kept with the history)."""
    last = kept.derived.get("title")
    if last is not None and last[0] is lines:
        return last[1]  # type: ignore[no-any-return]
    made = espn_bracket(kept.inputs, first.read_at, lines) or first
    kept.derived["title"] = (lines, made)
    return made
