"""The Yahoo accounts people connected, for the season pages of a Yahoo league.

A person connects Yahoo with Yahoo's own sign-in (OAuth, authorization code, this server
as a confidential client). What the server gets is permission to **read** their fantasy
leagues. The password never comes near it.

* **What is stored**: one refresh token per account, sealed with the data key and bound to
  that account, in ``yahoo.sqlite3`` beside the accounts file, with the day it was
  connected. Without a data key nothing can be connected.
* **What is only in memory**: access tokens (an hour each) and what was read of the
  leagues (minutes; :mod:`ontheclock.adapters.yahoo.season_client`).
* **How it ends**: Disconnect and account deletion both call :meth:`YahooAccounts.forget`,
  which removes the row (its bytes too), the access token, the answers kept and any
  sign-in under way. A person can also take the permission back at Yahoo: the next read is
  then refused and the row is removed. Yahoo documents no address for an app to hand a
  token back, so Disconnect can't tell Yahoo; the page says where to do that.

The sign-in's guards are those of :mod:`ontheclock.signin`: a one-use ``state`` that lasts
ten minutes, tied to the account that asked and, by a cookie, to its browser; PKCE; and a
return address built from the server's own setting, never from the request.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import secrets
import sqlite3
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlencode

import httpx

from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.yahoo.season_api import (
    YahooApi,
    YahooSignedOutError,
    YahooUnavailableError,
)
from ontheclock.adapters.yahoo.season_client import Index, Kept, Shelf, YahooLeagueClient
from ontheclock.config import Settings
from ontheclock.damaged import verify
from ontheclock.sealing import DataKey, SealError
from ontheclock.signin import pkce_challenge
from ontheclock.sqlite_erase import erase_deleted, erase_earlier

log = logging.getLogger(__name__)

YAHOO_FILE = "yahoo.sqlite3"
CALLBACK_PATH = "/auth/yahoo/callback"
FLOW_COOKIE = "__Host-otc_yahoo"
FLOW_SECONDS = 600.0
SCOPE = "fspt-r"
"""Yahoo's name for reading fantasy sports, and nothing else."""
MAX_PENDING = 500
MAX_TOKEN_LENGTH = 8192
TOKEN_TIMEOUT_SECONDS = 10.0
EARLY_SECONDS = 120.0
"""An access token this near its end is replaced before it is used."""
IDLE_SECONDS = 1800.0
"""An account nobody has used a Yahoo page of for this long has its answers dropped."""
MAX_ACCOUNTS_HELD = 200

_SCHEMA = """
CREATE TABLE IF NOT EXISTS yahoo (
    account INTEGER PRIMARY KEY,
    sealed TEXT NOT NULL,
    connected REAL NOT NULL
);
"""


