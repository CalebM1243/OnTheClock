"""What every HTTP response carries, and the phone dashboard's static files.

The API answers JSON that only its own clients read, and the dashboard is a page that
keeps an API key in its origin's storage, so both are locked down as far as they go:

* every request: a body of at most 2 MB, far less without a key, that must arrive in
  time (:mod:`ontheclock.api.body_limit`);
* every response: ``nosniff``, no referrer, never framed, and (in production, which is
  only ever served over https by the host) HSTS;
* API responses: ``Cache-Control: no-store`` (advice is per account and changes every
  pick) and a CSP that allows nothing, since JSON is never a page;
* the dashboard (``/app/``): the CSP its build was made for (``clients/`` documents it):
  its own scripts, connections, app manifest and service worker only, inline styles,
  ``data:`` images. Its ``index.html``
  is revalidated on every load, so a deploy reaches phones at once, and its hashed
  assets are cached for a year.

``/`` sends a browser to ``/app/`` when the dashboard is served.
"""

from __future__ import annotations

import mimetypes
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import HTTPConnection

from ontheclock.api.body_limit import BodyLimit
from ontheclock.api.earlier_assets import AssetFiles
from ontheclock.api.pages import missing_page, wants_missing_page
from ontheclock.api.security import holds_a_key

DASHBOARD_PATH = "/app"
THEME_INIT_HASH = "sha256-+V8iH/tvOE/mWky5zl0fBy4GtGgTLPDG0i2BmoQsPrY="
"""The one inline script the pages carry: it puts the saved light/dark choice on ``<html>``
before the first paint, so there is no flash. Its source is ``clients/src/site/theme-init.js``
(put inline by ``scripts/theme-init-plugin.mjs``); tests on both sides compare this hash
with that file. If the two drift apart, only the saved choice stops working, never the page."""

PICTURE_HOSTS = "https://a.espncdn.com https://sleepercdn.com"
"""The two image servers the player pictures come from (``ONTHECLOCK_PLAYER_PICTURES``)."""


def dashboard_csp(*, pictures: bool = True) -> str:
    """The dashboard's policy. With ``pictures`` off, the two image servers are left out, so
    the browser never asks them for anything and every player shows his letters."""
    images = f"'self' data: {PICTURE_HOSTS}" if pictures else "'self' data:"
    return (
        f"default-src 'none'; script-src 'self' '{THEME_INIT_HASH}'; connect-src 'self'; "
        f"img-src {images}; "
        "media-src 'self'; style-src 'unsafe-inline'; font-src 'self'; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'self'; "
        # The home-screen app and the worker that shows phone alerts (docs/ALERTS.md).
        "manifest-src 'self'; worker-src 'self'"
    )


DASHBOARD_CSP = dashboard_csp()
API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
HSTS = "max-age=31536000"
"""A year. No ``includeSubDomains``: the server doesn't know what else its domain runs."""

_COMMON = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}


ROBOTS_TXT = (
    "User-agent: *\n"
    "Allow: /$\n"
    "Allow: /app/$\n"
    "Allow: /app/assets/\n"
    "Allow: /app/share.png\n"
    "Allow: /app/front-panel.jpg\n"
    "Allow: /app/icons/\n"
    "Allow: /app/guide/\n"
    "Allow: /app/privacy/\n"
    "Allow: /app/terms/\n"
    "Disallow: /\n"
)
"""What search engines may list: the front page, the guide, the privacy notice and the
terms, plus the scripts and pictures the front page is drawn from (it is built by its
scripts, so a crawler that can't fetch them sees an empty page). Everything else (the
pages that need a league, the API, ``/admin``) is kept out. Robots rules are a request,
not a lock: every other page still asks for a sign-in."""


def _is_dashboard(path: str) -> bool:
    return path == DASHBOARD_PATH or path.startswith(DASHBOARD_PATH + "/")


def add_security_headers(app: FastAPI, *, hsts: bool, pictures: bool = True) -> None:
    add_missing_page(app)
    # The body ceiling first, so it runs inside the headers and a 413 carries them too.
    dashboard_policy = dashboard_csp(pictures=pictures)
    app.add_middleware(BodyLimit, known=lambda scope: holds_a_key(HTTPConnection(scope)))

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        headers = response.headers
        for name, value in _COMMON.items():
            headers.setdefault(name, value)
        if hsts:
            headers.setdefault("Strict-Transport-Security", HSTS)
        path = request.url.path
        if getattr(request.state, "server_page", False):
            pass  # a page the server made (e.g. "no such page"): it set its own policy
        elif _is_dashboard(path):
            headers["Content-Security-Policy"] = dashboard_policy
            # Built scripts carry a hash in their name, fonts a version: neither changes.
            kept = (DASHBOARD_PATH + "/assets/", DASHBOARD_PATH + "/fonts/")
            if path.startswith(kept) and response.status_code == 200:
                headers["Cache-Control"] = "public, max-age=31536000, immutable"
            else:
                headers["Cache-Control"] = "no-cache"
        else:
            headers.setdefault("Content-Security-Policy", API_CSP)
            headers.setdefault("Cache-Control", "no-store")
        return response


def mount_dashboard(app: FastAPI, folder: Path, earlier: Path | None = None) -> None:
    """Serve the built dashboard at ``/app/``. Refuses to start without its
    ``index.html``, so a wrong path is found at deploy, not by the first visitor.
    With ``earlier``, scripts of earlier builds kept there are served too."""
    if not (folder / "index.html").is_file():
        raise RuntimeError(
            f"ONTHECLOCK_DASHBOARD_DIR has no index.html ({folder}): build it with "
            "`npm run build:dashboard` in clients/"
        )
    mimetypes.add_type("application/manifest+json", ".webmanifest")
    # follow_symlink stays off: nothing outside the folder is ever served.
    if earlier is not None:
        # Before the whole folder's mount, which would answer 404 itself.
        scripts = AssetFiles(folder / "assets", earlier)
        app.mount(DASHBOARD_PATH + "/assets", scripts, name="dashboard-assets")
    app.mount(DASHBOARD_PATH, StaticFiles(directory=folder, html=True), name="dashboard")

    add_favicon(app, folder)

    @app.get("/", include_in_schema=False)
    async def home() -> RedirectResponse:
        return RedirectResponse(DASHBOARD_PATH + "/", status_code=307)

    @app.get("/robots.txt", include_in_schema=False)
    async def robots() -> Response:
        return Response(ROBOTS_TXT, media_type="text/plain; charset=utf-8")


def add_missing_page(app: FastAPI) -> None:
    """A browser that asks for an address the server doesn't know gets a small page that
    looks like the app (:func:`ontheclock.api.pages.missing_page`); everything else keeps
    the JSON ``{"detail": "Not Found"}``. A 404 a route chose to send stays JSON too."""

    @app.exception_handler(StarletteHTTPException)
    async def not_found(request: Request, exc: StarletteHTTPException) -> Response:
        if exc.status_code == 404 and wants_missing_page(request):
            request.state.server_page = True
            return missing_page()
        return await http_exception_handler(request, exc)


FAVICON_FILE = "icons/icon-180.png"
"""The dashboard's own home-screen icon, which a browser's ``/favicon.ico`` asks for."""


def add_favicon(app: FastAPI, folder: Path) -> None:
    icon = folder / FAVICON_FILE

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon() -> Response:
        if not icon.is_file():
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        return FileResponse(
            icon, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"}
        )
