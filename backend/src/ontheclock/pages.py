"""The dashboard's pages, as each describes itself in ``clients/src/dashboard/*/page.json``.

The build writes what the server needs of them into ``pages.json`` beside the built pages.
Without a build (tests, a checkout) the source files are read instead.

The League page's pages under More are read the same way: ``league-pages.json`` of the
build, else ``clients/src/league/pages/*.json``.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

_SOURCE: Final = Path(__file__).resolve().parents[3] / "clients" / "src" / "dashboard"

_LEAGUE_SOURCE: Final = _SOURCE.parent / "league" / "pages"


@dataclass(frozen=True)
class DashboardPage:
    id: str
    file: str
    """Its file in the built dashboard."""
    report: str
    """Its name in a problem report."""
    listed: dict[str, Any] | None
    """Set when a search engine may list it: its place in the sitemap, and more."""
    preview: bool
    """Whether it describes itself to a chat app that previews its link."""


def from_source(root: Path) -> list[dict[str, Any]]:
    """The list as the build would write it, from the source files."""
    found = []
    for file in [root / "page.json", *sorted(root.glob("*/page.json"))]:
        page = json.loads(file.read_text(encoding="utf-8"))
        folder = "" if file.parent == root else file.parent.name
        found.append(
            {
                "id": page.get("id", folder),
                "file": f"{folder}/index.html" if folder else "index.html",
                "report": page["report"],
                "listed": page.get("listed"),
                "preview": "description" in page and page.get("preview", True),
            }
        )
    return found


def load(built: Path | None, source: Path = _SOURCE) -> tuple[DashboardPage, ...]:
    """The built list when there is one, else the source files."""
    listing = None if built is None else built / "pages.json"
    if listing is not None and listing.is_file():
        rows = json.loads(listing.read_text(encoding="utf-8"))
    elif (source / "page.json").is_file():
        rows = from_source(source)
    else:
        rows = []
    return tuple(DashboardPage(**row) for row in rows)


def load_league_ids(built: Path | None, source: Path = _LEAGUE_SOURCE) -> tuple[str, ...]:
    """The ids of the League page's pages under More, in the More list's order."""
    listing = None if built is None else built / "league-pages.json"
    if listing is not None and listing.is_file():
        return tuple(json.loads(listing.read_text(encoding="utf-8")))
    found = []
    for file in source.glob("*.json"):
        page = json.loads(file.read_text(encoding="utf-8"))
        order = page["order"]
        found.append((order is None, order or 0, file.stem, page["id"]))
    return tuple(row[-1] for row in sorted(found))


_BUILT: Final = os.environ.get("ONTHECLOCK_DASHBOARD_DIR")

PAGES: Final = load(Path(_BUILT) if _BUILT else None)
LEAGUE_PAGE_IDS: Final = load_league_ids(Path(_BUILT) if _BUILT else None)
