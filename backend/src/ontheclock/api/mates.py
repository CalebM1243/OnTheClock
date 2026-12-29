"""``/api/v1/mate-notes/{league}``: a person's own notes on their leaguemates (#3047).

Only ever shown back to the account that wrote them: nothing here reads or changes any
advice, and no other route gives them out (but the person's own copy of their data). Kept
with the prep board's notes (board/notes.py), in the shape of board/mates.py.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import Field

from ontheclock.account_data import forget_if_deleted
from ontheclock.adapters.errors import AdapterError, NotFoundError
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.api.board import get_notes
from ontheclock.api.scouting import get_report_store_of
from ontheclock.api.security import limit_client, require_token
from ontheclock.api.turns import TooManyWaiting, places_of
from ontheclock.api.waivers import _caller_account, _caller_key
from ontheclock.board import mates as kept_mates
from ontheclock.board.mates import (
    MAX_MATES,
    League,
    MateBody,
    MateMark,
    Mates,
    NoteTakenError,
    TeamId,
)
from ontheclock.board.notes import MateLimitError, NoteStore
from ontheclock.domain.models import DomainModel
from ontheclock.scouting.service import own_mates
from ontheclock.usage.features import Feature, counts_as

_log = logging.getLogger(__name__)

SLEEPER_SECONDS = 6.0
"""How long the league's teams are waited for; without them notes show by team number."""
SEASONS_BACK = 3

