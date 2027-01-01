"""Who may call the API, and how often.

Each API request turns into several calls to a platform from this server's one IP
address, so an open, unlimited API would let anyone get that address blocked and break
every user's live draft. The guards, all cheap:

* a **key** per caller: an account's own key (:mod:`ontheclock.accounts`; invite only
  unless the operator opens sign-up) or the operator's shared ``ONTHECLOCK_API_TOKEN``, sent as
  ``Authorization: Bearer <key>`` (on the live channel, in its hello). In production
  the API refuses to work until one of the two is set up, so a fresh deploy is closed,
  not open. A blank token counts as none, and production refuses to start with one
  shorter than 32 characters. Wrong keys are counted per address;
* **per-account limits**: requests per minute, simulations and advice waiting, open
  channels and live drafts followed are counted per account, so one person can't use
  up what everyone shares. Callers with the shared token (and everyone on a local
  server with no keys) are counted by client address instead. The address comes from
  the proxy's headers, which a client can forge unless the host overwrites them, so
  for them treat it as a courtesy limit;
* (in :mod:`ontheclock.adapters.ratelimit`) one budget for every platform call the
  process makes, so even valid clients together can't exceed the platform's limit.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from fastapi import HTTPException, Request, WebSocket
from starlette.requests import HTTPConnection

from ontheclock.account_data import caller_key
from ontheclock.accounts import Account, AccountStore, key_hash, looks_like_session
from ontheclock.adapters.fair import note_account
from ontheclock.addresses import address_block
from ontheclock.config import Settings
from ontheclock.features import Features
from ontheclock.signin import SESSION_COOKIE

MAX_TRACKED_CLIENTS = 10_000
"""Memory bound: beyond this many client addresses, the ones seen longest ago are
forgotten (which only resets their allowance)."""
WRONG_KEYS_PER_MINUTE = 20
"""Wrong keys one address may send a minute before it is told to wait."""
MAX_KEY_LENGTH = 512
"""Longer is never a key; it is not even hashed."""
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class ClientRateLimit:
    """A token bucket per client: ``per_minute`` requests a minute, bursts up to
    ``per_minute``."""

    def __init__(
        self,
        per_minute: int,
        *,
        max_clients: int = MAX_TRACKED_CLIENTS,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if per_minute < 1 or max_clients < 1:
            raise ValueError("per_minute and max_clients must be >= 1")
        self.per_minute = per_minute
        self._max_clients = max_clients
        self._monotonic = monotonic
        self._buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()  # tokens, at

    def retry_after(self, client: str) -> float | None:
        """Count one request by ``client``. ``None`` if it may proceed, else the seconds
        until it may try again."""
        now = self._monotonic()
        tokens, at = self._buckets.pop(client, (float(self.per_minute), now))
        tokens = min(float(self.per_minute), tokens + (now - at) * self.per_minute / 60.0)
        allowed = tokens >= 1.0
        if allowed:
            tokens -= 1.0
        self._buckets[client] = (tokens, now)
        while len(self._buckets) > self._max_clients:
            self._buckets.popitem(last=False)
        return None if allowed else (1.0 - tokens) * 60.0 / self.per_minute

    def __len__(self) -> int:
        return len(self._buckets)


@dataclass(frozen=True)
class Caller:
    """Who a request or channel is from, once let in."""

    key: str
    """What the per-client limits count against: ``account:<id>`` for an account, the
    client's address otherwise (the shared token, or a local server with no keys)."""
    account: Account | None = None
    credential: str | None = field(default=None, repr=False, compare=False)
    """The SHA-256 of the account key it came in with, to check later that the key
    still works (see :meth:`Gate.still_valid`). Never the key itself."""


CONNECTOR_SCOPE_KEY = "ontheclock.connector.grant"
"""The ASGI scope key through which the connector's tools call this app as an account
(:mod:`ontheclock.connector.inproc`). A scope is built by the web server or by our own
code, never from anything a client sends (a header, query or body cannot set a key
of it), and only a :class:`ConnectorGrant` instance counts."""


class ConnectorGrant:
    """Who a call made from inside this process is for. Only
    :mod:`ontheclock.connector.inproc` makes one, for a request that has already been
    checked (token, account, route list)."""

    __slots__ = ("caller",)

    def __init__(self, caller: Caller) -> None:
        self.caller = caller


