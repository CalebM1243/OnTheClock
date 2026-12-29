"""A league's season preview, between the draft and week 1 (#2714). Read-only.

``GET /api/v1/{sleeper|espn}/leagues/{league_id}/season-preview``: each team's chances
from today's rosters, played as the draft report plays a season
(:mod:`ontheclock.report.preview`). From week 1's first kickoff on, the last one made
before it is answered instead (``frozen``), with where each team stands now.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request
from pydantic import Field, ValidationError

from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.errors import (
    AdapterError,
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.espn import mapping as espn
from ontheclock.adapters.espn.schemas import EspnScoringItem
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper import mapping as sleeper
from ontheclock.adapters.sleeper.schemas import SleeperLeague
from ontheclock.adapters.sleeper.team_names import read_team_names
from ontheclock.api.security import client_address, limit_client, require_token
from ontheclock.api.waivers import (
    _caller_account,
    _caller_key,
    get_espn_store_of,
    get_game_lines,
    league_place,
    no_espn_read,
)
from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Position, RosterSlot
from ontheclock.domain.models import (
    DomainModel,
    PlayerRef,
    RosterRequirements,
    ScoringSettings,
    SeasonSettings,
)
from ontheclock.league_copies import Kind, restored
from ontheclock.practice.espn import KeptLeague
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.report.preview import PreviewLeague, PreviewTeam, TeamPreview
from ontheclock.report.simulate import SEASON_WEEKS
from ontheclock.season_preview_store import SeasonPreviewStore
from ontheclock.sessions.advice import (
    AdviceBusyError,
    AdviceService,
    ProjectionsUnavailableError,
)
from ontheclock.sessions.preview import PreviewService
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.espn import EspnWaiverSnapshot, roster_positions, season_shape
from ontheclock.waivers.espn_store import Kept

log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["season preview"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

NOT_DRAFTED = "The preview comes once your league has drafted."
ROSTERS_NOT_FULL = "Some teams still have empty starting spots. The preview comes once they fill."
GUILLOTINE = "There is no season preview for guillotine leagues yet."
BEST_BALL = "There is no season preview for best ball leagues yet."
OTHER_SEASON = "The season preview is for the coming season, and this league is from another."
NONE_MADE = "The preview is made before week 1, and none was made for this league then."
NO_NUMBERS = "There are no projections for this season yet."
ESPN_NO_SCORING = "Open your league on ESPN again so its scoring rules can be read."
_GUILLOTINE_TYPE = 6
"""ESPN's ``createdAsLeagueType`` of a knockout league."""


class PreviewTeamOut(TeamPreview):
    name: str
    opponent: int | None = None
    """Week 1's opponent, when the platform says."""
    wins_now: float = 0
    losses_now: float = 0
    ties_now: float = 0


class SeasonPreviewOut(DomainModel):
    season: str
    frozen: bool = False
    """What was said before week 1; ``wins_now`` and so on say where teams stand."""
    made_at: datetime
    regular_weeks: int
    playoff_teams: int | None
    league_settings: bool
    """The season is the league's own, not the common one for its size."""
    my_team: int | None = None
    teams: list[PreviewTeamOut]


class _Frozen(DomainModel):
    """What is kept: team numbers and chances, no names of anyone."""

    season: str
    made_at: datetime
    regular_weeks: int
    playoff_teams: int | None
    league_settings: bool
    teams: list[TeamPreview] = Field(max_length=64)


@dataclass
class _Now:
    """What a platform says of one league today."""

    season: str
    names: Mapping[int, str]
    records: Mapping[int, tuple[float, float, float]]
    opponents: Mapping[int, int] = field(default_factory=dict)
    mine: int | None = None
    league: PreviewLeague | None = None
    scoring: ScoringSettings | None = None
    refused: str | None = None
    """Why no preview can be made from today's league."""


def get_previews_of(app: FastAPI) -> PreviewService:
    service: PreviewService | None = getattr(app.state, "season_preview_service", None)
    if service is None:
        service = app.state.season_preview_service = PreviewService()
    return service


def get_preview_store_of(app: FastAPI) -> SeasonPreviewStore:
    store: SeasonPreviewStore | None = getattr(app.state, "season_previews", None)
    if store is None:
        store = app.state.season_previews = SeasonPreviewStore(None)
    return store


def _check_rosters(league: PreviewLeague) -> str | None:
    if len(league.teams) < 2 or any(len(t.players) < league.roster.starters for t in league.teams):
        return ROSTERS_NOT_FULL
    return None


def _in_slot_order(
    teams: Sequence[PreviewTeam], slots: Mapping[int, int]
) -> tuple[PreviewTeam, ...]:
    """As the draft report lists them: by draft slot, then by team number as text."""
    return tuple(
        sorted(teams, key=lambda t: (t.team not in slots, slots.get(t.team, 0), str(t.team)))
    )


