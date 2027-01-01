"""Managing accounts on a running server: ``/api/v1/admin/accounts``.

Only the operator uses these, through ``ontheclock admin accounts ...``, with
``ONTHECLOCK_ADMIN_TOKEN``. The routes exist only when that token is set, are left out
of the API's published schema, and answer every wrong token the same way as the API's
keys (401, then 429 past a few a minute per address). The admin token is not an
account: it can't read drafts, and an account key can't manage accounts.

A new or rotated key is in the response body once and nowhere else: not in a log, not
in the database (which keeps its hash).
"""

from __future__ import annotations

import asyncio
import secrets
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import Field, SecretStr

from ontheclock.account_data import AccountDataHolders
from ontheclock.accounts import (
    Account,
    AccountError,
    AccountNotFoundError,
    AccountStore,
    DeletedNumbers,
    OtherAccountsFileError,
)
from ontheclock.alerts_push.store import PushStore
from ontheclock.api import placed_by_hand
from ontheclock.api.security import Gate, bearer, limit_client, request_address
from ontheclock.domain.models import DomainModel
from ontheclock.imports import ImportStore
from ontheclock.unused_accounts import due_at_once

NamePath = Annotated[
    str, Path(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9][A-Za-z0-9 _.-]*$")
]


def require_admin(request: Request) -> None:
    require_token(request, request.app.state.settings.admin_token)


def require_token(request: Request, *accepted: SecretStr | None) -> None:
    """Lets the request in if it sends one of the ``accepted`` tokens (compared in
    constant time); otherwise 401, or 429 past a few wrong ones a minute per address."""
    sent = (bearer(request) or "").strip().encode()
    matched = False
    for token in accepted:
        expected = token.get_secret_value().encode() if token is not None else b""
        # Every token is compared, so the time taken says nothing about which one.
        if expected and sent and secrets.compare_digest(sent, expected):
            matched = True
    if matched:
        return
    gate: Gate = request.app.state.gate
    address = request_address(request)
    if gate.count_wrong(address):
        raise HTTPException(
            status_code=429, detail="Too many wrong keys; wait a minute.",
            headers={"Retry-After": "60"},
        )  # fmt: skip
    raise HTTPException(
        status_code=401, detail="Missing or wrong admin token.",
        headers={"WWW-Authenticate": "Bearer"},
    )  # fmt: skip


router = APIRouter(
    prefix="/api/v1/admin",
    tags=["admin"],
    include_in_schema=False,
    dependencies=[Depends(require_admin), Depends(limit_client)],
)


class AccountOut(DomainModel):
    name: str
    key_hint: str
    created_at: datetime
    disabled: bool
    last_seen_at: datetime | None

    @classmethod
    def of(cls, account: Account) -> AccountOut:
        return cls(
            name=account.name,
            key_hint=account.key_hint,
            created_at=account.created_at,
            disabled=account.disabled,
            last_seen_at=account.last_seen_at,
        )


class NewKey(DomainModel):
    account: AccountOut
    key: str
    """Shown this once. Give it to the account's owner; the server can't show it again."""


class NewAccount(DomainModel):
    name: str


def _store(request: Request) -> AccountStore:
    store: AccountStore | None = request.app.state.accounts
    if store is None:
        raise HTTPException(
            status_code=409,
            detail="Accounts are not set up on this server: set ONTHECLOCK_ACCOUNTS_DB.",
        )
    return store


Store = Annotated[AccountStore, Depends(_store)]


def _http(exc: AccountError) -> HTTPException:
    return HTTPException(
        status_code=404 if isinstance(exc, AccountNotFoundError) else 409, detail=str(exc)
    )


class DroppedOut(DomainModel):
    emails: int
    google_ids: int
    invites: int
    phones: int = 0
    alerts_restart: bool = False
    """Phone alerts got a new signing key: they are back after the next restart."""


@router.post("/sign-in-data/drop-unreadable", response_model=DroppedOut)
def drop_unreadable(request: Request, store: Store) -> DroppedOut:
    """For a data key lost for good: forget the sealed emails, Google ids and invite-list
    entries this server can't open (security review, PR 160), and the phones that were
    turned on under it (#1297). Counts only."""
    dropped = store.drop_unreadable()
    alerts: PushStore | None = getattr(request.app.state, "alerts_store", None)
    phones = None if alerts is None else alerts.drop_unreadable()
    return DroppedOut(
        emails=dropped.emails,
        google_ids=dropped.google_ids,
        invites=dropped.invites,
        phones=phones or 0,
        alerts_restart=phones is not None,
    )


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(store: Store) -> list[AccountOut]:
    return [AccountOut.of(account) for account in store.accounts()]


