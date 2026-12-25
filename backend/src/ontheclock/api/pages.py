"""The frame every page the server itself makes shares: the sign-in messages, the admin
pages and the "no such page" answer.

A stranger meets these pages at the moment they decide whether to trust the site (a
sign-in that didn't finish, an old link), so each one starts with the logo and the
name, uses the site's colours and says where to go next. A page never shows any part of
the address that was asked for, and carries no script: the policy below allows none.
"""

from __future__ import annotations

import html

from fastapi import Request
from fastapi.responses import HTMLResponse

PRODUCT_NAME = "Handcuff"
"""The name people read. One place, so the rename's later steps change one line."""

PAGE_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src 'self'; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)

#: The app's headline font, served by the dashboard. A server without the dashboard
#: simply draws the body font.
TITLE_FONT = "/app/fonts/barlow-condensed-700-v1.woff2"

#: The round "!" of the app's own problem block (``clients/src/site/Problem.tsx``).
MARK_SVG = (
    '<svg class="mark" width="40" height="40" viewBox="0 0 24 24" fill="none" '
    'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
    'aria-hidden="true" focusable="false">'
    '<path d="M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 8v4M12 16h.01"/></svg>'
)

#: Where a browser lands from these pages (the dashboard's own routes).
APP_HOME = "/app/"
LINKS = (("League", "/app/league/"), ("Draft", "/app/"), ("Guide", "/app/guide/"))

#: The approved mark (an H of two posts, amber and cream, joined by a football), the
#: same drawing as ``clients/src/ui/common.tsx``. Ids are fixed: a page holds one.
LOGO_SVG = (
    '<svg width="32" height="32" viewBox="12 12 72 72" fill="none" aria-hidden="true" '
    'focusable="false"><mask id="hc-a" maskUnits="userSpaceOnUse" x="0" y="0" width="96" '
    'height="96"><rect width="96" height="96" fill="white"/>'
    '<path d="M24 48Q48 21 72 48Q48 75 24 48Z" fill="black"/></mask>'
    '<g mask="url(#hc-a)"><rect x="17" y="16" width="17" height="64" rx="8.5" class="hc-one"/>'
    '<rect x="62" y="16" width="17" height="64" rx="8.5" class="hc-two"/></g>'
    '<mask id="hc-b" maskUnits="userSpaceOnUse" x="0" y="0" width="96" height="96">'
    '<path d="M29.5 48Q48 26 66.5 48Q48 70 29.5 48Z" fill="white"/>'
    '<path d="M41 48H55M44 44v8M52 44v8" stroke="black" stroke-width="2.6" '
    'stroke-linecap="round"/></mask>'
    '<rect x="24" y="30" width="48" height="36" class="hc-one" mask="url(#hc-b)"/></svg>'
)

#: The site's own colors (``clients/src/site/tokens.ts``), by the names used below. These
#: pages carry no script, so they follow the device, not the choice made in the site's menu.
DARK = {
    "bg": "#1a1210",
    "card": "#261b17",
    "text": "#f8f1e6",
    "text-2": "#e4d8c8",
    "muted": "#c0ae9b",
    "line": "#443229",
    "edge": "#5e473a",
    "field": "#8a7362",
    "button": "#33251f",
    "link": "#9cc4ff",
    "good": "#7fe0a8",
    "bad": "#ff9484",
    "one": "#ffb224",
    "two": "#f6f1e6",
    "accent": "#ffb224",
    "ink": "#1f1204",
}
LIGHT = {
    "bg": "#f5efe3",
    "card": "#fffdf9",
    "text": "#2a1911",
    "text-2": "#443228",
    "muted": "#66513f",
    "line": "#e8dac5",
    "edge": "#c9b291",
    "field": "#8f7457",
    "button": "#fffdf9",
    "link": "#1a55a8",
    "good": "#0d6540",
    "bad": "#ad231b",
    "one": "#d98a00",
    "two": "#2a1911",
    "accent": "#ffb224",
    "ink": "#1f1204",
}


def _vars(colors: dict[str, str]) -> str:
    return "".join(f"--{name}:{value};" for name, value in colors.items())


COLORS_CSS = (
    f":root{{color-scheme:dark;{_vars(DARK)}}}\n"
    f"@media (prefers-color-scheme:light){{:root{{color-scheme:light;{_vars(LIGHT)}}}}}"
)


def page(
    title: str,
    body: str,
    *,
    status: int = 200,
    extra_css: str = "",
    back: bool = True,
    block: bool = False,
) -> HTMLResponse:
    """A small server-made page (``body`` is HTML the caller has escaped; ``extra_css``
    is the page's own rules, written by us). The tab reads "Title · Handcuff".
    ``block`` centres the body under the round mark, as the app's problem block does."""
    back_link = (
        f'<p class="back"><a href="{APP_HOME}">Back to {PRODUCT_NAME}</a></p>' if back else ""
    )
    if block:
        body = f'<div class="block">{MARK_SVG}{body}</div>'
    text = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark light">
