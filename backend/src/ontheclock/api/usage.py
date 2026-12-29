"""Notes which parts of the app an account used (#1157, :mod:`ontheclock.usage`).

One place for HTTP requests (:class:`CountUse`, after the answer) and one for the live
channels (:func:`watch_channels`). Counting never fails or slows a request: a mark goes
into memory and a task writes it every :data:`WRITE_EVERY_SECONDS`.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import FastAPI
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ontheclock.account_data import AccountDataHolders
from ontheclock.accounts import Account, AccountStore
from ontheclock.api.security import CONNECTOR_SCOPE_KEY, Caller, ConnectorGrant
from ontheclock.config import Settings
from ontheclock.damaged import opened_or_replaced
from ontheclock.usage import telling
from ontheclock.usage.features import PLATFORMS, Feature, features_of
from ontheclock.usage.store import USAGE_FILE, UsageStore

log = logging.getLogger(__name__)

WRITE_EVERY_SECONDS = 600.0
HOLDER = "usage-days"

_warned: set[str] = set()


def _warn(exc: Exception) -> None:
    """Once per kind of fault."""
    if type(exc).__name__ not in _warned:
        _warned.add(type(exc).__name__)
        log.error("use of the app could not be counted (%s)", type(exc).__name__)


def _store(app: Any) -> UsageStore | None:
    store: UsageStore | None = getattr(app.state, "usage", None)
    return store


def counted_account(app: Any, caller: object) -> Account | None:
    """The account to count: not the shared token and not the operator."""
    if not isinstance(caller, Caller) or caller.account is None:
        return None
    settings: Settings = app.state.settings
    return None if caller.account.email in settings.admin_email_set else caller.account


def note_use(app: Any, caller: object, features: Feature) -> None:
    """``caller`` used ``features``, if theirs is counted. Never raises."""
    try:
        store = _store(app)
        account = counted_account(app, caller)
        if store is not None and account is not None:
            store.mark(account.id, features)
    except Exception as exc:  # an extra: the answer goes out all the same
        _warn(exc)


def _note_request(scope: Scope) -> None:
    try:
        app = scope["app"]
        grant = scope.get(CONNECTOR_SCOPE_KEY)
        if isinstance(grant, ConnectorGrant):
            # The connector reading a page is not the person opening it.
            note_use(app, grant.caller, Feature.CLAUDE_CONNECTOR)
            return
        route = getattr(scope.get("route"), "path", None)
        if route is None:
            return
        platform = scope.get("path_params", {}).get("platform")
        features = features_of(scope.get("endpoint"), route, platform)
        if features:
            note_use(app, scope.get("state", {}).get("caller"), features)
    except Exception as exc:
        _warn(exc)


class CountUse:
    """Middleware: a 2xx answer to a counted route marks its caller's day."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def noting(message: Message) -> None:
            if message["type"] == "http.response.start" and 200 <= message["status"] < 300:
                _note_request(scope)
            await send(message)

        await self.app(scope, receive, noting)


def watch_channels(app: FastAPI) -> None:
    """Count the live channels, once they are made: a channel is not a request."""
    for name, features in (
        ("live_channels", Feature.LIVE_DRAFT | PLATFORMS["sleeper"]),
        ("espn_channels", Feature.LIVE_DRAFT | PLATFORMS["espn"]),
        ("yahoo_channels", Feature.LIVE_DRAFT | PLATFORMS["yahoo"]),
        ("practice_channels", Feature.PRACTICE),
    ):

        def watched(caller: Caller, used: Feature = features) -> None:
            note_use(app, caller, used)

        getattr(app.state, name).on_watch = watched


def signed_up(app: Any, email: str, source: str, *, tried: bool = False) -> None:
    """A new account was made by signing in. Off the event loop; never raises."""
    try:
        store = _store(app)
        settings: Settings = app.state.settings
        if store is not None and email not in settings.admin_email_set:
            store.signed_up(source)
            if tried:
                store.try_step("signed_up")
    except Exception as exc:
        _warn(exc)


def _is_owner(app: Any, token: str | None) -> bool:
    """Whether ``token`` is the operator's live sign-in. Reads only: nothing is renewed
    and a wrong token is not held against anyone."""
    accounts: AccountStore | None = app.state.accounts
    session = None if accounts is None or not token else accounts.session_for(token)
    if accounts is None or session is None:
        return False
    account = accounts.account_by_id(session.account_id)
    settings: Settings = app.state.settings
    return account is not None and account.email in settings.admin_email_set


