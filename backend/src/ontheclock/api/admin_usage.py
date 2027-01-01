"""``/admin/usage``: how the app is used, for the operator (issue #1158).

Made on the server with no script or chart library, behind the same check as ``/admin``
(:func:`~ontheclock.api.auth._admin`), with its styles and security policy. Totals only:
no list of who used what, no email, name or account number.
"""

from __future__ import annotations

import asyncio
import html
import logging
import sqlite3
from datetime import date
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import RedirectResponse

from ontheclock.accounts import AccountStore
from ontheclock.alerts_push.webpush import Delivery
from ontheclock.api import placed_by_hand
from ontheclock.api.auth import _admin, _admin_form, _message_page, form_token
from ontheclock.api.pages import page
from ontheclock.api.usage import owners
from ontheclock.called import CalledStore, Total
from ontheclock.lineup_orders import LineupOrderStore
from ontheclock.problems.names import page_label
from ontheclock.route_times import MIN_REQUESTS, SLOW_SECONDS, STEPS, RouteTimes, Row
from ontheclock.usage import telling
from ontheclock.usage.features import Feature
from ontheclock.usage.report import (
    DEFAULT_PERIOD,
    PERIODS,
    Bar,
    Now,
    Part,
    UsageNumbers,
    build,
)
from ontheclock.usage.store import CENTRAL, UsageStore

log = logging.getLogger(__name__)

router = APIRouter(include_in_schema=False)

PERIOD_WORDS = {7: "7 days", 30: "30 days", 90: "90 days", 365: "A year"}
PART_WORDS = {
    Feature.LIVE_DRAFT: "Live draft",
    Feature.PRACTICE: "Practice",
    Feature.LINEUP: "Lineup",
    Feature.WAIVERS: "Waivers",
    Feature.TRADES: "Trades",
    Feature.PLAYOFF_ODDS: "Playoff odds",
    Feature.POWER_RANKINGS: "Power rankings",
    Feature.RIVALRIES: "Rivalries",
    Feature.SCOUTING: "Scouting",
    Feature.REPORT_CARDS: "Season report cards",
    Feature.DRAFT_REPORT: "Draft report",
    Feature.WEEK_RECAP: "Week recap",
    Feature.PREP_BOARD: "Prep board",
    Feature.CHEAT_SHEET: "Cheat sheet",
    Feature.KEEPERS: "Keepers",
    Feature.DYNASTY: "Dynasty",
    Feature.REWIND: "Rewind",
    Feature.CLAUDE_CONNECTOR: "Claude connector",
}
SOURCE_WORDS = {"direct": "direct", "extension": "extension", "other": "other"}
REFUSED_WORDS = {
    "full": "server full",
    "full_today": "full for the day",
    "not_invited": "not invited",
}
CSS = """
body{max-width:760px}
nav.periods{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 18px}
nav.periods a{display:inline-flex;align-items:center;min-height:44px;padding:0 12px;
border:1px solid #3a4452;border-radius:10px;text-decoration:none}
nav.periods a[aria-current]{background:#eef1f5;color:#14181f;font-weight:600}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px}
.tile{background:#171c23;border:1px solid #2a323d;border-radius:10px;padding:10px 12px}
.tile strong{display:block;font-size:26px;line-height:1.2}
.tile span{display:block;color:#c3cad4;font-size:14px}
.tile small{color:#a7b1bf}
.bars{display:flex;align-items:flex-end;gap:1px;height:96px;border-bottom:1px solid #3a4452}
.bars i{flex:1 1 0;min-width:0;background:#8ab8ff;border-radius:2px 2px 0 0}
.bars i.so-far{background:none;border:1px dashed #8ab8ff;border-bottom:0;box-sizing:border-box}
.ends{display:flex;justify-content:space-between;color:#a7b1bf;font-size:13px}
details{margin:8px 0} summary{cursor:pointer;min-height:44px;display:flex;align-items:center}
td.n,th.n{text-align:right} td.n{white-space:nowrap}
td.page{overflow-wrap:anywhere}
.foot{color:#a7b1bf;font-size:14px;margin-top:32px}
@media (max-width:420px){body{padding:24px 12px}table{font-size:14px}}
"""


def _day(day: date) -> str:
    return f"{day:%b} {day.day}"


def _tile(value: str, label: str, before: int | None = None) -> str:
    was = "" if before is None else f"<small>({before} before)</small>"
    return f'<div class="tile"><strong>{value}</strong><span>{html.escape(label)}</span>{was}</div>'


