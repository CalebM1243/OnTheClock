"""The connector's web pages and OAuth endpoints (see :mod:`ontheclock.connector`).

* ``/.well-known/oauth-protected-resource[/mcp]`` and ``/.well-known/oauth-authorization-server``:
  where Claude finds out how to sign in;
* ``GET /oauth/authorize``: checks the request, then sends the person on to
  ``/oauth/continue`` (through Google sign-in if they have no session);
* ``GET /oauth/continue`` and ``POST /oauth/consent``: the consent page and its answer. The
  form carries an anti-forgery token only the signed-in person's own session can make,
  must come from this site, and the page can't be framed. Its CSP names the one return
  address already checked, because ``form-action`` also covers the redirect after the form;
* ``POST /oauth/token`` and ``POST /oauth/revoke``: form-encoded, public clients (PKCE);
* ``GET /oauth/connections`` and ``POST /oauth/disconnect``: the person's connected apps,
  with a Disconnect for each (linked from the account page); the same list as JSON is
  at ``/api/v1/account/connections`` for a key or session.

Everything answers 404 unless the connector is on (:mod:`ontheclock.connector.wiring`).
No token, code, username or email is ever logged.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import parse_qsl, quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import Field

from ontheclock.accounts import Account, AccountStore
from ontheclock.api import placed_by_hand
from ontheclock.api.auth import _message_page
from ontheclock.api.pages import page
from ontheclock.api.security import (
    Caller,
    ClientRateLimit,
    cookie_session,
    limit_client,
    request_address,
    require_token,
    same_origin,
)
from ontheclock.connector.clients import form_action_source, return_host
from ontheclock.connector.oauth import (
    AuthRequest,
    ConnectorAuth,
    PageError,
    RedirectError,
    address_block,
)
from ontheclock.connector.store import ConnectorStore, RefusedError, valid_sleeper_name
from ontheclock.domain.models import DomainModel
from ontheclock.usage.features import ACCOUNT, not_counted

MAX_FORM_BYTES = 4096
REQUESTS_PER_MINUTE = 60
NOTES = {"done": "Disconnected.", "gone": "That app was already disconnected."}
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


def new_limit() -> ClientRateLimit:
    return ClientRateLimit(REQUESTS_PER_MINUTE)


router = APIRouter(include_in_schema=False)
account_router = APIRouter(
    prefix="/api/v1/account/connections",
    include_in_schema=False,
    tags=["account"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


# ----------------------------------------------------------------- helpers


def _auth(request: Request) -> ConnectorAuth:
    auth: ConnectorAuth | None = getattr(request.app.state, "connector_auth", None)
    if auth is None:
        raise HTTPException(status_code=404, detail="Not found")
    return auth


def _limited(request: Request) -> bool:
    limit: ClientRateLimit = request.app.state.connector_limit
    return limit.retry_after(address_block(request_address(request))) is not None


def _consent_token(session_token: str, request_id: str) -> str:
    return hmac.new(
        session_token.encode(), b"otc-connector-consent\n" + request_id.encode(), hashlib.sha256
    ).hexdigest()


def _same(given: str, expected: str) -> bool:
    return hmac.compare_digest(given.encode(), expected.encode())  # bytes: any text compares


def _oauth_error(code: str, description: str, status: int = 400) -> JSONResponse:
    return JSONResponse(
        {"error": code, "error_description": description}, status_code=status, headers=NO_STORE
    )


def _back_to_app(
    auth: ConnectorAuth, request: AuthRequest, **query: str | None
) -> RedirectResponse:
    """Send the browser to the (already checked) return address with an OAuth answer."""
    fields = {k: v for k, v in {**query, "state": request.state, "iss": auth.origin}.items() if v}
    separator = "&" if "?" in request.redirect_uri else "?"
    return RedirectResponse(
        request.redirect_uri + separator + urlencode(fields, quote_via=quote), status_code=303
    )


def _session(request: Request) -> tuple[str, Account] | None:
    """The browser's own session and its account (never an API key)."""
    token = cookie_session(request)
    store: AccountStore | None = request.app.state.accounts
    if token is None or store is None:
        return None
    session = store.session_for(token)
    account = store.account_by_id(session.account_id) if session is not None else None
    return None if account is None else (token, account)


