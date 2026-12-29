"""An ESPN league's own draft, replayed and at its best (#2263; docs/REWIND.md).

* ``GET /api/v1/rewind/espn/drafts``: the drafts of the caller's kept ESPN leagues, in
  the seasons rewinds cover.
* ``GET /api/v1/rewind/espn/{league_id}/{season}``: the rewind.
* ``GET /api/v1/rewind/espn/{league_id}/{season}/hindsight``: the best team possible.

The draft comes from the history the extension sent (kept a week, months once the season
is over), the scoring from its waivers read. Only the caller's own reads are used.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request

from ontheclock.api.hindsight import HindsightOut
from ontheclock.api.league_names import own_team
from ontheclock.api.rewind import (
    _HANDLED,
    DraftRewindOut,
    RewindDraftOut,
    Service,
    _platform_error,
)
from ontheclock.api.rewind import get_service as rewind_service
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.transactions import get_card_store_of
from ontheclock.api.waivers import _caller_key, get_espn_store_of
from ontheclock.backtest.rewind import CLEAN_SEASONS
from ontheclock.domain.enums import DraftType
from ontheclock.league_copies import Kind, restore_each, restored
from ontheclock.rewind.espn import (
    ASSUMED_WEEK,
    ODDS_NOTE,
    EspnDraft,
    Matched,
    board,
    matched,
    notes,
)
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.transactions.store import KeptCard
from ontheclock.usage.features import Feature, counts_as
from ontheclock.waivers.espn_form import league_scoring_of

router = APIRouter(
    prefix="/api/v1/rewind/espn",
    tags=["rewind"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)
LeagueId = Annotated[str, Path(pattern=r"^\d{1,20}$")]
Season = Annotated[str, Path(pattern=r"^\d{4}$")]
OPEN_ONCE = "Open your league on ESPN once, with the extension, and try again."


class EspnRewindOut(DraftRewindOut):
    notes: list[str]


class EspnHindsightOut(HindsightOut):
    notes: list[str]


def _listed(league_id: str, draft: EspnDraft) -> RewindDraftOut:
    kind = None if draft.teams < 2 else board(draft)[0]
    problem = None
    if kind is DraftType.AUCTION:
        problem = "Only snake and linear drafts can be rewound."
    return RewindDraftOut(
        draft_id=league_id,
        season=draft.season,
        name=draft.name,
        started_at=None,
        week=ASSUMED_WEEK.get(draft.season),
        draft_type=None if kind is None else kind.value,
        mock=False,
        teams=draft.teams,
        rounds=draft.rounds,
        problem=problem,
    )


@router.get("/drafts", response_model=list[RewindDraftOut])
@counts_as(Feature.REWIND)
async def espn_drafts(request: Request) -> list[RewindDraftOut]:
    caller = _caller_key(request)
    store = get_card_store_of(request.app)

    def listed(card: KeptCard) -> RewindDraftOut | None:
        if card.picks is None or card.picks.season not in CLEAN_SEASONS:
            return None
        return _listed(card.league_id, card.picks)

    def look(league_id: str) -> RewindDraftOut | None:
        card = store.get(caller, league_id)
        return None if card is None else listed(card)

    def in_memory() -> dict[str, RewindDraftOut]:
        cards = ((card.league_id, listed(card)) for card in store.leagues(caller))
        return {league_id: one for league_id, one in cards if one is not None}

    # One league at a time, so that several big ones don't have to fit in memory at once.
    found = in_memory()
    on_file = await restore_each(request, Kind.HISTORY, look, name="drafts", exact=False)
    # Looked at again: one that another page opened meanwhile is no longer only on the file.
    found = {one.draft_id: one for one in on_file} | found | in_memory()
    return sorted(found.values(), key=lambda d: (d.season, d.name or ""), reverse=True)


async def _read(request: Request, league_id: str, season: str) -> tuple[Matched, int, str]:
    """The kept draft as a rewind takes it, the person's column, and its cache name."""
    caller = _caller_key(request)
    kept = get_card_store_of(request.app).get(caller, league_id)
    draft = None if kept is None else kept.picks
    if draft is None or draft.season != season:
        raise HTTPException(status_code=404, detail=OPEN_ONCE)
    week = get_espn_store_of(request.app).get(caller, league_id)
    scoring = None
    if week is not None and week.snapshot is not None and str(week.season) == season:
        scoring = league_scoring_of(week.snapshot)
    if scoring is None:
        raise HTTPException(status_code=409, detail=f"We need your league's scoring. {OPEN_ONCE}")
    players: SleeperPlayerList = request.app.state.sleeper_players
    index = await players.index()
    if index is None:
        raise HTTPException(status_code=503, detail="Sleeper's player list can't be read.")
    read = matched(draft, league_id, scoring, index)
    team = own_team(request.app, caller, league_id)
    team = draft.team if team is None else team
    seat = None if team is None else read.columns.get(team)
    if seat is None:
        raise HTTPException(
            status_code=409, detail=f"We don't know which team is yours. {OPEN_ONCE}"
        )
    # A newer read of the league is another draft to the cache.
    name = f"espn:{league_id}:{season}:{hash(read.draft.model_dump_json())}"
    return read, seat, name


@router.get(
    "/{league_id}/{season}",
    response_model=EspnRewindOut,
    dependencies=[restored(Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.REWIND)
async def espn_rewind(request: Request, league_id: LeagueId, season: Season) -> EspnRewindOut:
    service = rewind_service(request)
    try:
        read, seat, key = await _read(request, league_id, season)
        answer = await service.rewind_of(_caller_key(request), key, read.draft, seat)
    except _HANDLED as exc:
        raise _platform_error(exc) from exc
    said = notes(read.unmatched)
    if answer.strategy == "advice":
        said.append(ODDS_NOTE)
    return EspnRewindOut.model_validate({**answer.model_dump(), "notes": said})


@router.get(
    "/{league_id}/{season}/hindsight",
    response_model=EspnHindsightOut,
    dependencies=[restored(Kind.HISTORY, Kind.WAIVERS)],
)
@counts_as(Feature.REWIND)
async def espn_hindsight(
    request: Request, service: Service, league_id: LeagueId, season: Season
) -> EspnHindsightOut:
    try:
        read, seat, key = await _read(request, league_id, season)
        answer = await service.hindsight_of(_caller_key(request), key, read.draft, seat)
    except _HANDLED as exc:
        raise _platform_error(exc) from exc
    return EspnHindsightOut.model_validate({**answer.model_dump(), "notes": notes(read.unmatched)})


ORDER = -1  # /rewind/espn/drafts also matches rewind's {platform} routes, so it comes before
