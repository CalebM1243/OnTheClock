"""What search engines see: which pages may be listed, under which address, and how each
one describes itself.

One switch, ``ONTHECLOCK_SEARCH_LISTING``, off by default. Off, every answer carries
``X-Robots-Tag: noindex, nofollow``, so nothing is listed anywhere. On, only the pages in
:data:`PAGES` that anyone can read are listed, and only under the server's own address
(``ONTHECLOCK_PUBLIC_URL``): the same page on another host name stays unlisted.

The header is the lock, not ``robots.txt``: a search engine that may not read a page never
sees its "noindex" and can still list the bare address when someone links to it. So
``robots.txt`` lets pages be read and keeps crawlers off the API, except the few answers a
listed page is drawn from.

Apart from the switch, each of those pages is served with its full address in its head
(the canonical link and the share picture), because chat apps and social sites show no
picture for a relative one. The address comes from the settings only, never from the
request or the repository.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from typing import Final
from xml.sax.saxutils import escape as xml_escape

from fastapi import FastAPI, Request, Response

from ontheclock.api.drawn import DrawnFiles, html_answer
from ontheclock.config import Settings

NOINDEX: Final = "noindex, nofollow"
NAME: Final = "Handcuff"
SHARE_PICTURE: Final = "/app/share.png"
FRONT_PAGE: Final = "/app/"

HARMLESS_QUERY: Final = re.compile(r"from|ref|utm_[a-z]+|fbclid|gclid|msclkid")
"""Names a link may carry and still be the same page. Any other (a draft, a league) makes
it one person's page, which is never listed."""


def _always(_settings: Settings) -> bool:
    return True


def _stats_open(settings: Settings) -> bool:
    return settings.stats_public


@dataclass(frozen=True)
class Page:
    """A page a search engine may list, once a stranger can read it."""

    path: str
    file: str
    """Its file in the built dashboard."""
    readable: Callable[[Settings], bool] = _always
    """Whether someone who isn't signed in sees the page itself, not a sign-in box."""
    reads: tuple[str, ...] = ()
    """The API answers it is drawn from: a crawler needs them to see the page."""


PAGES: Final = (
    Page(FRONT_PAGE, "index.html"),
    Page("/app/guide/", "guide/index.html"),
    Page("/app/privacy/", "privacy/index.html"),
    Page("/app/terms/", "terms/index.html"),
    Page("/app/new/", "new/index.html"),
    Page("/app/guillotine/", "guillotine/index.html"),
    Page("/app/draft-order/", "draft-order/index.html"),
    Page("/app/stats/", "stats/index.html", _stats_open, ("/api/v1/stats",)),
    Page("/app/strategies/", "strategies/index.html", _stats_open, ("/api/v1/strategies",)),
    Page("/app/handcuffs/", "handcuffs/index.html", reads=("/api/v1/handcuffs",)),
)
"""Every page that may ever be listed. A new page is unlisted until it is added here."""

PREVIEWED: Final = tuple(
    f"{name}/index.html"
    for name in (
        "account",
        "board",
        "cheatsheet",
        "dynasty",
        "extension",
        "grade",
        "hindsight",
        "host",
        "keepers",
        "league",
        "practice",
        "problem",
        "rewind",
        "scoring",
        "scouting",
        "teams",
        "trade-check",
        "season",
    )
)
"""Pages that are never listed but whose links get sent to friends. A chat app shows the
picture only when its address is in full, so the server writes it into these too."""


class SearchListing:
    """The switch, the listed pages and what is served about them."""

    def __init__(self, settings: Settings) -> None:
        self.on = settings.search_listing
        self.origin = settings.public_origin
        self.pages = tuple(page for page in PAGES if page.readable(settings))
        self._paths = frozenset(page.path for page in self.pages)

    def _own_host(self, request: Request) -> bool:
        host = request.headers.get("host", "").lower()
        return self.origin is not None and self.origin.split("://", 1)[1] == host

    def may_list(self, request: Request, response: Response) -> bool:
        """Whether this answer goes out without "noindex"."""
        if not self.on or not self._own_host(request):
            return False
        path = request.url.path
        if path in ("/", "/robots.txt"):
            return True  # "/" only leads to the front page
        if response.status_code not in (200, 304):
            return False
        if path.startswith("/app/") and response.headers.get("content-type", "").startswith(
            "image/"
        ):
            return True  # the icon beside a result, and the pictures on a listed page
        return path in self._paths and all(
            HARMLESS_QUERY.fullmatch(name) for name in request.query_params
        )

    def robots_txt(self) -> str:
        opened = [read for page in self.pages for read in page.reads]
        lines = ["User-agent: *", *(f"Allow: {read}" for read in opened), "Disallow: /api/"]
        if self.on:
            lines += ["", f"Sitemap: {self.origin}/sitemap.xml"]
        return "\n".join(lines) + "\n"

    def sitemap_xml(self) -> str:
        # No dates: an untrue "last changed" teaches a search engine to ignore them all.
        rows = "".join(
            f"  <url><loc>{xml_escape(f'{self.origin}{page.path}')}</loc></url>\n"
            for page in self.pages
        )
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{rows}</urlset>\n"
        )


