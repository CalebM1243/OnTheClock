"""Sign in with Google, sessions, and the operator's admin page.

Routes (all exist on every server; without Google set up they say so):

* ``GET /auth/google/start``: a browser (``?next=/app/...``) or the extension
  (``?client=extension&redirect_uri=...&code_challenge=...&state=...``) starts a
  sign-in and is sent to Google;
* ``GET /auth/google/callback``: Google sends the person back here. An allowed email
  gets a session (a browser: an HttpOnly cookie; the extension: a one-use code sent to
  its own address); anyone else gets the "invite only" page, or, when sign-up is open
  and full, the "full right now" page;
* ``POST /auth/extension/token``: the extension trades that code and its PKCE
  verifier for a session token;
* ``GET /auth/me``: who is signed in (cookie or bearer), and whether Google sign-in
  is set up;
* ``POST /auth/signout``: ends the session it is sent with;
* ``/admin``: a page for the operator's emails only (``ONTHECLOCK_ADMIN_EMAILS``) to
  keep the allowlist and sign people out.

How the cookie is guarded: ``__Host-`` prefix (https, whole site, no other domain can
set it), ``Secure``, ``HttpOnly`` (page scripts can't read it), ``SameSite=Lax`` (other
sites' requests don't carry it, except a plain link). Every request that changes
something and comes with the cookie must come from this server's own origin
(``Origin`` header), and the admin page's forms also carry a token derived from the
session (:func:`form_token`). Nothing here logs a token, a code or an email.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import logging
from functools import partial
from typing import Annotated, Literal
from urllib.parse import parse_qs, urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import Field

from ontheclock import unused_accounts
from ontheclock.accounts import (
    SESSION_MAX,
    Account,
    AccountError,
    AccountStore,
    CannotJudgeError,
    SignInRefusedError,
    looks_like_session,
    normal_email,
)
from ontheclock.alerts_push.store import PushStore
from ontheclock.api import placed_by_hand, usage
from ontheclock.api.pages import PRODUCT_NAME, page
from ontheclock.api.security import (
    ClientRateLimit,
    bearer,
    client_address,
    cookie_session,
    request_address,
    same_origin,
)
from ontheclock.domain.models import DomainModel
from ontheclock.features import Features
from ontheclock.signin import (
    FLOW_COOKIE,
    FLOW_SECONDS,
    SESSION_COOKIE,
    Flow,
    MissingFlowCookieError,
    SignIn,
    SignInError,
)
from ontheclock.usage.tags import link_tag
from ontheclock.yahoo_accounts import FLOW_COOKIE as YAHOO_FLOW_COOKIE
from ontheclock.yahoo_accounts import YahooAccounts

log = logging.getLogger(__name__)

SIGNIN_REQUESTS_PER_MINUTE = 30
"""Sign-in steps one address may take a minute (each start holds a little memory)."""
MAX_FORM_BYTES = 4096
IPHONE_WAY = (
    "On an iPhone: close this page, then sign in in Safari, remove the app from your "
    "Home Screen and add it again."
)

router = APIRouter(include_in_schema=False)


# ------------------------------------------------------------------- helpers


def form_token(session_token: str) -> str:
    """The admin page's anti-forgery token: only someone who holds the session (which
    page scripts and other sites can't read) can make it."""
    return hmac.new(session_token.encode(), b"otc-admin-form", hashlib.sha256).hexdigest()


def _signin(request: Request) -> SignIn | None:
    signin: SignIn | None = getattr(request.app.state, "signin", None)
    return signin


def _store(request: Request) -> AccountStore | None:
    store: AccountStore | None = request.app.state.accounts
    return store


def _limited(request: Request) -> bool:
    limit: ClientRateLimit = request.app.state.signin_limit
    return limit.retry_after(client_address(request)) is not None


def _message_page(
    title: str,
    text: str,
    *,
    status: int,
    again: bool = True,
    action: tuple[str, str] | None = None,
    aside: str = "",
) -> HTMLResponse:
    """What happened, then the one thing to do next (``action``: address and label;
    ``again`` alone is "Sign in again"). ``aside`` is a second, smaller case."""
    if action is None and again:
        action = ("/auth/google/start", "Sign in again")
    button = (
        ""
        if action is None
        else f'<p><a class="button primary" href="{html.escape(action[0])}">{action[1]}</a></p>'
    )
    more = f"<p>{html.escape(aside)}</p>" if aside else ""
    return page(
        title,
        f"<h1>{html.escape(title)}</h1><p>{html.escape(text)}</p>{button}{more}",
        status=status,
        block=True,
    )


