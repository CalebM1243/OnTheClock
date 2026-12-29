"""What counts as using the app (#1157): one list from (method, route) to a feature.

A request counts when it is answered 2xx for a signed-in account that is not the
operator. Every API route is in :data:`COUNTED` or, with the reason, in
:data:`NOT_COUNTED` (or under :data:`NOT_COUNTED_UNDER`); ``test_usage_app.py`` fails on
one that is in neither, so a new page can't be forgotten. The two live channels are not
HTTP requests and are noted where a channel is let in (:mod:`ontheclock.api.usage`).

The Lineup tab also asks for the Waivers answer when nobody on the bench can fill a spot,
so a few Lineup visits count as Waivers too. That is rare and left as it is.
"""

from __future__ import annotations

from collections.abc import Mapping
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
_SLEEPER = f"{_API}/sleeper"
_ESPN = f"{_API}/espn"
_YAHOO = f"{_API}/yahoo"


def _both(method: str, path: str, feature: Feature) -> dict[tuple[str, str], Feature]:
    return {(method, f"{root}{path}"): feature for root in (_SLEEPER, _ESPN)}


def _all(method: str, path: str, feature: Feature) -> dict[tuple[str, str], Feature]:
    return {**_both(method, path, feature), (method, f"{_YAHOO}{path}"): feature}


def _each(feature: Feature, *routes: str) -> dict[tuple[str, str], Feature]:
    """``"GET /path"`` strings under ``/api/v1``."""
    found: dict[tuple[str, str], Feature] = {}
    for route in routes:
        method, path = route.split(" ", 1)
        found[(method, f"{_API}{path}")] = feature
    return found


_LEAGUE = "/leagues/{league_id}"
_OFFERS = "/{platform}/leagues/{league_id}/trade-offers"

