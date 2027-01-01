"""Puts the 32 rows into the built handcuffs page (``clients/src/handcuffs/draw.tsx``).

The build draws the page around an empty list and hands over one row as a template, with
``__NAME__``-like marks, so the markup is written once. The same list goes beside it as
data, for the page's script to draw the same again.
"""

from __future__ import annotations

import json
import re
from html import escape
from typing import Any, Final

DATA: Final = re.compile(r'(<script type="application/json" id="ot-drawn">)(.*?)(</script>)', re.S)
LIST: Final = re.compile(r'(<ul class="oth-list"[^>]*>)(.*?)(</ul>)', re.S)
LINE: Final = re.compile(r'(<p class="oth-date"[^>]*>)(.*?)(</p>)', re.S)
MARKS: Final = ("name", "starter", "backup")
LOGO_MARKS: Final = ("qqq", "QQQ")
"""Stand for the logo's name in an address and, in capitals, for the team's letters."""


def _row(template: str, team: dict[str, Any]) -> str:
    logo = escape(str(team["logo"]), quote=True)
    # The logo first: a player's name must not be able to hold the mark.
    template = template.replace(LOGO_MARKS[0], logo).replace(LOGO_MARKS[1], logo.upper())
    for mark in MARKS:
        template = template.replace(f"__{mark.upper()}__", escape(str(team[mark]), quote=True))
    return template


def filled(html: str, listing: dict[str, Any]) -> str:
    """The page with ``listing`` (the API's answer) in it. A page without a drawing, or a
    list not read yet, is left to the script."""
    found = DATA.search(html)
    if found is None:
        return html
    data = json.loads(found[2])
    # "<" can't appear, so no name can end the script tag.
    beside = json.dumps(listing if listing["teams"] else None).replace("<", "\\u003c")
    html = DATA.sub(lambda m: m[1] + beside + m[3], html, count=1)
    if not listing["teams"] or not isinstance(data, dict) or "row" not in data:
        return html
    rows = "".join(_row(data["row"], team) for team in listing["teams"])
    html = LIST.sub(lambda m: m[1] + rows + m[3], html, count=1)
    return LINE.sub(lambda m: m[1] + escape(listing["line"]) + m[3], html, count=1)
