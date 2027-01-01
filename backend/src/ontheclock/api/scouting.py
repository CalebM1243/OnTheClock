"""Pre-draft scouting reports (docs/SCOUTING.md). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/scouting``: each leaguemate's habits from
  the league's past drafts, and who the model expects them to take in rounds 1-2.
* ``POST /api/v1/espn/leagues/{league_id}/scouting``: an ESPN league's report from the
  past drafts the extension read on the league page with the person's login (team
  names and owner keys, never ESPN account ids). The drafts are kept for the account
  like the draft room's (:func:`ontheclock.api.imports.keep_history`); the report is
  kept in memory so the dashboard can show it (``GET`` the same path).
"""

from __future__ import annotations

import json
import random
import re
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request
from pydantic import Field, ValidationError, model_validator

from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.espn.history import MAX_PAST_SEASONS, EspnPastSeason, past_drafts
from ontheclock.adapters.espn.schemas import OwnerKey
from ontheclock.api import last_season
from ontheclock.api.espn import _body, _parse
from ontheclock.api.imports import keep_history
from ontheclock.api.security import client_address, limit_client, require_token
from ontheclock.api.waivers import _caller_account, _caller_key, league_place
from ontheclock.domain.enums import DraftStatus
from ontheclock.domain.models import DraftContext, ExtensionModel
from ontheclock.imports import ImportStore
from ontheclock.keep_seconds import UNDRAFTED_SECONDS, WEEK_SECONDS, keep_for
from ontheclock.league_copies import Apply, Copy, Kind, keep_copy, read_ran_out, restored
from ontheclock.practice.drafts import PracticeDrafts
from ontheclock.practice.espn import KeptLeague, espn_practice_context
from ontheclock.practice.league import ORDER_NOT_SET, LeagueNotUsableError, LeftOut
from ontheclock.scouting.report import Leaguemate, ScoutingReport, with_early
from ontheclock.scouting.service import (
    EARLY_ROUNDS,
    ESPN_EARLY,
    ESPN_KEEPERS,
    ScoutingService,
)
from ontheclock.scouting.store import ReportStore
from ontheclock.scouting.styles import TeamStyles
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.usage.features import UPLOAD, Feature, counts_as, not_counted

