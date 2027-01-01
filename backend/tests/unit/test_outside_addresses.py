"""Every address outside ours that the server's code names has a watcher in
:data:`ontheclock.outside.SOURCES`, or a reason why it needs none (#2140)."""

from __future__ import annotations

import re
from pathlib import Path

import ontheclock
from ontheclock import outside

SOURCE = Path(ontheclock.__file__).parent

WATCHED = {
    "api.sleeper.app": (outside.SLEEPER, outside.SCORES),
    "api.sleeper.com": (outside.NUMBERS,),
    "github.com/nflverse/nflverse-data/releases/download/depth_charts": (outside.DEPTH_CHARTS,),
    "lm-api-reads.fantasy.espn.com": (outside.ESPN,),
    "noaa-hrrr-bdp-pds.s3.amazonaws.com": (outside.RAIN,),
    "fantasysports.yahooapis.com": (outside.YAHOO,),
    "api.login.yahoo.com": (outside.YAHOO,),
    "oauth2.googleapis.com": (outside.GOOGLE,),
    "accounts.google.com": (outside.GOOGLE,),
}
"""Address (a host, or a host and the start of its path) to the names that watch it."""

NOT_WATCHED = {
    "a.espncdn.com": "pictures the reader's browser fetches",
    "g.espncdn.com": "pictures the reader's browser fetches",
    "sleepercdn.com": "pictures the reader's browser fetches",
    "claude.ai": "Claude's apps call us",
    "claude.com": "Claude's apps call us",
    "platform.claude.com": "a link in a message",
    "docs.sleeper.com": "a link in a comment",
    "help.fantasyfootballcalculator.com": "a link in a comment",
    "github.com/CalebM1243": "links to this repository",
    "github.com/nflverse": "history and model files, read by jobs that fail where they run",
    "github.com/ffverse": "model files, read by jobs that fail where they run",
    "raw.githubusercontent.com": "expert ranks: a stand-in does their work",
    "fantasyfootballcalculator.com": "draft order: a kept copy does its work",
    "api.fantasypros.com": "read only with a key the server doesn't have",
    "freetsa.org": "news stamping, a job on the owner's PC",
    "timestamp.digicert.com": "news stamping, a job on the owner's PC",
    "storage.googleapis.com": "news headlines: the pages say since when none were read",
    "www.gdeltproject.org": "a link in a licence note",
    "registry.opendata.aws": "a link in a comment",
    "ontheclock-production.up.railway.app": "ours",
    "127.0.0.1": "this computer",
    "schema.org": "a name in page data, never read",
    "www.sitemaps.org": "a name in the sitemap, never read",
}

_ADDRESS = re.compile(r"https?://([a-z0-9-]+(?:\.[a-z0-9-]+)+)(/[A-Za-z0-9_./-]*)?")


def unknown(folder: Path) -> set[str]:
    """The addresses in ``folder``'s code that neither list covers."""
    found: set[str] = set()
    for path in folder.rglob("*.py"):
        for host, rest in _ADDRESS.findall(path.read_text(encoding="utf-8")):
            address = host + rest
            if not any(
                address == known or address.startswith(f"{known}/")
                for known in [*WATCHED, *NOT_WATCHED]
            ):
                found.add(address)
    return found


def test_every_outside_address_is_watched_or_has_its_reason() -> None:
    assert unknown(SOURCE) == set()


def test_the_names_exist() -> None:
    assert {name for names in WATCHED.values() for name in names} <= set(outside.SOURCES)


def test_a_new_address_is_found(tmp_path: Path) -> None:
    (tmp_path / "new.py").write_text('URL = "https://api.example.net/v1/x"\n', "utf-8")
    assert unknown(tmp_path) == {"api.example.net/v1/x"}