# -------------------------------------------------------------------------- Sleeper


@contextmanager
def _sleeper_reads() -> Iterator[None]:
    try:
        yield
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


def _number(value: object) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def _records(rosters: list[Any]) -> dict[int, tuple[float, float, float]]:
    found: dict[int, tuple[float, float, float]] = {}
    for roster in rosters:
        if isinstance(roster, dict) and type(roster.get("roster_id")) is int:
            raw = roster.get("settings")
            s = raw if isinstance(raw, dict) else {}
            found[roster["roster_id"]] = (
                _number(s.get("wins")),
                _number(s.get("losses")),
                _number(s.get("ties")),
            )
    return found


def _pairs(matchups: object) -> dict[int, int]:
    """Team -> opponent, from a week's ``matchups``."""
    games: dict[int, list[int]] = {}
    for line in matchups if isinstance(matchups, list) else []:
        if isinstance(line, dict):
            game, team = line.get("matchup_id"), line.get("roster_id")
            if type(game) is int and type(team) is int:
                games.setdefault(game, []).append(team)
    return {a: b for both in games.values() if len(both) == 2 for a, b in (both, both[::-1])}


async def _sleeper_teams(
    client: SleeperClient, league: SleeperLeague, draft_id: str
) -> tuple[PreviewTeam, ...]:
    """Each roster in the order it was drafted, the teams by draft slot; and each
    team's division."""
    rosters = await client.get_league_rosters(league.league_id)
    picks = await client.get_draft_picks(draft_id)
    divisions = sleeper.map_divisions(league, rosters)
    pick_no = {p.player_id: p.pick_no for p in picks}
    slots: dict[int, int] = {}
    for pick in picks:
        if pick.roster_id is not None:
            slots.setdefault(pick.roster_id, pick.draft_slot)
    teams = [
        PreviewTeam(
            team=r.roster_id,
            players=tuple(
                PlayerRef(
                    platform_id=p, player_key=f"sleeper:{p}", name="", position=None, nfl_team=None
                )
                for p in sorted(r.players or [], key=lambda p: (pick_no.get(p, len(picks) + 1), p))
            ),
            division=divisions.get(str(r.roster_id)),
        )
        for r in rosters
    ]
    return _in_slot_order(teams, slots)


async def _sleeper(request: Request, league_id: str, user: str | None) -> _Now:
    client: SleeperClient = request.app.state.sleeper_client
    with _sleeper_reads():
        league = await client.get_league(league_id)
        raw = await client.get_raw(f"/league/{league_id}/rosters")
        if not isinstance(raw, list):
            raise NotFoundError("league not found")
        names = dict(await read_team_names(client, league_id, raw))
        mine = await _sleeper_mine(client, raw, user)
        now = _Now(league.season, names, _records(raw), mine=mine)
        if sleeper.map_league_kind(league) is LeagueKind.GUILLOTINE:
            now.refused = GUILLOTINE
        elif league.settings.best_ball:
            now.refused = BEST_BALL
        elif league.draft_id is None or league.status in ("pre_draft", "drafting"):
            now.refused = NOT_DRAFTED
        else:
            await _sleeper_drafted(client, league, league.draft_id, now)
    return now


async def _sleeper_drafted(
    client: SleeperClient, league: SleeperLeague, draft_id: str, now: _Now
) -> None:
    draft = await client.get_draft(draft_id)
    if sleeper.map_status(draft.status) is not DraftStatus.COMPLETE:
        now.refused = NOT_DRAFTED
        return
    teams = await _sleeper_teams(client, league, draft_id)
    auction = sleeper.map_draft_type(draft.type) is DraftType.AUCTION
    now.league = PreviewLeague(
        roster=sleeper.map_roster(league, draft.settings, auction=auction),
        season_settings=sleeper.map_season(league),
        teams=teams,
    )
    now.scoring = sleeper.map_scoring(league, draft)
    now.refused = _check_rosters(now.league)
    try:
        now.opponents = _pairs(await client.get_raw(f"/league/{league.league_id}/matchups/1"))
    except AdapterError:
        now.opponents = {}


async def _sleeper_mine(client: SleeperClient, rosters: list[Any], user: str | None) -> int | None:
    if not user:
        return None
    try:
        owner = (await client.get_user(user)).user_id
    except NotFoundError:
        return None
    for roster in rosters:
        if isinstance(roster, dict) and (
            roster.get("owner_id") == owner or owner in (roster.get("co_owners") or [])
        ):
            found = roster.get("roster_id")
            return found if type(found) is int else None
    return None


# ----------------------------------------------------------------------------- ESPN