<title>{html.escape(title)} · {PRODUCT_NAME}</title>
<style>
@font-face{{font-family:"Barlow Condensed";font-weight:700;font-display:swap;
src:url({TITLE_FONT}) format("woff2")}}
{COLORS_CSS}
.hc-one{{fill:var(--one)}} .hc-two{{fill:var(--two)}}
html{{background:var(--bg);color:var(--text);
font:16px/1.5 Inter,system-ui,-apple-system,"Segoe UI",sans-serif}}
body{{margin:0 auto;max-width:640px;padding:24px 20px 48px}}
.brand{{display:flex;align-items:center;gap:10px;margin:0 0 32px;font-weight:700;font-size:20px}}
.brand a{{display:flex;align-items:center;gap:10px;color:var(--text);text-decoration:none}}
.brand,h1{{font-family:"Barlow Condensed",Inter,system-ui,sans-serif}} .brand{{font-size:24px}}
h1{{font-size:32px;line-height:1.2;margin:0 0 12px}} h2{{font-size:19px;margin:32px 0 10px}}
p{{color:var(--text-2)}} a{{color:var(--link)}}
.button{{display:inline-flex;align-items:center;gap:10px;min-height:44px;padding:0 20px;
border-radius:10px;background:var(--text);color:var(--bg);font-weight:600;text-decoration:none;
border:0;font-size:16px;cursor:pointer}}
.quiet{{background:var(--button);color:var(--text);border:1px solid var(--edge)}}
.primary{{background:var(--accent);color:var(--ink);font-weight:700}}
.block{{display:flex;flex-direction:column;align-items:center;gap:8px;text-align:center;
background:var(--card);border-radius:14px;padding:32px 16px}}
.block h1,.block p{{margin:0;max-width:40ch;text-wrap:balance}}
.block .links{{justify-content:center}}
.mark{{color:var(--muted)}}
a:focus-visible,.button:focus-visible,input:focus-visible{{outline:2px solid var(--link);
outline-offset:2px}}
.links{{display:flex;flex-wrap:wrap;gap:12px;margin:20px 0}}
.back{{margin-top:28px}}
table{{width:100%;border-collapse:collapse;font-size:15px}}
td,th{{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:middle}}
th{{color:var(--muted);font-weight:600}}
form.inline{{display:inline}}
input[type=email]{{min-height:44px;border-radius:10px;border:1px solid var(--field);
background:var(--card);color:var(--text);padding:0 12px;font:inherit;min-width:16em}}
.note{{color:var(--good)}} .bad{{color:var(--bad)}}
{extra_css}</style></head><body>
<div class="brand"><a href="{APP_HOME}">{LOGO_SVG}<span>{PRODUCT_NAME}</span></a></div>
<main>{body}</main>{back_link}</body></html>"""
    response = HTMLResponse(text, status_code=status)
    response.headers["Content-Security-Policy"] = PAGE_CSP
    response.headers["Cache-Control"] = "no-store"
    return response


def missing_page() -> HTMLResponse:
    """The 404 a browser sees for an address the server doesn't know. Says nothing of
    the address asked for (it could carry anything a stranger typed)."""
    links = "".join(
        f'<a class="button {"primary" if i == 0 else "quiet"}" href="{href}">{name}</a>'
        for i, (name, href) in enumerate(LINKS)
    )
    body = (
        "<h1>This page doesn't exist</h1>"
        "<p>The address may be old or have a typo.</p>"
        f'<div class="links">{links}</div>'
    )
    return page("Page not found", body, status=404, back=False, block=True)


#: Where the server answers JSON (or its own pages), so a missing address stays JSON.
_NOT_PAGES = ("/api/", "/auth/", "/admin", "/healthz", "/app/assets/")


def wants_missing_page(request: Request) -> bool:
    """Whether a 404 for this request should be the friendly page: a browser asking
    (GET or HEAD, ``text/html`` accepted) for an address that no route took, outside the
    API, sign-in, admin and health addresses and the dashboard's asset folder (a page
    there would be read as a script and hide the real fault)."""
    if request.method not in ("GET", "HEAD"):
        return False
    if "route" in request.scope:  # a route took it and chose to say "not found"
        return False
    path = request.url.path
    if path in ("/api", "/auth") or path.startswith(_NOT_PAGES):
        return False
    return "text/html" in request.headers.get("accept", "").lower()
