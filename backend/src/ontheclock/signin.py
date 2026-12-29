"""Sign in with Google: the OAuth steps, with no web framework in them.

The server runs Google's "authorization code" flow itself, as a confidential client
(it holds the client secret), with every check the flow has:

* **state** (one use, ten minutes) ties Google's answer to a sign-in this server
  started; for a browser it is also tied to that browser by a short-lived cookie
  (:data:`FLOW_COOKIE`), so nobody can finish a sign-in in someone else's browser;
* **PKCE** (S256) on the server's request to Google, and a **nonce** checked in the ID
  token, so a stolen code or a replayed token is useless;
* the **ID token** comes straight from Google's token endpoint over TLS, which OpenID
  Connect (Core 3.1.3.7) accepts in place of checking its signature; its issuer,
  audience (this client), expiry, nonce and ``email_verified`` are all checked;
* the person must then be **allowed in** (:meth:`AccountStore.admit_google`): on the
  operator's allowlist, or one of the operator's own, or, only when the operator has
  opened sign-up (``ONTHECLOCK_SIGNUP=open``), anyone while the account and day caps
  have room.

A browser then gets a session cookie. The **extension** can't take cookies from this
site, so it starts the flow through ``chrome.identity.launchWebAuthFlow`` with a PKCE
challenge of its own. At the end, the server sends a one-use code (two minutes) to the
extension's own ``https://<id>.chromiumapp.org/`` address, which only that extension
receives, and the extension trades it, with its PKCE verifier, for a session token
(:meth:`SignIn.redeem`). Only the extension ids in ``ONTHECLOCK_EXTENSION_IDS`` are
accepted.

Everything pending lives in this process's memory and is bounded; a restart only means
a sign-in in progress has to be started again.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import secrets
import threading
import time
from collections import Counter, OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from ontheclock import outside
from ontheclock.config import Settings

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
log = logging.getLogger(__name__)
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 (a URL, not a secret)
GOOGLE_ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})
CALLBACK_PATH = "/auth/google/callback"
FLOW_COOKIE = "__Host-otc_signin"
SESSION_COOKIE = "__Host-otc_session"
FLOW_SECONDS = 600.0
"""How long a started sign-in may take at Google."""
HANDOFF_SECONDS = 120.0
"""How long the extension has to trade its one-use code for a session."""
PENDING_PER_ADDRESS = 100
"""Sign-ins one place (:func:`ontheclock.addresses.address_block`) may have started and not
finished."""
MAX_PENDING = 10_000
"""Sign-ins (and codes) waiting at once."""
GOOGLE_TIMEOUT_SECONDS = 10.0
CLOCK_SKEW_SECONDS = 300
EXTENSION_REDIRECT = re.compile(r"^https://([a-p]{32})\.chromiumapp\.org/[A-Za-z0-9/_-]{0,64}$")
PKCE_CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{43}$")
PKCE_VERIFIER = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")
CLIENT_STATE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
NEXT_PATH = re.compile(
    r"^(?:/(?:app|admin)(?:/[A-Za-z0-9/_.?=&%-]{0,400})?"
    r"|/oauth/continue\?request=[A-Za-z0-9_-]{43})$"
)
"""Where a browser may go after signing in: the dashboard, the admin page, and (only)
the connector's consent step with a request id of ours."""
DEFAULT_NEXT = "/app/"


class SignInError(Exception):
    """A sign-in that can't go on. The message is safe to show the person."""


class MissingFlowCookieError(SignInError):
    """A browser's sign-in came back with no sign-in cookie at all: cookies are blocked,
    or (on an iPhone) it was finished somewhere with cookies of its own."""


@dataclass(frozen=True)
class Flow:
    """A sign-in sent to Google and not back yet."""

    verifier: str
    """Our PKCE verifier for Google."""
    nonce: str
    started: float
    next_path: str = DEFAULT_NEXT
    tag: str | None = None
    """The ``from`` tag of the link a browser sign-in started on (usage counts)."""
    tried: bool = False
    """The browser sign-in started on the try-draft page (#1188)."""
    binding: str | None = None
    """SHA-256 of the browser's flow cookie (a browser sign-in)."""
    redirect: str | None = None
    """The extension's chromiumapp.org address (an extension sign-in)."""
    challenge: str | None = None
    """The extension's own PKCE challenge."""
    client_state: str | None = None
    """The extension's own state, sent back to it unchanged."""
    address: str = ""
    """The place that started it (empty: not known)."""

    @property
    def for_extension(self) -> bool:
        return self.redirect is not None


@dataclass(frozen=True)
class GoogleUser:
    subject: str
    email: str