def _again(flow: Flow, label: str) -> tuple[str, str]:
    """A new sign-in that comes back to where this one was going."""
    return (f"/auth/google/start?{urlencode({'next': flow.next_path})}", label)


def _not_an_iphone(request: Request) -> bool:
    """Windows and Android say so. An iPad can call itself a Mac, so Macs keep the line."""
    agent = request.headers.get("user-agent", "")
    return "Android" in agent or "Windows" in agent


def _set_cookie(response: Response, name: str, value: str, max_age: int) -> None:
    response.set_cookie(
        name, value, max_age=max_age, path="/", secure=True, httponly=True, samesite="lax"
    )


def _clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, path="/", secure=True, httponly=True, samesite="lax")


# --------------------------------------------------------------- the sign-in


@router.get("/auth/google/start")
def start(
    request: Request,
    next_path: Annotated[str | None, Query(alias="next", max_length=512)] = None,
    client: Annotated[str | None, Query(max_length=20)] = None,
    redirect_uri: Annotated[str | None, Query(max_length=200)] = None,
    code_challenge: Annotated[str | None, Query(max_length=128)] = None,
    state: Annotated[str | None, Query(max_length=128)] = None,
) -> Response:
    signin = _signin(request)
    if signin is None:
        return _message_page(
            "Sign-in is not set up",
            "This server does not have Sign in with Google turned on yet.",
            status=404,
            again=False,
        )
    if _limited(request):
        return _message_page(
            "Too many tries", "Wait a minute, then try again.", status=429, again=False
        )
    if client == "extension":
        try:
            url = signin.start_extension(
                redirect_uri or "", code_challenge or "", state or "", request_address(request)
            )
        except SignInError as exc:
            return _message_page("Sign-in refused", str(exc), status=400, again=False)
        return RedirectResponse(url, status_code=302)
    tag = link_tag(request.query_params.getlist("from"))
    tried = request.query_params.getlist("tried") == ["1"]
    url, binding = signin.start_web(
        next_path, tag=tag, tried=tried, address=request_address(request)
    )
    response = RedirectResponse(url, status_code=302)
    _set_cookie(response, FLOW_COOKIE, binding, int(FLOW_SECONDS))
    return response