async def _form(request: Request) -> dict[str, str] | None:
    length = request.headers.get("content-length", "")
    if not length.isdecimal() or int(length) > MAX_FORM_BYTES:
        return None
    if not request.headers.get("content-type", "").startswith("application/x-www-form-urlencoded"):
        return None
    body = (await request.body())[:MAX_FORM_BYTES].decode("utf-8", "replace")
    try:
        pairs = parse_qsl(body, keep_blank_values=True, max_num_fields=20)
    except ValueError:  # more fields than that
        return None
    fields = dict(pairs)
    return fields if len(fields) == len(pairs) else None


# -------------------------------------------------------------- discovery


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
def protected_resource(request: Request) -> JSONResponse:
    return JSONResponse(
        _auth(request).resource_metadata(), headers={"Cache-Control": "public, max-age=300"}
    )


@router.get("/.well-known/oauth-authorization-server")
def authorization_server(request: Request) -> JSONResponse:
    return JSONResponse(
        _auth(request).server_metadata(), headers={"Cache-Control": "public, max-age=300"}
    )


# --------------------------------------------------------------- authorize


@router.get("/oauth/authorize")
def authorize(request: Request) -> Response:
    auth = _auth(request)
    if _limited(request):
        return _message_page(
            "Too many tries", "Wait a minute, then try again.", status=429, again=False
        )
    pairs = request.query_params.multi_items()
    if len({key for key, _ in pairs}) != len(pairs):
        return _message_page(
            "Connection refused", "That request repeated a setting.", status=400, again=False
        )
    try:
        checked = auth.check_authorize(dict(pairs))
    except PageError as exc:
        return _message_page("Connection refused", str(exc), status=400, again=False)
    except RedirectError as exc:
        fields = {
            k: v
            for k, v in {
                "error": exc.error,
                "error_description": exc.description,
                "state": exc.state,
                "iss": auth.origin,
            }.items()
            if v
        }
        separator = "&" if "?" in exc.redirect_uri else "?"
        return RedirectResponse(
            exc.redirect_uri + separator + urlencode(fields, quote_via=quote), status_code=303
        )
    request_id = auth.remember(checked, request_address(request))
    return RedirectResponse(f"/oauth/continue?request={request_id}", status_code=303)


