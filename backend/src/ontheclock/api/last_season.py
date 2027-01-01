"""The copy of an ESPN league as its season ended (issue #3044,
:mod:`ontheclock.practice.last_season`): made whenever a finished season's read arrives, and
at start-up from the reads already kept; used by practice and Scouting once their own reads
have run out, and by the off-season league news (:mod:`ontheclock.api.league_news`); listed
and deleted alone on the account page.

* ``GET /api/v1/last-season``: the copies this account has.
* ``DELETE /api/v1/last-season/{league}``: delete one. It isn't made again for that season.

It is read from the sealed file when it is asked for. Only what is worked out from it (the
scouting report and the teams' starting styles) is remembered, for a day.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request, Response
from pydantic import ValidationError

from ontheclock.account_data import AccountDataHolders, caller_key, forget_if_deleted
from ontheclock.accounts import Account, AccountStore
from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.espn.history import past_season_draft
from ontheclock.adapters.espn.schemas import EspnTeam
from ontheclock.api.security import Caller, client_address, limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.league_copies import Copy, Kind, LeagueCopies, Restorer
from ontheclock.practice.drafts import PracticeDrafts
from ontheclock.practice.espn import EspnPracticeSnapshot, KeptLeague
from ontheclock.practice.last_season import LastSeason, Mark, Reads, last_season
from ontheclock.scouting.service import LastRead, ScoutingService
from ontheclock.scouting.styles import TeamStyles
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.transactions.espn import EspnHistorySnapshot
from ontheclock.usage.features import ACCOUNT, not_counted
from ontheclock.waivers.espn import EspnKeptRules

log = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/last-season",
    tags=["account"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)

SOURCES = (Kind.HISTORY_OVER, Kind.PRACTICE, Kind.RULES, Kind.LAST_SEASON)
MAX_REMEMBERED = 32
REMEMBER_SECONDS = 24 * 3600.0
"""A person who asks not to be profiled is left out by the next day at the latest."""
BETWEEN_SECONDS = 1.0
"""Rest between two leagues when the copies are made at start-up."""
REWORK_LOOK_SECONDS = 600.0
"""How often the server looks for a new pick model, to work the teams' styles out again."""
QUIET_SECONDS = 5.0
"""How often it looks again while a live draft is followed."""

_making = threading.Lock()
"""One copy is made or deleted at a time, so that two reads of a league that arrive
together both end up in it, and one deleted meanwhile isn't written again."""


def _store(app: FastAPI) -> LeagueCopies | None:
    restorer: Restorer | None = getattr(app.state, "league_restorer", None)
    return None if restorer is None else restorer.store


@dataclass(frozen=True)
class Who:
    """Whose copies: a request's caller, or an account the server itself works for."""

    app: FastAPI
    account_id: int | None
    client: str
    """The key the per-caller stores use."""

    @classmethod
    def asking(cls, request: Request) -> Who:
        account = _account_of(request)
        return cls(request.app, None if account is None else account.id, client_address(request))

    @classmethod
    def account(cls, app: FastAPI, account_id: int) -> Who:
        return cls(app, account_id, caller_key(account_id))


def _account_of(request: Request) -> Account | None:
    caller = getattr(request.state, "caller", None)
    return caller.account if isinstance(caller, Caller) else None


# ------------------------------------------------------------------------- making it


def _read[M](copies: dict[Kind, Copy], kind: Kind, read: Callable[[bytes], M]) -> M | None:
    """A kept read, or ``None``: there is none, or this code can't use it."""
    copy = copies.get(kind)
    if copy is None:
        return None
    try:
        return read(copy.payload)
    except (ValidationError, ValueError) as exc:
        log.warning("last season: a %s read could not be used (%s)", kind, type(exc).__name__)
        return None


def _load(store: LeagueCopies, account: int, tag: str) -> tuple[str, Reads] | None:
    found = store.load(account, {(tag, kind) for kind in SOURCES})
    if not found:
        return None
    copies = {copy.kind: copy for copy in found}
    history = _read(copies, Kind.HISTORY_OVER, EspnHistorySnapshot.model_validate_json)
    practice = _read(copies, Kind.PRACTICE, EspnPracticeSnapshot.model_validate_json)
    return found[0].league_id, Reads(
        history=None if history is None else (history, copies[Kind.HISTORY_OVER].read_at),
        practice=None if practice is None else (practice, copies[Kind.PRACTICE].read_at),
        rules=_read(copies, Kind.RULES, EspnKeptRules.model_validate_json),
        before=_read(copies, Kind.LAST_SEASON, LastSeason.model_validate_json),
    )