COUNTED: Mapping[tuple[str, str], Feature] = {
    **_each(
        Feature.LIVE_DRAFT,
        "GET /sleeper/drafts/{draft_id}/live",
        "GET /sleeper/drafts/{draft_id}/block",
        "GET /sleeper/drafts/{draft_id}/availability",
        "GET /sleeper/drafts/{draft_id}/advice",
        "PUT /sleeper/drafts/{draft_id}/presence",
        "GET /espn/feeds/{feed_id}/live",
        "PUT /espn/feeds/{feed_id}/presence",
        "GET /yahoo/feeds/{feed_id}/live",
        "PUT /yahoo/feeds/{feed_id}/presence",
    ),
    **_each(
        Feature.PRACTICE,
        "POST /practice",
        "POST /practice/first-rounds",
        "DELETE /practice/first-rounds",
        "POST /practice/from-draft",
        "POST /practice/from-try",
        "GET /practice/leagues/{league_id}",
        "GET /practice/{draft_id}",
        "GET /practice/{draft_id}/players",
        "POST /practice/{draft_id}/pick",
        "POST /practice/{draft_id}/undo",
        "POST /practice/{draft_id}/again",
        "POST /practice/{draft_id}/nominate",
        "POST /practice/{draft_id}/bid",
        "DELETE /practice/by-hand",
        "DELETE /practice/{draft_id}",
    ),
    **_each(Feature.WAIVERS, "GET /time-out"),
    **_all("GET", f"{_LEAGUE}/lineup", Feature.LINEUP),
    **_each(
        Feature.LINEUP,
        f"GET /sleeper{_LEAGUE}/advice-record",
        f"GET /espn{_LEAGUE}/advice-record",
    ),
    **_each(
        Feature.WAIVERS,
        f"GET /sleeper{_LEAGUE}/pickup-record",
        f"GET /espn{_LEAGUE}/pickup-record",
    ),
    **_all("GET", f"{_LEAGUE}/lineup/matchup", Feature.LINEUP),
    **_each(Feature.LINEUP, f"GET /sleeper{_LEAGUE}/preview", f"GET /espn{_LEAGUE}/preview"),
    **_all("GET", f"{_LEAGUE}/waivers", Feature.WAIVERS),
    **_each(Feature.WAIVERS, f"GET /sleeper{_LEAGUE}/claims"),  # Sleeper only
    **_both("GET", f"{_LEAGUE}/swap", Feature.WAIVERS),
    **_both("GET", f"{_LEAGUE}/waiver-money", Feature.WAIVERS),
    **_both("GET", f"{_LEAGUE}/player", Feature.WAIVERS),
    **_both("GET", f"{_LEAGUE}/free", Feature.WAIVERS),
    **_both("GET", f"{_LEAGUE}/players", Feature.WAIVERS),
    **_both("GET", f"{_LEAGUE}/owners", Feature.WAIVERS),
    **_both("GET", f"{_LEAGUE}/hurt", Feature.WAIVERS),
    **_both("GET", f"{_LEAGUE}/steady", Feature.WAIVERS),
    **_both("GET", f"{_LEAGUE}/drops", Feature.WAIVERS),
    **_both("GET", f"{_LEAGUE}/weeks-ahead", Feature.WAIVERS),
    **_both("GET", f"{_LEAGUE}/week-leaders", Feature.WAIVERS),
    **_both("GET", f"{_LEAGUE}/allowed", Feature.WAIVERS),
    **_both("GET", f"{_LEAGUE}/streamers", Feature.WAIVERS),
    **_each(Feature.WAIVERS, "GET /streamers"),
    ("GET", f"{_API}/rankings"): Feature.WAIVERS,
    **_both("GET", f"{_LEAGUE}/followed", Feature.WAIVERS),
    **_both("PUT", f"{_LEAGUE}/followed/{{player_id}}", Feature.WAIVERS),
    **_both("DELETE", f"{_LEAGUE}/followed/{{player_id}}", Feature.WAIVERS),
    **_all("GET", f"{_LEAGUE}/trade-league", Feature.TRADES),
    **_all("POST", f"{_LEAGUE}/trade-analysis", Feature.TRADES),
    **_all("POST", f"{_LEAGUE}/trade-ideas", Feature.TRADES),
    **_each(
        Feature.TRADES,
        *(
            route.format(offers)
            for offers in (_OFFERS, f"/yahoo{_LEAGUE}/trade-offers")
            for route in ("GET {}", "PUT {}", "DELETE {}/{{idea}}")
        ),
    ),
    **_all("GET", f"{_LEAGUE}/playoff-odds", Feature.PLAYOFF_ODDS),
    **_all("GET", f"{_LEAGUE}/power", Feature.POWER_RANKINGS),
    **_both("GET", f"{_LEAGUE}/strengths", Feature.POWER_RANKINGS),
    **_all("GET", f"{_LEAGUE}/rivalries", Feature.RIVALRIES),
    **_all("GET", f"{_LEAGUE}/rivalries/{{team}}/games", Feature.RIVALRIES),
    # No Yahoo twin: the champions and records are read for Sleeper and ESPN only.
    **_each(
        Feature.RIVALRIES,
        f"GET /sleeper{_LEAGUE}/history",
        f"GET /espn{_LEAGUE}/history",
        f"GET /sleeper{_LEAGUE}/records",
        f"GET /espn{_LEAGUE}/records",
    ),
    ("GET", f"/api/v1/sleeper{_LEAGUE}/awards"): Feature.REPORT_CARDS,
    ("GET", f"/api/v1/espn{_LEAGUE}/awards"): Feature.REPORT_CARDS,
    **_all("GET", f"{_LEAGUE}/scouting", Feature.SCOUTING),
    **_all("GET", f"{_LEAGUE}/transactions", Feature.REPORT_CARDS),
    **_both("GET", f"{_LEAGUE}/activity", Feature.REPORT_CARDS),
    **_both("GET", f"{_LEAGUE}/built", Feature.REPORT_CARDS),
    **_both("GET", f"{_LEAGUE}/players/{{player_id}}/path", Feature.REPORT_CARDS),
    **_both("GET", f"{_LEAGUE}/prizes", Feature.REPORT_CARDS),
    **_both("PUT", f"{_LEAGUE}/prizes", Feature.REPORT_CARDS),
    **_all("GET", f"{_LEAGUE}/draft-report", Feature.DRAFT_REPORT),
    **_all("GET", f"{_LEAGUE}/story", Feature.WEEK_RECAP),
    **_each(Feature.WEEK_RECAP, f"POST /sleeper{_LEAGUE}/recaps", f"POST /espn{_LEAGUE}/recaps"),
    **_each(Feature.DRAFT_REPORT, "GET /sleeper/drafts/{draft_id}/report"),
    **_each(Feature.TRADES, "POST /trade-check", "GET /trade-chart"),
    **_each(
        Feature.PREP_BOARD,
        "GET /board",
        "GET /early-picks",
        "GET /board/notes",
        "GET /board/notes/order",
        "PUT /board/notes/order",
        "PUT /board/notes/{player_id}",
        "DELETE /board/notes/{player_id}",
        "GET /plans/{league}",
        "PUT /plans/{league}",
        "GET /board/players/{player_id}/average-picks",
    ),
    **_each(Feature.CHEAT_SHEET, "POST /sheet", "GET /sleeper/drafts/{draft_id}/sheet"),
    **_each(
        Feature.KEEPERS,
        "POST /keepers",
        "GET /keepers/players",
        "GET /keepers/sleeper/{league_id}",
        "GET /keepers/sleeper/{league_id}/everyone",
        "GET /keepers/espn/{league_id}/everyone",
    ),
    **_each(Feature.WAIVERS, "GET /steady"),
    **_each(
        Feature.DYNASTY,
        "GET /dynasty/trade-values",
        "GET /dynasty/values/{player_id}/history",
        "POST /dynasty/trade-check",
        "GET /sleeper/leagues/{league_id}/dynasty-roster",
    ),
    **_each(
        Feature.REWIND,
        "GET /rewind",
        "GET /rewind/sleeper/drafts",
        "GET /rewind/{platform}/{draft_id}",
        "GET /rewind/sleeper/{draft_id}/hindsight",
        "GET /rewind/espn/drafts",
        "GET /rewind/espn/{league_id}/{season}",
        "GET /rewind/espn/{league_id}/{season}/hindsight",
    ),
}


