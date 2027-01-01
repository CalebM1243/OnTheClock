"""Whether an answer from Sleeper is whole (issue #1664).

Sleeper's addresses are partly unpublished and change without notice. An answer that comes
back with a field missing is worse than none: rosters without players read as empty lineups,
projections without points as "100% to win". So the season pages' and the alerts' client
(:class:`SeasonSleeperClient`) looks at the answers they are worked out from, and one that
can't be the truth is an error like any other: the pages say Sleeper sent something we
can't read, and nothing is sent to a phone.

Not for live drafts, the crawlers or the captures, which read straight.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, date, datetime
from typing import Any

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.client import SleeperClient
from ontheclock.adapters.sleeper.projections import SEASON_POSITIONS, SleeperStatRow

log = logging.getLogger(__name__)

MIN_PROJECTED = 200
"""Players with projected points, a name, a position and an NFL team in a whole list of
projections. Real weeks have 382 to 529 (weeks 1,
10, 17 and 18 of 2025, week 18 of 2024, weeks 16 to 18 of 2026; read 25 Dec 2026), real
seasons 596 to 685."""
MIN_INJURED = 20
"""Players with an injury status in a week's projections. Real ones had 254."""
POINTS = ("pts_std", "pts_half_ppr", "pts_ppr")
EVERYBODYS = re.compile(r"/state/nfl|/players/nfl|/projections/nfl/.*")
"""Addresses about no league and no user: Sleeper not knowing one is Sleeper's trouble."""
_ROSTERS = re.compile(r"/league/\d+/rosters")
_PROJECTIONS = re.compile(r"/projections/nfl/(\d{4})(?:/\d{1,2})?\?.*")


class NotWholeError(UnexpectedPayloadError):
    """Sleeper answered, but with something missing that is always there."""


def season_on(today: date) -> int | None:
    """The NFL season being played, September to January; ``None`` in the other months, when
    lists are thin for good reasons."""
    if today.month >= 9:
        return today.year
    return today.year - 1 if today.month == 1 else None


def check(path: str, answer: Any, today: date) -> None:
    """Raise :class:`NotWholeError` for an answer to ``path`` that can't be whole. An answer
    of the wrong kind altogether is left to whoever parses it."""
    if path == "/state/nfl":
        _state(answer)
    elif _ROSTERS.fullmatch(path):
        _rosters(answer)
    elif asked := _PROJECTIONS.fullmatch(path):
        everybody = path.count("position[]=") == len(SEASON_POSITIONS)
        if everybody and int(asked[1]) == season_on(today):
            _projections(answer)


def _state(answer: Any) -> None:
    if not isinstance(answer, dict):
        return
    if not str(answer.get("season") or "").isdecimal():
        raise NotWholeError("the NFL state has no season")
    kind = answer.get("season_type")
    if not isinstance(kind, str) or not kind:
        raise NotWholeError("the NFL state has no season type")
    if kind == "regular" and type(answer.get("week")) is not int:
        raise NotWholeError("the NFL state has no week")


def _rosters(answer: Any) -> None:
    """Lineups with players in them, and the rosters say neither who the players are nor
    whose the teams are. (Before a draft there are no players; :func:`check_drafted` knows
    the league.)"""
    teams = [t for t in answer if isinstance(t, dict)] if isinstance(answer, list) else []
    playing = [t for t in teams if _named(t.get("starters"))]
    if not playing:
        return
    if not any("owner_id" in team for team in teams):
        raise NotWholeError("no roster says whose it is")
    if any(not team.get("players") for team in playing):
        # In 1,481 real 2025 leagues 405 teams had no players; none of them started anyone.
        raise NotWholeError("a team starts players and has none")
    cut = sum(1 for team in playing if not _holds_its_starters(team))
    if 2 * cut > len(playing):
        raise NotWholeError(f"{cut} rosters don't hold the players they start")


def _named(starters: object) -> list[str]:
    """The players in a list of starters; Sleeper marks an empty spot with "0"."""
    if not isinstance(starters, list):
        return []
    return [str(p) for p in starters if p not in (None, "", "0", 0)]