@router.get("/oauth/continue")
def continue_(
    request: Request, request_id: Annotated[str, Query(alias="request", max_length=64)] = ""
) -> Response:
    auth = _auth(request)
    pending = auth.pending(request_id)
    if pending is None:
        return _message_page(
            "This request has expired",
            "Start adding the connector again from Claude.",
            status=400,
            again=False,
        )
    session = _session(request)
    if session is None:
        if request.app.state.signin is None:
            return _message_page(
                "Sign-in is not set up",
                "This server can't sign anyone in.",
                status=404,
                again=False,
            )
        next_path = quote(f"/oauth/continue?request={request_id}", safe="")
        return RedirectResponse(f"/auth/google/start?next={next_path}", status_code=303)
    token, account = session
    if auth.account_ok(account.id) is None:
        return _message_page(
            "Not for you",
            "Only this server's owner can connect Claude to it.",
            status=403,
            again=False,
        )
    auth.protect(request_id)
    saved = auth.store.sleeper(account.id) or ""
    csrf = _consent_token(token, request_id)
    username = (
        "<p><label>Sleeper username (optional, so Claude need not be told it each time) "
        f'<input name="sleeper" value="{html.escape(saved)}" maxlength="40" '
        'pattern="[A-Za-z0-9_]{1,40}" autocomplete="off"></label></p>'
        if auth.store.can_keep_username
        else ""
    )
    app_name = html.escape(pending.client.label)
    who = html.escape(account.email or account.name)
    host = html.escape(return_host(pending.redirect_uri))
    body = f"""<h1>Connect {app_name} to Handcuff?</h1>
<p>{app_name} is asking to read your fantasy football leagues and the advice Handcuff
gives for them, as <strong>{who}</strong>.</p>
<ul>
<li>It can only <strong>read</strong>. It cannot change a lineup, claim a player or
touch a league.</li>
<li>After you choose, your browser is sent to <strong>{host}</strong>.</li>
<li>You can disconnect it any time from your account page.</li>
<li>Only allow this if you just started it in Claude yourself.</li>
</ul>
<form method="post" action="/oauth/consent">
<input type="hidden" name="request" value="{html.escape(request_id)}">
<input type="hidden" name="csrf" value="{csrf}">
{username}
<button class="button" type="submit" name="decision" value="allow">Allow</button>
<button class="button quiet" type="submit" name="decision" value="cancel">Cancel</button>
</form>"""
    response = page("Connect Claude", body)
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
        f"form-action 'self' {form_action_source(pending.redirect_uri)}; "
        "frame-ancestors 'none'; base-uri 'none'"
    )
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/oauth/consent")
async def consent(request: Request) -> Response:
    auth = _auth(request)
    if not same_origin(request):
        return _message_page("Refused", "Cross-site request refused.", status=403, again=False)
    session = _session(request)
    if session is None:
        return _message_page(
            "Sign in first", "Open the connect link again.", status=403, again=False
        )
    token, account = session
    fields = await _form(request)
    if fields is None:
        return _message_page("Refused", "That form could not be read.", status=400, again=False)
    request_id = fields.get("request", "")
    if not _same(fields.get("csrf", ""), _consent_token(token, request_id)):
        return _message_page(
            "Refused", "The page was out of date. Start again from Claude.", status=403, again=False
        )
    if auth.account_ok(account.id) is None:
        return _message_page(
            "Not for you",
            "Only this server's owner can connect Claude to it.",
            status=403,
            again=False,
        )
    # Left empty: a name saved before is forgotten. Not on the form: nothing changes.
    sleeper = fields["sleeper"].strip() if "sleeper" in fields else None
    if sleeper and not valid_sleeper_name(sleeper):
        return _message_page(
            "Refused", "A Sleeper username is letters, digits and _ only.", status=400, again=False
        )
    pending = auth.take_pending(request_id)
    if pending is None:
        return _message_page(
            "This request has expired", "Start again from Claude.", status=400, again=False
        )
    if fields.get("decision") != "allow":
        return _back_to_app(auth, pending, error="access_denied")
    code = auth.issue_code(pending, account.id, sleeper)
    return _back_to_app(auth, pending, code=code)


# ------------------------------------------------------------------- token


@router.post("/oauth/token")
async def token(request: Request) -> JSONResponse:
    auth = _auth(request)
    if _limited(request):
        return _oauth_error("invalid_request", "Too many requests; wait a minute.", 429)
    form = await _form(request)
    if form is None:
        return _oauth_error("invalid_request", "A form-encoded body of under 4 KB is required.")
    grant = form.get("grant_type")
    try:
        if grant == "authorization_code":
            pair = await asyncio.to_thread(auth.exchange_code, form)
        elif grant == "refresh_token":
            pair = await asyncio.to_thread(auth.refresh, form)
        else:
            return _oauth_error(
                "unsupported_grant_type", "Only authorization_code and refresh_token."
            )
    except RefusedError as exc:
        return _oauth_error(
            exc.code, exc.message, 503 if exc.code == "temporarily_unavailable" else 400
        )
    return JSONResponse(
        {
            "access_token": pair.access,
            "token_type": "Bearer",
            "expires_in": pair.expires_in,
            "refresh_token": pair.refresh,
            "scope": pair.scope,
        },
        headers=NO_STORE,
    )


@router.post("/oauth/revoke")
async def revoke(request: Request) -> JSONResponse:
    auth = _auth(request)
    if _limited(request):
        return _oauth_error("invalid_request", "Too many requests; wait a minute.", 429)
    form = await _form(request)
    if form is None:
        return _oauth_error("invalid_request", "A form-encoded body of under 4 KB is required.")
    await asyncio.to_thread(auth.revoke, form)
    return JSONResponse({}, headers=NO_STORE)


# ------------------------------------------------------ the account page's list


def _disconnect_token(session_token: str) -> str:
    return hmac.new(session_token.encode(), b"otc-connector-disconnect", hashlib.sha256).hexdigest()