def _tiles(numbers: UsageNumbers) -> str:
    def told(value: Now, label: str) -> str:
        return _tile(str(value.now), label, value.before)

    return (
        '<div class="tiles">'
        + told(numbers.new_7, "new, last 7 days")
        + told(numbers.active_7, "active, last 7 days")
        + told(numbers.active_30, "active, last 30 days")
        + _tile(f"{numbers.newcomers_still} of {numbers.newcomers}", "newcomers still here")
        + "</div>"
    )


def _label(bar: Bar, weekly: bool) -> str:
    text = f"{_day(bar.first)} to {_day(bar.last)}" if weekly else _day(bar.first)
    return f"{text} (so far)" if bar.so_far else text


def _chart(title: str, bars: list[Bar], weekly: bool) -> str:
    top = max((bar.value for bar in bars), default=0) or 1
    drawn = "".join(
        f"<i{' class="so-far"' if bar.so_far else ''} "
        f'style="height:{max(round(100 * bar.value / top), 2 if bar.value else 0)}%" '
        f'title="{html.escape(_label(bar, weekly))}: {bar.value}"></i>'
        for bar in bars
    )
    rows = "".join(
        f'<tr><td>{html.escape(_label(bar, weekly))}</td><td class="n">{bar.value}</td></tr>'
        for bar in reversed(bars)
    )
    total = sum(bar.value for bar in bars)
    return (
        f"<h2>{html.escape(title)}</h2>"
        f'<div class="bars" role="img" aria-label="{html.escape(title)}: highest '
        f'{top if total else 0}, the table below has every number">{drawn}</div>'
        f'<div class="ends"><span>{_day(bars[0].first)}</span><span>today</span></div>'
        f"<details><summary>Show as a table</summary><table><thead><tr><th>When</th>"
        f'<th class="n">People</th></tr></thead><tbody>{rows}</tbody></table></details>'
    )


def _average(value: float | None) -> str:
    return "" if value is None else f"{value:.1f}".removesuffix(".0")


def _parts(parts: list[Part]) -> str:
    rows = "".join(
        f"<tr><td>{html.escape(PART_WORDS[part.feature])}</td>"
        f'<td class="n">{part.people}</td><td class="n">{_average(part.average)}</td>'
        f'<td class="n">{_average(part.average_before)}</td></tr>'
        for part in parts
    )
    return (
        "<h2>What people used, last 30 days</h2>"
        '<table><thead><tr><th>Part</th><th class="n">People</th>'
        '<th class="n">A day, now</th><th class="n">A day, before</th></tr></thead>'
        f"<tbody>{rows}</tbody></table>"
    )


TRY_WORDS = ("Opened", "Started", "Finished", "Signed up after it")


def _share(part: int, whole: int) -> str:
    return f"{round(100 * part / whole)}%" if whole else ""


def _tried(tries: dict[int, list[int]]) -> str:
    rows = "".join(
        f"<tr><td>{words}</td>"
        + "".join(
            f'<td class="n">{counts[step]}</td>'
            f'<td class="n">{_share(counts[step], counts[step - 1]) if step else ""}</td>'
            for counts in tries.values()
        )
        + "</tr>"
        for step, words in enumerate(TRY_WORDS)
    )
    heads = "".join(f'<th class="n">{days} days</th><th class="n">Share</th>' for days in tries)
    return (
        "<h2>Tried a draft</h2>"
        f"<table><thead><tr><th>Step</th>{heads}</tr></thead><tbody>{rows}</tbody></table>"
        "<p>Tries, not people, and bots count too. A browser keeps what it has read for a day, "
        "so a second try of the same picks may count as opened only.</p>"
    )


def _pairs(title: str, pairs: list[tuple[str, int]], none: str) -> str:
    rows = "".join(
        f'<tr><td>{html.escape(name)}</td><td class="n">{value}</td></tr>' for name, value in pairs
    )
    table = f"<table><tbody>{rows}</tbody></table>" if rows else f"<p>{html.escape(none)}</p>"
    return f"<h2>{html.escape(title)}</h2>{table}"


NO_PHONE = "No phone is turned on yet. Open the League page on your phone and press Turn on alerts."


ROWS_SHOWN = 30
TIMED = ((24, "24 hours"), (7 * 24, "7 days"))