def note_try(app: Any, token: str | None, step: str) -> None:
    """A try-draft answer went out (#1188). ``token``: the sign-in sent with it, looked
    at only to leave the owner out. Never raises."""
    try:
        store = _store(app)
        if store is not None and not _is_owner(app, token):
            store.try_step(step)
    except Exception as exc:  # an extra: the answer goes out all the same
        _warn(exc)


def turned_away(app: Any, reason: str) -> None:
    """A sign-in was refused. Only the three reasons about room and invitations."""
    try:
        store = _store(app)
        if store is not None and reason in ("full", "full_today", "not_invited"):
            store.turned_away(reason)
    except Exception as exc:
        _warn(exc)


def add_holder(app: FastAPI, holders: AccountDataHolders) -> None:
    """Deleting an account drops its days."""
    app.state.usage = None

    def store() -> UsageStore | None:
        held = _store(app)
        beside = app.state.settings.accounts_db
        # A file that can't be opened may hold the account's days.
        if held is None and beside is not None and beside.with_name(USAGE_FILE).exists():
            raise RuntimeError("the usage counts file can't be opened")
        return held

    def count(account_id: int) -> int:
        held = store()
        return 0 if held is None else held.count(account_id)

    def forget(account_id: int) -> int:
        held = store()
        return 0 if held is None else held.forget(account_id)

    holders.register(
        HOLDER,
        "Days you used the app in the last 35 days, and which parts",
        count=count,
        forget=forget,
    )


def _opened(app: FastAPI, settings: Settings) -> UsageStore | None:
    """The store beside the accounts file; off without one, or when it can't be opened."""
    if settings.accounts_db is None:
        return None
    path = settings.accounts_db.with_name(USAGE_FILE)
    return opened_or_replaced(
        lambda: UsageStore(path, counting=settings.usage_counts),
        path,
        "usage counts",
        app.state.data_health,
    )


def _exists(app: FastAPI) -> Callable[[int], bool]:
    accounts: AccountStore = app.state.accounts
    return lambda account_id: accounts.account_by_id(account_id) is not None


@contextlib.asynccontextmanager
async def counting(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """Open the counts while the server runs, write them now and then, and once more at
    shutdown. Entered after the accounts file is open."""
    store = _opened(app, settings)
    if store is None:
        yield
        return
    exists = _exists(app)

    async def write() -> None:
        try:
            if store.due():
                await asyncio.to_thread(store.flush, exists)
        except Exception as exc:  # an extra: the loop goes on
            _warn(exc)

    async def loop() -> None:
        while True:
            await write()  # at once too: rows past their time go at a start
            await asyncio.sleep(WRITE_EVERY_SECONDS)

    app.state.usage = store
    task = asyncio.create_task(loop(), name="usage-writer")
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await write()
        app.state.usage = None
        store.close()


def owners(app: Any) -> list[int]:
    """The operator's account numbers."""
    accounts: AccountStore | None = app.state.accounts
    if accounts is None:
        return []
    admins: frozenset[str] = app.state.settings.admin_email_set
    return [a.id for a in accounts.accounts() if a.email in admins and not a.disabled]


async def _tick(app: FastAPI, store: UsageStore) -> datetime | None:
    accounts: AccountStore = app.state.accounts
    alerts = getattr(app.state, "alerts", None)
    stats = await asyncio.to_thread(accounts.signup_stats)
    return await telling.tick(
        store,
        None if alerts is None else alerts.store,
        None if alerts is None else alerts.sender,
        await asyncio.to_thread(owners, app),
        (stats.accounts, stats.max_accounts),
        datetime.now(UTC),
    )


@contextlib.asynccontextmanager
async def telling_the_owner(app: FastAPI) -> AsyncIterator[None]:
    """The phone message about sign-ups, while the server runs. Entered after phone
    alerts have started; sleeps until something is due."""
    store = _store(app)
    if store is None:
        yield
        return
    wake = asyncio.Event()
    running = asyncio.get_running_loop()
    store.on_signup = lambda: running.call_soon_threadsafe(wake.set)

    async def loop() -> None:
        while True:
            wake.clear()
            try:
                due = await _tick(app, store)
            except Exception as exc:  # an extra: try again later
                _warn(exc)
                due = datetime.now(UTC) + telling.APART
            seconds = None
            if due is not None:
                seconds = max((due - datetime.now(UTC)) / timedelta(seconds=1), 1.0)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(wake.wait(), seconds)

    task = asyncio.create_task(loop(), name="signup-message")
    try:
        yield
    finally:
        store.on_signup = None
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