def make(store: LeagueCopies, account: int, tag: str, mark: Mark) -> bool:
    """Make a league's copy again from the reads on the file. Whether it changed."""
    with _making:
        loaded = _load(store, account, tag)
        if loaded is None:
            return False
        league_id, reads = loaded
        made = last_season(reads, mark)
        if made is None or made == reads.before:
            return False
        if store.dropped_last_season(account, tag, made.season):
            return False
        return store.save(account, league_id, Kind.LAST_SEASON, made.saved(), made.read_at)


async def _mark(app: FastAPI) -> Mark:
    service: ScoutingService | None = getattr(app.state, "scouting", None)
    return (lambda _: None) if service is None else await service.owner_mark()


async def keep_last_season(request: Request, league_id: str) -> None:
    """After a history or practice read was saved: bring the league's copy up to date. Never
    raises: the read itself was taken. Call it before ``forget_if_deleted``."""
    store, account = _store(request.app), _account_of(request)
    tag = None if store is None else store.tag(league_id)
    if store is None or account is None or tag is None:
        return
    try:
        await asyncio.to_thread(make, store, account.id, tag, await _mark(request.app))
    except Exception as exc:  # whatever it is, the read was taken
        log.warning("last season: not kept (%s)", type(exc).__name__)


async def make_all(app: FastAPI, pause: float = BETWEEN_SECONDS) -> int:
    """Once after a start: a copy for every finished league whose reads are still kept, so
    that nobody has to open ESPN again for it. How many were made or changed."""
    store: LeagueCopies | None = _store(app)
    accounts: AccountStore | None = getattr(app.state, "accounts", None)
    if store is None or accounts is None:
        return 0
    mark, made = await _mark(app), 0
    for account_id in await asyncio.to_thread(store.accounts):
        account = await asyncio.to_thread(accounts.account_by_id, account_id)
        if account is None:
            continue
        stamps = await asyncio.to_thread(store.stamps, account_id) or {}
        for tag in sorted({tag for tag, _ in stamps}):
            last = stamps.get((tag, Kind.LAST_SEASON), float("-inf"))
            newer = (stamps.get((tag, k), last) > last for k in (Kind.HISTORY_OVER, Kind.PRACTICE))
            if not any(newer):
                continue
            try:
                made += await asyncio.to_thread(make, store, account_id, tag, mark)
            except Exception as exc:  # one league is never why the others get none
                log.warning("last season: not made (%s)", type(exc).__name__)
            await forget_if_deleted(app, account)
            await asyncio.sleep(pause)
    if made:
        log.info("last season: %d copies made from kept reads", made)
    return made


# ------------------------------------------------------- the styles, ahead of being asked