router = APIRouter(
    prefix="/api/v1",
    tags=["scouting"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


def get_scouting(request: Request) -> ScoutingService:
    service: ScoutingService | None = getattr(request.app.state, "scouting", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Scouting reports aren't ready yet")
    return service


@router.get(
    "/sleeper/leagues/{league_id}/scouting",
    response_model=ScoutingReport,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.SCOUTING)
async def sleeper_scouting(
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[ScoutingService, Depends(get_scouting)],
) -> ScoutingReport:
    try:
        return await service.sleeper(league_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="No such Sleeper league") from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(status_code=502, detail="Unexpected data from Sleeper") from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Sleeper is unavailable") from exc


MAX_SCOUTING_BYTES = 2_000_000
"""A snapshot holds up to four seasons' drafts and drafted players (~50 KB each)."""
EspnLeagueId = Annotated[str, Path(pattern=r"^\d{1,12}$")]


class EspnScoutingTeam(ExtensionModel):
    id: int = Field(ge=0, le=10_000)
    name: str = Field(min_length=1, max_length=80)
    owner_key: OwnerKey = None
    """The owner key the extension made (a raw ESPN id is dropped)."""


class EspnScoutingSnapshot(ExtensionModel):
    season: int = Field(ge=2000, le=2100)
    """The season of the league page (its draft counts once it is done)."""
    teams: list[EspnScoutingTeam] = Field(max_length=32)
    seasons: list[EspnPastSeason] = Field(default_factory=list, max_length=MAX_PAST_SEASONS)
    drafted: bool | None = None
    """ESPN's ``draftDetail.drafted`` of the league page; ``None`` from older extensions."""
    unread: list[str] = Field(default_factory=list)
    """A line for each past season that couldn't be read; never taken from the request."""

    @model_validator(mode="before")
    @classmethod
    def _leave_out_unread_seasons(cls, data: Any) -> Any:
        """One past season that can't be read loses that season, not all of them."""
        if not isinstance(data, dict):
            return data
        seasons = data.get("seasons")
        if not isinstance(seasons, list) or len(seasons) > MAX_PAST_SEASONS:
            return {**data, "unread": []}
        kept: list[EspnPastSeason] = []
        unread: list[str] = []
        for season in seasons:
            try:
                kept.append(EspnPastSeason.model_validate(season))
            except ValidationError:
                year = season.get("season") if isinstance(season, dict) else None
                named = isinstance(year, str) and re.fullmatch(r"\d{4}", year)
                unread.append(f"{year if named else 'A past season'}: couldn't be read")
        return {**data, "seasons": kept, "unread": unread}


def _managers(request: Request, snapshot: EspnScoutingSnapshot) -> dict[str, tuple[int, str]]:
    """The teams by their managers' keyed hashes, to name the columns of shared drafts."""
    imports: ImportStore | None = getattr(request.app.state, "imports", None)
    if imports is None or not imports.can_hash:
        return {}
    return {
        imports.manager_of("espn", team.owner_key): (team.id, team.name)
        for team in snapshot.teams
        if team.owner_key
    }


RAN_OUT = (
    "The last ESPN read of this league's past drafts has expired: "
    "open the league on ESPN with the extension."
)


FIRSTS_GONE = "Open your league's page on ESPN with the extension to see whom each team took first."


def get_report_store_of(app: FastAPI) -> ReportStore:
    store: ReportStore | None = getattr(app.state, "espn_scouting", None)
    if store is None:
        store = ReportStore()
        app.state.espn_scouting = store
    return store


def get_report_store(request: Request) -> ReportStore:
    return get_report_store_of(request.app)


@router.post(
    "/espn/leagues/{league_id}/scouting",
    response_model=ScoutingReport,
    # After a restart the saved report is back first, so an older season is seen as older.
    dependencies=[restored(Kind.SCOUTING)],
)
@not_counted(UPLOAD)
async def espn_scouting_from_snapshot(
    request: Request,
    league_id: EspnLeagueId,
    service: Annotated[ScoutingService, Depends(get_scouting)],
    store: Annotated[ReportStore, Depends(get_report_store)],
) -> ScoutingReport:
    snapshot = _parse(EspnScoutingSnapshot, await _body(request, MAX_SCOUTING_BYTES))
    newer = store.get(_caller_key(request), league_id)
    if newer is not None and newer.season is not None and newer.season > snapshot.season:
        # Last season's page changes nothing (#1267).
        return newer
    players: SleeperPlayerList | None = getattr(request.app.state, "sleeper_players", None)
    index = None if players is None else await players.index()
    drafts, notes = past_drafts(
        snapshot.seasons,
        index,
        league_id=league_id,
        # This season's finished draft is history for the next one.
        current_season=str(snapshot.season + 1),
    )
    mates = [
        Leaguemate(str(team.id), team.owner_key, team.name, None)
        for team in sorted(snapshot.teams, key=lambda t: t.id)
    ]
    report = await service.espn(mates, drafts, (*notes, *snapshot.unread))
    # The draft to come: this season's until it is held.
    coming = snapshot.season if snapshot.drafted is False else snapshot.season + 1
    styles = await service.espn_styles(mates, drafts, str(coming))
    read_at = datetime.now(UTC)
    report = report.model_copy(update={"read_at": read_at, "season": snapshot.season})
    await keep_history(request, "espn", league_id, drafts)
    store.put(
        _caller_key(request),
        league_id,
        report,
        keep=keep_for(snapshot.drafted),
        styles=styles,
        managers=_managers(request, snapshot),
    )
    # The report, not the upload: that holds past drafts, saved only with consent.
    kept = _saved_copy(report, styles)
    kind = Kind.SCOUTING_PRE if snapshot.drafted is False else Kind.SCOUTING
    await keep_copy(request, league_id, kind, kept, read_at)
    await forget_if_deleted(request.app, _caller_account(request))
    return report


@router.get(
    "/espn/leagues/{league_id}/scouting",
    response_model=ScoutingReport,
    dependencies=[restored(Kind.SCOUTING, Kind.PRACTICE)],
)
@counts_as(Feature.SCOUTING)
async def espn_scouting_kept(
    request: Request,
    league_id: EspnLeagueId,
    service: Annotated[ScoutingService, Depends(get_scouting)],
    store: Annotated[ReportStore, Depends(get_report_store)],
) -> ScoutingReport:
    report = store.get(_caller_key(request), league_id)
    if report is None:
        last = await last_season.scouted(last_season.Who.asking(request), league_id)
        if last is not None:
            return last.report
        if await read_ran_out(request, league_id, "scouting"):
            raise HTTPException(status_code=410, detail=RAN_OUT)
        raise HTTPException(
            status_code=404,
            detail="No ESPN read of this league's past drafts yet: "
            "open the league on ESPN with the extension.",
        )
    return await _with_likely_picks(request, league_id, report, service, store)


async def _with_likely_picks(
    request: Request,
    league_id: str,
    report: ScoutingReport,
    service: ScoutingService,
    store: ReportStore,
) -> ScoutingReport:
    """The kept report with the coming draft's likely picks, worked out from the copy of
    the league sent for practice. Made when the report is read, so the extension's upload
    waits for nothing, and remembered until that copy or the report changes."""
    drafts: PracticeDrafts | None = getattr(request.app.state, "practice_drafts", None)
    if drafts is None:
        return report
    kept = drafts.espn_leagues.get(client_address(request), league_id)
    if kept is None or (report.season is not None and kept.season != report.season):
        return report
    caller = _caller_key(request)
    # One for each sending of either: a new order or new habits are worked out afresh.
    made_from = (kept.at, report.read_at)
    known = store.likely(caller, league_id, made_from)
    if known is not None:
        return known
    out = await _likely(kept, report, service, store.styles(caller, league_id))
    store.keep_likely(caller, league_id, made_from, out)
    return out


async def _likely(
    kept: KeptLeague,
    report: ScoutingReport,
    service: ScoutingService,
    styles: TeamStyles | None,
) -> ScoutingReport:
    notes = tuple(n for n in report.notes if n != ESPN_EARLY)
    left_out = LeftOut()
    order_set = True

    def read(*, need_order: bool) -> DraftContext:
        return espn_practice_context(
            kept,
            draft_id="scouting",
            season=str(kept.season),
            rng=random.Random(0),  # noqa: S311 - not security
            need_order=need_order,
            left_out=left_out,
        )

    try:
        try:
            context = read(need_order=True)
        except LeagueNotUsableError as exc:
            if str(exc) != ORDER_NOT_SET:
                raise
            order_set = False
            context = read(need_order=False)
    except LeagueNotUsableError as exc:
        return report.model_copy(update={"notes": (*notes, str(exc))})
    detail = kept.league.draft_detail
    if detail.drafted or detail.in_progress:
        status = DraftStatus.COMPLETE if detail.drafted else DraftStatus.DRAFTING
    else:
        status = DraftStatus.PRE_DRAFT
    if left_out.keepers and status is DraftStatus.PRE_DRAFT:
        return report.model_copy(update={"notes": (*notes, ESPN_KEEPERS)})
    context = context.model_copy(update={"status": status})
    early, note = await service.espn_early(context, styles, order_set)
    notes = (*notes, note) if note else notes
    report = report.model_copy(update={"notes": notes})
    if not early:
        return report
    seats = {team: slot for slot, team in context.slot_to_manager_id.items()}
    rounds = EARLY_ROUNDS if order_set else 1
    return with_early(report, seats if order_set else None, early, rounds)


def _saved_copy(report: ScoutingReport, styles: TeamStyles | None) -> bytes:
    """The report as saved for after a restart, with the teams' starting styles."""
    # Never the players anyone took: only the privacy page's team names and habits.
    out = report.model_dump(
        mode="json",
        by_alias=True,
        exclude={"leaguemates": {"__all__": {"past_firsts"}}},
    )
    if styles is not None:
        out["styles"] = styles.saved()
    return json.dumps(out, separators=(",", ":")).encode()


async def restore_scouting(app: FastAPI, caller: str, copy: Copy, age: float) -> Apply:
    saved = json.loads(copy.payload)
    styles = TeamStyles.read(saved.pop("styles", None)) if isinstance(saved, dict) else None
    report = ScoutingReport.model_validate(saved)
    if any(mate.seasons for mate in report.leaguemates) and FIRSTS_GONE not in report.notes:
        report = report.model_copy(update={"notes": (*report.notes, FIRSTS_GONE)})
    keep = UNDRAFTED_SECONDS if copy.kind is Kind.SCOUTING_PRE else WEEK_SECONDS
    return lambda: get_report_store_of(app).put(
        caller, copy.league_id, report, age=age, keep=keep, styles=styles
    )
