"""Putting connected Yahoo accounts into the app (:mod:`ontheclock.yahoo_accounts`).

They need the Yahoo app's id and secret, the accounts file, the data key and a public
address; without them, or with the ``yahoo_leagues`` feature off, every Yahoo League route
answers 404. The file is opened whenever there is an accounts file, so that deleting an
account always clears it, whatever is switched off.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from ontheclock.account_data import AccountDataHolders
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.fair import FairTurns
from ontheclock.adapters.ratelimit import RateLimiter
from ontheclock.adapters.yahoo.season_api import YahooApi
from ontheclock.config import Settings
from ontheclock.damaged import opened_or_replaced
from ontheclock.privacy import OptedOut
from ontheclock.sealing import DataKey
from ontheclock.sessions.espn_players import SleeperPlayerList
from ontheclock.yahoo_accounts import YAHOO_FILE, YahooAccounts, YahooStore

log = logging.getLogger(__name__)

BURST = 15
"""Calls that may go together after a quiet spell: one page's reads."""
MAX_WAIT_SECONDS = 20.0
LET_GO_SECONDS = 60.0
"""How often answers past their time, and people who are gone, are dropped from memory."""


def _transport() -> httpx.AsyncBaseTransport | None:
    """How Yahoo is reached: ``None`` is the network. Tests put a made-up Yahoo here."""
    return None


@asynccontextmanager
async def running(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """The file and, where Yahoo is set up, the accounts, while the server runs."""
    beside = settings.accounts_db
    store: YahooStore | None = None
    if beside is not None:
        path = beside.with_name(YAHOO_FILE)
        key = None if settings.data_key is None else DataKey(settings.data_key.get_secret_value())
        store = opened_or_replaced(
            lambda: YahooStore(path, key), path, "yahoo sign-ins", app.state.data_health
        )
    accounts: YahooAccounts | None = None
    problem = settings.yahoo_problem
    if problem is not None and settings.yahoo_client_id is not None:
        log.warning("connecting Yahoo is off: %s", problem)
    if problem is None and store is not None:
        limiter = RateLimiter(
            settings.yahoo_calls_per_minute, burst=BURST, max_wait_seconds=MAX_WAIT_SECONDS
        )
        accounts = YahooAccounts(
            settings,
            store,
            YahooApi(
                base_url=settings.yahoo_api_url,
                # As for Sleeper: a page that has begun waits longer for its next calls,
                # or the ones it has had were spent for nothing.
                limiter=FairTurns(
                    limiter,
                    max_wait_seconds=MAX_WAIT_SECONDS,
                    finish_wait_seconds=2 * MAX_WAIT_SECONDS,
                ),
                transport=_transport(),
            ),
            lambda: app.state.sleeper_client,
            lambda: _index(app),
            opted_out=OptedOut(settings.profile_exclusions_file, settings.profile_salt_file),
            transport=_transport(),
        )
    app.state.yahoo_store, app.state.yahoo_accounts = store, accounts
    letting_go = None if accounts is None else asyncio.create_task(_let_go(accounts))
    try:
        yield
    finally:
        if letting_go is not None:
            letting_go.cancel()
            await asyncio.gather(letting_go, return_exceptions=True)
        app.state.yahoo_store = app.state.yahoo_accounts = None
        if accounts is not None:
            await accounts.aclose()
        if store is not None:
            await asyncio.to_thread(store.close)


async def _let_go(accounts: YahooAccounts) -> None:
    while True:
        await asyncio.sleep(LET_GO_SECONDS)
        accounts.let_go()


async def _index(app: FastAPI) -> SleeperIndex | None:
    players: SleeperPlayerList = app.state.sleeper_players
    return await players.index()


def add_holder(app: FastAPI, holders: AccountDataHolders) -> None:
    """So deleting an account removes its Yahoo sign-in and all that was read with it."""

    def held() -> YahooStore | None:
        store: YahooStore | None = getattr(app.state, "yahoo_store", None)
        beside = app.state.settings.accounts_db
        # As for imports: a file that can't be opened may hold the account's sign-in.
        if store is None and beside is not None and beside.with_name(YAHOO_FILE).exists():
            raise RuntimeError("the Yahoo sign-ins file can't be opened")
        return store

    def count(account_id: int) -> int:
        store = held()
        return 0 if store is None else int(store.connected(account_id) is not None)

    def forget(account_id: int) -> int:
        accounts: YahooAccounts | None = getattr(app.state, "yahoo_accounts", None)
        if accounts is not None:
            return accounts.forget(account_id)
        store = held()
        return 0 if store is None else store.delete_account(account_id)

    holders.register(
        "yahoo-sign-in",
        "Your connection to Yahoo, encrypted (it can only read your fantasy leagues)",
        count=count,
        forget=forget,
    )
