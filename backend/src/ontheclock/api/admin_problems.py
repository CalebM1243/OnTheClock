"""``/admin/problems``: the operator reads the problem reports (issue #1162).

Made on the server with no script, behind the same check as ``/admin``
(:func:`~ontheclock.api.auth._admin`: a session of an ``ONTHECLOCK_ADMIN_EMAILS`` email),
with the same styles and security policy. Open reports come first, newest first, 50 a
page. The buttons "Handled", "Open again" and "Delete" are forms checked like the admin
forms' (same origin and the session's form token).

A report's text is always escaped and shown as plain text with its line breaks (an
address in it is not turned into a link). Whose email it is shows only when the sender
ticked that they may be written to, and then is looked up from the account: the
reports file never holds one.
"""

from __future__ import annotations

import asyncio
import html
from typing import Annotated
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import RedirectResponse

from ontheclock.accounts import AccountStore
from ontheclock.api import placed_by_hand
from ontheclock.api.auth import _admin, _admin_form, _message_page, form_token
from ontheclock.api.pages import page
from ontheclock.problems.names import page_label
from ontheclock.problems.store import Report

router = APIRouter(include_in_schema=False)

PER_PAGE = 50
CENTRAL = ZoneInfo("America/Chicago")
KIND_WORDS = {"wrong": "Something is wrong", "off": "Something looks off", "idea": "An idea"}
OFF_WORDS = "Reports are switched off on this server (it has no data key)."
CSS = """
.report{border:1px solid #2a323d;border-radius:10px;padding:14px 16px;margin:0 0 14px;
background:#171c23}
.report.done{opacity:.75}
.report h2{margin:0 0 8px;font-size:17px}
.report .when{color:#a7b1bf;font-weight:400;font-size:14px}
.report pre{white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word;margin:0 0 10px;
font:inherit;color:#eef1f5;unicode-bidi:isolate}
.report dl{display:grid;grid-template-columns:max-content 1fr;gap:2px 14px;margin:0 0 10px;
font-size:14px;color:#c3cad4}
.report dt{color:#a7b1bf} .report dd{margin:0;overflow-wrap:anywhere}
.report form.inline{margin-right:8px}
.tag{display:inline-block;border:1px solid #3a4452;border-radius:6px;padding:0 6px;font-size:13px}
@media (max-width:420px){body{padding:24px 12px}.report dl{grid-template-columns:1fr}}
"""


def _when(report: Report) -> str:
    return report.at.astimezone(CENTRAL).strftime("%b %d %Y, %I:%M %p").replace(" 0", " ") + " CT"


def _who(report: Report, accounts: AccountStore | None) -> str:
    if report.account is None:
        return "signed out"
    if report.may_email and accounts is not None:
        account = accounts.account_by_id(report.account)
        if account is not None and account.email:
            return f"signed in. May email: {account.email}"
    return "signed in"


def _button(action: str, label: str, report: Report, csrf: str, current: int) -> str:
    fields = {"number": str(report.number), "page": str(current), "csrf": csrf}
    hidden = "".join(
        f'<input type="hidden" name="{name}" value="{html.escape(value)}">'
        for name, value in fields.items()
    )
    return (
        f'<form class="inline" method="post" action="/admin/problems/{action}">{hidden}'
        f'<button class="button quiet" type="submit">{html.escape(label)}</button></form>'
    )