def _not(reason: str, *routes: str) -> dict[tuple[str, str], str]:
    found: dict[tuple[str, str], str] = {}
    for route in routes:
        method, path = route.split(" ", 1)
        found[(method, f"{_API}{path}")] = reason
    return found


_UPLOAD = "sent by the extension, which also does it by itself"

NOT_COUNTED: Mapping[tuple[str, str], str] = {
    **_not(
        "a page to look something up on, with no part of its own in the totals",
        f"GET /sleeper{_LEAGUE}/rules",
        f"GET /espn{_LEAGUE}/rules",
        "GET /season-leaders",
        f"GET /sleeper{_LEAGUE}/season-leaders",
        f"GET /espn{_LEAGUE}/season-leaders",
        f"GET /sleeper{_LEAGUE}/injury-luck",
        f"GET /espn{_LEAGUE}/injury-luck",
    ),
    **_not("a look something up page, with no part of its own in the totals", "GET /start"),
    **_not(
        "a table to look something up in, with no part of its own in the totals",
        "GET /touchdown-luck",
        "GET /club-changes",
        "GET /espn/leagues/{league_id}/rostered",
    ),
    **_not(
        "the try without an account: counted on its own (usage.note_try, #1188)",
        "GET /try",
        "GET /try/{pack}/{path}",
    ),
    **_not(
        "a shared recap: the person's own links, and reading one without an account (#2151)",
        "GET /recaps",
        "DELETE /recaps/{recap_id}",
        "GET /recaps/{recap_id}",
    ),
    **_not(
        "grading a pasted draft without an account: nothing about the visitor is kept (#2108)",
        "GET /grade",
        "POST /grade",
    ),
    **_not(
        _UPLOAD,
        "POST /sleeper/drafts/{draft_id}/feed",
        "POST /espn/feeds",
        "GET /espn/feeds/mine",
        "POST /espn/feeds/{feed_id}/goodbye",
        "POST /espn/feeds/{feed_id}/frames",
        "POST /espn/leagues/{league_id}/waivers",
        "POST /espn/leagues/{league_id}/transactions",
        "POST /espn/leagues/{league_id}/rivalries",
        "POST /espn/leagues/{league_id}/scouting",
        "POST /espn/leagues/{league_id}/practice",
        "POST /espn/leagues/{league_id}/share",
        "POST /yahoo/feeds",
        "GET /yahoo/feeds/mine",
        "POST /yahoo/feeds/{feed_id}/goodbye",
        "POST /yahoo/feeds/{feed_id}/frames",
    ),
    **_not(
        "a lookup on the way to a page, or one a page makes by itself",
        "GET /sleeper/drafts/{draft_id}/context",
        "GET /sleeper/drafts/{draft_id}/picks",
        "GET /sleeper/drafts/{draft_id}/find",
        "GET /sleeper/leagues/{league_id}/draft",
        "GET /sleeper/leagues/{league_id}/format",
        "GET /sleeper/leagues/{league_id}/teams",
        "GET /sleeper/users/{username}/leagues",
        "GET /espn/leagues",
        "GET /espn/leagues/{league_id}/share",
        "GET /sleeper/leagues/{league_id}/players/{player_id}",
        "GET /espn/leagues/{league_id}/players/{player_id}",
        "GET /nfl/players/names",
        "GET /sleeper/leagues/{league_id}/players/{player_id}/weeks/{week}/points",
        "GET /espn/leagues/{league_id}/players/{player_id}/weeks/{week}/points",
        "GET /players/{player_id}",
        "GET /sleeper/leagues/{league_id}/players/{player_id}/seasons",
        "GET /espn/leagues/{league_id}/players/{player_id}/seasons",
        "GET /players/{player_id}/seasons",
        "GET /players/{player_id}/injury-history",
        "GET /practice/espn-leagues",
        "GET /yahoo/leagues",
        "GET /yahoo/leagues/{league_id}/format",
        "GET /yahoo/leagues/{league_id}/keepers",
        "GET /yahoo/leagues/{league_id}/setup",
        "GET /yahoo/leagues/{league_id}/last-week",
        "GET /sleeper/leagues/{league_id}/last-week",
        "GET /sleeper/leagues/{league_id}/pictures",
    ),
    **_not(
        "the account and its settings",
        "GET /access",
        "GET /account",
        "GET /account/data",
        "GET /account/draft-reading",
        "DELETE /account",
        "GET /account/league",
        "GET /yahoo/account",
        "POST /yahoo/account/connect",
        "DELETE /yahoo/account",
        "PUT /account/league",
        "GET /account/connections",
        "DELETE /account/connections/{connection_id}",
        "DELETE /espn/leagues/{league_id}/share",
        "GET /imports",
        "DELETE /imports/{league}",
        "GET /alerts",
        "POST /alerts/all",
        "POST /alerts/drafts",
        "POST /alerts/near",
        "POST /alerts/leagues",
        "POST /alerts/devices",
        "POST /alerts/devices/check",
        "POST /alerts/devices/remove",
        "POST /alerts/kinds",
        "POST /alerts/leagues/leave",
        "POST /alerts/off",
        "POST /alerts/scores",
        "POST /alerts/test",
        "GET /alerts/messages",
        "DELETE /alerts/messages",
    ),
    **_not(
        "about the app, not a part of it",
        "GET /stats",
        "GET /strategies",
        "GET /handcuffs",
        "GET /draft-class",
        "GET /nfl/teams/{team}",
        "GET /corrections",
        "GET /corrections/league",
        "GET /nfl/schedule",
        "GET /corrections/espn",
        "GET /problems/about",
        "POST /problems",
        # Reading your own reports is not using a fantasy feature.
        "GET /problems/mine",
        "POST /page-errors",
        "POST /usage/shared",
    ),
    **_not(
        "the NFL's own numbers: no league in them, and no feature bit of their own",
        "GET /nfl/games",
        "GET /nfl/games/{week}/{home}",
        "GET /nfl/roles",
        "GET /nfl/byes",
        "GET /nfl/outlook",
        "GET /injuries",
        "GET /milestones",
    ),
    **_not(
        "the NFL's own plays: no league in it, and no feature bit of its own",
        "GET /near-goal",
        "GET /offenses",
    ),
    **_not(
        "the playoff pool: the whole NFL, no league in it, and no feature bit of its own",
        "GET /playoff-pool",
        "GET /nfl/playoffs",
        "GET /nfl/playoffs/mine",
    ),
    **_not(
        "survivor pools: the whole NFL, no league in it, and no feature bit of its own",
        "GET /win-chances",
    ),
    **_not("a list of the season's new players: no feature bit of its own", "GET /rookies"),
    **_not("the week's best players: no league in it", "GET /week-leaders"),
    **_not(
        "a list of everybody's adds: no feature bit of its own",
        "GET /trending",
        "GET /trending/leagues",
    ),
    **_not(
        "the NFL's own scores: no league in it, and no feature bit of its own", "GET /nfl/games"
    ),
    **_not(
        "a look back at past seasons, and no feature bit of its own",
        "GET /sleeper/career",
        "GET /espn/career",
    ),
    **_not(
        "picking NFL winners: no league in it, and no feature bit of its own",
        "GET /picks",
        "GET /picks/{season}/{week}",
        "PUT /picks/{season}/{week}",
    ),
    **_not("the NFL's own standings: no league in it", "GET /nfl/standings"),
    **_not(
        "public player numbers of a season: no league in it, and no feature bit of its own",
        "GET /season-values",
    ),
}

NOT_COUNTED_UNDER: Mapping[str, str] = {f"{_API}/admin/": "the operator's tools"}


def features_of(method: str, route: str, platform: str | None = None) -> Feature:
    """The bits a 2xx answer of this route counts as (none for a route not counted).
    ``platform``: the path's, for a route that takes it as a parameter."""
    feature = COUNTED.get((method, route))
    if feature is None:
        return Feature(0)
    if platform is None:
        platform = next((name for name in PLATFORMS if route.startswith(f"{_API}/{name}/")), "")
    return feature | PLATFORMS.get(platform, Feature(0))
