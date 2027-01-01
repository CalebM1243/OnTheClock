"""A person's own account: what is kept about it, and deleting it.

``GET /api/v1/account`` shows everything the server keeps for the caller's account;
``DELETE /api/v1/account`` deletes all of it, with no operator involved (the privacy
notice and the Chrome Web Store's user-data rules promise both). The dashboard's
account page (``/app/account/``) is the way in; the extension's settings page links to
it.

Deleting removes, in this order:

1. what other parts of the server keep for the account
   (:class:`~ontheclock.account_data.AccountDataHolders`). If any of them fails, the
   answer is 503 and **the account is kept**, so the person can sign in and try again;
2. the account itself, its sessions and its email's invite-list entry, in one
   transaction (:meth:`AccountStore.delete_own`). ESPN drafts it was following end in
   step 1 (their boards are dropped); live channels it had open notice on their next
   tick (the key no longer works) and close;
3. step 1 once more, for anything a request already let in before the delete managed
   to store in between (such as the extension's ESPN league read).

The body must name the account (``{"confirm": "<account name>"}``), so a stray or
replayed request can't delete one by accident. A browser sends its session cookie
along, so a request that changes something must come from this server's own pages
(:func:`~ontheclock.api.security.cookie_session` refuses the rest with 403).

The routes run on the event loop, as every other user of the live ESPN feeds does:
the holders touch asyncio objects (ending a feed sets its event) and are quick, in
memory. Only the accounts file is read and written in a worker thread.

Only an account can be deleted: the operator's shared token, or a local server without
keys, has no account (409).
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import Field

from ontheclock.account_data import AccountDataHolders
from ontheclock.accounts import (
    GOOGLE_KEY_HINT,
    Account,
    AccountNotFoundError,
    AccountStore,
    DeletedAccount,
)
from ontheclock.api import placed_by_hand
from ontheclock.api.listed import listed_players
from ontheclock.api.security import Caller, bearer, cookie_session, limit_client, require_token
from ontheclock.domain.models import DomainModel
from ontheclock.draft_readings import DraftReadings, Pace, Platform
from ontheclock.features import YAHOO_LEAGUES, feature_on
from ontheclock.imports import ImportStore
from ontheclock.saved_league import LeagueChoice, SavedLeagues
from ontheclock.signin import SESSION_COOKIE
from ontheclock.usage.features import ACCOUNT, not_counted
from ontheclock.yahoo_accounts import YahooAccounts

router = APIRouter(
    prefix="/api/v1",
    tags=["account"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class SessionOut(DomainModel):
    id: int
    """The sign-in's number, which ``POST /auth/signout-one`` takes. Not a secret: it
    ends nothing without a sign-in of the same account."""
    current: bool
    """Whether this request was made with it."""
    last_used_at: datetime
    """When it was last used, written at most once an hour; its sign-in until then."""
    kind: str
    """``web`` (a browser) or ``extension``."""
    created_at: datetime
    expires_at: datetime


class KeptOut(DomainModel):
    what: str
    """In words, for the account page."""
    count: int
    """Items kept; -1 if the server couldn't count them just now."""


class AccountDataOut(DomainModel):
    name: str
    sign_in: Literal["google", "key"]
    email: str | None
    created_at: datetime
    last_seen_at: datetime | None
    sessions: list[SessionOut]
    kept: list[KeptOut]
    """What other parts of the server keep for the account (each kind, even when 0)."""


class DeleteRequest(DomainModel):
    confirm: Annotated[str, Field(min_length=1, max_length=64)]
    """The account's name, as the account page shows it."""


class DeletedOut(DomainModel):
    sessions_ended: int
    invite_removed: bool
    removed: list[KeptOut]
    """What other parts of the server dropped (only kinds that held something)."""


def _holders(request: Request) -> AccountDataHolders:
    holders: AccountDataHolders | None = getattr(request.app.state, "account_data", None)
    return holders if holders is not None else AccountDataHolders()


async def _own_account(request: Request) -> tuple[AccountStore, Account]:
    caller: Caller = request.state.caller
    store: AccountStore | None = request.app.state.accounts
    if caller.account is None or store is None:
        raise HTTPException(
            status_code=409,
            detail="This key isn't an account, so there is no account to show or delete.",
        )
    account = await asyncio.to_thread(store.account_by_id, caller.account.id)
    if account is None:
        raise HTTPException(status_code=404, detail="That account no longer exists.")
    return store, account


