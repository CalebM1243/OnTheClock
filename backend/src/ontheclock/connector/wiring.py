"""Putting the connector into the app (:func:`add`), and running it (:func:`running`).

``ONTHECLOCK_CONNECTOR`` is ``owner`` (the default) or ``off``. ``owner`` needs Google
sign-in, a public address and at least one admin email; without all three the connector
is off and every one of its addresses answers 404. Off is also the kill switch.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from ontheclock.account_data import AccountDataHolders
from ontheclock.config import Settings
from ontheclock.connector.oauth import ConnectorAuth
from ontheclock.connector.store import CONNECTOR_FILE, ConnectorStore
from ontheclock.damaged import DataHealth, opened_or_replaced
from ontheclock.sealing import DataKey

log = logging.getLogger(__name__)


def why_off(settings: Settings) -> str | None:
    """Why the connector is off with these settings, or ``None`` when it is on."""
    if settings.connector == "off":
        return "ONTHECLOCK_CONNECTOR=off"
    if settings.signin_problem is not None:
        return f"Sign in with Google is not set up ({settings.signin_problem})"
    if not settings.admin_email_set:
        return "no admin email is set (ONTHECLOCK_ADMIN_EMAILS)"
    return None


def _key(settings: Settings) -> DataKey | None:
    return None if settings.data_key is None else DataKey(settings.data_key.get_secret_value())


class _Endpoint:
    """``/mcp``: hands the request to the MCP app (which checks the token itself)."""

    def __init__(self, inner: object) -> None:
        self._inner = inner

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # A copy: the MCP app sets its own ``app`` in the scope, and the middlewares in
        # front of it (which ask the real app) must keep seeing the real one.
        await self._inner(dict(scope), receive, send)  # type: ignore[operator]


def add(app: FastAPI, settings: Settings) -> None:
    """Add the connector's routes if it is on. (Its store opens when the server starts.)"""
    app.state.connector_store = None
    app.state.connector_auth = None
    app.state.connector_mcp = None
    reason = why_off(settings)
    if reason is not None:
        if settings.connector != "off" and settings.google_client_id is not None:
            log.warning("the Claude connector is off: %s", reason)
        return
    from ontheclock.api import connector as routes
    from ontheclock.connector import server  # the `mcp` package loads only when it is on

    auth = ConnectorAuth(settings, None, lambda: app.state.accounts)
    inner = server.build(app, auth)
    app.state.connector_auth = auth
    app.state.connector_mcp = inner
    app.state.connector_limit = routes.new_limit()
    app.include_router(routes.router)
    app.include_router(routes.account_router)
    app.router.routes.append(
        Route("/mcp", _Endpoint(inner), methods=["GET", "POST", "DELETE"], include_in_schema=False)
    )


@asynccontextmanager
async def running(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """Open the connector's file beside the accounts file and run the MCP app, for as
    long as the server runs. (The file is opened even with the connector off: deleting
    an account must still be able to clear what it holds.)"""
    beside = settings.accounts_db
    health: DataHealth = app.state.data_health
    store: ConnectorStore | None = None
    key = _key(settings)
    if beside is not None:
        path = beside.with_name(CONNECTOR_FILE)
        store = opened_or_replaced(lambda: ConnectorStore(path, key), path, "connector", health)
    app.state.connector_store = store
    auth: ConnectorAuth | None = app.state.connector_auth
    if auth is not None:
        # Without a usable file the connector still works, for as long as the server runs.
        auth.store = store or ConnectorStore(None, key)
    inner = app.state.connector_mcp
    try:
        if inner is None:
            yield
        else:
            async with inner.router.lifespan_context(inner):
                yield
    finally:
        app.state.connector_store = None
        if auth is not None:
            auth.store.close()  # the real one, or the memory one it stood on
            auth.store = None
        if store is not None:
            store.close()


def add_holder(app: FastAPI, holders: AccountDataHolders) -> None:
    """What the connector keeps per account (its connections and Sleeper username), so
    deleting an account removes it too."""

    def held() -> ConnectorStore | None:
        store: ConnectorStore | None = getattr(app.state, "connector_store", None)
        beside = app.state.settings.accounts_db
        # As for imports: a file that can't be opened may hold the account's connections.
        if store is None and beside is not None and beside.with_name(CONNECTOR_FILE).exists():
            raise RuntimeError("the connector file can't be opened")
        return store

    def count(account_id: int) -> int:
        store = held()
        return 0 if store is None else store.count(account_id)

    def forget(account_id: int) -> int:
        store = held()
        return 0 if store is None else store.forget(account_id)

    holders.register(
        "claude-connector",
        "Apps connected to your account (Claude), and your saved Sleeper username",
        count=count,
        forget=forget,
    )