def _card(report: Report, accounts: AccountStore | None, csrf: str, current: int) -> str:
    done = report.handled_at is not None
    kind = html.escape(KIND_WORDS.get(report.kind, "Report"))
    version = html.escape(report.version) + (
        f" (extension {html.escape(report.extension)})" if report.extension else ""
    )
    rows = (
        ("Page", page_label(report.page)),
        ("Version", version),
        ("Browser", f"{report.browser} {report.browser_version} on {report.system}"),
        ("Window", f"{report.width} x {report.height}"),
        ("From", _who(report, accounts)),
    )
    facts = "".join(
        f"<dt>{html.escape(name)}</dt><dd>{value if name == 'Version' else html.escape(value)}</dd>"
        for name, value in rows
    )
    toggle = (
        _button("reopen", "Open again", report, csrf, current)
        if done
        else _button("handled", "Handled", report, csrf, current)
    )
    status = '<span class="tag">handled</span>' if done else '<span class="tag">open</span>'
    return (
        f'<article class="report{" done" if done else ""}">'
        f'<h2>{kind} <span class="when">#{report.number} · {html.escape(_when(report))} '
        f"{status}</span></h2>"
        f'<pre dir="auto">{html.escape(report.text)}</pre><dl>{facts}</dl>'
        f"{toggle}{_button('delete', 'Delete', report, csrf, current)}</article>"
    )


@router.get("/admin/problems")
async def problems_page(
    request: Request,
    page_number: Annotated[int, Query(alias="page", ge=1, le=100_000)] = 1,
    note: Annotated[str | None, Query(max_length=200)] = None,
) -> Response:
    checked = _admin(request)
    if isinstance(checked, Response):
        return checked
    accounts, token = checked
    store = getattr(request.app.state, "problems", None)
    if store is None or not store.on:
        return _message_page("Problem reports", OFF_WORDS, status=200, again=False)
    reports, open_count, total = await asyncio.to_thread(
        lambda: (store.page(page_number, PER_PAGE), store.open_count(), store.total())
    )
    csrf = form_token(token)
    cards = "".join(_card(r, accounts, csrf, page_number) for r in reports)
    more = (
        f'<p><a href="/admin/problems?page={page_number + 1}">Older reports</a></p>'
        if total > page_number * PER_PAGE
        else ""
    )
    newer = (
        f'<p><a href="/admin/problems?page={page_number - 1}">Newer reports</a></p>'
        if page_number > 1
        else ""
    )
    note_html = f'<p class="note" role="status">{html.escape(note)}</p>' if note else ""
    body = (
        f"<h1>Problem reports</h1>{note_html}"
        f"<p>{open_count} open, {total} kept. Handled ones are deleted 30 days after, "
        'the rest after 180 days. <a href="/admin">Back to admin</a></p>'
        f"{newer}{cards or '<p>No reports yet.</p>'}{more}"
    )
    return page("Problem reports", body, extra_css=CSS)


def _back(note: str, current: str) -> RedirectResponse:
    query = {"note": note}
    if current.isdecimal() and 1 <= int(current) <= 100_000:
        query["page"] = current
    return RedirectResponse(f"/admin/problems?{urlencode(query)}", status_code=303)


async def _act(request: Request, action: str) -> Response:
    checked = await _admin_form(request)
    if isinstance(checked, Response):
        return checked
    _accounts, fields = checked
    store = getattr(request.app.state, "problems", None)
    number = fields.get("number", "")
    if store is None or not number.isdecimal() or len(number) > 12:
        return _message_page("Refused", "That report is not known.", status=404, again=False)
    n = int(number)
    if action == "delete":
        found = await asyncio.to_thread(store.delete, n)
        note = f"Deleted report {n}." if found else "That report was already gone."
    else:
        found = await asyncio.to_thread(store.set_handled, n, action == "handled")
        note = "Marked report %d handled." if action == "handled" else "Report %d is open again."
        note = note % n if found else "That report was already gone."
    return _back(note, fields.get("page", ""))


@router.post("/admin/problems/handled")
async def mark_handled(request: Request) -> Response:
    return await _act(request, "handled")


@router.post("/admin/problems/reopen")
async def mark_open(request: Request) -> Response:
    return await _act(request, "reopen")


@router.post("/admin/problems/delete")
async def delete_report(request: Request) -> Response:
    return await _act(request, "delete")


INCLUDE = placed_by_hand