@router.post("/accounts", response_model=NewKey, status_code=201)
def create_account(body: NewAccount, store: Store) -> NewKey:
    try:
        account, key = store.create(body.name)
    except AccountError as exc:
        raise _http(exc) from exc
    return NewKey(account=AccountOut.of(account), key=key)


@router.post("/accounts/{name}/rotate", response_model=NewKey)
def rotate_key(name: NamePath, store: Store) -> NewKey:
    try:
        account, key = store.rotate(name)
    except AccountError as exc:
        raise _http(exc) from exc
    return NewKey(account=AccountOut.of(account), key=key)


@router.post("/accounts/{name}/disable", response_model=AccountOut)
def disable_account(name: NamePath, store: Store) -> AccountOut:
    try:
        return AccountOut.of(store.set_disabled(name, True))
    except AccountError as exc:
        raise _http(exc) from exc


@router.post("/accounts/{name}/enable", response_model=AccountOut)
def enable_account(name: NamePath, store: Store) -> AccountOut:
    try:
        return AccountOut.of(store.set_disabled(name, False))
    except AccountError as exc:
        raise _http(exc) from exc


@router.delete("/accounts/{name}", status_code=204)
async def delete_account(name: NamePath, store: Store, request: Request) -> Response:
    """The account, its sessions and what other parts of the server keep for it
    (:mod:`ontheclock.account_data`). If any of those fails, the account is kept (503),
    so the delete can be run again. On the event loop, like every other user of the
    live ESPN feeds (a holder ends them); the accounts file in a worker thread."""
    try:
        account = await asyncio.to_thread(store.get, name)
    except AccountError as exc:
        raise _http(exc) from exc
    holders: AccountDataHolders | None = getattr(request.app.state, "account_data", None)
    if holders is not None and holders.forget(account.id).failed:
        raise HTTPException(
            status_code=503,
            detail="Some of the account's data couldn't be deleted; the account was kept. "
            "Run the delete again.",
        )
    try:
        await asyncio.to_thread(store.delete, name)
    except AccountError as exc:
        raise _http(exc) from exc
    if holders is not None:  # what a request let in just before stored meanwhile
        holders.forget(account.id)
    return Response(status_code=204)


MAX_DELETED_LISTED = 100_000
"""More numbers than any accounts file here can have given out."""


class DeletedList(DomainModel):
    """The numbers of the deleted accounts, to save before a copy of the disk is put
    back and to send again afterwards (``docs/DEPLOY.md``, "Putting a copy back")."""

    file_id: str = Field(min_length=1, max_length=64)
    issued: int = Field(ge=0, le=MAX_DELETED_LISTED)
    saved_at: datetime
    numbers: list[int] = Field(max_length=MAX_DELETED_LISTED)


class RepeatDeletions(DeletedList):
    apply: bool = False
    """False: only say which accounts would be deleted."""
    expect: list[int] | None = Field(default=None, max_length=MAX_DELETED_LISTED)
    """With ``apply``: the accounts the call without it answered. Deleted only if they
    are still exactly the accounts that are back."""


class RepeatedOut(DomainModel):
    applied: bool
    restored: list[int]
    """Accounts on the list that this copy of the disk brought back."""
    deleted: list[int]
    kept: list[int]
    """Accounts whose data couldn't all be deleted: send the list again."""
    most: int
    """More accounts back than this, and ``apply`` is refused."""


CLOCK_SLACK = timedelta(minutes=5)
"""How far ahead of this server's clock a list's time may be (two clocks differ)."""


@router.get("/deleted-accounts", response_model=DeletedList)
async def deleted_accounts(store: Store) -> DeletedList:
    saved = await asyncio.to_thread(store.deleted_numbers)
    return DeletedList(
        file_id=saved.file_id, issued=saved.issued, saved_at=saved.saved_at, numbers=saved.numbers
    )