router = APIRouter(
    prefix="/api/v1/mate-notes",
    tags=["mate-notes"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

MateLeague = Annotated[str, Path(pattern=r"^(sleeper|espn|yahoo):[A-Za-z0-9_.-]{1,40}$")]
MateTeam = Annotated[TeamId, Path()]
Notes = Annotated[NoteStore, Depends(get_notes)]


class MateNote(DomainModel):
    manager_id: str
    """The team's number in its league, as the draft and the scouting report give it."""
    name: str
    """The team's name, as last read."""
    note: str
    marks: tuple[MateMark, ...]


class MateQuestion(DomainModel):
    """A note from before the teams changed: whose is it now?"""

    id: str
    name: str
    """The team's name when the note was written."""
    note: str
    marks: tuple[MateMark, ...]
    manager_id: str | None
    """The team that may be theirs now."""


class MateNotes(DomainModel):
    notes: tuple[MateNote, ...] = ()
    questions: tuple[MateQuestion, ...] = ()


class MateAnswer(DomainModel):
    manager_id: TeamId | None
    """The team that is theirs now; ``None`` throws the note away."""
    name: str = Field(default="", max_length=80)


def _out(mates: Mates) -> MateNotes:
    return MateNotes(
        notes=tuple(
            MateNote(manager_id=team, name=m.name, note=m.note, marks=tuple(m.marks))
            for team, m in sorted(mates.shown().items())
        ),
        questions=tuple(
            MateQuestion(id=a.id, name=a.name, note=a.note, marks=tuple(a.marks), manager_id=a.team)
            for a in mates.asked
        ),
    )


async def _sleeper(request: Request, league_id: str) -> League | None:
    """Who has each team of a Sleeper league now; ``None`` when Sleeper doesn't say."""
    client: SleeperClient | None = getattr(request.app.state, "sleeper_client", None)
    if client is None or not league_id.isdecimal():
        return None
    try:
        async with (
            asyncio.timeout(SLEEPER_SECONDS),
            places_of(request.app).place(_caller_key(request)),
        ):
            rosters, users = await asyncio.gather(
                client.get_league_rosters(league_id), client.get_league_users(league_id)
            )
    except (TimeoutError, TooManyWaiting, AdapterError) as exc:
        _log.info("mate notes: no teams from Sleeper (%s)", type(exc).__name__)
        return None
    teams = own_mates(rosters, users, {})
    return League(
        season=datetime.now(UTC).year,
        people={t.manager_id: t.account for t in teams} or None,
        names={t.manager_id: t.team_name[:80] for t in teams if t.team_name},
    )


async def _league(request: Request, league: str) -> League:
    platform, _, league_id = league.partition(":")
    nothing = League(season=datetime.now(UTC).year)
    if platform == "sleeper":
        return await _sleeper(request, league_id) or nothing
    if platform == "espn":
        report = get_report_store_of(request.app).get(_caller_key(request), league_id)
        if report is not None and report.season is not None:
            names = {m.manager_id: m.team_name[:80] for m in report.leaguemates}
            return League(season=report.season, names=names)
    return nothing


def _down() -> HTTPException:
    return HTTPException(status_code=503, detail="Sleeper is unavailable")


async def _earlier(request: Request, store: NoteStore, league: str) -> str | None:
    """The kept Sleeper league this one was renewed from (ESPN keeps a league's number).
    Asks Sleeper only when another of its leagues has notes, and answers 503 when Sleeper
    doesn't: a note written now would hide the ones to carry over."""
    platform, _, league_id = league.partition(":")
    if platform != "sleeper" or not league_id.isdecimal():
        return None
    others = set(await asyncio.to_thread(store.mate_leagues, _caller_key(request)))
    client: SleeperClient | None = getattr(request.app.state, "sleeper_client", None)
    if client is None or not any(o.startswith("sleeper:") for o in others):
        return None
    try:
        async with (
            asyncio.timeout(SLEEPER_SECONDS),
            places_of(request.app).place(_caller_key(request)),
        ):
            for _ in range(SEASONS_BACK):
                before = (await client.get_league(league_id)).previous_league_id
                if before is None or not before.isdecimal() or int(before) == 0:
                    return None
                if f"sleeper:{before}" in others:
                    return f"sleeper:{before}"
                league_id = before
    except NotFoundError:
        return None
    except (TimeoutError, AdapterError) as exc:
        _log.info("mate notes: no earlier league from Sleeper (%s)", type(exc).__name__)
        raise _down() from exc
    return None


async def _keep(
    request: Request, store: NoteStore, league: str, after: Mates, was: str | None, old: str | None
) -> None:
    """Keep what a look at the league made of its notes, unless they changed meanwhile."""
    caller = _caller_key(request)

    def change(now: str | None) -> str | None:
        return kept_mates.write(after) if now == was else now

    try:
        await asyncio.to_thread(store.change_mates, caller, league, change)
    except MateLimitError:
        if old is None:
            raise
        # No room for one more league: the new season's notes take last season's place.
        await asyncio.to_thread(store.change_mates, caller, old, lambda _: None)
        await asyncio.to_thread(store.change_mates, caller, league, change)
    await forget_if_deleted(request.app, _caller_account(request))


async def _settled(request: Request, store: NoteStore, league: str) -> tuple[Mates, League | None]:
    """The league's notes as they stand now, last season's carried over the first time;
    and the league, where it had to be read."""
    caller = _caller_key(request)
    was = await asyncio.to_thread(store.mates, caller, league)
    old = None if was is not None else await _earlier(request, store, league)
    text = was if old is None else await asyncio.to_thread(store.mates, caller, old)
    before = kept_mates.read(text)
    if before.held == 0:
        return before, None
    known = await _league(request, league)
    if old is not None and known.people is None:
        raise _down()  # whose team is whose isn't known, so no note can stand on one
    after = kept_mates.settle(before, known, renewed=old is not None)
    if after != before or old is not None:
        await _keep(request, store, league, after, was, old)
    return after, known


async def _save(
    request: Request, store: NoteStore, league: str, change: Callable[[Mates], Mates]
) -> MateNotes:
    caller = _caller_key(request)
    others = await asyncio.to_thread(store.mate_leagues, caller)
    # An emptied league is remembered as empty, or last season's notes would come back.
    remember = any(o.startswith("sleeper:") and o != league for o in others)
    remember = remember and league.startswith("sleeper:")

    def changed(now: str | None) -> str | None:
        after = change(kept_mates.read(now))
        return kept_mates.write(after) if after.held > 0 or remember else None

    try:
        text = await asyncio.to_thread(store.change_mates, caller, league, changed)
    except MateLimitError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    # A request let in just before the account was deleted must not leave a note.
    await forget_if_deleted(request.app, _caller_account(request))
    return _out(kept_mates.read(text))


@router.get("/{league}", response_model=MateNotes)
@counts_as(Feature.SCOUTING)
async def get_mate_notes(request: Request, league: MateLeague, store: Notes) -> MateNotes:
    """The caller's own notes on a league's teams; empty when there are none."""
    return _out((await _settled(request, store, league))[0])


@router.put("/{league}/teams/{manager_id}", response_model=MateNotes)
@counts_as(Feature.SCOUTING)
async def put_mate_note(
    request: Request, league: MateLeague, manager_id: MateTeam, body: MateBody, store: Notes
) -> MateNotes:
    """Replace the note and marks on one team; one with neither is removed."""
    _, known = await _settled(request, store, league)
    known = known or await _league(request, league)
    body = body.model_copy(update={"note": body.note.strip()})

    def change(kept: Mates) -> Mates:
        after = kept_mates.put(kept, manager_id, body, known)
        if after.held > max(MAX_MATES, kept.held):
            raise HTTPException(status_code=409, detail=f"at most {MAX_MATES} notes in a league")
        return after

    return await _save(request, store, league, change)


@router.put("/{league}/questions/{question}", response_model=MateNotes)
@counts_as(Feature.SCOUTING)
async def answer_mate_question(
    request: Request,
    league: MateLeague,
    question: Annotated[str, Path(pattern=r"^[0-9a-f]{8}$")],
    body: MateAnswer,
    store: Notes,
) -> MateNotes:
    """Say whose team a note from before belongs to now."""
    known = await _league(request, league)

    def change(kept: Mates) -> Mates:
        name = body.name.strip() or f"Team {body.manager_id}"
        try:
            return kept_mates.answer(kept, question, body.manager_id, name, known)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="no such question") from exc
        except NoteTakenError as exc:
            raise HTTPException(status_code=409, detail="that team has a note already") from exc

    return await _save(request, store, league, change)
