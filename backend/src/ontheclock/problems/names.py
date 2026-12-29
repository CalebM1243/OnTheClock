"""The fixed lists a report's short fields come from.

A report never carries a free-form page name, user agent or address: the page names the
place it was sent from out of :data:`PAGES`, and the browser works out a short
browser and system name out of :data:`BROWSERS` and :data:`SYSTEMS`. Anything else is
refused (or, on the page, becomes ``other``). Each page names itself in its ``page.json``
(:mod:`ontheclock.pages`); ``clients/src/site/problem-from.ts`` reads the same files, and
``clients/tests/problem-from.test.ts`` compares the lists kept here.
"""

from __future__ import annotations

from ontheclock.pages import PAGES as DASHBOARD_PAGES

KINDS = ("wrong", "off", "idea")
"""Something is wrong, something looks off, an idea."""

LEAGUE_TABS = (
    "week",
    "lineup",
    "waivers",
    "trade",
    "standings",
    "week-by-week",
    "odds",
    "power",
    "luck",
    "injury-luck",
    "rivalries",
    "league-history",
    "records",
    "waiver-results",
    "built",
    "awards",
    "prizes",
    "moves",
    "whatif",
    "regret",
    "week-recap",
    "recap",
    "all-league",
    "managers",
    "draft",
    "league-rules",
    "all-rosters",
    "whos-left",
    "dynasty-roster",
    "players",
    "weeks-ahead",
    "nfl-games",
    "defenses",
    "two-teams",
    "who-is-hurt",
    "more",
)
"""The League page's tab ids (``clients/src/league/tabs.ts``)."""

OTHER_LABELS = {
    "panel-espn": "Draft panel on ESPN",
    "panel-sleeper": "Draft panel on Sleeper",
    "extension-settings": "Extension settings",
    "front": "Front page",
    "other": "Other page",
}
"""Places a report comes from that are no page of their own."""

# Words for the page names, for the admin page and the report page's list.
PAGE_LABELS = {**{page.id: page.report for page in DASHBOARD_PAGES}, **OTHER_LABELS}

PAGES = (*PAGE_LABELS, *(f"league-{tab}" for tab in LEAGUE_TABS))
"""Where a report was written from."""

BROWSERS = ("Chrome", "Edge", "Firefox", "Safari", "Opera", "Samsung Internet", "other")
SYSTEMS = ("Windows", "macOS", "Linux", "Android", "iOS", "ChromeOS", "other")


def page_label(name: str) -> str:
    """A page name in words ("league-waivers" -> "League, Waivers")."""
    if name in PAGE_LABELS:
        return PAGE_LABELS[name]
    head, _, tab = name.partition("-")
    if head == "league" and tab in LEAGUE_TABS:
        return f"League, {tab.capitalize()}"
    return "Other page"