@router.get("/oauth/connections")
async def connections_page(
    request: Request, note: Annotated[str | None, Query(max_length=20)] = None
) -> Response:
    """The apps connected to the signed-in person's account, each with a Disconnect."""
    auth = _auth(request)
    session = _session(request)
    if session is None:
        return _message_page(
            "Sign in first",
            "Sign in to see which apps are connected to your account.",
            status=401,
            again=False,
        )
    token, account = session
    found = await asyncio.to_thread(auth.store.connections_of, account.id)
    csrf = _disconnect_token(token)
    rows = (
        "".join(
            f"<tr><td>{html.escape(c.label)}</td>"
            f"<td>{datetime.fromtimestamp(c.created, UTC):%b %d, %Y}</td>"
            f"<td>{datetime.fromtimestamp(c.last_used, UTC):%b %d, %Y}</td>"
            '<td><form method="post" action="/oauth/disconnect">'
            f'<input type="hidden" name="csrf" value="{csrf}">'
            f'<input type="hidden" name="connection" value="{c.id}">'
            '<button class="button quiet" type="submit">Disconnect</button></form></td></tr>'
            for c in found
        )
        or '<tr><td colspan="4">No apps are connected.</td></tr>'
    )
    said = NOTES.get(note or "")
    shown = f'<p class="note" role="status">{said}</p>' if said else ""
    body = f"""<h1>Connected apps</h1>{shown}
<p>These apps can read your leagues through Handcuff. Disconnecting one ends its access at once.</p>
<table><thead><tr><th>App</th><th>Connected</th><th>Last used</th><th></th></tr></thead>
<tbody>{rows}</tbody></table>
<p><a href="/app/account/">Back to your account</a></p>"""
    return page("Connected apps", body)


@router.post("/oauth/disconnect")
async def disconnect_form(request: Request) -> Response:
    auth = _auth(request)
    if not same_origin(request):
        return _message_page("Refused", "Cross-site request refused.", status=403, again=False)
    session = _session(request)
    fields = await _form(request)
    if session is None or fields is None:
        return _message_page("Refused", "Sign in and try again.", status=403, again=False)
    token, account = session
    if not _same(fields.get("csrf", ""), _disconnect_token(token)):
        return _message_page(
            "Refused", "The page was out of date. Open it again.", status=403, again=False
        )
    wanted = fields.get("connection", "")
    ended = (
        wanted.isascii()
        and wanted.isdecimal()
        and await asyncio.to_thread(auth.store.disconnect, account.id, int(wanted))
    )
    return RedirectResponse(
        f"/oauth/connections?note={'done' if ended else 'gone'}", status_code=303
    )


class ConnectionOut(DomainModel):
    id: int
    app: str
    connected_at: datetime
    last_used_at: datetime


def _store(request: Request) -> ConnectorStore:
    store: ConnectorStore | None = getattr(request.app.state, "connector_store", None)
    if store is None:
        raise HTTPException(status_code=404, detail="Not found")
    return store


def _account_of(request: Request) -> Account:
    caller = getattr(request.state, "caller", None)
    if not isinstance(caller, Caller) or caller.account is None:
        raise HTTPException(status_code=409, detail="This key isn't an account.")
    return caller.account


@account_router.get("", response_model=list[ConnectionOut])
@not_counted(ACCOUNT)
async def list_connections(request: Request) -> list[ConnectionOut]:
    """The apps connected to the caller's account (not their tokens)."""
    account = _account_of(request)
    found = await asyncio.to_thread(_store(request).connections_of, account.id)
    return [
        ConnectionOut(
            id=c.id,
            app=c.label,
            connected_at=datetime.fromtimestamp(c.created, UTC),
            last_used_at=datetime.fromtimestamp(c.last_used, UTC),
        )
        for c in found
    ]


class Disconnected(DomainModel):
    disconnected: bool = Field(default=True)


@account_router.delete("/{connection_id}", response_model=Disconnected)
@not_counted(ACCOUNT)
async def disconnect(request: Request, connection_id: int) -> Disconnected:
    """Disconnect one app: its tokens stop working at once."""
    account = _account_of(request)
    ended = await asyncio.to_thread(_store(request).disconnect, account.id, connection_id)
    if not ended:
        raise HTTPException(status_code=404, detail="No such connection.")
    return Disconnected()


INCLUDE = placed_by_hand