def _took(seconds: float | None) -> str:
    """The step a time fell in, as words."""
    if seconds is None:
        return "too few"
    if seconds > STEPS[-1]:
        return f"over {STEPS[-1]:g} s"
    return f"{seconds:g} s"


def _timed_row(row: Row) -> str:
    notes = [
        f"{row.over} over {SLOW_SECONDS:g} s" if row.over else "",
        f"Sleeper {row.sleeper:.1f} s" if row.sleeper >= 0.05 else "",
        f"our queue {row.queue:.1f} s" if row.queue >= 0.05 else "",
        f"{row.refused} refused" if row.refused else "",
        f"{row.cut} cut off" if row.cut else "",
        f"{row.starting} just after a start" if row.starting else "",
    ]
    said = ", ".join(note for note in notes if note)
    return (
        f'<tr><td class="page"><code>{html.escape(row.route)}</code>'
        f'{f"<br>{said}" if said else ""}</td><td class="n">{row.asked}</td>'
        f'<td class="n">{_took(row.usual) if row.asked else ""}</td>'
        f'<td class="n">{_took(row.slow) if row.asked else ""}</td></tr>'
    )


def _speed(times: RouteTimes | None) -> str:
    """How long each page's answer took (ontheclock.route_times), slowest first."""
    if times is None:
        return ""
    parts = [
        "<h2>How fast the pages answer</h2><p>Usual: half were this fast or faster. "
        f"Slow: nine in ten were; under {MIN_REQUESTS} answers there is no slow time.</p>"
    ]
    for hours, words in TIMED:
        rows = times.table(hours)
        if not rows:
            parts.append(f"<h3>Last {words}</h3><p>Nothing timed yet.</p>")
            continue
        body = "".join(_timed_row(row) for row in rows[:ROWS_SHOWN])
        more = len(rows) - ROWS_SHOWN
        parts.append(
            f'<h3>Last {words}</h3><table><thead><tr><th>Page</th><th class="n">Asked</th>'
            f'<th class="n">Usual</th><th class="n">Slow</th></tr></thead><tbody>{body}</tbody>'
            f"</table>{f'<p>And {more} faster or less used.</p>' if more > 0 else ''}"
        )
    return "".join(parts)


def _broken(rows: list[tuple[str, str, str, str, str, int]]) -> str:
    body = "".join(
        f"<tr><td>{html.escape(page_label(page))}</td><td>{html.escape(kind)}<br>"
        f"<code>{html.escape(place)}</code><br>{html.escape(build)}, {html.escape(device)}</td>"
        f'<td class="n">{times}</td></tr>'
        for page, kind, place, build, device, times in rows
    )
    table = (
        '<table><thead><tr><th>Page</th><th>Error and place</th><th class="n">Times</th>'
        f"</tr></thead><tbody>{body}</tbody></table>"
        if body
        else "<p>None reported.</p>"
    )
    return f"<h2>Pages that broke, last 7 days</h2>{table}"


CARD_WORDS = {
    "draft-grade": "Draft grade",
    "practice-grade": "Practice grade",
    "week-win": "Week won",
    "week-loss": "Week lost",
    "rivalry": "Rivalry",
    "playoff-chance": "Playoff chance",
    "title-chance": "Title chance",
    "champion": "Champion",
    "season": "Season recap",
}


def _shares(rows: list[tuple[str, int, int, int]]) -> str:
    body = "".join(
        f"<tr><td>{html.escape(CARD_WORDS.get(card, card))}</td>"
        f'<td class="n">{shared}</td><td class="n">{copied}</td><td class="n">{saved}</td></tr>'
        for card, shared, copied, saved in rows
    )
    table = (
        '<table><thead><tr><th>Picture</th><th class="n">Shared</th><th class="n">Copied</th>'
        f'<th class="n">Saved</th></tr></thead><tbody>{body}</tbody></table>'
        "<p>A copy isn't proof that it was posted.</p>"
        if body
        else "<p>None in this time.</p>"
    )
    return f"<h2>Pictures shared, last 30 days</h2>{table}"


CALLED_WORDS = {"league": "League drafts", "mock": "Mock drafts"}


