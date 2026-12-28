"""The fixed lists a report's short fields come from.

A report never carries a free-form page name, user agent or address: the page names the
place it was sent from out of :data:`PAGES`, and the browser works out a short
browser and system name out of :data:`BROWSERS` and :data:`SYSTEMS`. Anything else is
refused (or, on the page, becomes ``other``). ``clients/src/site/problem-from.ts`` holds
the same list of pages; ``clients/tests/problem-from.test.ts`` compares the two.
"""

from __future__ import annotations

KINDS = ("wrong", "off", "idea")
"""Something is wrong, something looks off, an idea."""

LEAGUE_TABS = (
    "week",
    "lineup",
    "waivers",
    "trade",
    "standings",
    "odds",
    "power",
    "luck",
    "rivalries",
    "league-history",
    "moves",
    "whatif",
    "regret",
    "week-recap",
    "recap",
    "managers",
    "draft",
    "league-rules",
    "whos-left",
    "dynasty-roster",
    "players",
    "weeks-ahead",
    "nfl-games",
    "defenses",
    "more",
)
"""The League page's tab ids (``clients/src/league/tabs.ts``)."""

PAGES = (
    "panel",
    "panel-espn",
    "panel-sleeper",
    "practice",
    "keepers",
    "start",
    "touchdowns",
    "moves",
    "board",
    "league",
    *(f"league-{tab}" for tab in LEAGUE_TABS),
    "scouting",
    "leaders",
    "teams",
    "scoring",
    "corrections",
    "career",
    "dynasty",
    "stats",
    "strategies",
    "roles",
    "handcuffs",
    "recap",
    "rankings",
    "guillotine",
    "trade-check",
    "sunday",
    "host",
    "streamers",
    "how-long-out",
    "trending",
    "try",
    "cheatsheet",
    "rewind",
    "picks",
    "hindsight",
    "season",
    "outlook",
    "rookies",
    "guide",
    "privacy",
    "terms",
    "new",
    "account",
    "extension",
    "extension-settings",
    "problem",
    "front",
    "other",
)
"""Where a report was written from."""

BROWSERS = ("Chrome", "Edge", "Firefox", "Safari", "Opera", "Samsung Internet", "other")
SYSTEMS = ("Windows", "macOS", "Linux", "Android", "iOS", "ChromeOS", "other")

PAGE_LABELS = {
    "panel": "Draft panel",
    "panel-espn": "Draft panel on ESPN",
    "panel-sleeper": "Draft panel on Sleeper",
    "practice": "Practice",
    "keepers": "Keepers",
    "start": "Who should I start",
    "touchdowns": "Touchdown luck",
    "moves": "Who went where",
    "board": "Board",
    "league": "League",
    "scouting": "Scouting",
    "leaders": "Best of the week",
    "teams": "Teams",
    "scoring": "Your scoring",
    "corrections": "Score corrections",
    "career": "Your career",
    "dynasty": "Dynasty trades",
    "picks": "Pick the winners",
    "stats": "How it did",
    "strategies": "Strategies",
    "handcuffs": "Handcuffs",
    "roles": "Playing time",
    "recap": "Shared recap",
    "rankings": "Rankings",
    "guillotine": "Guillotine calculator",
    "trade-check": "Trade check",
    "sunday": "Sunday on the TV",
    "host": "Host a draft",
    "streamers": "Defenses and kickers",
    "how-long-out": "How long out",
    "trending": "Trending",
    "try": "Try a draft",
    "cheatsheet": "Sheet",
    "rewind": "Your past draft",
    "hindsight": "Best possible draft",
    "season": "Season cards",
    "outlook": "Game weather",
    "rookies": "Rookies",
    "guide": "Guide",
    "privacy": "Privacy",
    "terms": "Terms",
    "new": "What's new",
    "account": "Account",
    "extension": "Extension page",
    "extension-settings": "Extension settings",
    "problem": "Report a problem",
    "front": "Front page",
    "other": "Other page",
}
"""Words for the page names, for the admin page and the report page's list."""


def page_label(name: str) -> str:
    """A page name in words ("league-waivers" -> "League, Waivers")."""
    if name in PAGE_LABELS:
        return PAGE_LABELS[name]
    head, _, tab = name.partition("-")
    if head == "league" and tab in LEAGUE_TABS:
        return f"League, {tab.capitalize()}"
    return "Other page"