def _espn_roster(snapshot: EspnWaiverSnapshot, page: KeptLeague | None) -> RosterRequirements:
    if page is not None:
        return espn.map_roster(page.league)
    slots = [
        RosterSlot(name) for name in roster_positions(snapshot.lineup_slot_counts) if name != "IR"
    ]
    return RosterRequirements.from_slot_list(slots)


def _espn_scoring(snapshot: EspnWaiverSnapshot, page: KeptLeague | None) -> ScoringSettings | None:
    items = [] if page is None else page.league.settings.scoring_settings.scoring_items
    if not items:
        items = [
            EspnScoringItem(
                statId=i.stat_id, points=i.points, pointsOverrides=dict(i.points_overrides)
            )
            for i in snapshot.scoring_items or []
        ]
    return espn.map_scoring(items)[0] if items else None


def _espn_season(snapshot: EspnWaiverSnapshot, page: KeptLeague | None) -> SeasonSettings | None:
    if page is not None and (found := espn.map_season(page.league)) is not None:
        return found
    regular, teams, _ = season_shape(snapshot)
    try:
        return SeasonSettings(regular_weeks=regular, playoff_teams=teams)
    except ValidationError:
        return None


def _espn_teams(snapshot: EspnWaiverSnapshot, page: KeptLeague | None) -> tuple[PreviewTeam, ...]:
    picks = [] if page is None else page.league.draft_detail.picks
    pick_no: dict[int, int] = {}
    slots: dict[int, int] = {}
    for pick in sorted(picks, key=lambda p: p.overall_pick_number or 0):
        if pick.player_id is None or pick.team_id is None or pick.overall_pick_number is None:
            continue
        pick_no[pick.player_id] = pick.overall_pick_number
        slots.setdefault(pick.team_id, pick.round_pick_number or pick.overall_pick_number)
    listed = {p.id: p for p in snapshot.players}
    divisions = {} if page is None else espn.map_divisions(page.league)

    def player(number: int) -> PlayerRef:
        known = listed[number]
        position = espn.POSITIONS.get(known.default_position_id)
        team = espn.defense_team(number) or espn.nfl_team(known.pro_team_id)
        key = f"sleeper:{team}" if position is Position.DEF and team else f"espn:{number}"
        return PlayerRef(
            platform_id=str(number),
            player_key=key,
            name=known.full_name,
            position=position,
            nfl_team=team,
        )

    teams = [
        PreviewTeam(
            team=t.id,
            players=tuple(
                player(p)
                for p in sorted(t.players, key=lambda p: (pick_no.get(p, len(picks) + 1), p))
                if p in listed
            ),
            division=divisions.get(t.id),
        )
        for t in snapshot.teams
    ]
    return _in_slot_order(teams, slots)


def _as_sent(kept: Kept, held: EspnWaiverSnapshot) -> EspnWaiverSnapshot:
    """The kept read leaves team names and records out; what was sent still has them."""
    sent = kept.sent()
    if not sent:
        return held
    try:
        return EspnWaiverSnapshot.model_validate_json(sent)
    except ValidationError:
        return held


async def _espn(request: Request, league_id: str) -> _Now:
    kept = get_espn_store_of(request.app).get(_caller_key(request), league_id)
    if kept is None or kept.snapshot is None:
        raise await no_espn_read(request, league_id)
    snapshot = _as_sent(kept, kept.snapshot)
    page = request.app.state.practice_drafts.espn_leagues.get(client_address(request), league_id)
    if page is not None and page.season != snapshot.season:
        page = None
    now = _Now(
        season=str(snapshot.season),
        names={t.id: (t.name or "").strip() for t in snapshot.teams},
        records={t.id: (t.wins or 0, t.losses or 0, t.ties) for t in snapshot.teams},
        mine=snapshot.team_id,
    )
    if snapshot.period == 1 and snapshot.opponent_team_id is not None:
        a, b = snapshot.team_id, snapshot.opponent_team_id
        now.opponents = {a: b, b: a}
    if snapshot.league_type == _GUILLOTINE_TYPE:
        now.refused = GUILLOTINE
    elif snapshot.drafted is False or (page and not page.league.draft_detail.drafted):
        now.refused = NOT_DRAFTED
    else:
        try:
            now.league = PreviewLeague(
                roster=_espn_roster(snapshot, page),
                season_settings=_espn_season(snapshot, page),
                teams=_espn_teams(snapshot, page),
            )
            now.scoring = _espn_scoring(snapshot, page)
        except (UnexpectedPayloadError, ValueError) as exc:
            log.warning("ESPN league %s: no preview (%s)", league_id, type(exc).__name__)
            raise HTTPException(status_code=502, detail="Unexpected data from ESPN") from exc
        now.refused = ESPN_NO_SCORING if now.scoring is None else _check_rosters(now.league)
    return now