@router.get("/auth/google/callback")
async def callback(
    request: Request,
    state: Annotated[str | None, Query(max_length=128)] = None,
    code: Annotated[str | None, Query(max_length=2048)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> Response:
    signin = _signin(request)
    store = _store(request)
    if signin is None or store is None:
        return _message_page(
            "Sign-in is not set up", "This server can't sign anyone in.", status=404, again=False
        )
    try:
        flow = signin.take_flow(state, request.cookies.get(FLOW_COOKIE))
    except MissingFlowCookieError:
        return _message_page(
            "Sign-in didn't finish",
            "This sign-in was started in another browser, or its cookie was blocked. "
            "Allow cookies for this site, then try again.",
            status=400,
            action=("/auth/google/start", "Try again"),
            aside="" if _not_an_iphone(request) else IPHONE_WAY,
        )
    except SignInError as exc:
        return _message_page("Sign-in didn't finish", str(exc), status=400)
    if error is not None:
        return _refused(
            flow,
            "cancelled",
            "Sign-in was cancelled",
            "Nothing was changed.",
            400,
            action=_again(flow, "Try again"),
        )
    try:
        user = await signin.google_user(code or "", flow)
    except SignInError as exc:
        return _refused(
            flow, "failed", "Sign-in didn't finish", str(exc), 400, action=_again(flow, "Try again")
        )
    source = "extension" if flow.for_extension else flow.tag or "direct"
    try:
        account = await asyncio.to_thread(
            store.admit_google,
            user.subject,
            user.email,
            on_new=partial(
                usage.signed_up,
                request.app,
                user.email.strip().lower(),
                source,
                tried=flow.tried,
            ),
        )
    except SignInRefusedError as exc:
        usage.turned_away(request.app, exc.reason)
        label = _NEXT[exc.reason]
        action = None if label is None else _again(flow, label)
        return _refused(flow, *_REFUSALS[exc.reason](user.email), action=action)
    except AccountError as exc:
        return _refused(
            flow, "failed", "Sign-in didn't finish", str(exc), 409, action=_again(flow, "Try again")
        )
    if account.disabled:
        return _refused(
            flow,
            "disabled",
            "Account turned off",
            "This account has been turned off. To ask why, send a report.",
            403,
            action=("/app/problem/", "Report a problem"),
        )
    log.info(
        "account %s signed in with Google (%s)",
        account.id,
        "extension" if flow.for_extension else "web",
    )
    if flow.for_extension:
        query = urlencode({"code": signin.handoff(account.id, flow), "state": flow.client_state})
        return RedirectResponse(f"{flow.redirect}?{query}", status_code=302)
    _, token = await asyncio.to_thread(store.start_session, account.id, "web")
    response = RedirectResponse(flow.next_path, status_code=303)
    _set_cookie(response, SESSION_COOKIE, token, int(SESSION_MAX.total_seconds()))
    _clear_cookie(response, FLOW_COOKIE)
    return response


def _not_invited(email: str) -> tuple[str, str, str, int]:
    return (
        "not_invited",
        "Handcuff is invite only",
        f"{email} isn't on the invite list. Ask whoever invited you to add it, "
        "or use an account that is on it.",
        403,
    )


def _full(_email: str) -> tuple[str, str, str, int]:
    return (
        "full",
        "Handcuff is full right now",
        "It isn't taking new people for now, so check back later. Nothing about you was "
        "kept. If you already have an account, sign in with that one.",
        503,
    )


def _full_today(_email: str) -> tuple[str, str, str, int]:
    return (
        "full_today",
        "Handcuff is full for today",
        "Try again tomorrow. Nothing about you was kept. If you already have an account, "
        "sign in with that one.",
        503,
    )


def _made_today(_email: str) -> tuple[str, str, str, int]:
    return (
        "made_today",
        "Your account was deleted today",
        "Your account was deleted today. You can sign up again tomorrow.",
        403,
    )


_REFUSALS = {
    "not_invited": _not_invited,
    "full": _full,
    "full_today": _full_today,
    "made_today": _made_today,
}
"""A sign-in check's refusal -> the reason the extension is told, and the page's title,
text and status. No waiting list: nothing about a refused person is stored."""

_NEXT: dict[str, str | None] = {
    "not_invited": "Use another account",
    "full": "Use another account",
    "full_today": "Use another account",
    "made_today": None,  # the line says to come back tomorrow; "Back to Handcuff" is under it
}
"""The button under each refusal. Google asks which account every time."""


def _refused(
    flow: Flow,
    reason: str,
    title: str,
    text: str,
    status: int,
    *,
    action: tuple[str, str] | None = None,
) -> Response:
    """A sign-in that ends without a session: the extension is told why at its own
    address (its page shows it); a browser gets a page."""
    if flow.for_extension:
        query = urlencode({"error": reason, "state": flow.client_state})
        return RedirectResponse(f"{flow.redirect}?{query}", status_code=302)
    response = _message_page(title, text, status=status, again=False, action=action)
    _clear_cookie(response, FLOW_COOKIE)
    return response


class TokenRequest(DomainModel):
    code: str = Field(min_length=1, max_length=128)
    verifier: str = Field(min_length=43, max_length=128)


class SessionOut(DomainModel):
    token: str
    """The session token: sent as ``Authorization: Bearer`` and in a channel's hello."""
    email: str
    expires_in_days: int


@router.post("/auth/extension/token", response_model=SessionOut)
def extension_token(body: TokenRequest, request: Request) -> SessionOut:
    signin = _signin(request)
    store = _store(request)
    if signin is None or store is None:
        raise HTTPException(status_code=404, detail="Sign-in is not set up on this server.")
    if _limited(request):
        raise HTTPException(status_code=429, detail="Too many tries; wait a minute.")
    account_id = signin.redeem(body.code, body.verifier)
    account = store.account_by_id(account_id) if account_id is not None else None
    if account is None or account.disabled or account.email is None:
        raise HTTPException(
            status_code=401, detail="That sign-in code is not valid. Sign in again."
        )
    session, token = store.start_session(account.id, "extension")
    days = (session.expires_at - session.created_at).days
    return SessionOut(token=token, email=account.email, expires_in_days=days)


class Me(DomainModel):
    signed_in: bool
    email: str | None = None
    name: str | None = None
    admin: bool = False
    google: bool
    """Whether Sign in with Google is set up on this server."""
    signup: Literal["invite", "open", "full"] = "invite"
    """``invite``: only invited people may sign up; ``open``: anyone may; ``full``: open,
    but at a cap right now. Pages word themselves by it."""
    features: list[str] = Field(default_factory=list)
    """The switchable features that are on for this person, sorted; signed out, only
    those open to strangers. A page uses it only to show or hide things: the server
    checks every feature itself."""
    front_results: bool = False
    """Whether the public front page may show the replay results (a server setting, off by
    default)."""
    extension: bool = False
    """Whether the browser extension has ever signed in to this account. A page then says
    what is left to do instead of telling its owner to get it."""
    stats_public: bool = False
    """Whether the results and Strategies pages open without signing in (a server setting)."""


def _session_account(request: Request, token: str | None) -> Account | None:
    store = _store(request)
    if store is None or not token or not looks_like_session(token):
        return None
    session = store.session_for(token)
    return store.account_by_id(session.account_id) if session is not None else None


@router.get("/auth/me", response_model=Me)
def me(request: Request) -> Me:
    google = _signin(request) is not None
    if _limited(request):
        raise HTTPException(status_code=429, detail="Too many requests; wait a minute.")
    store = _store(request)
    signup = store.signup_stats().state if store is not None else "invite"
    results = request.app.state.settings.front_results
    stats = request.app.state.settings.stats_public
    account = _session_account(request, bearer(request) or cookie_session(request))
    features: Features = request.app.state.features
    if account is None:
        return Me(
            signed_in=False,
            google=google,
            signup=signup,
            front_results=results,
            stats_public=stats,
            features=features.names_for_strangers(),
        )
    admins: frozenset[str] = request.app.state.settings.admin_email_set
    if store is not None:
        store.note_use(account.id)  # an open page is use (ontheclock.unused_accounts)
    return Me(
        signed_in=True,
        features=features.names_on(account),
        email=account.email,
        name=account.name,
        admin=account.email in admins,
        extension=store is not None and store.used_extension(account.id),
        google=google,
        signup=signup,
        front_results=results,
        stats_public=stats,
    )


@router.post("/auth/signout", status_code=204)
def signout(request: Request) -> Response:
    store = _store(request)
    token = bearer(request) or cookie_session(request)
    account = _session_account(request, token)
    ours = same_origin(request)  # the cookie of a sign-in under way is not another site's to end
    _stop_connecting_yahoo(
        request,
        None if account is None else account.id,
        request.cookies.get(YAHOO_FLOW_COOKIE) if ours else None,
    )
    if store is not None and token:
        store.end_session(token)
    response = Response(status_code=204)
    _clear_cookie(response, SESSION_COOKIE)
    if ours:
        _clear_cookie(response, YAHOO_FLOW_COOKIE)
    return response


def _stop_connecting_yahoo(
    request: Request, account_id: int | None, binding: str | None = None
) -> None:
    """End a Yahoo sign-in that is under way: whoever comes back from Yahoo's page may be
    someone else. A Yahoo account already connected stays connected."""
    accounts: YahooAccounts | None = getattr(request.app.state, "yahoo_accounts", None)
    if accounts is not None:
        accounts.stop_connecting(account_id, binding)


class SignedOutElsewhere(DomainModel):
    sessions_ended: int
    phones_removed: int


@router.post("/auth/signout-others", response_model=SignedOutElsewhere)
async def signout_others(request: Request) -> SignedOutElsewhere:
    """Sign out everywhere else: ends the account's other sessions and turns its phone
    alerts off. The session that asks stays signed in."""
    store = _store(request)
    token = bearer(request) or cookie_session(request)
    if cookie_session(request) is not None and not same_origin(request):
        raise HTTPException(status_code=403, detail="not from this site")
    account = _session_account(request, token)
    if store is None or token is None or account is None:
        raise HTTPException(status_code=401, detail="sign in first")
    _stop_connecting_yahoo(request, account.id)
    ended = await asyncio.to_thread(store.end_other_sessions, account.id, token)
    removed = await asyncio.to_thread(_remove_phones, request, account.id)
    return SignedOutElsewhere(sessions_ended=ended, phones_removed=removed)


class SignOutOne(DomainModel):
    session: Annotated[int, Field(ge=1, le=2**53)]
    """The sign-in's number, from ``GET /api/v1/account``."""


def _signed_in_asker(request: Request) -> Account:
    """The account of the session this request carries, from our own pages only. An access
    key is not a sign-in. A dependency, so a stranger is refused before the body is read."""
    if _limited(request):
        raise HTTPException(status_code=429, detail="Too many requests; wait a minute.")
    if cookie_session(request) is not None and not same_origin(request):
        raise HTTPException(status_code=403, detail="not from this site")
    account = _session_account(request, bearer(request) or cookie_session(request))
    if account is None:
        raise HTTPException(status_code=401, detail="sign in first")
    return account


@router.post("/auth/signout-one", status_code=204)
async def signout_one(
    body: SignOutOne,
    request: Request,
    account: Annotated[Account, Depends(_signed_in_asker)],
) -> Response:
    """End one sign-in of the asker's account. A number that isn't there and one that is
    someone else's get the same 404. Phone alerts are not touched: they belong to phones."""
    store = _store(request)
    ended = store is not None and await asyncio.to_thread(
        store.end_session_numbered, account.id, body.session
    )
    if not ended:
        raise HTTPException(status_code=404, detail="That sign-in has already ended.")
    _stop_connecting_yahoo(request, account.id)
    return Response(status_code=204)


def _remove_phones(request: Request, account_id: int) -> int:
    """Take every phone of the account off alerts (none when alerts are not set up)."""
    held: PushStore | None = getattr(request.app.state, "alerts_store", None)
    return 0 if held is None else held.remove_all(account_id)


# ------------------------------------------------------------- the admin page


def _admin(request: Request) -> tuple[AccountStore, str] | Response:
    """The store and the admin's session token, or the page to answer with instead."""
    store = _store(request)
    if store is None:
        return _message_page(
            "No accounts", "Accounts are not set up on this server.", status=404, again=False
        )
    token = request.cookies.get(SESSION_COOKIE)
    account = _session_account(request, token)
    if account is None or token is None:
        return RedirectResponse("/auth/google/start?next=/admin", status_code=303)
    if account.email not in request.app.state.settings.admin_email_set:
        return _message_page(
            "Not for you", "Only the server's operator can open this page.", status=403, again=False
        )
    return store, token


ADMIN_PAGE_SIZE = 100
"""Accounts shown at once on ``/admin``: it stays usable with thousands."""


@router.get("/admin")
def admin_page(
    request: Request,
    note: Annotated[str | None, Query(max_length=200)] = None,
    page: Annotated[int, Query(ge=0, le=1000)] = 0,
) -> Response:
    checked = _admin(request)
    if isinstance(checked, Response):
        return checked
    store, token = checked
    reports = getattr(request.app.state, "problems", None)
    waiting = reports.open_count() if reports is not None and reports.on else None
    return _admin_html(
        store,
        form_token(token),
        note,
        page,
        request.app.state.features,
        forget_after_days=request.app.state.settings.forget_after_days,
        open_reports=waiting,
    )


def _admin_html(
    store: AccountStore,
    csrf: str,
    note: str | None,
    page_number: int = 0,
    features: Features | None = None,
    *,
    forget_after_days: int = 0,
    open_reports: int | None = None,
) -> HTMLResponse:
    def form(action: str, label: str, fields: dict[str, str], *, quiet: bool = True) -> str:
        hidden = "".join(
            f'<input type="hidden" name="{html.escape(k)}" value="{html.escape(v)}">'
            for k, v in {**fields, "csrf": csrf, "page": str(page_number)}.items()
        )
        css = "button quiet" if quiet else "button"
        return (
            f'<form class="inline" method="post" action="{action}">{hidden}'
            f'<button class="{css}" type="submit">{html.escape(label)}</button></form>'
        )

    shown, pages = store.accounts_page(page_number, ADMIN_PAGE_SIZE)
    page_number = min(max(page_number, 0), pages - 1)
    stats = store.signup_stats()
    allowed = (
        "".join(
            f"<tr><td>{html.escape(entry.email)}</td>"
            f"<td>{form('/admin/disallow', 'Remove', {'email': entry.email})}</td></tr>"
            for entry in store.owner_invites()
        )
        or '<tr><td colspan="2">Nobody yet. Your own email is always allowed.</td></tr>'
    )
    chosen = (
        []
        if features is None
        else [name for name in sorted(features.catalog) if features.level(name) == "chosen"]
    )
    ticked = store.features_of([account.id for account in shown]) if chosen else {}
    rows = []
    for account in shown:
        sessions = len(store.sessions_of(account.id))
        seen = account.last_seen_at.strftime("%b %d") if account.last_seen_at else "never"
        toggle = (
            form("/admin/enable", "Turn on", {"name": account.name})
            if account.disabled
            else form("/admin/disable", "Turn off", {"name": account.name})
        )
        signout_form = (
            form("/admin/signout", "Sign out", {"name": account.name}) if sessions else ""
        )
        marks = " ".join(
            form(
                "/admin/feature",
                f"{name}: {'on' if name in ticked.get(account.id, ()) else 'off'}",
                {
                    "name": account.name,
                    "feature": name,
                    "on": "0" if name in ticked.get(account.id, ()) else "1",
                },
            )
            for name in chosen
        )
        rows.append(
            f"<tr><td>{html.escape(account.name)}</td>"
            f"<td>{html.escape(account.email or 'key only')}</td>"
            f"<td>{seen}</td><td>{sessions}</td><td>{marks}</td>"
            f"<td>{signout_form} {toggle}</td></tr>"
        )
    open_note = (
        "<strong>Sign-up is open</strong>: people let in by the open door are not listed here, "
        "and removing someone only signs them out; they can sign in again. To keep someone "
        "out, use <em>Turn off</em> on their account below."
        if stats.open
        else ""
    )
    note_html = f'<p class="note" role="status">{html.escape(note)}</p>' if note else ""
    reports_html = (
        ""
        if open_reports is None
        else f'<p><a href="/admin/problems">Problem reports: {open_reports} open</a></p>'
    )
    body = f"""<h1>{PRODUCT_NAME} admin</h1>{note_html}{reports_html}
<p><a href="/admin/usage">Usage: sign-ups, active people and what they use</a></p>
<h2>Invite list</h2>
<p>People whose Google email is here can sign in. Removing one signs them out at once.
{open_note}</p>
<form method="post" action="/admin/allow">
<input type="hidden" name="csrf" value="{html.escape(csrf)}">
<input type="hidden" name="page" value="{page_number}">
<label>Email <input type="email" name="email" required maxlength="254" autocomplete="off"></label>
<button class="button" type="submit">Add</button></form>
<table><thead><tr><th>Email</th><th></th></tr></thead><tbody>{allowed}</tbody></table>
<h2>Accounts</h2>
<p>Sign-up is <strong>{"open" if stats.open else "invite only"}</strong>.
{stats.accounts} of {stats.max_accounts} places used (invited people skip the cap);
{stats.new_today} of {stats.new_per_day} new today (UTC); {stats.seen_7_days} seen in the
last 7 days. To change these, see docs/DEPLOY.md, "Opening sign-up".</p>
<p>{_unused_line(store, forget_after_days)}</p>
<table><thead><tr><th>Name</th><th>Email</th><th>Last seen</th><th>Signed in</th>
<th>{"Features" if chosen else ""}</th><th></th>
</tr></thead>
<tbody>{"".join(rows) or '<tr><td colspan="6">No accounts yet.</td></tr>'}</tbody></table>
{_pager(page_number, pages)}
<p><a href="/app/">Back to the draft page</a></p>"""
    return page("Admin", body, back=False)


def _unused_line(store: AccountStore, days: int) -> str:
    """Numbers only: how many accounts the removal of unused ones would take."""
    rule = (
        f"Unused accounts are removed after {days} days."
        if days
        else "Removing unused accounts is off."
    )
    asked = days or unused_accounts.SUGGESTED_DAYS
    try:
        count = str(unused_accounts.would_be_removed(store, asked))
    except CannotJudgeError:
        count = "can't tell (see the server's log)"
    return f"{rule} Would be removed in the next 30 days at {asked} days: {count}."


def _pager(page: int, pages: int) -> str:
    if pages <= 1:
        return ""
    links = []
    if page > 0:
        links.append(f'<a href="/admin?page={page - 1}">Previous 100</a>')
    if page < pages - 1:
        links.append(f'<a href="/admin?page={page + 1}">Next 100</a>')
    return f"<p>Page {page + 1} of {pages}. {' · '.join(links)}</p>"


async def _admin_form(request: Request) -> tuple[AccountStore, dict[str, str]] | Response:
    """The store and the posted form of an admin action, once it is checked to be the
    admin's own, from the admin page."""
    if not same_origin(request):
        return _message_page("Refused", "Cross-site request refused.", status=403, again=False)
    checked = _admin(request)
    if isinstance(checked, Response):
        return checked
    store, token = checked
    length = request.headers.get("content-length", "")
    if not length.isdecimal() or int(length) > MAX_FORM_BYTES:
        return _message_page("Refused", "That form is too big.", status=413, again=False)
    body = (await request.body())[:MAX_FORM_BYTES].decode("utf-8", "replace")
    fields = {key: values[0] for key, values in parse_qs(body).items() if values}
    if not hmac.compare_digest(fields.get("csrf", ""), form_token(token)):
        return _message_page(
            "Refused", "The page was out of date. Open it again.", status=403, again=False
        )
    return store, fields


def _back(note: str, fields: dict[str, str] | None = None) -> RedirectResponse:
    """Back to the admin page, on the page of accounts the person was looking at."""
    query = {"note": note}
    page = (fields or {}).get("page", "")
    if page.isdecimal() and 0 < int(page) <= 1000:
        query["page"] = page
    return RedirectResponse(f"/admin?{urlencode(query)}", status_code=303)


@router.post("/admin/allow")
async def admin_allow(request: Request) -> Response:
    checked = await _admin_form(request)
    if isinstance(checked, Response):
        return checked
    store, fields = checked
    try:
        entry = await asyncio.to_thread(store.allow_email, fields.get("email", ""))
    except AccountError as exc:
        return _back(str(exc), fields)
    return _back(f"Added {entry.email}.", fields)


@router.post("/admin/disallow")
async def admin_disallow(request: Request) -> Response:
    checked = await _admin_form(request)
    if isinstance(checked, Response):
        return checked
    store, fields = checked
    email = fields.get("email", "")
    try:
        account_id = await asyncio.to_thread(store.id_with_email, email)
        ended = await asyncio.to_thread(store.disallow_email, email)
        if account_id is not None and normal_email(email) not in store.always_allowed:
            await asyncio.to_thread(_remove_phones, request, account_id)
    except AccountError as exc:
        return _back(str(exc), fields)
    return _back(f"Removed. {ended} sign-in(s) ended.", fields)


@router.post("/admin/signout")
async def admin_signout(request: Request) -> Response:
    checked = await _admin_form(request)
    if isinstance(checked, Response):
        return checked
    store, fields = checked
    name = fields.get("name", "")
    try:
        ended = await asyncio.to_thread(store.end_sessions, name)
        account_id = await asyncio.to_thread(store.id_named, name)
        if account_id is not None:
            _stop_connecting_yahoo(request, account_id)
            await asyncio.to_thread(_remove_phones, request, account_id)
    except AccountError as exc:
        return _back(str(exc), fields)
    return _back(f"Signed out of {ended} place(s).", fields)


@router.post("/admin/feature")
async def admin_feature(request: Request) -> Response:
    """Tick or untick a feature for one account. Only a feature whose level is ``chosen``
    can be ticked: the page offers nothing else, and a hand-made post gets the same
    answer."""
    checked = await _admin_form(request)
    if isinstance(checked, Response):
        return checked
    store, fields = checked
    features: Features = request.app.state.features
    feature = fields.get("feature", "")
    if feature not in features.catalog or features.level(feature) != "chosen":
        return _back("That feature can't be given to chosen accounts.", fields)
    if fields.get("on") not in ("0", "1"):
        return _back("Say whether to turn it on or off.", fields)
    on = fields["on"] == "1"
    try:
        await asyncio.to_thread(store.set_feature, fields.get("name", ""), feature, on)
    except AccountError as exc:
        return _back(str(exc), fields)
    name = fields.get("name", "").strip()
    return _back(f"{feature} turned {'on' if on else 'off'} for {name}.", fields)


@router.post("/admin/disable")
async def admin_disable(request: Request) -> Response:
    return await _toggle(request, disabled=True)


@router.post("/admin/enable")
async def admin_enable(request: Request) -> Response:
    return await _toggle(request, disabled=False)


async def _toggle(request: Request, *, disabled: bool) -> Response:
    checked = await _admin_form(request)
    if isinstance(checked, Response):
        return checked
    store, fields = checked
    try:
        account = await asyncio.to_thread(store.set_disabled, fields.get("name", ""), disabled)
    except AccountError as exc:
        return _back(str(exc), fields)
    return _back(f"{account.name} turned {'off' if disabled else 'on'}.", fields)


INCLUDE = placed_by_hand