class StyleRework:
    """Works each copy's scouting report and starting styles out again for a new pick
    model, so that nobody waits for it in August: in the background, one league at a time,
    and none while a live draft is followed. Once for a model; again after a day, when what
    was worked out is forgotten."""

    def __init__(
        self,
        app: FastAPI,
        *,
        busy: Callable[[], bool],
        pause: float = BETWEEN_SECONDS,
        quiet: float = QUIET_SECONDS,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._app = app
        self._busy = busy
        self._pause = pause
        self._quiet = quiet
        self._sleep = sleep
        self._done: tuple[str, float] | None = None
        """The model last worked through, and when."""

    async def look(self) -> int:
        """One pass, if there is a reason for one: how many copies it went through."""
        service: ScoutingService | None = getattr(self._app.state, "scouting", None)
        store = _store(self._app)
        accounts: AccountStore | None = getattr(self._app.state, "accounts", None)
        if service is None or store is None or accounts is None:
            return 0
        mark = await service.model_mark()
        if mark is None:
            return 0
        if self._done is not None:
            done, at = self._done
            if done == mark and time.monotonic() - at < REMEMBER_SECONDS:
                return 0
        went = 0
        for account_id in await asyncio.to_thread(store.accounts):
            account = await asyncio.to_thread(accounts.account_by_id, account_id)
            if account is None:
                continue
            for copy, _ in await asyncio.to_thread(_all, store, account_id):
                while self._busy():
                    await self._sleep(self._quiet)
                try:
                    await scouted(Who.account(self._app, account_id), copy.league_id)
                    went += 1
                except Exception as exc:  # one league is never why the others wait
                    log.warning("last season: styles not worked out (%s)", type(exc).__name__)
                await forget_if_deleted(self._app, account)
                await self._sleep(self._pause)
        self._done = mark, time.monotonic()
        return went


# -------------------------------------------------------------------------- using it


async def saved(who: Who, league_id: str) -> LastSeason | None:
    """The league's copy, if there is one."""
    store = _store(who.app)
    tag = None if store is None else store.tag(league_id)
    if store is None or who.account_id is None or tag is None:
        return None
    found = await asyncio.to_thread(store.load, who.account_id, {(tag, Kind.LAST_SEASON)})
    return _read({c.kind: c for c in found}, Kind.LAST_SEASON, LastSeason.model_validate_json)


def _kept(league_id: str, last: LastSeason) -> KeptLeague:
    snapshot = last.for_practice()
    age = max(0.0, time.time() - last.read_at.timestamp())
    return KeptLeague(
        league_id,
        snapshot.season,
        snapshot.team_id,
        snapshot.league,
        time.monotonic() - age,
        last_season=last.read_at.date(),
    )


async def practice_league(who: Who, league_id: str | None) -> KeptLeague | None:
    """The league's last season to practice in, when its own practice read has run out."""
    drafts: PracticeDrafts | None = getattr(who.app.state, "practice_drafts", None)
    if (
        league_id is None
        or drafts is None
        or drafts.espn_leagues.get(who.client, league_id) is not None
    ):
        return None
    last = await saved(who, league_id)
    return None if last is None else _kept(league_id, last)


async def practice_leagues(request: Request, have: set[str]) -> list[KeptLeague]:
    """Every league of the person whose practice read has run out, newest first."""
    store, account = _store(request.app), _account_of(request)
    if store is None or account is None:
        return []
    out = [
        _kept(copy.league_id, last)
        for copy, last in await asyncio.to_thread(_all, store, account.id)
        if copy.league_id not in have
    ]
    return sorted(out, key=lambda kept: kept.at, reverse=True)


def _all(store: LeagueCopies, account: int) -> list[tuple[Copy, LastSeason]]:
    rows = {row for row in store.rows(account) or () if row[1] is Kind.LAST_SEASON}
    found = []
    for copy in store.load(account, rows):
        last = _read({copy.kind: copy}, Kind.LAST_SEASON, LastSeason.model_validate_json)
        if last is not None:
            found.append((copy, last))
    return found


@dataclass(frozen=True)
class _Known:
    at: float
    read: LastRead


def _remembered(app: FastAPI) -> OrderedDict[tuple[object, ...], _Known]:
    known: OrderedDict[tuple[object, ...], _Known] | None
    known = getattr(app.state, "last_season_reads", None)
    if known is None:
        known = app.state.last_season_reads = OrderedDict()
    return known


async def scouted(who: Who, league_id: str) -> LastRead | None:
    """The scouting report and the teams' starting styles from the league's last season;
    ``None`` without a copy. Worked out again for another pick model, another read of
    either, and after a day."""
    service: ScoutingService | None = getattr(who.app.state, "scouting", None)
    if service is None or who.account_id is None:
        return None
    last = await saved(who, league_id)
    if last is None:
        return None
    teams, now_read = _teams_now(who, league_id, last)
    key = (
        who.account_id,
        league_id,
        last.season,
        last.read_at,
        now_read,
        await service.model_mark(),
    )
    known, now = _remembered(who.app), time.monotonic()
    drop_old_reads(who.app)
    if key in known:
        return known[key].read
    players: SleeperPlayerList | None = getattr(who.app.state, "sleeper_players", None)
    index = None if players is None else await players.index()
    notes: tuple[str, ...] = ()
    try:
        draft = past_season_draft(last.past, index, league_id=league_id)
    except (UnexpectedPayloadError, ValueError) as exc:
        log.info("last season: its draft can't be used (%s)", type(exc).__name__)
        draft, notes = None, (f"{last.season}: its draft can't be read",)
    read = await service.last_season(last, teams, draft, notes)
    report = read.report.model_copy(
        update={"read_at": last.read_at, "season": last.season, "last_season": True}
    )
    done = LastRead(report, read.styles)
    # Deleted while it was worked out: not remembered. Nothing may wait between the two.
    if _still_kept(who.app, who.account_id, league_id):
        known[key] = _Known(now, done)
        while len(known) > MAX_REMEMBERED:
            known.popitem(last=False)
    return done


def _still_kept(app: FastAPI, account: int, league_id: str) -> bool:
    store = _store(app)
    rows = None if store is None else store.rows(account, purge=False)
    return store is not None and (store.tag(league_id), Kind.LAST_SEASON) in (rows or ())


def drop_old_reads(app: FastAPI) -> None:
    """Forget what was worked out over a day ago."""
    known, now = _remembered(app), time.monotonic()
    for old in [k for k, v in list(known.items()) if now - v.at >= REMEMBER_SECONDS]:
        known.pop(old, None)


def _teams_now(who: Who, league_id: str, last: LastSeason) -> tuple[list[EspnTeam], float | None]:
    """The teams of the league now: from its new season's practice read when there is one,
    else as last season ended."""
    drafts: PracticeDrafts | None = getattr(who.app.state, "practice_drafts", None)
    kept = None if drafts is None else drafts.espn_leagues.get(who.client, league_id)
    if kept is None or kept.season < last.season:
        return last.league.teams, None
    return kept.league.teams, kept.at


async def team_styles(who: Who, league_id: str, newest: TeamStyles | None) -> TeamStyles | None:
    """Where a league's computer teams start: ``newest`` (from the extension's own read of
    its past drafts) while the pick model is the one it was made with, else from last
    season's copy."""
    service: ScoutingService | None = getattr(who.app.state, "scouting", None)
    if service is None:
        return newest
    if newest is not None and newest.model == await service.model_mark():
        return newest
    read = await scouted(who, league_id)
    return newest if read is None or read.styles is None else read.styles


# ------------------------------------------------------------------- the account page


class LastSeasonOut(DomainModel):
    league: str
    """The copy's own code, to delete it with."""
    name: str
    season: int
    read_at: datetime


@router.get("", response_model=list[LastSeasonOut])
@not_counted(ACCOUNT)
async def list_last_seasons(request: Request) -> list[LastSeasonOut]:
    """This account's ESPN leagues as their last season ended."""
    store, account = _store(request.app), _account_of(request)
    if store is None or account is None:
        return []
    return [
        LastSeasonOut(
            league=store.tag(copy.league_id) or "",
            name=(last.league.settings.name or "An ESPN league")[:60],
            season=last.season,
            read_at=last.read_at,
        )
        for copy, last in reversed(await asyncio.to_thread(_all, store, account.id))
    ]


def _delete(store: LeagueCopies, account: int, tag: str) -> bool:
    with _making:
        found = store.load(account, {(tag, Kind.LAST_SEASON)})
        last = _read({c.kind: c for c in found}, Kind.LAST_SEASON, LastSeason.model_validate_json)
        return last is not None and store.drop_last_season(account, tag, last.season)


@router.delete("/{league}", status_code=204, responses={404: {"description": "No such copy."}})
@not_counted(ACCOUNT)
async def delete_last_season(
    request: Request, league: Annotated[str, Path(pattern=r"^[0-9a-zA-Z_-]{8,128}$")]
) -> Response:
    """Delete one league's copy, now and for that season."""
    store, account = _store(request.app), _account_of(request)
    deleted = False
    if store is not None and account is not None:
        deleted = await asyncio.to_thread(_delete, store, account.id, league)
        _forget_remembered(request.app, account.id)
    if not deleted:
        raise HTTPException(status_code=404, detail="We keep no such league for this account.")
    return Response(status_code=204)


def _forget_remembered(app: FastAPI, account: int) -> None:
    known = _remembered(app)
    for key in [k for k in list(known) if k[0] == account]:
        known.pop(key, None)


def register(app: FastAPI, holders: AccountDataHolders) -> None:
    """The copies among what an account holds."""

    def count(account: int) -> int:
        store = _store(app)
        rows = set() if store is None else store.rows(account)
        if rows is None:
            raise RuntimeError("the saved league reads can't be asked")
        return sum(kind is Kind.LAST_SEASON for _, kind in rows)

    def forget(account: int) -> int:
        store = _store(app)
        gone = 0 if store is None else store.forget_last_seasons(account)
        _forget_remembered(app, account)  # after the file: see _still_kept's caller
        return gone

    holders.register(
        "espn-last-season",
        "Your ESPN leagues as last season ended, encrypted (kept up to 400 days)",
        count=count,
        forget=forget,
    )