# --------------------------------------------------------------------------- answer


async def _week_one_started(request: Request, now: _Now) -> bool:
    """Whether week 1's first game has kicked off. A game already counted says so too."""
    if any(any(record) for record in now.records.values()):
        return True
    week = await get_game_lines(request).week(int(now.season), 1)
    if week is None or not week.games:
        return False
    return datetime.now(UTC) >= min(game.kickoff for game in week.games.values())


def _teams_out(teams: Sequence[TeamPreview], now: _Now) -> list[PreviewTeamOut]:
    out = []
    for team in teams:
        wins, losses, ties = now.records.get(team.team, (0, 0, 0))
        out.append(
            PreviewTeamOut(
                **dict(team),
                name=now.names.get(team.team) or f"Team {team.team}",
                opponent=now.opponents.get(team.team),
                wins_now=wins,
                losses_now=losses,
                ties_now=ties,
            )
        )
    return out


def _out(kept: _Frozen, now: _Now, *, frozen: bool) -> SeasonPreviewOut:
    return SeasonPreviewOut(
        season=kept.season,
        frozen=frozen,
        made_at=kept.made_at,
        regular_weeks=kept.regular_weeks,
        playoff_teams=kept.playoff_teams,
        league_settings=kept.league_settings,
        my_team=now.mine,
        teams=_teams_out(kept.teams, now),
    )


def _frozen(request: Request, platform: str, league_id: str, now: _Now) -> SeasonPreviewOut:
    text = get_preview_store_of(request.app).get(_caller_key(request), platform, league_id)
    if text is not None:
        try:
            kept = _Frozen.model_validate_json(text)
        except ValidationError:
            kept = None
        if kept is not None and kept.season == now.season:
            return _out(kept, now, frozen=True)
    raise HTTPException(status_code=409, detail=NONE_MADE)


async def _made(request: Request, now: _Now) -> _Frozen:
    advice: AdviceService = request.app.state.advice
    if now.league is None or now.scoring is None or now.refused is not None:
        raise HTTPException(status_code=409, detail=now.refused or NOT_DRAFTED)
    try:
        inputs = await advice.season_inputs(now.season)
        if inputs.payload.season != now.season:
            raise HTTPException(status_code=409, detail=NO_NUMBERS)
        found = await get_previews_of(request.app).preview(now.league, now.scoring, inputs)
    except AdviceBusyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ProjectionsUnavailableError as exc:
        raise HTTPException(status_code=503, detail=NO_NUMBERS) from exc
    except AdviceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _Frozen(
        season=now.season,
        made_at=datetime.now(UTC),
        regular_weeks=SEASON_WEEKS if found.fmt is None else found.fmt.regular_weeks,
        playoff_teams=None if found.fmt is None else found.fmt.playoff_teams,
        league_settings=now.league.season_settings is not None,
        teams=found.teams,
    )


async def _answer(request: Request, platform: str, league_id: str, now: _Now) -> SeasonPreviewOut:
    advice: AdviceService = request.app.state.advice
    if now.season != advice.playing_season():
        raise HTTPException(status_code=409, detail=OTHER_SEASON)
    if await _week_one_started(request, now):
        return _frozen(request, platform, league_id, now)
    made = await _made(request, now)
    await asyncio.to_thread(
        get_preview_store_of(request.app).put,
        _caller_key(request),
        platform,
        league_id,
        made.model_dump_json(),
    )
    # A request let in just before the account was deleted must not leave a row.
    await forget_if_deleted(request.app, _caller_account(request))
    return _out(made, now, frozen=False)


SleeperLeagueId = Annotated[str, Path(pattern=r"^\d{1,25}$")]
EspnLeagueId = Annotated[str, Path(pattern=r"^\d{1,20}$")]
SleeperUser = Annotated[str, Query(pattern=r"^\w{1,40}$")]


@router.get(
    "/sleeper/leagues/{league_id}/season-preview",
    response_model=SeasonPreviewOut,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.PLAYOFF_ODDS)
async def sleeper_season_preview(
    request: Request, league_id: SleeperLeagueId, user: SleeperUser | None = None
) -> SeasonPreviewOut:
    return await _answer(request, "sleeper", league_id, await _sleeper(request, league_id, user))


@router.get(
    "/espn/leagues/{league_id}/season-preview",
    response_model=SeasonPreviewOut,
    dependencies=[restored(Kind.WAIVERS, Kind.PRACTICE)],
)
@counts_as(Feature.PLAYOFF_ODDS)
async def espn_season_preview(request: Request, league_id: EspnLeagueId) -> SeasonPreviewOut:
    return await _answer(request, "espn", league_id, await _espn(request, league_id))
