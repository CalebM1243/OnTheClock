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

``/`` sends a browser to ``/app/`` when the dashboard is served. What search engines may
list is :mod:`ontheclock.api.search`.
"""

from __future__ import annotations

import mimetypes
import re
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import HTTPConnection

from ontheclock.api import drawn, search
from ontheclock.api.body_limit import BodyLimit
from ontheclock.api.earlier_assets import AssetFiles
from ontheclock.api.pages import missing_page, wants_missing_page
from ontheclock.api.security import holds_a_key
from ontheclock.config import Settings
from ontheclock.usage.tags import link_tag

DASHBOARD_PATH = "/app"
THEME_INIT_HASH = "sha256-HDiS3/mjboqG7I1d/SR7kkLYZI5c4/ZuF+f0CMokv0s="
"""The one inline script the pages carry: it puts the saved light/dark choice on ``<html>``
before the first paint, so there is no flash, and marks a browser that has used the app
(``data-known``), whose phone header names the page instead of the product. Its source is
``clients/src/site/theme-init.js`` (put inline by ``scripts/theme-init-plugin.mjs``); tests on
both sides compare this hash with that file. If the two drift apart, only the saved choice and
that mark stop working, never the page."""

PICTURE_HOSTS = "https://a.espncdn.com https://g.espncdn.com https://sleepercdn.com"
"""The image servers pictures come from (``ONTHECLOCK_PLAYER_PICTURES``): players and NFL
logos, and on ``g.espncdn.com`` ESPN's ready-made fantasy team pictures."""


SLEEPER_API_HOST = "https://api.sleeper.app"
"""Sleeper's public API. Only the draft page's address may ask it: it reads a followed
draft's picks there (issue #1461; ``clients/src/dashboard/page-feed.ts``), and the front page,
which a stranger gets at the same address, reads the visitor's own league for "See your own
league first" (``clients/src/dashboard/front/peek-read.ts``)."""

DRAFT_PAGE_PATHS = (DASHBOARD_PATH + "/", DASHBOARD_PATH + "/index.html")
HOST_PAGE_PATHS = (DASHBOARD_PATH + "/host/", DASHBOARD_PATH + "/host/index.html")
"""The page that hosts a living room draft: it reads Sleeper's list of players."""


