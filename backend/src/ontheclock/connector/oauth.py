"""The authorization-code flow (with PKCE) for Claude's connector, with no web framework.

The ``mcp`` package advises against its built-in authorization server, so this is
written on top of :mod:`ontheclock.signin` (who the person is) and the connector store
(what they connected). The steps:

1. **Authorize** (:meth:`ConnectorAuth.check_authorize`): the client, its return address,
   the PKCE challenge (S256 only), the ``resource`` and the scope are all checked
   *before* anything else. An unknown client or return address is an error page and
   never a redirect (a redirect would send the person to an address the caller chose).
2. The person signs in with Google (the existing flow) and sees a **consent page**; only
   their Allow makes a **code**: one use, 60 seconds, bound to the client, return
   address, challenge, resource and account.
3. **Token** (:meth:`ConnectorAuth.exchange_code`, :meth:`ConnectorAuth.refresh`): the
   code is traded, with the PKCE verifier, for tokens (:mod:`ontheclock.connector.store`).
   Every exchange asks again whether the account may still connect.

Pending requests and codes live in this process's memory, bounded; a restart only means
a connection in progress has to be started again.
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from ontheclock.accounts import Account, AccountStore
from ontheclock.config import Settings
from ontheclock.connector.clients import Client, find_client
from ontheclock.connector.store import ConnectorStore, Pair, RefusedError
from ontheclock.signin import PKCE_CHALLENGE, PKCE_VERIFIER, pkce_challenge

log = logging.getLogger(__name__)

SCOPE = "leagues:read"
ACCEPTED_SCOPES = frozenset({SCOPE, "offline_access"})
PENDING_SECONDS = 600.0
CODE_SECONDS = 60.0
USED_CODE_SECONDS = 600.0
MAX_PENDING = 1000
MAX_PENDING_PER_ADDRESS = 5
MAX_STATE = 512
MAX_CODE_LENGTH = 128


def address_block(address: str) -> str:
    """What counts as one place for a limit: an IPv4 address, or the /64 block of an IPv6
    one (one home holds billions of addresses, but one /64)."""
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return address
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


@dataclass
class _Pending:
    request: AuthRequest
    started: float
    block: str
    protected: bool = False


@dataclass
class _Used:
    """A code that has been traded (or refused): who got tokens, once known."""

    account: int
    started: float
    connection: int | None = None
    reused: bool = False


class PageError(Exception):
    """An authorize request that can't be answered by sending the person anywhere: shown
    as a page. The text is ours, safe to show."""


@dataclass(frozen=True)
class RedirectError(Exception):
    """An authorize request with a good client and return address but a bad part: the
    person is sent back with this OAuth error."""

    redirect_uri: str
    state: str | None
    error: str
    description: str


@dataclass(frozen=True)
class AuthRequest:
    """A checked authorize request."""

    client: Client
    redirect_uri: str
    state: str | None
    challenge: str
    resource: str
    scope: str


@dataclass(frozen=True)
class _Code:
    account: int
    request: AuthRequest
    sleeper: str | None
    started: float


class ConnectorAuth:
    """Safe to call from any thread."""

    def __init__(
        self,
        settings: Settings,
        store: ConnectorStore | None,
        accounts: Callable[[], AccountStore | None],
        *,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        origin = settings.public_origin
        if origin is None:
            raise ValueError("the connector needs ONTHECLOCK_PUBLIC_URL")
        self.origin = origin
        self.resource = f"{origin}/mcp"
        self._store = store
        self._settings = settings
        self._accounts = accounts
        self._monotonic = monotonic
        self._lock = threading.Lock()
        self._pending: OrderedDict[str, _Pending] = OrderedDict()
        self._codes: OrderedDict[str, _Code] = OrderedDict()
        self._used: OrderedDict[str, _Used] = OrderedDict()
        self._seen_clients: set[str] = set()

    @property
    def store(self) -> ConnectorStore:
        """The connections' store (opened when the server starts)."""
        if self._store is None:
            raise RuntimeError("the connector's store is not open yet")
        return self._store

    @store.setter
    def store(self, store: ConnectorStore | None) -> None:
        self._store = store

    # ------------------------------------------------------------- the account

    def account_ok(self, account_id: int) -> Account | None:
        """The account if it may use the connector *now*: it exists, isn't turned off,
        may still sign in, and is one of the operator's own (``owner`` mode). Asked on
        every call, so deleting, disabling or disallowing an account ends its
        connections at once."""
        accounts = self._accounts()
        if accounts is None:
            return None
        account = accounts.account_by_id(account_id)
        if account is None or account.disabled or account.email is None:
            return None
        if account.email not in self._settings.admin_email_set:
            return None
        if not accounts.may_sign_in(account.email):
            return None
        return account

    # --------------------------------------------------------------- metadata

    def resource_metadata(self) -> dict[str, object]:
        return {
            "resource": self.resource,
            "authorization_servers": [self.origin],
            "scopes_supported": [SCOPE],
            "bearer_methods_supported": ["header"],
            "resource_name": "Handcuff",
        }

    def server_metadata(self) -> dict[str, object]:
        return {
            "issuer": self.origin,
            "authorization_endpoint": f"{self.origin}/oauth/authorize",
            "token_endpoint": f"{self.origin}/oauth/token",
            "revocation_endpoint": f"{self.origin}/oauth/revoke",
            "response_types_supported": ["code"],
            "response_modes_supported": ["query"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_methods_supported": ["none"],
            "revocation_endpoint_auth_methods_supported": ["none"],
            "code_challenge_methods_supported": ["S256"],
            "client_id_metadata_document_supported": True,
            "authorization_response_iss_parameter_supported": True,
            "scopes_supported": [SCOPE],
        }

    # -------------------------------------------------------------- authorize

    def check_authorize(self, query: Mapping[str, str]) -> AuthRequest:
        """Check an authorize request. Raises :class:`PageError` (bad client or return
        address) or :class:`RedirectError` (anything else)."""
        client = find_client(query.get("client_id", ""))
        if client is None:
            raise PageError("This app is not one that can connect here.")
        redirect = query.get("redirect_uri", "")
        if not client.allows_return(redirect):
            raise PageError("This app asked to be sent to an address it is not allowed to use.")
        state = query.get("state")
        if state is not None and len(state) > MAX_STATE:
            state = None

        def refuse(error: str, description: str) -> RedirectError:
            return RedirectError(redirect, state, error, description)

        if query.get("response_type") != "code":
            raise refuse("unsupported_response_type", "Only response_type=code is supported.")
        challenge = query.get("code_challenge", "")
        if query.get("code_challenge_method") != "S256" or not PKCE_CHALLENGE.fullmatch(challenge):
            raise refuse("invalid_request", "A PKCE code_challenge with method S256 is required.")
        resource = query.get("resource", self.resource)
        if resource != self.resource:
            raise refuse("invalid_target", "That resource is not this server's.")
        asked = set(query.get("scope", SCOPE).split())
        if not asked or not asked <= ACCEPTED_SCOPES:
            raise refuse("invalid_scope", f"The only scope is {SCOPE}.")
        return AuthRequest(client, redirect, state, challenge, resource, SCOPE)

    def remember(self, request: AuthRequest, address: str = "") -> str:
        """Keep a checked request while the person signs in and decides: its id.
        ``address`` is where it came from: one place may hold only
        :data:`MAX_PENDING_PER_ADDRESS` (its oldest goes first), and when there are too
        many in all, those whose signed-in owner has not shown up (see :meth:`protect`)
        go before one that has."""
        request_id = secrets.token_urlsafe(32)
        block = address_block(address)
        with self._lock:
            self._prune()
            mine = [k for k, v in self._pending.items() if v.block == block]
            for old in self._unprotected_first(mine)[
                : max(0, len(mine) - MAX_PENDING_PER_ADDRESS + 1)
            ]:
                del self._pending[old]
            self._pending[request_id] = _Pending(request, self._monotonic(), block)
            over = len(self._pending) - MAX_PENDING
            if over > 0:
                for old in self._unprotected_first(list(self._pending))[:over]:
                    del self._pending[old]
        return request_id

    def _unprotected_first(self, keys: list[str]) -> list[str]:
        return [k for k in keys if not self._pending[k].protected] + [
            k for k in keys if self._pending[k].protected
        ]

    def protect(self, request_id: str) -> None:
        """Note that the request's person is signed in as an account that may connect:
        it is the last to be pushed out."""
        with self._lock:
            kept = self._pending.get(request_id)
            if kept is not None:
                kept.protected = True

    def pending(self, request_id: str) -> AuthRequest | None:
        with self._lock:
            self._prune()
            kept = self._pending.get(request_id)
        return None if kept is None else kept.request

    def take_pending(self, request_id: str) -> AuthRequest | None:
        with self._lock:
            self._prune()
            kept = self._pending.pop(request_id, None)
        return None if kept is None else kept.request

    def issue_code(self, request: AuthRequest, account: int, sleeper: str | None) -> str:
        """``sleeper``: the username to keep, ``""`` to forget the one kept, ``None`` to
        leave it."""
        code = secrets.token_urlsafe(32)
        with self._lock:
            self._prune()
            self._codes[_digest(code)] = _Code(account, request, sleeper, self._monotonic())
            while len(self._codes) > MAX_PENDING:
                self._codes.popitem(last=False)
        return code

    def _prune(self) -> None:
        now = self._monotonic()
        for key in [k for k, v in self._pending.items() if now - v.started >= PENDING_SECONDS]:
            del self._pending[key]
        while self._codes and now - next(iter(self._codes.values())).started >= CODE_SECONDS:
            self._codes.popitem(last=False)
        while self._used and now - next(iter(self._used.values())).started >= USED_CODE_SECONDS:
            self._used.popitem(last=False)

    # ------------------------------------------------------------------ token

    def exchange_code(self, form: Mapping[str, str]) -> Pair:
        """Trade a code and its PKCE verifier for tokens. Raises :class:`RefusedError`
        with an OAuth error name."""
        code = form.get("code", "")
        if not code or len(code) > MAX_CODE_LENGTH:
            raise RefusedError("invalid_request", "No code was sent.")
        key = _digest(code)
        earlier: _Used | None = None
        connection: int | None = None
        with self._lock:
            self._prune()
            kept = self._codes.pop(key, None)
            if kept is not None:
                # Noted in the same step as taking it, so a second use at the same moment
                # finds it: that one ends the connection as soon as it exists.
                self._used[key] = _Used(kept.account, self._monotonic())
                while len(self._used) > MAX_PENDING:
                    self._used.popitem(last=False)
            else:
                earlier = self._used.get(key)
                if earlier is not None:
                    earlier.reused = True
                    connection = earlier.connection
        if kept is None:
            if earlier is not None and connection is not None:
                # A code used twice: whoever got tokens from it loses them.
                self.store.disconnect(earlier.account, connection)
            raise RefusedError("invalid_grant", "That code is not valid or was already used.")
        request = kept.request
        verifier = form.get("code_verifier", "")
        if (
            form.get("client_id") != request.client.client_id
            or form.get("redirect_uri") != request.redirect_uri
            or not PKCE_VERIFIER.fullmatch(verifier)
            or not secrets.compare_digest(pkce_challenge(verifier), request.challenge)
        ):
            raise RefusedError("invalid_grant", "That code does not match this request.")
        resource = form.get("resource")
        if resource is not None and resource != request.resource:
            raise RefusedError("invalid_target", "That resource is not this server's.")
        if self.account_ok(kept.account) is None:
            raise RefusedError("invalid_grant", "This account can't use the connector.")
        if kept.sleeper is not None:
            self.store.set_sleeper(kept.account, kept.sleeper)
        pair = self.store.start(
            kept.account,
            request.client.client_id,
            request.client.label,
            request.resource,
            request.scope,
        )
        with self._lock:
            mine = self._used.get(key)
            twice = mine is not None and mine.reused
            if mine is not None:
                mine.connection = pair.connection
            first = request.client.client_id not in self._seen_clients
            self._seen_clients.add(request.client.client_id)
        if twice:
            # The code was used again while this one was being made.
            self.store.disconnect(kept.account, pair.connection)
            raise RefusedError("invalid_grant", "That code is not valid or was already used.")
        if first:
            # Claude's apps' own client id isn't in its documentation: log it once so it
            # can be pinned (docs/CONNECTOR.md). It is a fixed-shape public address.
            log.info("connector: first connection by client %s", request.client.client_id)
        return pair

    def refresh(self, form: Mapping[str, str]) -> Pair:
        """Trade a refresh token for a new pair (the old one is used up)."""
        client = find_client(form.get("client_id", ""))
        token = form.get("refresh_token", "")
        if client is None or not token:
            raise RefusedError("invalid_request", "A client_id and refresh_token are required.")
        resource = form.get("resource")
        if resource is not None and resource != self.resource:
            raise RefusedError("invalid_target", "That resource is not this server's.")
        pair = self.store.refresh(token, client.client_id)
        connection = self.store.connection_of_access(pair.access)
        if connection is None or self.account_ok(connection.account) is None:
            self.store.revoke(pair.access, client.client_id)
            raise RefusedError("invalid_grant", "This account can't use the connector.")
        return pair

    def revoke(self, form: Mapping[str, str]) -> None:
        """RFC 7009: end the connection a token belongs to. Says nothing about whether
        the token was known."""
        client = find_client(form.get("client_id", ""))
        token = form.get("token", "")
        if client is not None and token:
            self.store.revoke(token, client.client_id)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