class YahooSignInError(Exception):
    """A connection that can't go on. ``code`` is what the account page is told."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class YahooStore:
    """The refresh tokens, sealed. Safe to call from any thread."""

    def __init__(self, path: Path | None, key: DataKey | None) -> None:
        """Without a key nothing is kept or read; an account can still be cleared."""
        self._key = key
        self._lock = threading.Lock()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(
            ":memory:" if path is None else str(path),
            check_same_thread=False,
            isolation_level=None,
        )
        try:
            self._db.execute("PRAGMA busy_timeout=2000")
            verify(self._db)
            erase_deleted(self._db)
            self._db.executescript(_SCHEMA)
            erase_earlier(self._db)
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _seal(self, account: int, token: str) -> str:
        if self._key is None:
            raise ValueError("a Yahoo sign-in is only kept encrypted, and there is no key")
        return self._key.seal(token, self._context(account))

    @staticmethod
    def _context(account: int) -> str:
        return f"yahoo refresh token:{account}"

    def connect(self, account: int, token: str, now: float) -> None:
        sealed = self._seal(account, token)
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO yahoo (account, sealed, connected) VALUES (?, ?, ?)",
                (account, sealed, now),
            )

    def replace(self, account: int, token: str, *, instead_of: str) -> bool:
        """Put a newer token in place of ``instead_of``. ``False``, and nothing written,
        when that is no longer the one kept: the account disconnected or connected again."""
        sealed = self._seal(account, token)
        with self._lock:
            if self._token(account) != instead_of:
                return False
            self._db.execute("UPDATE yahoo SET sealed = ? WHERE account = ?", (sealed, account))
            return True

    def drop(self, account: int, token: str) -> None:
        """Remove a sign-in, unless another one has taken its place."""
        with self._lock:
            if self._token(account) == token:
                self._db.execute("DELETE FROM yahoo WHERE account = ?", (account,))

    def token(self, account: int) -> str | None:
        with self._lock:
            return self._token(account)

    def _token(self, account: int) -> str | None:
        """With the lock held."""
        row = self._db.execute("SELECT sealed FROM yahoo WHERE account = ?", (account,)).fetchone()
        if row is None or self._key is None:
            return None
        try:
            return self._key.open(row[0], self._context(account))
        except SealError:
            log.warning("a Yahoo sign-in can't be opened with this data key")
            return None

    def connected(self, account: int) -> float | None:
        with self._lock:
            row = self._db.execute(
                "SELECT connected FROM yahoo WHERE account = ?", (account,)
            ).fetchone()
        return None if row is None else float(row[0])

    def delete_account(self, account: int) -> int:
        with self._lock:
            return self._db.execute("DELETE FROM yahoo WHERE account = ?", (account,)).rowcount


class Finished(NamedTuple):
    """A sign-in that worked: whose, and the page it was started from."""

    account: int
    back: str


@dataclass(frozen=True)
class _Flow:
    account: int
    verifier: str
    binding: str
    """SHA-256 of the browser's cookie."""
    started: float
    back: str
    """The page a yes leads back to: a word of ours, never an address."""


@dataclass
class Person:
    """What is held in memory for one connected account."""

    client: YahooLeagueClient
    points: YahooLeagueClient
    """The same leagues, matchups without lineups."""
    used: float
    left_out: set[str] = field(default_factory=set)
    """The marks of managers seen in these leagues who asked not to be profiled, or of
    whom that can't be told now. Never shown in a scouting report."""
    services: dict[str, Any] = field(default_factory=dict)
    """The season pages' services for this person (:mod:`ontheclock.api.yahoo_season`):
    they keep worked-out answers, so nobody else may share them."""