def dashboard_csp(*, pictures: bool = True, draft_page: bool = False) -> str:
    """The dashboard's policy. With ``pictures`` off, the image servers are left out, so
    the browser never asks them for anything and every player shows his letters. The
    ``draft_page`` kind (the draft page and the
    one that hosts a draft) may also connect to Sleeper's API."""
    images = f"'self' data: {PICTURE_HOSTS}" if pictures else "'self' data:"
    connect = f"'self' {SLEEPER_API_HOST}" if draft_page else "'self'"
    return (
        f"default-src 'none'; script-src 'self' '{THEME_INIT_HASH}'; connect-src {connect}; "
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


BAR_PAGES = frozenset(
    DASHBOARD_PATH + page for page in ("/", "/league/", "/board/", "/today/", "/account/")
)
"""The five places of the bottom bar. Each is a file the build made, the same for everybody
and for as long as this server runs: no setting changes it and nothing of a person is in it."""

PAGE_KEPT_SECONDS = 300
PAGE_STALE_SECONDS = 86400
PAGE_CACHE = f"private, max-age={PAGE_KEPT_SECONDS}, stale-while-revalidate={PAGE_STALE_SECONDS}"
"""How long a browser keeps a bar page: a tap on the bar within five minutes of the last
look (or of the fetch ahead, clients/src/site/early-start.ts) draws the page without asking
the server first; for a day after that a browser that knows how draws its copy and asks
behind it. ``private``: never a shared store between us and the browser. A copy from before
a deploy still finds its scripts: they are kept a week (``earlier_assets``). A reload always
asks."""


def page_cache(path: str, status: int) -> str:
    """The ``Cache-Control`` of an answer under the dashboard that isn't a kept asset."""
    return PAGE_CACHE if path in BAR_PAGES and status in (200, 304) else "no-cache"


def _is_dashboard(path: str) -> bool:
    return path == DASHBOARD_PATH or path.startswith(DASHBOARD_PATH + "/")


def add_security_headers(
    app: FastAPI, *, hsts: bool, listing: search.SearchListing, pictures: bool = True
) -> None:
    add_missing_page(app)
    add_refusals(app)
    # The body ceiling first, so it runs inside the headers and a 413 carries them too.
    dashboard_policy = dashboard_csp(pictures=pictures)
    draft_policy = dashboard_csp(pictures=pictures, draft_page=True)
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
        if not listing.may_list(request, response):
            headers["X-Robots-Tag"] = search.NOINDEX
        path = request.url.path
        if getattr(request.state, "server_page", False):
            pass  # a page the server made (e.g. "no such page"): it set its own policy
        elif _is_dashboard(path):
            draft = path in DRAFT_PAGE_PATHS + HOST_PAGE_PATHS
            headers["Content-Security-Policy"] = draft_policy if draft else dashboard_policy
            # Built scripts carry a hash in their name, fonts a version: neither changes.
            kept = (DASHBOARD_PATH + "/assets/", DASHBOARD_PATH + "/fonts/")
            if path.startswith(kept) and response.status_code == 200:
                headers["Cache-Control"] = "public, max-age=31536000, immutable"
            else:
                headers["Cache-Control"] = page_cache(path, response.status_code)
        else:
            headers.setdefault("Content-Security-Policy", API_CSP)
            headers.setdefault("Cache-Control", "no-store")
        return response


FORGET_MARK = re.compile(r"<li\s+hidden(?:=\"\")?\s+data-forget-unused(?:=\"\")?\s*>\s*</li>")
"""The empty place in the privacy notice and the terms for the line about unused
accounts, filled only while the server removes them."""


def forget_sentence(days: int) -> str:
    time = "13 months" if days == 400 else f"{days} days"
    return f"We delete an account that hasn't been used for {time}."


def _forget_fills(folder: Path, days: int) -> dict[str, Callable[[str], str]]:
    """Fill the line into the two pages. Refuses to start if a page has no place for it:
    accounts must not be removed while the notice can't say so."""
    line = f"<li>{forget_sentence(days)}</li>"

    def fill(html: str) -> str:
        return FORGET_MARK.sub(line, html)

    files = ("privacy/index.html", "terms/index.html")
    for name in files:
        file = folder / name
        text = file.read_text(encoding="utf-8") if file.is_file() else ""
        if len(FORGET_MARK.findall(text)) != 1:
            raise RuntimeError(
                f"ONTHECLOCK_FORGET_AFTER_DAYS is set but {name} has no place to say so; "
                "build the dashboard again"
            )
    return dict.fromkeys(files, fill)


def mount_dashboard(
    app: FastAPI,
    folder: Path,
    listing: search.SearchListing,
    settings: Settings,
    fills: dict[str, Callable[[str], str]],
    earlier: Path | None = None,
    *,
    forget_after_days: int = 0,
) -> None:
    """Serve the built dashboard at ``/app/``. Refuses to start without its
    ``index.html``, so a wrong path is found at deploy, not by the first visitor.
    With ``earlier``, scripts of earlier builds kept there are served too."""
    if not (folder / "index.html").is_file():
        raise RuntimeError(
            f"ONTHECLOCK_DASHBOARD_DIR has no index.html ({folder}): build it with "
            "`npm run build:dashboard` in clients/"
        )
    mimetypes.add_type("application/manifest+json", ".webmanifest")
    if forget_after_days:
        fills = {**fills, **_forget_fills(folder, forget_after_days)}
    pages = drawn.DrawnFiles(folder, settings, fills)
    search.add_routes(app, listing, pages)
    # follow_symlink stays off: nothing outside the folder is ever served.
    if earlier is not None:
        # Before the whole folder's mount, which would answer 404 itself.
        scripts = AssetFiles(folder / "assets", earlier)
        app.mount(DASHBOARD_PATH + "/assets", scripts, name="dashboard-assets")
    app.mount(DASHBOARD_PATH, drawn.DashboardFiles(pages), name="dashboard")

    add_favicon(app, folder)

    @app.get("/", include_in_schema=False)
    async def home(request: Request) -> RedirectResponse:
        # A link's tag (issue #1160) is the only part of the query passed on.
        tag = link_tag(request.query_params.getlist("from"))
        query = "" if tag is None else f"?from={tag}"
        # Once listed, the move is for good, so links to the bare address count for the page.
        status = 308 if listing.on else 307
        return RedirectResponse(DASHBOARD_PATH + "/" + query, status_code=status)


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


def add_refusals(app: FastAPI) -> None:
    """A request that doesn't fit gets FastAPI's own 422, or a shorter one (where, what
    and why) if the full one can't be made."""

    @app.exception_handler(RequestValidationError)
    async def refused(request: Request, exc: RequestValidationError) -> Response:
        try:
            return await request_validation_exception_handler(request, exc)
        except (ValueError, RecursionError):
            detail = [{k: e[k] for k in ("type", "loc", "msg")} for e in exc.errors()]
            return JSONResponse({"detail": detail}, status_code=422)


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