def about_the_app(origin: str) -> str:
    """The front page's structured data: the site's name and what the app is. Only facts
    the page itself states; no ratings, reviews or user numbers, because there are none."""
    data = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "name": NAME,
                "alternateName": "Handcuff Fantasy Football",
                "url": f"{origin}/",
            },
            {
                "@type": "WebApplication",
                "name": NAME,
                "url": f"{origin}{FRONT_PAGE}",
                "applicationCategory": "SportsApplication",
                "operatingSystem": "Any",
                "description": "Fantasy football help for Sleeper and ESPN leagues.",
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
            },
        ],
    }
    # "<" can't appear, so nothing in it can end the script tag.
    return json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")


def with_picture(html: str, origin: str) -> str:
    """The page with a full share picture address."""
    picture = escape(f"{origin}{SHARE_PICTURE}", quote=True)
    return html.replace(f'content="{SHARE_PICTURE}"', f'content="{picture}"')


def with_address(html: str, path: str, origin: str) -> str:
    """The page with its one true address in its head and a full share picture address."""
    address = escape(f"{origin}{path}", quote=True)
    head = f'<link rel="canonical" href="{address}">\n<meta property="og:url" content="{address}">'
    if path == FRONT_PAGE:
        head += f'\n<script type="application/ld+json">{about_the_app(origin)}</script>'
    html = with_picture(html, origin)
    return html.replace("</head>", f"{head}\n</head>", 1)


def _add_page(app: FastAPI, path: str, body: Callable[[], bytes]) -> None:
    async def answer(request: Request) -> Response:
        return html_answer(body(), request.headers)

    app.add_api_route(path, answer, methods=["GET", "HEAD"], include_in_schema=False)


def _body(drawn: DrawnFiles, file: str, addressed: Callable[[str], str]) -> Callable[[], bytes]:
    """The page's bytes with its address: made once, or at each visit for a drawn page."""

    def made() -> bytes:
        html = drawn.html(file)
        if html is None:
            html = (drawn.folder / file).read_text(encoding="utf-8")
        return addressed(html).encode("utf-8")

    if drawn.html(file) is None:
        body = made()
        return lambda: body
    return made


RECAP_PAGE: Final = "recap/index.html"
_RECAP_TITLE: Final = b'property="og:title" content="Week recap \xc2\xb7 Handcuff"'


def _add_recap_page(app: FastAPI, body: Callable[[], bytes]) -> None:
    """The shared recap page. A chat app's preview says which week (``?w=14``) and shows
    our picture: never a team's name, and nothing is looked up."""

    async def answer(request: Request) -> Response:
        html = body()
        week = request.query_params.get("w", "")
        if re.fullmatch(r"[1-9]|1\d|2[0-2]", week):
            title = f'property="og:title" content="Week {week} recap"'.encode()
            html = html.replace(_RECAP_TITLE, title)
        return html_answer(html, request.headers)

    app.add_api_route("/app/recap/", answer, methods=["GET", "HEAD"], include_in_schema=False)


def add_routes(app: FastAPI, search: SearchListing, drawn: DrawnFiles) -> None:
    """``/robots.txt``, ``/sitemap.xml`` (only while listed) and the pages with their
    address. Call it before the dashboard's folder is mounted, which would answer first."""

    @app.get("/robots.txt", include_in_schema=False)
    async def robots() -> Response:
        return Response(search.robots_txt(), media_type="text/plain; charset=utf-8")

    if search.on:

        @app.get("/sitemap.xml", include_in_schema=False)
        async def sitemap() -> Response:
            return Response(search.sitemap_xml(), media_type="application/xml")

    origin = search.origin
    if origin is None:
        return
    for page in PAGES:
        if (drawn.folder / page.file).is_file():

            def addressed(html: str, path: str = page.path) -> str:
                return with_address(html, path, origin)

            _add_page(app, page.path, _body(drawn, page.file, addressed))
    for file in PREVIEWED:
        if not (drawn.folder / file).is_file():
            continue
        body = _body(drawn, file, lambda html: with_picture(html, origin))
        _add_page(app, f"/app/{file.removesuffix('index.html')}", body)
    if (drawn.folder / RECAP_PAGE).is_file():
        _add_recap_page(app, _body(drawn, RECAP_PAGE, lambda html: with_picture(html, origin)))