@router.post("/deleted-accounts/repeat", response_model=RepeatedOut)
async def repeat_deletions(body: RepeatDeletions, store: Store, request: Request) -> RepeatedOut:
    """After a copy of the disk was put back: delete again the accounts that were
    deleted between that copy and the list's time, each as a person deleting their own
    account does (their sessions, invite and everything kept for them). An account made
    after the list was saved is never touched, and a list from another accounts file
    is refused (409). With ``apply`` false nothing is deleted. Either way new accounts
    are numbered above the list's highest number from now on.

    Three stops, since the server can't check the list itself: a list dated in the
    future is refused (the "made before the list" guard would protect nobody); ``apply``
    must name in ``expect`` the accounts the call without it answered, and is refused
    when they are no longer exactly the ones that are back; and it is refused when more
    came back than the share of all accounts that the unused-accounts check would remove
    at once (:func:`ontheclock.unused_accounts.due_at_once`)."""
    if body.saved_at.tzinfo is None:
        raise HTTPException(status_code=422, detail="savedAt needs a time zone.")
    if body.saved_at > store.now() + CLOCK_SLACK:
        raise HTTPException(status_code=422, detail="savedAt is in the future.")
    if body.apply and body.expect is None:
        raise HTTPException(
            status_code=422, detail="Send the accounts the first call answered as expect."
        )
    saved = DeletedNumbers(
        file_id=body.file_id, issued=body.issued, saved_at=body.saved_at, numbers=body.numbers
    )
    try:
        restored = await asyncio.to_thread(store.restored_before, saved)
    except OtherAccountsFileError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    most = due_at_once(await asyncio.to_thread(len, store))
    if not body.apply:
        return RepeatedOut(applied=False, restored=restored, deleted=[], kept=[], most=most)
    if sorted(set(body.expect or [])) != restored:
        raise HTTPException(
            status_code=409,
            detail=f"The accounts that are back changed since they were shown (now "
            f"{restored}); nothing was deleted. Look again without apply.",
        )
    if len(restored) > most:
        raise HTTPException(
            status_code=409,
            detail=f"{len(restored)} accounts are back, more than the {most} that may be "
            "deleted at once; nothing was deleted. Delete them one by one if that is right.",
        )
    holders: AccountDataHolders | None = getattr(request.app.state, "account_data", None)
    deleted: list[int] = []
    kept: list[int] = []
    for number in restored:
        if holders is not None and holders.forget(number).failed:
            kept.append(number)
            continue
        try:
            await asyncio.to_thread(store.delete_own, number)
        except AccountNotFoundError:
            continue
        if holders is not None:  # what a request let in just before stored meanwhile
            holders.forget(number)
        deleted.append(number)
    return RepeatedOut(applied=True, restored=restored, deleted=deleted, kept=kept, most=most)


def _imports(request: Request) -> ImportStore:
    imports: ImportStore | None = request.app.state.imports
    if imports is None:
        raise HTTPException(
            status_code=409,
            detail="Imported drafts are kept only with accounts: set ONTHECLOCK_ACCOUNTS_DB.",
        )
    return imports


def _closed() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail="Imported drafts are open only for deletion: ONTHECLOCK_DATA_KEY or "
        "ONTHECLOCK_IMPORT_SALT is missing or can't open them (see the server log).",
    )


Imports = Annotated[ImportStore, Depends(_imports)]


@router.get("/imports")
def export_imports(imports: Imports) -> Response:
    """Every imported draft once, as corpus lines (JSON Lines), without names or ids."""
    if not imports.readable:
        raise _closed()
    # Sent draft by draft: unpacked, they are many times what the store holds.
    lines = (draft.model_dump_json() + "\n" for draft in imports.export())
    return StreamingResponse(lines, media_type="application/x-ndjson")


class ImportedLeagueQuery(DomainModel):
    platform: Literal["espn"]
    league_id: str = Field(pattern=r"^\d{1,12}$")


class DeletedDrafts(DomainModel):
    league: str
    deleted: int


@router.post("/imports/delete", response_model=DeletedDrafts)
def delete_imported_league(body: ImportedLeagueQuery, imports: Imports) -> DeletedDrafts:
    """Forget a league's imported drafts for every account (a league member asked).
    Takes the platform's league id, which the server never stores: it is hashed the way
    the store hashes it and the matching drafts are deleted."""
    if not imports.can_hash:
        raise _closed()
    league = imports.league_of(body.platform, body.league_id)
    return DeletedDrafts(league=league, deleted=imports.delete_league(league))


INCLUDE = placed_by_hand
