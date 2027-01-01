"""What counts as using the app (#1157): each API route says it on itself.

A request counts when it is answered 2xx for a signed-in account that is not the
operator. Every API route's function carries :func:`counts_as` or, with the reason,
:func:`not_counted` (or its address is under :data:`NOT_COUNTED_UNDER`);
``test_usage_app.py`` fails on one with neither, so a new page can't be forgotten. The two
live channels are not HTTP requests and are noted where a channel is let in
(:mod:`ontheclock.api.usage`).

The Lineup tab also asks for the Waivers answer when nobody on the bench can fill a spot,
so a few Lineup visits count as Waivers too. That is rare and left as it is.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from enum import IntFlag, auto


class Feature(IntFlag):
    """One bit each, as stored. Only ever add at the end: a bit is never reused."""

    LIVE_DRAFT = auto()
    PRACTICE = auto()
    LINEUP = auto()
    WAIVERS = auto()
    TRADES = auto()
    PLAYOFF_ODDS = auto()
    POWER_RANKINGS = auto()
    RIVALRIES = auto()
    SCOUTING = auto()
    REPORT_CARDS = auto()
    DRAFT_REPORT = auto()
    WEEK_RECAP = auto()
    PREP_BOARD = auto()
    CHEAT_SHEET = auto()
    KEEPERS = auto()
    DYNASTY = auto()
    REWIND = auto()
    CLAUDE_CONNECTOR = auto()
    SLEEPER = auto()
    ESPN = auto()
    YAHOO = auto()


PLATFORMS: Mapping[str, Feature] = {
    "sleeper": Feature.SLEEPER,
    "espn": Feature.ESPN,
    "yahoo": Feature.YAHOO,
}


def name_of(feature: Feature) -> str:
    """The name a total is kept under (``live_draft``)."""
    return str(feature.name).lower()


_API = "/api/v1"
# Why a route counts as nothing.
ACCOUNT = "the account and its settings"
ON_THE_WAY = "a lookup on the way to a page, or one a page makes by itself"
UPLOAD = "sent by the extension, which also does it by itself"
NFL_NUMBERS = "the NFL's own numbers: no league in them, and no feature bit of their own"
PICKS = "picking NFL winners: no league in it, and no feature bit of its own"
ABOUT = "about the app, not a part of it"
LOOKUP_PAGE = "a page to look something up on, with no part of its own in the totals"
TABLE = "a table to look something up in, with no part of its own in the totals"
SHARED_RECAP = "a shared recap: the person's own links, and reading one without an account (#2151)"
NFL_PLAYS = "the NFL's own plays: no league in it, and no feature bit of its own"
PLAYOFF_POOL = "the playoff pool: the whole NFL, no league in it, and no feature bit of its own"
TRENDING = "a list of everybody's adds: no feature bit of its own"
PAST_SEASONS = "a look back at past seasons, and no feature bit of its own"
TRY = "the try without an account: counted on its own (usage.note_try, #1188)"
PASTED_GRADE = (
    "grading a pasted draft without an account: nothing about the visitor is kept (#2108)"
)

NOT_COUNTED_UNDER: Mapping[str, str] = {f"{_API}/admin/": "the operator's tools"}

_MARK = "usage_mark"


def _marked[F: Callable[..., object]](mark: Feature | str) -> Callable[[F], F]:
    def put(endpoint: F) -> F:
        setattr(endpoint, _MARK, mark)
        return endpoint

    return put


def counts_as[F: Callable[..., object]](feature: Feature) -> Callable[[F], F]:
    """A 2xx answer of this route is use of ``feature``. Goes right above the function."""
    return _marked(feature)


def not_counted[F: Callable[..., object]](reason: str) -> Callable[[F], F]:
    """This route counts as nothing, and why."""
    return _marked(reason)


def mark_of(endpoint: object) -> Feature | str | None:
    """What the route's function says: a feature, a reason, or nothing."""
    mark: Feature | str | None = getattr(endpoint, _MARK, None)
    return mark


def features_of(endpoint: object, route: str, platform: str | None = None) -> Feature:
    """The bits a 2xx answer of this route counts as (none for a route not counted).
    ``platform``: the path's, for a route that takes it as a parameter."""
    feature = mark_of(endpoint)
    if not isinstance(feature, Feature):
        return Feature(0)
    if platform is None:
        platform = next((name for name in PLATFORMS if route.startswith(f"{_API}/{name}/")), "")
    return feature | PLATFORMS.get(platform, Feature(0))