@dataclass
class _Access:
    token: str
    until: float


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class YahooAccounts:
    def __init__(
        self,
        settings: Settings,
        store: YahooStore,
        api: YahooApi,
        sleeper: Callable[[], SleeperClient],
        index: Index,
        *,
        opted_out: Callable[[str], bool],
        transport: httpx.AsyncBaseTransport | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        if settings.yahoo_problem is not None or settings.yahoo_client_secret is None:
            raise ValueError(f"Yahoo is not set up: {settings.yahoo_problem}")
        self._client_id = settings.yahoo_client_id or ""
        self._secret = settings.yahoo_client_secret
        self._redirect = f"{settings.public_origin}{CALLBACK_PATH}"
        self._login = settings.yahoo_login_url.rstrip("/")
        self._store = store
        self._api = api
        self._sleeper = sleeper
        self._index = index
        self._opted_out = opted_out
        self._transport = transport
        self._monotonic = monotonic
        self._wall_clock = wall_clock
        self._flows: OrderedDict[str, _Flow] = OrderedDict()
        self._access: dict[int, _Access] = {}
        self._renewing: dict[int, asyncio.Lock] = {}
        self._shelf = Shelf()
        self._connection: dict[int, object] = {}
        """Something new each time an account connects or disconnects: a token asked for
        before that is not held after it."""
        self._people: OrderedDict[int, Person] = OrderedDict()
        # An account is deleted from another thread than the one that reads.
        self._guard = threading.RLock()
        # New at every start: a manager's mark can't be matched with anything outside.
        self._salt = secrets.token_bytes(32)

    async def aclose(self) -> None:
        self._people.clear()
        self._access.clear()
        await self._api.aclose()

    # ---------------------------------------------------------------- connecting

    def start(self, account: int, back: str = "account") -> tuple[str, str]:
        """Yahoo's address to send the person to, and the value of the flow cookie."""
        now = self._monotonic()
        state, binding = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        with self._guard:
            while self._flows and now - next(iter(self._flows.values())).started >= FLOW_SECONDS:
                self._flows.popitem(last=False)
            self._drop_flows(account)  # one at a time per person
            self._flows[state] = _Flow(account, verifier, _digest(binding), now, back)
            while len(self._flows) > MAX_PENDING:
                self._flows.popitem(last=False)
        query = {
            "client_id": self._client_id,
            "redirect_uri": self._redirect,
            "response_type": "code",
            "scope": SCOPE,
            "state": state,
            "code_challenge": pkce_challenge(verifier),
            "code_challenge_method": "S256",
        }
        return f"{self._login}/oauth2/request_auth?{urlencode(query)}", binding

    def _drop_flows(self, account: int) -> None:
        for state in [s for s, flow in self._flows.items() if flow.account == account]:
            del self._flows[state]

    def stop_connecting(self, account: int | None, binding: str | None) -> None:
        """Someone signed out: end the sign-in under way for ``account``, and the one this
        browser's cookie belongs to (with an access key a sign-out names no account)."""
        with self._guard:
            if account is not None:
                self._drop_flows(account)
            if binding is not None:
                marked = _digest(binding)
                for state in [s for s, flow in self._flows.items() if flow.binding == marked]:
                    del self._flows[state]

    async def finish(
        self,
        state: str | None,
        binding: str | None,
        code: str | None,
        *,
        refused: bool,
        signed_in: int | None = None,
    ) -> Finished:
        """Yahoo sent the browser back: keep the sign-in.
        ``signed_in``: the account the browser is signed in to now, if any."""
        flow = self._flows.pop(state, None) if state else None
        if flow is None or self._monotonic() - flow.started >= FLOW_SECONDS:
            raise YahooSignInError("expired")
        if binding is None or not secrets.compare_digest(_digest(binding), flow.binding):
            raise YahooSignInError("expired")
        if signed_in is not None and signed_in != flow.account:
            raise YahooSignInError("expired")  # someone else has signed in on this browser
        if refused:
            raise YahooSignInError("cancelled")
        if not code or len(code) > 2048:
            raise YahooSignInError("failed")
        form = {"grant_type": "authorization_code", "code": code, "code_verifier": flow.verifier}
        try:
            answer = await self._ask_for_token(form)
        except (YahooSignedOutError, YahooUnavailableError):
            raise YahooSignInError("failed") from None
        refresh = answer.get("refresh_token")
        if not isinstance(refresh, str) or not 0 < len(refresh) <= MAX_TOKEN_LENGTH:
            raise YahooSignInError("failed")
        self._forget_held(flow.account)  # another Yahoo account's leagues, perhaps
        await asyncio.to_thread(
            self._store.connect, flow.account, refresh, float(self._wall_clock())
        )
        self._hold(flow.account, answer)
        return Finished(flow.account, flow.back)

    # -------------------------------------------------------------------- tokens

    async def _ask_for_token(self, form: dict[str, str]) -> dict[str, Any]:
        """Yahoo's token answer. The errors say nothing of what was sent or received."""
        try:
            async with httpx.AsyncClient(
                timeout=TOKEN_TIMEOUT_SECONDS, transport=self._transport, follow_redirects=False
            ) as http:
                answer = await http.post(
                    f"{self._login}/oauth2/get_token",
                    data={**form, "redirect_uri": self._redirect},
                    auth=(self._client_id, self._secret.get_secret_value()),
                )
        except httpx.HTTPError as exc:
            raise YahooUnavailableError(
                f"Yahoo's sign-in could not be reached ({type(exc).__name__})"
            ) from None
        body: Any = None
        with suppress(ValueError):
            body = answer.json()
        if answer.status_code != 200 or not isinstance(body, dict):
            error = body.get("error") if isinstance(body, dict) else None
            if error == "invalid_grant":  # taken back, or used up
                raise YahooSignedOutError("Yahoo no longer accepts this sign-in")
            log.warning("Yahoo's sign-in answered HTTP %d", answer.status_code)
            raise YahooUnavailableError("Yahoo's sign-in did not answer as expected")
        token = body.get("access_token")
        if not isinstance(token, str) or not 0 < len(token) <= MAX_TOKEN_LENGTH:
            raise YahooUnavailableError("Yahoo's sign-in sent no token")
        return body

    def _hold(self, account: int, answer: dict[str, Any]) -> str:
        lasts = answer.get("expires_in")
        seconds = float(lasts) if isinstance(lasts, int | float) and 0 < lasts <= 86400 else 3600.0
        held = _Access(answer["access_token"], self._monotonic() + seconds - EARLY_SECONDS)
        self._access[account] = held
        return held.token

    async def _token(self, account: int, again: bool) -> str:
        """The account's access token. ``again``: the one it had was refused."""
        refused = self._access.get(account) if again else None
        lock = self._renewing.setdefault(account, asyncio.Lock())
        async with lock:
            held = self._access.get(account)
            if held is not None and held is not refused and self._monotonic() < held.until:
                return held.token
            connection = self._connection.get(account)
            kept = await asyncio.to_thread(self._store.token, account)
            if kept is None:
                raise YahooSignedOutError("Yahoo is not connected")
            try:
                answer = await self._ask_for_token(
                    {"grant_type": "refresh_token", "refresh_token": kept}
                )
            except YahooSignedOutError:
                await asyncio.to_thread(self._store.drop, account, kept)
                raise
            newer = answer.get("refresh_token")
            if not isinstance(newer, str) or not 0 < len(newer) <= MAX_TOKEN_LENGTH:
                newer = kept
            # Written even when unchanged: it says whether the account is still connected.
            done = await asyncio.to_thread(self._store.replace, account, newer, instead_of=kept)
            if done and self._connection.get(account) is connection:
                return self._hold(account, answer)
        if await asyncio.to_thread(self._store.connected, account) is None:
            raise YahooSignedOutError("Yahoo was disconnected")
        raise YahooUnavailableError("Yahoo was connected again meanwhile")

    # -------------------------------------------------------------------- people

    def _mark(self, account: int, guid: str) -> str:
        """A manager as something only this process, for this account, can match."""
        return hmac.new(self._salt, f"{account}:{guid}".encode(), hashlib.sha256).hexdigest()[:24]

    def person(self, account: int) -> Person:
        """What is held for ``account``, made on first use."""
        with self._guard:
            return self._person(account)

    def _person(self, account: int) -> Person:
        now = self._monotonic()
        self.let_go()
        found = self._people.pop(account, None)
        if found is None:
            left_out: set[str] = set()

            def mark(guid: str) -> str:
                # The one moment the account id is here to be looked up in the list. What is
                # kept is marked again when it is read (season.owner_of): the mark of a mark.
                made = self._mark(account, guid)
                out = guid in left_out or self._opted_out(guid)
                (left_out.add if out else left_out.discard)(made)
                return made

            kept = Kept(
                self._api,
                lambda again: self._token(account, again),
                self._index,
                mark,
                shelf=self._shelf,
                monotonic=self._monotonic,
            )
            sleeper = self._sleeper()
            found = Person(
                YahooLeagueClient(sleeper, kept),
                YahooLeagueClient(sleeper, kept, points_only=True),
                now,
                left_out,
            )
        found.used = now
        self._people[account] = found
        while len(self._people) > MAX_ACCOUNTS_HELD:
            self._drop_oldest()
        return found

    def _drop_oldest(self) -> None:
        gone, _ = self._people.popitem(last=False)
        self._access.pop(gone, None)
        self._renewing.pop(gone, None)

    def let_go(self) -> None:
        """Drop what is held for people who haven't opened a Yahoo page for a while, and
        every answer that is past its time."""
        self._shelf.tidy()
        now = self._monotonic()
        with self._guard:
            while self._people and now - next(iter(self._people.values())).used >= IDLE_SECONDS:
                self._drop_oldest()

    def _forget_held(self, account: int) -> None:
        with self._guard:
            self._connection[account] = object()
            self._drop_flows(account)
            self._people.pop(account, None)
            self._access.pop(account, None)

    def connected_at(self, account: int) -> datetime | None:
        at = self._store.connected(account)
        return None if at is None else datetime.fromtimestamp(at, UTC)

    def count(self, account: int) -> int:
        return int(self._store.connected(account) is not None)

    def forget(self, account: int) -> int:
        """Remove everything held for ``account``. How many sign-ins there were (0 or 1)."""
        self._forget_held(account)
        return self._store.delete_account(account)