def _holds_its_starters(team: Mapping[str, Any]) -> bool:
    """Whether everyone a team starts is on its roster, as Sleeper has it."""
    players = team.get("players")
    held = {str(p) for p in players} if isinstance(players, list) else set()
    return held.issuperset(_named(team.get("starters")))


def _projections(answer: Any) -> None:
    if not isinstance(answer, list):
        return
    found = sum(1 for row in answer if isinstance(row, dict) and _usable(row))
    if found < MIN_PROJECTED:
        raise NotWholeError(f"only {found} players have projected points, a name and a team")


def _usable(row: Mapping[str, Any]) -> bool:
    stats, player = row.get("stats"), row.get("player")
    if not isinstance(stats, dict) or not isinstance(player, dict):
        return False
    points = [stats.get(name) for name in POINTS]
    return (
        any(isinstance(p, int | float) and p > 0 for p in points)
        and bool(row.get("team") or player.get("team"))
        and bool(player.get("position"))
        and bool(player.get("last_name"))
    )


def check_season(league: Mapping[str, Any]) -> None:
    """Raise :class:`NotWholeError` for a league that doesn't say its season: it would pass
    for one of another year, about which there is nothing to say."""
    if not str(league.get("season") or "").isdecimal():
        raise NotWholeError("a league has no season")


def check_drafted(league: Mapping[str, Any], rosters: object) -> None:
    """Raise :class:`NotWholeError` when a league that is playing has no player on any team,
    or no team at all. One empty team is nothing odd (an orphan, a team that is out)."""
    teams = [t for t in rosters if isinstance(t, dict)] if isinstance(rosters, list) else []
    playing = league.get("status") in ("in_season", "post_season")
    if playing and not any(team.get("players") for team in teams):
        raise NotWholeError("a league that is playing has no players")


def check_lineups(league: Mapping[str, Any], rosters: object, matchups: object, spots: int) -> None:
    """Raise :class:`NotWholeError` when no team of a league that plays today has filled half
    of its ``spots``: then the lineups are missing, not the players. For the alerts only: a
    page is opened after a draft too, before anyone has set a lineup."""
    settings = league.get("settings")
    if isinstance(settings, Mapping) and settings.get("best_ball"):
        return  # nobody sets a lineup there
    week = [t["starters"] for t in _dicts(matchups) if isinstance(t.get("starters"), list)]
    lists = week or [t.get("starters") for t in _dicts(rosters)]  # as the lineup is read
    if 2 * max((len(_named(starters)) for starters in lists), default=0) < spots:
        raise NotWholeError("no team of a league that plays has a lineup")


def _dicts(value: object) -> list[dict[str, Any]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def injuries_known(rows: Iterable[SleeperStatRow], today: date) -> bool:
    """Whether a week's projections still say who is hurt: in the season somebody always is."""
    if season_on(today) is None:
        return True
    hurt = sum(1 for row in rows if row.player is not None and row.player.injury_status)
    return hurt >= MIN_INJURED


class SeasonSleeperClient(SleeperClient):
    """A :class:`SleeperClient` whose answers are whole (:func:`check`), or an error."""

    def __init__(
        self,
        *args: Any,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._today = today

    async def _get_json(
        self,
        path: str,
        *,
        base_url: str | None = None,
        max_bytes: int | None = None,
        off_loop: bool = False,
        fresh: bool = False,
        fields: frozenset[str] | None = None,
    ) -> Any:
        try:
            answer = await super()._get_json(
                path,
                base_url=base_url,
                max_bytes=max_bytes,
                off_loop=off_loop,
                fresh=fresh,
                fields=fields,
            )
        except NotFoundError as exc:
            if EVERYBODYS.fullmatch(path):
                raise PlatformUnavailableError(str(exc)) from exc
            raise
        try:
            check(path, answer, self._today())
        except NotWholeError as exc:
            log.warning("an answer from Sleeper is not whole: %s", exc)
            raise
        return answer