def may_read_owned(owner: object | None, caller: Caller) -> bool:
    """Whether ``caller`` may read something that ``owner`` started (an ESPN feed: a
    private league's live board). Only the account that started it may, and the
    operator's shared token (or a local server with no keys) may read anything. Started
    without an account (the shared token, a local server): anyone let in may read it,
    as before accounts existed."""
    if caller.account is None:
        return True
    if not isinstance(owner, Caller) or owner.account is None:
        return True
    return owner.key == caller.key


Verdict = Caller | tuple[int, str]
"""A :class:`Caller`, or why the request may not go on (HTTP status, message)."""


class Gate:
    """One rule for every way in (requests and the live channel).

    A caller sends a key. It is let in if the key is an enabled account's
    (:mod:`ontheclock.accounts`) or equals ``ONTHECLOCK_API_TOKEN``, the operator's
    shared token. With neither set up, a local server is open and a production one is
    closed (503): a fresh deploy never lets anyone in by accident. Wrong keys are
    counted per address: past ``wrong_keys_per_minute`` an address's wrong keys are
    answered 429 instead of 401 (a right key still gets in).
    """

    def __init__(
        self,
        settings: Settings,
        accounts: AccountStore | None,
        *,
        wrong_keys_per_minute: int = WRONG_KEYS_PER_MINUTE,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings
        self.accounts = accounts
        self.features = Features(
            settings.feature_levels, settings.admin_email_set, lambda: self.accounts
        )
        """The feature switches (:mod:`ontheclock.features`), answering from this gate's
        accounts."""
        self._wrong = ClientRateLimit(wrong_keys_per_minute, monotonic=monotonic)
        # Requests are checked in worker threads and channels in the event loop's.
        self._wrong_lock = threading.Lock()

    @property
    def is_open(self) -> bool:
        """No keys are set up and this is not production: anyone may call."""
        return (
            self.settings.api_token is None
            and self.accounts is None
            and self.settings.environment != "production"
        )

    def check(self, sent: str | None, address: str) -> Verdict:
        settings = self.settings
        if settings.api_token is None and self.accounts is None:
            if settings.environment == "production":
                return 503, (
                    "The API is closed: set up accounts (ONTHECLOCK_ACCOUNTS_DB) or "
                    "ONTHECLOCK_API_TOKEN on the server."
                )
            return Caller(address)
        sent = (sent or "").strip()
        if sent and len(sent) <= MAX_KEY_LENGTH:
            if self.accounts is not None:
                account = self.accounts.authenticate(sent)
                if account is not None:
                    return Caller(caller_key(account.id), account, key_hash(sent))
            if settings.api_token is not None:
                expected = settings.api_token.get_secret_value()
                # An empty token never matches, whatever the settings hold (they turn a
                # blank token into "no token", so this is a second lock on that door).
                if expected and secrets.compare_digest(sent.encode(), expected.encode()):
                    return Caller(address)
        if self.count_wrong(address):
            return 429, "Too many wrong keys from this address; wait a minute."
        return 401, "Missing or wrong API key."

    def count_wrong(self, address: str) -> bool:
        """Count a wrong key from ``address``; whether it has sent too many."""
        with self._wrong_lock:
            return self._wrong.retry_after(address) is not None

    def knows(self, sent: str | None) -> bool:
        """Whether :meth:`check` would let this key in, as far as memory says: nothing is
        counted, marked or waited for. Only for deciding how much of a body to hold
        before the real check (:mod:`ontheclock.api.body_limit`)."""
        if self.is_open:
            return True
        sent = (sent or "").strip()
        if not sent or len(sent) > MAX_KEY_LENGTH:
            return False
        if self.accounts is not None and self.accounts.still_valid(key_hash(sent)):
            return True
        shared = self.settings.api_token
        expected = shared.get_secret_value() if shared is not None else ""
        return bool(expected) and secrets.compare_digest(sent.encode(), expected.encode())

    def still_valid(self, caller: Caller) -> bool:
        """Whether a caller let in earlier may go on: its account's key has not been
        rotated and the account not disabled or deleted since. Never waits on the
        accounts file. (The shared token can't change while the server runs.)"""
        if caller.account is None:
            return True
        if self.accounts is None or caller.credential is None:
            return False
        return self.accounts.still_valid(caller.credential)


def token_problem(settings: Settings, sent: str | None) -> tuple[int, str] | None:
    """Why a caller who sent this token may not use an app with these settings and no
    accounts, or ``None`` if they may. (Kept for callers that have no :class:`Gate`.)"""
    verdict = Gate(settings, None).check(sent, "unknown")
    return None if isinstance(verdict, Caller) else verdict


def bearer(request: HTTPConnection) -> str | None:
    scheme, _, sent = request.headers.get("Authorization", "").partition(" ")
    return sent if scheme.lower() == "bearer" else None


def require_token(request: Request) -> None:
    """FastAPI dependency: let in only a caller with a right key (see :class:`Gate`),
    or the session cookie of a signed-in browser (:func:`cookie_session`). Records who
    it is for the per-client limits."""
    grant = request.scope.get(CONNECTOR_SCOPE_KEY)
    if isinstance(grant, ConnectorGrant):
        request.state.caller = grant.caller
        return
    gate: Gate = request.app.state.gate
    verdict = gate.check(bearer(request) or cookie_session(request), _address(request))
    if not isinstance(verdict, Caller):
        status, detail = verdict
        headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
        if status == 429:
            headers = {"Retry-After": "60"}
        raise HTTPException(status_code=status, detail=detail, headers=headers)
    request.state.caller = verdict
    note_account(verdict.key)


def holds_a_key(connection: HTTPConnection) -> bool:
    """Whether a request carries a key or session that lets someone in (see
    :meth:`Gate.knows`). Not an authorization: ``require_token`` still decides."""
    gate: Gate = connection.app.state.gate
    return gate.knows(bearer(connection) or connection.cookies.get(SESSION_COOKIE))


def own_origin(request: Request | WebSocket) -> str:
    """This server's origin: the configured public one, else the request's own."""
    origin: str | None = request.app.state.settings.public_origin
    if origin:
        return origin
    scheme = {"ws": "http", "wss": "https"}.get(request.url.scheme, request.url.scheme)
    return f"{scheme}://{request.url.netloc}"


def same_origin(request: Request | WebSocket) -> bool:
    """Whether a request comes from one of this server's own pages. Browsers send
    ``Origin`` on every request that can change something (and on websockets); old
    ones that don't still send ``Sec-Fetch-Site``."""
    sent = request.headers.get("origin")
    if sent is not None:
        return sent == own_origin(request)
    return request.headers.get("sec-fetch-site") == "same-origin"


def cookie_session(request: Request) -> str | None:
    """The session token in the request's cookie, if it may be used for this request:
    one that changes something must come from this server's own pages (else 403)."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token or not looks_like_session(token):
        return None
    if request.method not in SAFE_METHODS and not same_origin(request):
        raise HTTPException(status_code=403, detail="Cross-site request refused.")
    return token


def websocket_session(websocket: WebSocket) -> str | None:
    """The session cookie a websocket's handshake carried, if it came from one of this
    server's own pages (a page on another site can open a websocket here, and the
    browser would send the cookie along: its ``Origin`` gives it away)."""
    token = websocket.cookies.get(SESSION_COOKIE)
    if not token or not looks_like_session(token):
        return None
    sent = websocket.headers.get("origin")
    return token if sent is not None and sent == own_origin(websocket) else None


MAX_ADDRESS_LENGTH = 64
"""An IPv6 address with a zone is under this; anything longer is not an address."""


def _address(request: Request) -> str:
    return request_address(request)


def request_address(request: HTTPConnection) -> str:
    """The client's address, for the limits that count by address.

    Behind the host's proxy the web server's own idea of it comes from the first
    ``X-Forwarded-For`` entry, which the client controls. So when the settings name a
    header the host's proxy always sets (``client_ip_header``), that header wins. Without
    one (a local server, tests), or if it is missing, the web server's address is used.
    """
    settings: Settings | None = getattr(request.app.state, "settings", None)
    header = settings.client_ip_header if settings is not None else None
    if header:
        sent = request.headers.get(header, "").strip()
        if sent and len(sent) <= MAX_ADDRESS_LENGTH and "," not in sent:
            return address_block(sent)
    return address_block(request.client.host) if request.client else "unknown"


def client_address(request: Request) -> str:
    """Who a request counts against, for the per-client limits: its account once
    :func:`require_token` has let it in, else its address."""
    caller = getattr(request.state, "caller", None)
    return caller.key if isinstance(caller, Caller) else _address(request)


class DraftAllowance:
    """Live drafts one account may have the server follow at once.

    Following a draft costs platform calls for as long as anyone watches it, and the
    server follows at most ``max_live_drafts`` in all, so without this one account
    could take every place. A draft counts against an account while one of its
    channels is open on it, and for ``idle_seconds`` after its last request about it
    (the time the server keeps following a draft nobody asks about). Drafts that others
    already follow count too: the place is shared, the allowance is not.
    """

    def __init__(
        self,
        per_account: int,
        idle_seconds: float,
        *,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if per_account < 1 or idle_seconds <= 0:
            raise ValueError("per_account must be >= 1 and idle_seconds > 0")
        self.per_account = per_account
        self.idle_seconds = idle_seconds
        self._monotonic = monotonic
        # account key -> draft id -> [open channels, last used]
        self._drafts: dict[str, dict[str, list[float]]] = {}
        # account key -> drafts whose feed has ended: still tracked (a panel may stay
        # open on one) but no longer counted against the limit
        self._ended: dict[str, set[str]] = {}

    def _prune(self, key: str, now: float) -> dict[str, list[float]]:
        drafts = self._drafts.setdefault(key, {})
        for draft_id, (holds, used) in list(drafts.items()):
            if holds <= 0 and now - used >= self.idle_seconds:
                del drafts[draft_id]
                self._ended.get(key, set()).discard(draft_id)
        return drafts

    def resume(self, caller: Caller, draft_id: str) -> None:
        """The draft is followed again (a new session took over): it counts again. (That can
        leave the account one over its limit: the hub reopens a draft without asking the
        allowance, and the hub's own limits bound it.)"""
        self._ended.get(caller.key, set()).discard(draft_id)

    def _counted(self, key: str, drafts: dict[str, list[float]]) -> int:
        ended = self._ended.get(key, set())
        return sum(1 for draft_id in drafts if draft_id not in ended)

    def end(self, caller: Caller, draft_id: str) -> None:
        """The draft's feed has ended (it finished, or the server lost it): it stops
        counting against the limit even while a panel stays open on it."""
        if caller.account is not None and draft_id in self._drafts.get(caller.key, {}):
            self._ended.setdefault(caller.key, set()).add(draft_id)

    def use(self, caller: Caller, draft_id: str) -> str | None:
        """Count a request about ``draft_id``; why it is refused, or ``None``."""
        if caller.account is None:
            return None  # the operator's shared token, or a local server
        now = self._monotonic()
        drafts = self._prune(caller.key, now)
        if draft_id in drafts:
            drafts[draft_id][1] = now
            return None
        counted = self._counted(caller.key, drafts)
        if counted >= self.per_account:
            return (
                f"your account is already following {counted} drafts, its limit; "
                "a draft is let go a few minutes after you stop watching it"
            )
        drafts[draft_id] = [0.0, now]
        return None

    @contextmanager
    def hold(self, caller: Caller, draft_id: str) -> Iterator[str | None]:
        """Count a channel on ``draft_id`` for as long as it is open. Yields why it is
        refused, or ``None`` (and then holds the draft until the block ends)."""
        problem = self.use(caller, draft_id)
        if problem is not None or caller.account is None:
            yield problem
            return
        entry = self._drafts[caller.key][draft_id]
        entry[0] += 1
        try:
            yield None
        finally:
            entry[0] -= 1
            entry[1] = self._monotonic()

    def has(self, caller: Caller, draft_id: str) -> bool:
        return draft_id in self._drafts.get(caller.key, {})

    def forget(self, caller: Caller, draft_id: str, *, held: int = 0) -> None:
        """Give the place back: the draft could not be followed (it doesn't exist, or
        the platform can't be read), so it must not count for minutes. ``held``: the
        channels of the one asking that hold it (it is kept if any other does)."""
        drafts = self._drafts.get(caller.key)
        if drafts is not None and draft_id in drafts and drafts[draft_id][0] <= held:
            del drafts[draft_id]
            self._ended.get(caller.key, set()).discard(draft_id)

    def following(self, caller: Caller) -> int:
        key = caller.key
        return self._counted(key, self._prune(key, self._monotonic()))


def limit_client(request: Request) -> None:
    """FastAPI dependency: enforce the per-client request limit."""
    limit: ClientRateLimit = request.app.state.client_limit
    client = client_address(request)
    wait = limit.retry_after(client)
    if wait is not None:
        raise HTTPException(
            status_code=429,
            detail="Too many requests; slow down.",
            headers={"Retry-After": str(max(int(wait + 0.999), 1))},
        )


def stranger_may_see(request: Request, name: str) -> bool:
    """Whether a feature meant for people with no account is on for this request. At
    level ``all`` no credential is looked at; below it, only a signed-in person the
    feature is on for."""
    features: Features = request.app.state.features
    if features.on_for_stranger(name):
        return True
    if features.level(name) == "off":
        return False
    gate: Gate = request.app.state.gate
    sent = bearer(request) or request.cookies.get(SESSION_COOKIE)
    if not sent and not gate.is_open:
        return False
    caller = gate.check(sent, request_address(request))
    return isinstance(caller, Caller) and features.on_for(caller.account, name)
