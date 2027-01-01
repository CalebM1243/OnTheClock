"""Every route the server has refuses a caller with no key, except a short list that is
public on purpose.

Many threads add routes. Each route file closes itself (``require_token``, an admin or
models token, a sign-in check), and each has its own tests, but nothing checked the
whole: a new router included without its ``dependencies`` would be open to anyone who
knows the address. This test asks every route, with every feature turned on, without a
key, and fails on any that answers, naming it. A route that should be public goes in
:data:`PUBLIC` with its reason.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute, APIWebSocketRoute
from fastapi.testclient import TestClient
from pydantic import SecretStr
from starlette.routing import BaseRoute, Mount, Route
from starlette.websockets import WebSocketDisconnect

from ontheclock.api.search import PAGES
from ontheclock.config import Settings
from ontheclock.main import create_app

# (method, path) -> why it may answer a caller with no key. Not here on purpose: the
# stats and strategies data (/api/v1/stats, /api/v1/strategies), which the owner's
# ONTHECLOCK_STATS_PUBLIC switch opens; off (the default, and here) they need a key.
PUBLIC: dict[tuple[str, str], str] = {
    ("GET", "/"): "redirects to the dashboard",
    ("GET", "/robots.txt"): "tells search engines which pages to list",
    ("GET", "/sitemap.xml"): "the public pages, for search engines; only while listed",
    **{
        ("GET", page.path): "a public page, served with its full address in its head"
        for page in PAGES
    },
    ("GET", "/healthz"): "liveness; details only with the status token (#225)",
    ("GET", "/favicon.ico"): "the app's own icon, a public file (#1166)",
    ("GET", "/auth/google/start"): "starts Sign in with Google",
    ("GET", "/auth/google/callback"): "Google sends the person back here",
    ("GET", "/auth/yahoo/callback"): "Yahoo sends the person back here; needs the one-use "
    "state and the cookie of the browser that left",
    ("POST", "/auth/extension/token"): "trades a one-time sign-in code for a key",
    ("GET", "/auth/me"): "says whether this browser is signed in (no data otherwise)",
    ("POST", "/auth/signout"): "ends this browser's own session",
    ("GET", "/admin"): "redirects to sign-in; the page needs an operator session",
    # The Claude connector's OAuth steps (#1145): each checks what it is sent itself.
    ("GET", "/.well-known/oauth-protected-resource"): "public discovery document",
    ("GET", "/.well-known/oauth-protected-resource/mcp"): "public discovery document",
    ("GET", "/.well-known/oauth-authorization-server"): "public discovery document",
    ("GET", "/oauth/authorize"): "checks the request, then sends the person to sign in",
    ("GET", "/oauth/continue"): "signs the person in with Google first; its page needs a session",
    ("POST", "/oauth/consent"): "needs a session, this site's origin and a form token",
    ("POST", "/oauth/token"): "trades a one-use code or refresh token; PKCE-checked",
    ("POST", "/oauth/revoke"): "ends a connection only for the token it is sent",
    ("GET", "/oauth/connections"): "needs a browser session (answers 401 without one)",
    ("POST", "/oauth/disconnect"): "needs a browser session, this site's origin and a token",
    ("GET", "/admin/usage"): "redirects to sign-in; the page needs an operator session",
    ("GET", "/api/v1/draft-class"): "a year's combine numbers and draft places, from "
    "public nflverse files, for the public draft class page; no account or league in it (#2234)",
    ("GET", "/api/v1/milestones"): "NFL players' season numbers, birthdays and former "
    "clubs, from public stats; no account or league in it (#2219)",
    ("GET", "/api/v1/handcuffs"): "each NFL team's first two running backs, from public "
    "depth charts, for the public handcuffs page; no account or league in it (#1378)",
    ("GET", "/admin/problems"): "redirects to sign-in; the page needs an operator session",
    ("POST", "/admin/problems/handled"): "redirects to sign-in; needs an operator session",
    ("POST", "/admin/problems/reopen"): "redirects to sign-in; needs an operator session",
    ("POST", "/admin/problems/delete"): "redirects to sign-in; needs an operator session",
    ("POST", "/api/v1/page-errors"): "a page that broke, maybe for someone signed out: same "
    "origin or a right key, 1 kB, fixed lists only, limits per address and day (#1345)",
    ("GET", "/api/v1/problems/about"): "the server's version and whether reports are on, "
    "for the report page (nothing else)",
    ("POST", "/api/v1/problems"): "a report from someone who may be signed out: same origin "
    "only, 12 kB, every field checked, limits per account, address and day (#1162)",
    ("GET", "/api/v1/recaps/{recap_id}"): "a week recap someone chose to share, by its random "
    "address; team names only, behind the switch recap_link, off by default (#2151)",
    ("GET", "/api/v1/try"): "the try-draft's saved first board, for people without an "
    "account; behind the switch try_draft, off by default (#1185)",
    ("GET", "/api/v1/try/{pack}/{path}"): "one saved board or ending of the try-draft, "
    "behind the same switch (#1185)",
    ("GET", "/api/v1/grade"): "which season's drafts can be graded; behind the switch "
    "grade_draft, off by default (#2108)",
    ("POST", "/api/v1/grade"): "grades a finished Sleeper draft from its id, for people without "
    "an account: digits only, Sleeper's public address only, limits per address, per day and "
    "at once (#2108)",
}
# Not an API route (the MCP app answers it itself): it must refuse a caller with no token.
MCP_PATH = "/mcp"
REFUSED = {401, 403}
# A websocket must close with 4401 (wrong key) before it sends anything.
WEBSOCKET_CLOSED = {4401}
# Only the dev server has these (test_web.py checks production has none).
DEV_DOCS = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
# The built dashboard's static files: public pages; every call they make is an API route.
STATIC_MOUNTS = {"/app"}


def every_feature(tmp_path: Path) -> Settings:
    """Settings that turn on every optional router (sign-in, admin, model uploads,
    captures, draft rewinds, sealed imports)."""
    models = tmp_path / "models"
    models.mkdir()
    dashboard = tmp_path / "dashboard"
    dashboard.mkdir()
    for page in PAGES:
        (dashboard / page.file).parent.mkdir(exist_ok=True)
        (dashboard / page.file).write_text("<!doctype html><title>dashboard</title>")
    return Settings(
        environment="test",
        api_token=SecretStr("s3cret-token"),
        admin_token=SecretStr("a" * 43),
        models_token=SecretStr("m" * 43),
        status_token=SecretStr("t" * 43),
        accounts_db=tmp_path / "accounts.db",
        google_client_id="client-id",
        google_client_secret=SecretStr("client-secret"),
        public_url="https://example.test",
        search_listing=True,
        admin_emails="boss@example.com",
        client_ip_header="X-Real-IP",
        data_key=SecretStr("k" * 44),
        import_salt=SecretStr("ab" * 20),
        models_dir=models,
        model_uploads=True,
        captures_dir=tmp_path / "captures",
        rewind_dir=tmp_path / "rewind",
        dashboard_dir=dashboard,
    )


def walk(routes: list[BaseRoute], prefix: str = "") -> Iterator[tuple[str, BaseRoute]]:
    """(full path, route) for every route, through included routers (FastAPI 0.16x
    keeps an included router whole, as ``_IncludedRouter``)."""
    for route in routes:
        original = getattr(route, "original_router", None)
        if original is not None:
            inner = getattr(getattr(route, "include_context", None), "prefix", "") or ""
            yield from walk(list(original.routes), prefix + inner)
        else:
            yield prefix + str(getattr(route, "path", "")), route


def every_route(app: FastAPI) -> list[tuple[str, BaseRoute]]:
    """Every API and websocket route. Anything else must be a known dev docs route or
    static mount: a new sub-app mount or plain Starlette route fails here, by name."""
    found: list[tuple[str, BaseRoute]] = []
    unchecked: list[str] = []
    for path, route in walk(list(app.routes)):
        if isinstance(route, APIRoute | APIWebSocketRoute):
            found.append((path, route))
        elif not (
            (path in (DEV_DOCS | {MCP_PATH}) and isinstance(route, Route))
            or (path in STATIC_MOUNTS and isinstance(route, Mount))
        ):
            unchecked.append(f"{path} ({type(route).__name__})")
    assert unchecked == [], "routes this test can't check: " + "; ".join(unchecked)
    # If FastAPI changes how it keeps routes, fail loudly rather than check nothing.
    assert len(found) >= 60, f"found only {len(found)} routes: has route walking changed?"
    return found


# Values for path parameters; each parameter gets the first that fits its pattern, so
# a refusal is the key check, not the path's validation.
SAMPLES = (
    "1",
    "0" * 16,
    "0" * 8,
    "espn-" + "0" * 32,
    "yahoo-" + "0" * 32,
    "practice-" + "0" * 32,
    "someone",
    "sleeper",
    "sleeper:4046",
    "471000006288",
    "2025",
    "0" * 64,
    "0" * 32,
)


def concrete(path: str, route: BaseRoute) -> str:
    patterns: dict[str, str] = {}
    dependant = getattr(route, "dependant", None)
    for param in dependant.path_params if dependant is not None else []:
        for meta in param.field_info.metadata:
            if getattr(meta, "pattern", None):
                patterns[param.name] = meta.pattern

    def value(match: re.Match[str]) -> str:
        pattern = patterns.get(match.group(1))
        fitting = [v for v in SAMPLES if pattern is None or re.fullmatch(pattern, v)]
        assert fitting, f"no sample value fits {pattern!r} in {path}: add one to SAMPLES"
        return fitting[0]

    return re.sub(r"\{([^}:]+)[^}]*\}", value, path)


@pytest.fixture
def server(tmp_path: Path) -> Iterator[tuple[FastAPI, TestClient]]:
    app = create_app(every_feature(tmp_path))
    with TestClient(app) as client:
        yield app, client


def open_routes(app: FastAPI, client: TestClient, extra: dict[str, str]) -> list[str]:
    """Routes that answer a caller sending ``extra`` headers (and no real key)."""
    open_ones: list[str] = []
    asked: set[tuple[str, str]] = set()
    for number, (path, route) in enumerate(every_route(app)):
        if not isinstance(route, APIRoute):
            continue
        # Its own address each time, so the wrong-key limit (429) never answers instead.
        headers = {"X-Real-IP": f"10.9.{number // 250}.{number % 250 + 1}", **extra}
        for method in sorted(set(route.methods or ()) - {"HEAD"}):
            asked.add((method, path))
            if (method, path) in PUBLIC:
                continue
            answer = client.request(
                method, concrete(path, route), json={}, headers=headers, follow_redirects=False
            )
            if answer.status_code not in REFUSED:
                open_ones.append(f"{method} {path} -> {answer.status_code}")
    # Every public entry is still a route (a stale entry would hide a renamed one).
    assert set(PUBLIC) <= asked, f"no longer routes: {sorted(set(PUBLIC) - asked)}"
    return open_ones


@pytest.mark.rule
def test_every_http_route_refuses_a_caller_without_a_key(
    server: tuple[FastAPI, TestClient],
) -> None:
    app, client = server
    open_ones = open_routes(app, client, {})
    assert open_ones == [], "routes that answer without a key: " + "; ".join(open_ones)


@pytest.mark.rule
@pytest.mark.parametrize("prefix", ["otm_", "otmr_"])
def test_every_route_refuses_a_connector_shaped_token(
    server: tuple[FastAPI, TestClient], prefix: str
) -> None:
    """The connector's tokens (#1145) open ``/mcp`` only: sent to any other route, even
    well formed, they are just a wrong key."""
    app, client = server
    open_ones = open_routes(app, client, {"Authorization": f"Bearer {prefix}{'A' * 43}"})
    assert open_ones == [], "routes that answer a connector token: " + "; ".join(open_ones)


def test_the_mcp_endpoint_refuses_a_caller_without_a_token(
    server: tuple[FastAPI, TestClient],
) -> None:
    app, client = server
    assert any(getattr(route, "path", None) == MCP_PATH for route in app.routes)
    for headers in (
        {},
        {"Authorization": "Bearer s3cret-token"},  # the shared API token
        {"Authorization": "Bearer otm_" + "A" * 43},
    ):
        answer = client.post(MCP_PATH, json={}, headers={**headers, "X-Real-IP": "10.8.0.1"})
        assert answer.status_code == 401
        assert "resource_metadata" in answer.headers["www-authenticate"]


@pytest.mark.rule
def test_every_websocket_closes_on_a_caller_without_a_key(
    server: tuple[FastAPI, TestClient],
) -> None:
    app, client = server
    sockets = [(p, r) for p, r in every_route(app) if isinstance(r, APIWebSocketRoute)]
    assert len(sockets) >= 3
    for path, route in sockets:
        with client.websocket_connect(concrete(path, route)) as socket:
            socket.send_json({"token": "wrong"})
            with pytest.raises(WebSocketDisconnect) as closed:
                socket.receive_json()
        assert closed.value.code in WEBSOCKET_CLOSED, f"{path} closed with {closed.value.code}"


@pytest.mark.rule
def test_public_routes_give_nothing_away(server: tuple[FastAPI, TestClient]) -> None:
    _, client = server
    # /healthz says only its status without the status token.
    assert client.get("/healthz").json() == {"status": "ok"}
    # /auth/me says only that nobody is signed in.
    me = client.get("/auth/me").json()
    assert me["signedIn"] is False
    assert me["email"] is None