@router.get("/account", response_model=AccountDataOut)
@not_counted(ACCOUNT)
async def account_data(request: Request) -> AccountDataOut:
    """Everything the server keeps for the caller's account."""
    store, account = await _own_account(request)
    holders = _holders(request)
    sessions = await asyncio.to_thread(store.sessions_of, account.id)
    token = bearer(request) or cookie_session(request)
    this = await asyncio.to_thread(store.session_for, token) if token else None
    return AccountDataOut(
        name=account.name,
        sign_in="google" if account.key_hint == GOOGLE_KEY_HINT else "key",
        email=account.email,
        created_at=account.created_at,
        last_seen_at=account.last_seen_at,
        sessions=[
            SessionOut(
                id=s.id,
                current=this is not None and s.id == this.id,
                last_used_at=s.renewed_at,
                kind=s.kind,
                created_at=s.created_at,
                expires_at=s.expires_at,
            )
            for s in sessions
        ],
        kept=[
            KeptOut(what=holders.label(name), count=count)
            for name, count in holders.counts(account.id).items()
        ],
    )


DOWNLOADS_AN_HOUR = 3


def _download_room(request: Request, account_id: int) -> None:
    """At most :data:`DOWNLOADS_AN_HOUR` downloads an hour for one person."""
    state = request.app.state
    made: dict[int, list[float]] | None = getattr(state, "data_downloads", None)
    if made is None:
        made = state.data_downloads = {}
    now = time.monotonic()
    for old in [a for a, times in made.items() if now - times[-1] >= 3600.0]:
        del made[old]
    times = [at for at in made.get(account_id, []) if now - at < 3600.0]
    if len(times) >= DOWNLOADS_AN_HOUR:
        raise HTTPException(
            status_code=429,
            detail="You've downloaded your data three times this hour. Try again later.",
            headers={"Retry-After": str(int(3600.0 - (now - times[0])) + 1)},
        )
    made[account_id] = [*times, now]


@router.get("/account/data")
@not_counted(ACCOUNT)
async def download_data(request: Request) -> Response:
    """Everything kept under the caller's account, as a file a person can read
    (:mod:`ontheclock.account_export`)."""
    # Here and not at the top: it reads through the pages' own modules, which import this one.
    from ontheclock import account_export

    store, account = await _own_account(request)
    _download_room(request, account.id)
    holders = _holders(request)
    sessions = await asyncio.to_thread(store.sessions_of, account.id)
    names = listed_players(request.app)
    kept = []
    for name in holders.names:
        asked = (request.app, holders, name, account.id, names)
        if name in account_export.ON_THE_LOOP:  # in memory, and changed only there
            kept.append(account_export.kept_for(*asked))
        else:  # a file: off the event loop, holder by holder
            kept.append(await asyncio.to_thread(account_export.kept_for, *asked))
    body = {
        "madeAt": datetime.now(UTC).isoformat(timespec="seconds"),
        "account": {
            "name": account.name,
            "signIn": "google" if account.key_hint == GOOGLE_KEY_HINT else "key",
            "email": account.email,
            "createdAt": account.created_at.isoformat(),
            "lastSeenAt": None
            if account.last_seen_at is None
            else account.last_seen_at.isoformat(),
            "signIns": [
                {
                    "kind": s.kind,
                    "createdAt": s.created_at.isoformat(),
                    "expiresAt": s.expires_at.isoformat(),
                }
                for s in sessions
            ],
        },
        "kept": kept,
    }
    return Response(
        json.dumps(body, indent=2, ensure_ascii=False, default=str),
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="handcuff-my-data.json"',
            "Cache-Control": "no-store",
        },
    )


def _kept_for_now() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail="Some of your data couldn't be deleted just now, so your account was "
        "kept. Try again in a minute.",
        headers={"Retry-After": "60"},
    )


def _delete_own(
    store: AccountStore, imports: ImportStore | None, account_id: int
) -> DeletedAccount:
    """Delete the account. A delete needs a little room too: on a full disk, the space kept
    beside the imported drafts for deleting is given back and it is run once more."""
    try:
        return store.delete_own(account_id)
    except sqlite3.OperationalError as exc:
        if "full" in str(exc).lower() and imports is not None and imports.release_reserve():
            return store.delete_own(account_id)
        raise