def _called(totals: list[Total]) -> str:
    """How many of the other teams' picks we named in followed drafts (ontheclock.called)."""
    if not totals:
        return "<h2>Did we call it?</h2><p>No draft counted yet.</p>"
    body = "".join(
        f"<tr><td>{CALLED_WORDS.get(one.kind, html.escape(one.kind))}</td>"
        f'<td class="n">{one.drafts}</td><td class="n">{one.picks}</td>'
        f'<td class="n">{one.first} / {one.average_first}</td>'
        f'<td class="n">{one.three} / {one.average_three}</td></tr>'
        for one in totals
    )
    return (
        '<h2>Did we call it?</h2><table><thead><tr><th>Drafts followed</th><th class="n">Drafts'
        '</th><th class="n">Picks</th><th class="n">First name</th><th class="n">First three</th>'
        f"</tr></thead><tbody>{body}</tbody></table><p>Other teams' picks we named just before "
        "they were made, then what average pick order would have named. Only drafts this server "
        "followed to the end.</p>"
    )


def switch(on: bool, phones: int | None, csrf: str, note: str | None) -> str:
    """The sign-up message's switch and state in words. ``phones``: the operator's phones
    turned on; ``None``: phone alerts are off on this server."""
    if phones is None:
        state = "Phone alerts are off on this server."
    elif not on:
        state = "Off."
    elif not phones:
        state = NO_PHONE
    else:
        state = f"On, {phones} phone{'' if phones == 1 else 's'}."

    def button(action: str, label: str, fields: dict[str, str]) -> str:
        hidden = "".join(
            f'<input type="hidden" name="{name}" value="{html.escape(value)}">'
            for name, value in {**fields, "csrf": csrf}.items()
        )
        return (
            f'<form class="inline" method="post" action="/admin/usage/{action}">{hidden}'
            f'<button class="button quiet" type="submit">{label}</button></form> '
        )

    told = f'<p class="note" role="status">{html.escape(note)}</p>' if note else ""
    buttons = button("tell", "Turn off" if on else "Turn on", {"on": "0" if on else "1"})
    if phones:
        buttons += button("test", "Send a test message", {})
    return (
        f"<h2>Tell my phone when someone signs up</h2>{told}<p>{html.escape(state)}</p>"
        f"<p>{buttons}</p>"
    )


def render(
    numbers: UsageNumbers, *, places: str, phones: str, extra: str = "", speed: str = ""
) -> str:
    links = "".join(
        f'<a href="/admin/usage?days={days}"'
        f"{' aria-current="page"' if days == numbers.days else ''}>{PERIOD_WORDS[days]}</a>"
        for days in PERIODS
    )
    per = "week" if numbers.weekly else "day"
    names = ("Sleeper", "ESPN", "Yahoo")
    platforms = " · ".join(
        f"{name} {count}" for name, count in zip(names, numbers.platforms.values(), strict=True)
    )
    return (
        '<p><a href="/admin">Back to admin</a></p><h1>Usage</h1>'
        f'<nav class="periods" aria-label="How far back">{links}</nav>'
        + _tiles(numbers)
        + _chart(f"New people per {per}", numbers.new_bars, numbers.weekly)
        + _chart(f"Active people per {per}", numbers.active_bars, numbers.weekly)
        + f"<p>{places}</p><p>{phones}</p>"
        + extra
        + _parts(numbers.parts)
        + _shares(numbers.shared)
        + _broken(numbers.broke)
        + speed
        + f"<p>{platforms}</p>"
        + _pairs(
            "Where new people came from",
            [(SOURCE_WORDS.get(source, source), n) for source, n in numbers.sources],
            "Nobody new in this time.",
        )
        + "<p>To count where people come from, share a link with a tag on the end, such as "
        "<code>/?from=reddit</code> after the site's address.</p>"
        + _tried(numbers.tries)
        + _pairs(
            "Turned away",
            [(REFUSED_WORDS[reason], n) for reason, n in numbers.refused.items()],
            "Nobody.",
        )
        + '<p class="foot">You aren\'t counted.<br>Days are Central time.<br>'
        "Opening the Guide or another page without signing in isn't counted.<br>"
        "Reads the extension makes by itself aren't counted.<br>"
        "Lineup also counts This week and Your leagues, which read the lineup by themselves.</p>"
    )


def _numbers(
    store: UsageStore, accounts: AccountStore, admins: frozenset[str], days: int
) -> UsageNumbers:
    """In a worker thread: what waits is written first, so today is up to date."""
    store.flush(lambda account_id: accounts.account_by_id(account_id) is not None)
    created = {
        account.id: account.created_at.astimezone(CENTRAL).date()
        for account in accounts.accounts()
        if account.email not in admins
    }
    return build(store.read(), created, store.today(), days)


