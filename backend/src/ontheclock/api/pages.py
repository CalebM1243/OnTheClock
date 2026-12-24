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
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'; "
    "frame-ancestors 'none'; base-uri 'none'"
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
    '<g mask="url(#hc-a)"><rect x="17" y="16" width="17" height="64" rx="8.5" fill="#ffb224"/>'
    '<rect x="62" y="16" width="17" height="64" rx="8.5" fill="#f6f1e6"/></g>'
    '<mask id="hc-b" maskUnits="userSpaceOnUse" x="0" y="0" width="96" height="96">'
    '<path d="M29.5 48Q48 26 66.5 48Q48 70 29.5 48Z" fill="white"/>'
    '<path d="M41 48H55M44 44v8M52 44v8" stroke="black" stroke-width="2.6" '
    'stroke-linecap="round"/></mask>'
    '<rect x="24" y="30" width="48" height="36" fill="#ffb224" mask="url(#hc-b)"/></svg>'
)


def page(
    title: str,
    body: str,
    *,
    status: int = 200,
    extra_css: str = "",
    back: bool = True,
) -> HTMLResponse:
    """A small server-made page (``body`` is HTML the caller has escaped; ``extra_css``
    is the page's own rules, written by us). The tab reads "Title · Handcuff"."""
    back_link = (
        f'<p class="back"><a href="{APP_HOME}">Back to {PRODUCT_NAME}</a></p>' if back else ""
    )
    text = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<title>{html.escape(title)} · {PRODUCT_NAME}</title>
<style>
html{{background:#0f1318;color:#eef1f5;font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}}
body{{margin:0 auto;max-width:640px;padding:24px 20px 48px}}
.brand{{display:flex;align-items:center;gap:10px;margin:0 0 32px;font-weight:700;font-size:20px}}
.brand a{{display:flex;align-items:center;gap:10px;color:#eef1f5;text-decoration:none}}
h1{{font-size:26px;margin:0 0 12px}} h2{{font-size:19px;margin:32px 0 10px}}
p{{color:#c3cad4}} a{{color:#8ab8ff}}
.button{{display:inline-flex;align-items:center;gap:10px;min-height:44px;padding:0 20px;
border-radius:10px;background:#eef1f5;color:#14181f;font-weight:600;text-decoration:none;
border:0;font-size:16px;cursor:pointer}}
.quiet{{background:#1b212a;color:#eef1f5;border:1px solid #3a4452}}
a:focus-visible,.button:focus-visible,input:focus-visible{{outline:2px solid #8ab8ff;
outline-offset:2px}}
.links{{display:flex;flex-wrap:wrap;gap:12px;margin:20px 0}}
.back{{margin-top:28px}}
table{{width:100%;border-collapse:collapse;font-size:15px}}
td,th{{text-align:left;padding:8px 6px;border-bottom:1px solid #2a323d;vertical-align:middle}}
th{{color:#a7b1bf;font-weight:600}}
form.inline{{display:inline}}
input[type=email]{{min-height:44px;border-radius:10px;border:1px solid #3a4452;background:#171c23;
color:#eef1f5;padding:0 12px;font:inherit;min-width:16em}}
.note{{color:#5fe3b5}} .bad{{color:#ff8a5c}}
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
    links = "".join(f'<a class="button quiet" href="{href}">{name}</a>' for name, href in LINKS)
    body = (
        "<h1>This page doesn't exist</h1>"
        "<p>The address may be old or have a typo.</p>"
        f'<div class="links">{links}</div>'
    )
    return page("Page not found", body, status=404, back=False)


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