@router.delete("/account", response_model=DeletedOut)
@not_counted(ACCOUNT)
async def delete_account(request: Request, body: DeleteRequest, response: Response) -> DeletedOut:
    """Delete the caller's account and everything kept for it. Can't be undone."""
    store, account = await _own_account(request)
    if body.confirm.strip().casefold() != account.name.casefold():
        raise HTTPException(status_code=422, detail="Type the account's name exactly to confirm.")
    holders = _holders(request)
    forgotten = holders.forget(account.id)
    if forgotten.failed:
        raise _kept_for_now()
    try:
        deleted = await asyncio.to_thread(
            _delete_own, store, getattr(request.app.state, "imports", None), account.id
        )
    except AccountNotFoundError as exc:
        raise HTTPException(status_code=404, detail="That account no longer exists.") from exc
    except sqlite3.Error as exc:
        raise _kept_for_now() from exc
    # A request let in just before the delete may have stored something since step 1.
    for name, count in holders.forget(account.id).counts.items():
        forgotten.counts[name] = forgotten.counts.get(name, 0) + count
    # A browser that signed in loses its (now dead) cookie too.
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return DeletedOut(
        sessions_ended=deleted.sessions,
        invite_removed=deleted.invite_removed,
        removed=[
            KeptOut(what=holders.label(name), count=count)
            for name, count in forgotten.counts.items()
        ],
    )


class SavedLeagueOut(DomainModel):
    platform: Literal["sleeper", "espn", "yahoo"] | None = None
    league_id: str | None = None
    username: str | None = None


async def _keeps_yahoo(request: Request, account_id: int) -> bool:
    """A Yahoo league is kept and given out only while the ``yahoo_leagues`` feature is on
    for the caller and their account is connected to Yahoo."""
    accounts: YahooAccounts | None = getattr(request.app.state, "yahoo_accounts", None)
    if accounts is None or not feature_on(request, YAHOO_LEAGUES):
        return False
    return await asyncio.to_thread(accounts.connected_at, account_id) is not None


@router.get("/account/league", response_model=SavedLeagueOut)
@not_counted(ACCOUNT)
async def saved_league(request: Request, response: Response) -> SavedLeagueOut:
    """The league this account follows, as last chosen on any of its devices."""
    store, account = await _own_account(request)
    response.headers["Cache-Control"] = "no-store"
    choice = await asyncio.to_thread(SavedLeagues(store).get, account.id)
    if choice is None or (
        choice.platform == "yahoo" and not await _keeps_yahoo(request, account.id)
    ):
        return SavedLeagueOut()
    return SavedLeagueOut(**choice.model_dump())


@router.put("/account/league", status_code=204)
@not_counted(ACCOUNT)
async def save_league(request: Request, choice: LeagueChoice) -> None:
    """Keep the league chosen on this device, for the account's other devices."""
    store, account = await _own_account(request)
    leagues = SavedLeagues(store)
    not_connected = HTTPException(status_code=409, detail="Yahoo isn't connected for this account.")
    # A device that still remembers a Yahoo league must not bring it back after Disconnect.
    if choice.platform == "yahoo" and not await _keeps_yahoo(request, account.id):
        raise not_connected
    await asyncio.to_thread(leagues.save, account.id, choice)
    # Disconnected while it was being saved: the league goes with the connection.
    if choice.platform == "yahoo" and not await _keeps_yahoo(request, account.id):
        await asyncio.to_thread(leagues.forget_platform, account.id, "yahoo")
        raise not_connected


def note_draft_reading(
    request: Request,
    background: BackgroundTasks,
    platform: Platform,
    draft_id: str,
    picks: int,
    *,
    complete: bool,
) -> None:
    """Keep that this account's browser read a draft room (issue #1358), after the answer
    has gone out and off the event loop: picks never wait for it, or fail with it."""
    caller = getattr(request.state, "caller", None)
    store: AccountStore | None = getattr(request.app.state, "accounts", None)
    if not isinstance(caller, Caller) or caller.account is None or store is None:
        return
    pace: Pace | None = getattr(request.app.state, "draft_reading_pace", None)
    if pace is None:
        pace = request.app.state.draft_reading_pace = Pace()
    if pace.due(caller.account.id, platform, draft_id, complete=complete):
        background.add_task(DraftReadings(store).save, caller.account.id, platform, picks)


class DraftReadingOut(DomainModel):
    at: datetime
    picks: int


class DraftReadingsOut(DomainModel):
    espn: DraftReadingOut | None = None
    sleeper: DraftReadingOut | None = None


@router.get("/account/draft-reading", response_model=DraftReadingsOut)
@not_counted(ACCOUNT)
async def draft_reading(request: Request, response: Response) -> DraftReadingsOut:
    """When this account's browser last read a draft room on each platform."""
    store, account = await _own_account(request)
    response.headers["Cache-Control"] = "no-store"
    found = await asyncio.to_thread(DraftReadings(store).get, account.id)
    out = {name: DraftReadingOut(at=at, picks=picks) for name, (at, picks) in found.items()}
    return DraftReadingsOut.model_validate(out)


INCLUDE = placed_by_hand