@dataclass(frozen=True)
class _Handoff:
    account_id: int
    challenge: str
    started: float


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def pkce_challenge(verifier: str) -> str:
    return _b64url(hashlib.sha256(verifier.encode()).digest())


def safe_next(path: str | None) -> str:
    """Where a browser may be sent after signing in: a page of this server's
    dashboard or admin page, never another site."""
    if path and NEXT_PATH.fullmatch(path) and "//" not in path:
        return path
    return DEFAULT_NEXT


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class SignIn:
    """The pending sign-ins and the steps of each. Safe to call from any thread."""

    def __init__(
        self,
        settings: Settings,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        problem = settings.signin_problem
        if problem is not None or settings.google_client_secret is None:
            raise ValueError(f"Sign in with Google is not set up: {problem}")
        self.client_id: str = settings.google_client_id or ""
        self._secret = settings.google_client_secret
        self.origin: str = settings.public_origin or ""
        self.extension_ids = settings.extension_id_set
        self._monotonic = monotonic
        self._wall_clock = wall_clock
        self._transport = transport
        self._lock = threading.Lock()
        self._flows: OrderedDict[str, Flow] = OrderedDict()
        self._by_place: Counter[str] = Counter()
        self._handoffs: OrderedDict[str, _Handoff] = OrderedDict()

    @property
    def redirect_uri(self) -> str:
        return self.origin + CALLBACK_PATH

    # ------------------------------------------------------------------ starting

    def start_web(
        self,
        next_path: str | None,
        address: str = "",
        tag: str | None = None,
        *,
        tried: bool = False,
    ) -> tuple[str, str]:
        """A browser sign-in: Google's address to send it to, and the value of the
        flow cookie to set on it."""
        binding = secrets.token_urlsafe(32)
        url = self._start(
            address,
            next_path=safe_next(next_path),
            tag=tag,
            tried=tried,
            binding=_digest(binding),
        )
        return url, binding

    def start_extension(
        self, redirect: str, challenge: str, client_state: str, address: str = ""
    ) -> str:
        """An extension sign-in: Google's address for ``launchWebAuthFlow``."""
        match = EXTENSION_REDIRECT.match(redirect)
        if match is None or match.group(1) not in self.extension_ids:
            raise SignInError("This extension is not allowed to sign in to this server.")
        if not PKCE_CHALLENGE.match(challenge) or not CLIENT_STATE.match(client_state):
            raise SignInError("The extension's sign-in request was malformed.")
        return self._start(
            redirect=redirect, challenge=challenge, client_state=client_state, address=address
        )

    def _start(self, address: str = "", **flow: Any) -> str:
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        nonce = secrets.token_urlsafe(24)
        with self._lock:
            self._prune()
            if address and self._by_place[address] >= PENDING_PER_ADDRESS:
                self._forget(self._oldest_of(address))
            self._flows[state] = Flow(
                verifier=verifier,
                nonce=nonce,
                started=self._monotonic(),
                address=address,
                **flow,
            )
            self._by_place[address] += 1
            while len(self._flows) > MAX_PENDING:
                self._forget(self._oldest_of(self._by_place.most_common(1)[0][0]))
        query = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": "openid email",
            "state": state,
            "nonce": nonce,
            "code_challenge": pkce_challenge(verifier),
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(query)}"

    def _oldest_of(self, address: str) -> str:
        return next(state for state, flow in self._flows.items() if flow.address == address)

    def _forget(self, state: str) -> Flow | None:
        flow = self._flows.pop(state, None)
        if flow is not None:
            self._by_place[flow.address] -= 1
            if self._by_place[flow.address] <= 0:
                del self._by_place[flow.address]
        return flow

    def _prune(self) -> None:
        now = self._monotonic()
        while self._flows and now - next(iter(self._flows.values())).started >= FLOW_SECONDS:
            self._forget(next(iter(self._flows)))
        while (
            self._handoffs and now - next(iter(self._handoffs.values())).started >= HANDOFF_SECONDS
        ):
            self._handoffs.popitem(last=False)

    # ----------------------------------------------------------------- finishing

    def take_flow(self, state: str | None, binding: str | None) -> Flow:
        """The sign-in Google is answering (it can be taken once). For a browser
        sign-in, ``binding`` is the flow cookie the browser sent back."""
        if not state or len(state) > 128:
            raise SignInError("This sign-in link is not valid. Start again.")
        with self._lock:
            self._prune()
            flow = self._forget(state)
        if flow is None:
            raise SignInError("This sign-in has expired or was already used. Start again.")
        if not flow.for_extension and (
            binding is None
            or flow.binding is None
            or not secrets.compare_digest(_digest(binding), flow.binding)
        ):
            refusal = MissingFlowCookieError if binding is None else SignInError
            raise refusal(
                "This sign-in was started in another browser (or its cookie was blocked). "
                "Start again here."
            )
        return flow

    async def google_user(self, code: str, flow: Flow) -> GoogleUser:
        """Trade Google's code for the person's verified identity."""
        if not code or len(code) > 2048:
            raise SignInError("Google sent no sign-in code.")
        form = {
            "code": code,
            "client_id": self.client_id,
            "client_secret": self._secret.get_secret_value(),
            "redirect_uri": self.redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": flow.verifier,
        }
        try:
            async with httpx.AsyncClient(
                timeout=GOOGLE_TIMEOUT_SECONDS, transport=self._transport, follow_redirects=False
            ) as client:
                answer = await client.post(GOOGLE_TOKEN_URL, data=form)
        except httpx.HTTPError as exc:
            raise SignInError("Google could not be reached. Try again in a minute.") from exc
        if answer.status_code != 200:
            _note_refusal(answer)
            raise SignInError("Google did not accept the sign-in. Start again.")
        try:
            id_token = answer.json()["id_token"]
            claims = _claims(id_token)
        except (ValueError, KeyError, TypeError) as exc:
            raise SignInError("Google's answer could not be read. Start again.") from exc
        outside.good(outside.GOOGLE)
        return self._check(claims, flow.nonce)

    def _check(self, claims: dict[str, Any], nonce: str) -> GoogleUser:
        now = self._wall_clock()
        audience = claims.get("aud")
        audiences = audience if isinstance(audience, list) else [audience]
        expires, issued = claims.get("exp"), claims.get("iat")
        problems = [
            claims.get("iss") not in GOOGLE_ISSUERS,
            self.client_id not in audiences,
            not isinstance(expires, int | float) or expires < now - CLOCK_SKEW_SECONDS,
            isinstance(issued, int | float) and issued > now + CLOCK_SKEW_SECONDS,
            not isinstance(claims.get("nonce"), str)
            or not secrets.compare_digest(claims["nonce"].encode(), nonce.encode()),
            not isinstance(claims.get("sub"), str) or not claims["sub"],
        ]  # fmt: skip
        if any(problems):
            raise SignInError("Google's answer did not check out. Start again.")
        email = claims.get("email")
        if not isinstance(email, str) or claims.get("email_verified") is not True:
            raise SignInError("Your Google account has no verified email address.")
        return GoogleUser(subject=claims["sub"], email=email.strip().lower())

    # ------------------------------------------------------- the extension's code

    def handoff(self, account_id: int, flow: Flow) -> str:
        """A one-use code for the extension that started ``flow``."""
        if flow.challenge is None:
            raise ValueError("not an extension sign-in")
        code = secrets.token_urlsafe(32)
        with self._lock:
            self._prune()
            self._handoffs[_digest(code)] = _Handoff(account_id, flow.challenge, self._monotonic())
            while len(self._handoffs) > MAX_PENDING:
                self._handoffs.popitem(last=False)
        return code

    def redeem(self, code: str, verifier: str) -> int | None:
        """The account a one-use code was made for, if ``verifier`` is the one its
        extension started with. The code is used up either way."""
        if not code or len(code) > 128 or not PKCE_VERIFIER.match(verifier):
            return None
        with self._lock:
            self._prune()
            handoff = self._handoffs.pop(_digest(code), None)
        if handoff is None:
            return None
        if not secrets.compare_digest(pkce_challenge(verifier), handoff.challenge):
            return None
        return handoff.account_id

    def __len__(self) -> int:
        with self._lock:
            return len(self._flows) + len(self._handoffs)


_OURS = frozenset({"invalid_client", "deleted_client"})
"""Google's words for a client of ours it no longer accepts. Anything else (an expired or
wrong code, or ``unauthorized_client`` for a code made for another client) is one person's
sign-in, not our trouble."""


def _note_refusal(answer: httpx.Response) -> None:
    try:
        error = answer.json().get("error")
    except (ValueError, AttributeError):
        return
    if isinstance(error, str) and error in _OURS:
        log.error("Google does not accept this server's sign-in client (%s)", error)
        outside.bad(outside.GOOGLE)


def _claims(id_token: str) -> dict[str, Any]:
    """The claims of a JWT (its middle part). The signature is not checked: see the
    module's docstring for why that is right here."""
    if not isinstance(id_token, str) or id_token.count(".") != 2 or len(id_token) > 16_384:
        raise ValueError("not a JWT")
    payload = id_token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    if not isinstance(claims, dict):
        raise ValueError("JWT claims are not an object")
    return claims