def _changes(request: Request) -> str:
    """How the ESPN lineup changes made from here ended (#2010); nothing before the first."""
    orders: LineupOrderStore | None = getattr(request.app.state, "lineup_orders", None)
    found = {} if orders is None else orders.totals()
    if not found:
        return ""
    rows = [(name.replace("_", " ").replace(":", ": "), n) for name, n in found.items()]
    return _pairs("ESPN lineup changes made from here", rows, "None.")


def _off(text: str) -> Response:
    return _message_page("Usage", text, status=200, again=False)


@router.get("/admin/usage")
async def usage_page(
    request: Request,
    days: Annotated[str | None, Query(max_length=8)] = None,
    note: Annotated[str | None, Query(max_length=200)] = None,
) -> Response:
    checked = _admin(request)
    if isinstance(checked, Response):
        return checked
    accounts, token = checked
    store: UsageStore | None = getattr(request.app.state, "usage", None)
    if store is None:
        return _off("Usage counts are not available on this server.")
    chosen = next((n for n in PERIODS if str(n) == days), DEFAULT_PERIOD)
    admins: frozenset[str] = request.app.state.settings.admin_email_set
    push = getattr(request.app.state, "alerts_store", None)
    try:
        numbers = await asyncio.to_thread(_numbers, store, accounts, admins, chosen)
        stats = await asyncio.to_thread(accounts.signup_stats)
        with_phone = None if push is None else await asyncio.to_thread(push.accounts_with_a_phone)
    except (sqlite3.Error, OSError) as exc:
        log.error("the usage page could not be made (%s)", type(exc).__name__)
        return _off("The numbers can't be read just now. Try again in a minute.")
    places = (
        f"{stats.accounts} accounts, {max(stats.max_accounts - stats.accounts, 0)} of "
        f"{stats.max_accounts} places left."
    )
    phones = (
        "Phone alerts are off on this server."
        if with_phone is None
        else f"{with_phone} accounts have phone alerts on."
    )
    mine = None
    if push is not None:
        mine = len(await asyncio.to_thread(telling.owner_phones, push, owners(request.app)))
    on = (await asyncio.to_thread(store.waiting)).on
    extra = switch(on, mine, form_token(token), note)
    calls: CalledStore | None = getattr(request.app.state, "called", None)
    if calls is not None:
        extra += _called(await asyncio.to_thread(calls.totals))
    extra += _changes(request)
    speed = _speed(getattr(request.app.state, "route_times", None))
    body = render(numbers, places=places, phones=phones, extra=extra, speed=speed)
    if not store.counting:
        body = f'<p class="bad">Counting is turned off; nothing new is noted.</p>{body}'
    return page("Usage", body, extra_css=CSS)


def _back(note: str) -> RedirectResponse:
    return RedirectResponse(f"/admin/usage?{urlencode({'note': note})}", status_code=303)


@router.post("/admin/usage/tell")
async def tell(request: Request) -> Response:
    checked = await _admin_form(request)
    if isinstance(checked, Response):
        return checked
    _accounts, fields = checked
    store: UsageStore | None = getattr(request.app.state, "usage", None)
    if store is None or fields.get("on") not in ("0", "1"):
        return _back("That couldn't be changed.")
    on = fields["on"] == "1"
    try:
        await asyncio.to_thread(store.tell_phone, on)
    except (sqlite3.Error, OSError) as exc:
        log.error("the sign-up message switch could not be saved (%s)", type(exc).__name__)
        return _back("That couldn't be saved. Try again in a minute.")
    return _back(f"Messages about sign-ups are {'on' if on else 'off'}.")


@router.post("/admin/usage/test")
async def test_message(request: Request) -> Response:
    checked = await _admin_form(request)
    if isinstance(checked, Response):
        return checked
    alerts = getattr(request.app.state, "alerts", None)
    if alerts is None:
        return _back("Phone alerts are off on this server.")
    phones = await asyncio.to_thread(telling.owner_phones, alerts.store, owners(request.app))
    if not phones:
        return _back(NO_PHONE)
    outcomes = await telling.send(
        alerts.store,
        alerts.sender,
        phones,
        {
            "title": "Handcuff test",
            "body": "Sign-up messages reach this phone.",
            "url": telling.URL,
            "tag": telling.TAG,
        },
    )
    sent = outcomes.count(Delivery.SENT)
    return _back(f"Sent to {sent} of {len(phones)} phone{'' if len(phones) == 1 else 's'}.")


INCLUDE = placed_by_hand
