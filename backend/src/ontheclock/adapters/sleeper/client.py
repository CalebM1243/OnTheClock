"""Thin async HTTP client for Sleeper's public, read-only API.

No auth is needed. Sleeper's only published limit is "stay under 1,000 calls a minute per
IP"; one live draft costs at most about 54 calls a minute (see ``PollingConfig``), and
the server passes in a limiter that keeps every call it makes under one budget. The
client retries transient failures (timeouts, 429, 5xx) with exponential backoff, and
turns everything else into adapter errors.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import re
import time
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from types import TracebackType
from typing import Any, Self

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from ontheclock import __version__, outside
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.ratelimit import Limiter
from ontheclock.adapters.sleeper.matchups import games_only
from ontheclock.adapters.sleeper.projections import (
    MAX_ROWS,
    SEASON_POSITIONS,
    STAT_ROWS,
    SleeperStatRow,
    share_field_sets,
)
from ontheclock.adapters.sleeper.schemas import (
    SleeperDraft,
    SleeperDraftSummary,
    SleeperLeague,
    SleeperPick,
    SleeperRoster,
    SleeperTradedPick,
    SleeperUser,
)
from ontheclock.route_times import SLEEPER, waiting

log = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.sleeper.app/v1"
DEFAULT_PROJECTIONS_URL = "https://api.sleeper.com"
"""Where Sleeper's own apps read projections. Not part of the published API."""
DEFAULT_WEEKLY_PROJECTIONS_URL = "https://api.sleeper.app"
"""Where one week's projections were read (probed 2026-12-11, HTTP 200). Not part of
the published API either."""
TRENDING_KINDS = ("add", "drop")
MAX_TRENDING_LIMIT = 200
MAX_PROJECTION_BYTES = 20_000_000
"""The payload is about 3 MB. Much more than that is not it."""
MAX_PLAYERS_BYTES = 30_000_000
"""Sleeper's player list is about 5 MB (December 2026)."""
MAX_LINES_BYTES = 40_000_000
MAX_OWNERSHIP_BYTES = 2 * 1024 * 1024
"""A week's ownership of every player was about 30 kB (December 2026)."""
MAX_SCORES_BYTES = 2 * 1024 * 1024
"""Every sport's open lines were about 4.6 MB (December 2026)."""
_SEASON = re.compile(r"\d{4}")
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
_LONG_ID = re.compile(r"\d{6,}")
_ACCOUNT = re.compile(r"/user/[^/\s?#\"']+")


_MATCHUPS = re.compile(r"/league/\d+/matchups/\d{1,2}")


def redact_ids(text: str) -> str:
    """Replace Sleeper ids (long digit runs: user, league, draft ids) with ``<id>``,
    and whatever names an account in a ``/user/...`` path (an id or a username)."""
    return _LONG_ID.sub("<id>", _ACCOUNT.sub("/user/<id>", text))


_REDACT_ALL: ContextVar[bool] = ContextVar("ontheclock_sleeper_redact_all", default=False)


@contextmanager
def redacting_logs() -> Iterator[None]:
    """While this is open (in this task and the tasks it starts), no Sleeper id reaches
    a log line or an error message, whatever client is used: not ours, and not httpx's
    own request log. Code that reads other people's drafts wraps itself in this, so its
    privacy does not depend on how its caller built the client or set up logging."""
    token = _REDACT_ALL.set(True)
    try:
        yield
    finally:
        _REDACT_ALL.reset(token)


def _must_redact(path: str) -> bool:
    """Account lookups are always redacted: the path names somebody's account."""
    return _REDACT_ALL.get() or path.startswith("/user/")


class _RedactRequestLog(logging.Filter):
    """httpx logs every request's full URL at INFO. This rewrites those lines for
    account lookups, and for everything inside :func:`redacting_logs`."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # a log line we can't format is not ours to judge
            return True
        if _REDACT_ALL.get() or "/user/" in message:
            record.msg, record.args = redact_ids(message), None
        return True


logging.getLogger("httpx").addFilter(_RedactRequestLog())


FRESH_PARAM = "_"
"""A query parameter that changes on every read, so the read is never answered from a
shared cache. Sleeper's draft endpoints are served with ``s-maxage`` 15 s (picks) or
30 s (draft, traded picks) plus ``stale-while-revalidate=300``: a plain read during a
live draft can be 15 s or more behind (measured in a live mock on 2026-12-12: a run
of CPU picks one second apart showed up 12 s late on the plain URL and at once with
this parameter, and a panel opened before the start kept saying the draft hadn't
started). Sleeper ignores the parameter; caches key on it."""

_DRAFTS = TypeAdapter(list[SleeperDraft])
_DRAFT_SUMMARIES = TypeAdapter(list[SleeperDraftSummary])
_LEAGUES = TypeAdapter(list[SleeperLeague])
_PICKS = TypeAdapter(list[SleeperPick])
_TRADED = TypeAdapter(list[SleeperTradedPick])
_USERS = TypeAdapter(list[SleeperUser])
_ROSTERS = TypeAdapter(list[SleeperRoster])


def _only(fields: frozenset[str]) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """A ``json.loads`` hook that drops a player's other fields."""

    def keep(found: dict[str, Any]) -> dict[str, Any]:
        if "player_id" not in found:
            return found
        return {name: value for name, value in found.items() if name in fields}

    return keep


class SleeperClient:
    """Typed access to the Sleeper endpoints the draft assistant needs.

    Use as an async context manager, or pass in a shared ``httpx.AsyncClient`` (the
    caller then owns its lifetime).
    """

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        projections_url: str = DEFAULT_PROJECTIONS_URL,
        weekly_projections_url: str = DEFAULT_WEEKLY_PROJECTIONS_URL,
        http: httpx.AsyncClient | None = None,
        timeout_seconds: float = 10.0,
        max_attempts: int = 3,
        backoff_seconds: float = 0.5,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        redact_logs: bool = False,
        limiter: Limiter | None = None,
    ) -> None:
        """``redact_logs`` keeps account ids out of logs and error messages (crawling).
        ``limiter`` is asked before every request, retries included; share one between
        everything in the process that talks to Sleeper."""
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(
            timeout=timeout_seconds,
            headers={"User-Agent": f"OnTheClock/{__version__}"},
        )
        self._base_url = base_url.rstrip("/")
        self._projections_url = projections_url.rstrip("/")
        self._weekly_projections_url = weekly_projections_url.rstrip("/")
        self._max_attempts = max_attempts
        self._backoff_seconds = backoff_seconds
        self._sleep = sleep
        self._redact = redact_logs
        self._limiter = limiter
        self._fresh_tokens = itertools.count(time.time_ns())

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    # --------------------------------------------------------------- endpoints

    async def get_league(self, league_id: str, *, fresh: bool = False) -> SleeperLeague:
        data = await self._get_json(f"/league/{league_id}", fresh=fresh)
        return _parse_one(SleeperLeague, data, "league")

    async def get_league_users(self, league_id: str, *, fresh: bool = False) -> list[SleeperUser]:
        data = await self._get_json(f"/league/{league_id}/users", fresh=fresh)
        return _parse_list(_USERS, data, "users")

    async def get_league_rosters(
        self, league_id: str, *, fresh: bool = False
    ) -> list[SleeperRoster]:
        data = await self._get_json(f"/league/{league_id}/rosters", fresh=fresh)
        return _parse_list(_ROSTERS, data, "rosters")

    async def get_league_drafts(self, league_id: str) -> list[SleeperDraft]:
        data = await self._get_json(f"/league/{league_id}/drafts")
        return _parse_list(_DRAFTS, data, "drafts")

    async def get_draft(self, draft_id: str, *, fresh: bool = False) -> SleeperDraft:
        """``fresh``: skip Sleeper's shared cache (see :data:`FRESH_PARAM`); for live drafts."""
        data = await self._get_json(f"/draft/{draft_id}", fresh=fresh)
        return _parse_one(SleeperDraft, data, "draft")

    async def get_draft_settings(self, draft_id: str) -> dict[str, Any]:
        """The draft's ``settings`` as Sleeper sends them, for what :class:`SleeperDraft`
        leaves out (:mod:`ontheclock.api.draft_clock`)."""
        data = await self._get_json(f"/draft/{draft_id}")
        settings = data.get("settings") if isinstance(data, dict) else None
        return settings if isinstance(settings, dict) else {}

    async def get_draft_picks(self, draft_id: str, *, fresh: bool = False) -> list[SleeperPick]:
        data = await self._get_json(f"/draft/{draft_id}/picks", fresh=fresh)
        return _parse_list(_PICKS, data, "picks")

    async def get_traded_picks(
        self, draft_id: str, *, fresh: bool = False
    ) -> list[SleeperTradedPick]:
        data = await self._get_json(f"/draft/{draft_id}/traded_picks", fresh=fresh)
        return _parse_list(_TRADED, data, "traded picks")

    async def get_user(self, username_or_id: str) -> SleeperUser:
        data = await self._get_json(f"/user/{username_or_id}")
        return _parse_one(SleeperUser, data, "user", private=True)

    async def get_user_drafts(
        self,
        user_id: str,
        season: str,
        *,
        on_bad_entry: Callable[[UnexpectedPayloadError], None] | None = None,
    ) -> list[SleeperDraftSummary]:
        """Every NFL draft the user was in for a season (league drafts and mocks).

        One entry we can't read normally fails the whole list. With ``on_bad_entry``
        the entry is left out instead and reported to that function, so a crawl does
        not lose a user's other drafts to one odd one."""
        data = await self._get_json(f"/user/{user_id}/drafts/nfl/{season}")
        if on_bad_entry is None or not isinstance(data, list):
            return _parse_list(_DRAFT_SUMMARIES, data, "user drafts", private=True)
        summaries: list[SleeperDraftSummary] = []
        for entry in data:
            try:
                summaries.append(_parse_one(SleeperDraftSummary, entry, "user draft", private=True))
            except UnexpectedPayloadError as exc:
                on_bad_entry(exc)
        return summaries

    async def get_user_leagues(self, user_id: str, season: str) -> list[SleeperLeague]:
        """The user's leagues for a season, read league by league: one league with an odd
        field no longer hides the rest. An odd league keeps its id, name, status and
        sport (so it is still listed and its alerts keep running) and loses the rest;
        one with no readable id is left out. Either way it is logged without a value.
        An answer that is not a list, or whose every league is unreadable, is still an
        error, never an empty list."""
        data = await self._get_json(f"/user/{user_id}/leagues/nfl/{season}")
        if not isinstance(data, list):
            return _parse_list(_LEAGUES, data, "user leagues", private=True)
        leagues: list[SleeperLeague] = []
        odd = 0
        for entry in data:
            try:
                leagues.append(_parse_one(SleeperLeague, entry, "user league", private=True))
                continue
            except UnexpectedPayloadError as exc:
                reason = str(exc)
            odd += 1
            bare = _bare_league(entry, season)
            log.warning(
                "sleeper user leagues: one league read with only its basics (%s)"
                if bare
                else "sleeper user leagues: one league left out, no readable id (%s)",
                reason,
            )
            if bare:
                leagues.append(bare)
        if data and odd == len(data) and not leagues:
            raise UnexpectedPayloadError(
                "could not parse Sleeper user leagues (no league readable)"
            )
        return leagues

    async def get_season_projections(
        self, season: str, positions: Sequence[str] = SEASON_POSITIONS
    ) -> list[SleeperStatRow]:
        """Every player's projected season totals (see
        :mod:`ontheclock.adapters.sleeper.projections`). One call, about 3 MB."""
        return await _stat_rows(await self.get_raw_season_projections(season, positions))

    async def get_raw_season_projections(
        self, season: str, positions: Sequence[str] = SEASON_POSITIONS
    ) -> Any:
        """The same payload, unparsed (to save it)."""
        if not _SEASON.fullmatch(season):
            raise ValueError(f"not a season: {season!r}")
        unknown = [position for position in positions if position not in SEASON_POSITIONS]
        if unknown or not positions:
            raise ValueError(f"positions must be among {', '.join(SEASON_POSITIONS)}")
        asked = "&".join(f"position[]={position}" for position in positions)
        return await self._get_json(
            f"/projections/nfl/{season}?season_type=regular&{asked}&order_by=adp_ppr",
            base_url=self._projections_url,
            max_bytes=MAX_PROJECTION_BYTES,
            off_loop=True,
        )

    async def get_raw_season_stats(
        self, season: str, positions: Sequence[str] = SEASON_POSITIONS
    ) -> Any:
        """Every player's real regular-season totals for ``season``, unparsed: the
        same shape as the projections payload, from the same unpublished endpoint.
        Used for multi-season work (age curves, dynasty backtests)."""
        if not _SEASON.fullmatch(season):
            raise ValueError(f"not a season: {season!r}")
        unknown = [position for position in positions if position not in SEASON_POSITIONS]
        if unknown or not positions:
            raise ValueError(f"positions must be among {', '.join(SEASON_POSITIONS)}")
        asked = "&".join(f"position[]={position}" for position in positions)
        return await self._get_json(
            f"/stats/nfl/{season}?season_type=regular&{asked}",
            base_url=self._projections_url,
            max_bytes=MAX_PROJECTION_BYTES,
            off_loop=True,
        )

    async def get_raw_week_stats(
        self,
        season: str,
        week: int,
        positions: Sequence[str] = SEASON_POSITIONS,
        *,
        fresh: bool = False,
    ) -> Any:
        """Every player's real stats for one regular-season week, unparsed: the row
        shape of :meth:`get_raw_season_stats`, with ``week`` set (the draft rewind, the
        backtests and the in-season form estimate score teams week by week on these).
        ``fresh`` skips Sleeper's edge cache, for a week whose stat corrections may
        still come."""
        if not _SEASON.fullmatch(season):
            raise ValueError(f"not a season: {season!r}")
        if not 1 <= week <= 18:
            raise ValueError(f"not a regular-season week: {week!r}")
        unknown = [position for position in positions if position not in SEASON_POSITIONS]
        if unknown or not positions:
            raise ValueError(f"positions must be among {', '.join(SEASON_POSITIONS)}")
        asked = "&".join(f"position[]={position}" for position in positions)
        return await self._get_json(
            f"/stats/nfl/{season}/{week}?season_type=regular&{asked}",
            base_url=self._projections_url,
            max_bytes=MAX_PROJECTION_BYTES,
            off_loop=True,
            fresh=fresh,
        )

    async def get_week_stats(
        self,
        season: str,
        week: int,
        positions: Sequence[str] = SEASON_POSITIONS,
        *,
        fresh: bool = False,
    ) -> list[SleeperStatRow]:
        """One regular-season week's real stats, parsed and checked like
        :meth:`get_season_projections`."""
        raw = await self.get_raw_week_stats(season, week, positions, fresh=fresh)
        return await _stat_rows(raw)

    async def get_raw_week_projections(
        self, season: str, week: int, positions: Sequence[str] = SEASON_POSITIONS
    ) -> Any:
        """Every player's projected stats for one regular-season week, unparsed: the
        same row shape as the season payload, with ``week`` set. Each row's ``player``
        holds the player's injury status as Sleeper had it when it answered."""
        if not _SEASON.fullmatch(season):
            raise ValueError(f"not a season: {season!r}")
        if not 1 <= week <= 18:
            raise ValueError(f"not a regular-season week: {week!r}")
        unknown = [position for position in positions if position not in SEASON_POSITIONS]
        if unknown or not positions:
            raise ValueError(f"positions must be among {', '.join(SEASON_POSITIONS)}")
        asked = "&".join(f"position[]={position}" for position in positions)
        return await self._get_json(
            f"/projections/nfl/{season}/{week}?season_type=regular&{asked}",
            base_url=self._weekly_projections_url,
            max_bytes=MAX_PROJECTION_BYTES,
            off_loop=True,
            fresh=True,
        )

    async def get_week_defenders(self, season: str, week: int) -> list[SleeperStatRow]:
        """The weekly payload's rows for defensive players: a read of its own, for their
        names, clubs and injury status (:mod:`ontheclock.waivers.defenders`)."""
        if not _SEASON.fullmatch(season):
            raise ValueError(f"not a season: {season!r}")
        if not 1 <= week <= 18:
            raise ValueError(f"not a regular-season week: {week!r}")
        asked = "&".join(f"position[]={position}" for position in ("DL", "LB", "DB"))
        raw = await self._get_json(
            f"/projections/nfl/{season}/{week}?season_type=regular&{asked}",
            base_url=self._weekly_projections_url,
            max_bytes=MAX_PROJECTION_BYTES,
            off_loop=True,
            fresh=True,
        )
        return await _stat_rows(raw)

    async def get_week_projections(
        self, season: str, week: int, positions: Sequence[str] = SEASON_POSITIONS
    ) -> list[SleeperStatRow]:
        """One regular-season week's projections, parsed and checked like
        :meth:`get_season_projections`."""
        return await _stat_rows(await self.get_raw_week_projections(season, week, positions))

    async def get_raw_nfl_state(self) -> Any:
        """Sleeper's view of the NFL calendar: ``season``, ``season_type`` (pre,
        regular, post, off), ``week`` and more, unparsed. Published endpoint."""
        return await self._get_json("/state/nfl", fresh=True)

    async def get_raw_trending(
        self, kind: str, *, lookback_hours: int = 24, limit: int = 100
    ) -> Any:
        """The players most added (``kind="add"``) or dropped across Sleeper leagues in
        the last ``lookback_hours``: a list of ``{"player_id", "count"}``, unparsed.
        Published endpoint; Sleeper asks that a product showing it credit Sleeper."""
        if kind not in TRENDING_KINDS:
            raise ValueError(f"kind must be one of {', '.join(TRENDING_KINDS)}")
        if not 1 <= lookback_hours <= 168 or not 1 <= limit <= MAX_TRENDING_LIMIT:
            raise ValueError("lookback_hours must be 1 to 168 and limit 1 to 200")
        return await self._get_json(
            f"/players/nfl/trending/{kind}?lookback_hours={lookback_hours}&limit={limit}",
            fresh=True,
        )

    async def get_raw_players(self, fields: frozenset[str] | None = None) -> Any:
        """Sleeper's whole NFL player list, unparsed: a dict of player id -> player,
        about 15 MB. Sleeper asks that it be read at most once a day.

        ``fields``: keep only these of each player, dropped as the body is parsed. A
        whole player has some 50, and holding them all for a moment left the server
        about 30 MB larger for good, the kept values being spread among the others."""
        return await self._get_json(
            "/players/nfl", max_bytes=MAX_PLAYERS_BYTES, off_loop=True, fields=fields
        )

    async def get_raw_scores(self, season: int, week: int) -> Any:
        """One regular week's games with their kickoff times, unparsed. Where Sleeper's
        apps read them: not part of the published API."""
        if not 2000 <= season <= 2100 or not 1 <= week <= 18:
            raise ValueError("not a regular-season week")
        return await self._get_json(
            f"/scores/nfl/regular/{season}/{week}",
            base_url=self._projections_url,
            max_bytes=MAX_SCORES_BYTES,
            fresh=True,
        )

    async def get_raw_playoff_scores(self, season: int, week: int) -> Any:
        """One playoff round's games, unparsed (weeks count from 1 again), from where
        :meth:`get_raw_scores` reads."""
        if not 2000 <= season <= 2100 or not 1 <= week <= 4:
            raise ValueError("not a playoff round")
        return await self._get_json(
            f"/scores/nfl/post/{season}/{week}",
            base_url=self._projections_url,
            max_bytes=MAX_SCORES_BYTES,
            fresh=True,
        )

    async def get_raw_playoff_stats(self, season: int, week: int) -> Any:
        """Every player's stats of one playoff round, unparsed: the row shape of
        :meth:`get_raw_week_stats`."""
        if not 2000 <= season <= 2100 or not 1 <= week <= 4:
            raise ValueError("not a playoff round")
        asked = "&".join(f"position[]={position}" for position in SEASON_POSITIONS)
        return await self._get_json(
            f"/stats/nfl/{season}/{week}?season_type=post&{asked}",
            base_url=self._projections_url,
            max_bytes=MAX_PROJECTION_BYTES,
            off_loop=True,
            fresh=True,
        )

    async def get_raw_preseason_stats(self, season: int, week: int) -> Any:
        """Every player's stats of one preseason week, unparsed: the row shape of
        :meth:`get_raw_week_stats`. Week 0 is the Hall of Fame game."""
        if not 2000 <= season <= 2100 or not 0 <= week <= 4:
            raise ValueError("not a preseason week")
        asked = "&".join(f"position[]={position}" for position in ("QB", "RB", "WR", "TE"))
        return await self._get_json(
            f"/stats/nfl/{season}/{week}?season_type=pre&{asked}",
            base_url=self._projections_url,
            max_bytes=MAX_PROJECTION_BYTES,
            off_loop=True,
            fresh=True,
        )

    async def get_raw_ownership(self, season: str, week: int) -> Any:
        """In what share of leagues each player is owned and started in one regular-season
        week, unparsed: ``{player id: {"owned", "started"}}``. Not part of the published
        API; a week with no list yet is :class:`NotFoundError`."""
        if not _SEASON.fullmatch(season):
            raise ValueError(f"not a season: {season!r}")
        if not 1 <= week <= 18:
            raise ValueError(f"not a regular-season week: {week!r}")
        return await self._get_json(
            f"/players/nfl/research/regular/{season}/{week}",
            base_url=self._weekly_projections_url,
            max_bytes=MAX_OWNERSHIP_BYTES,
        )

    async def get_raw_lines(self) -> Any:
        """The open over/under lines Sleeper shows on single players, every sport,
        unparsed. Where Sleeper's apps read them: not part of the published API."""
        return await self._get_json(
            "/lines/available",
            base_url=self._projections_url,
            max_bytes=MAX_LINES_BYTES,
            off_loop=True,
            fresh=True,
        )

    def waiting(self) -> int:
        """Calls queued for their turn at the limiter (0 without one that says)."""
        return getattr(self._limiter, "waiting", lambda: 0)()

    async def get_raw(self, path: str) -> Any:
        """Unparsed JSON for ``path``, but for a week of matchups with no games in it
        (:func:`~ontheclock.adapters.sleeper.matchups.games_only`)."""
        found = await self._get_json(path)
        return games_only(found) if _MATCHUPS.fullmatch(path) else found

    # --------------------------------------------------------------- transport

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
        """``fields``: of each object with a ``player_id``, parse only these.
        ``max_bytes``: a longer body is refused before it is parsed (it has been
        received by then; this bounds what parsing it would cost). ``off_loop``: the
        body is megabytes, so it is parsed on a thread. ``fresh``: each attempt asks
        for a URL no cache has seen (:data:`FRESH_PARAM`)."""
        url = f"{base_url or self._base_url}{path}"
        redact = self._redact or _must_redact(path)
        shown = redact_ids(path) if redact else path
        last_error = "no attempts made"
        for attempt in range(1, self._max_attempts + 1):
            try:
                with waiting(SLEEPER):  # the wait for a place in our budget too
                    if self._limiter is not None:
                        await self._limiter.acquire()
                    # Merged into the path's own query: httpx's ``params=`` would replace it.
                    target = (
                        httpx.URL(url).copy_merge_params(
                            {FRESH_PARAM: str(next(self._fresh_tokens))}
                        )
                        if fresh
                        else url
                    )
                    response = await self._http.get(target)
            except httpx.TransportError as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                if redact:
                    last_error = redact_ids(last_error)
            else:
                if response.status_code == 404:
                    raise NotFoundError(f"Sleeper returned 404 for {shown}")
                if response.status_code in _RETRY_STATUS:
                    last_error = f"HTTP {response.status_code}"
                elif response.is_error:
                    _note_status(response.status_code)
                    raise PlatformUnavailableError(
                        f"Sleeper returned HTTP {response.status_code} for {shown}"
                    )
                else:
                    if max_bytes is not None and len(response.content) > max_bytes:
                        outside.bad(outside.SLEEPER)
                        raise UnexpectedPayloadError(
                            f"response for {shown} is {len(response.content)} bytes"
                        )
                    only = {} if fields is None else {"object_hook": _only(fields)}
                    try:
                        if off_loop:
                            data = await asyncio.to_thread(response.json, **only)
                        else:
                            data = response.json(**only)
                    except ValueError as exc:
                        outside.bad(outside.SLEEPER)
                        raise UnexpectedPayloadError(f"non-JSON response for {shown}") from exc
                    # Sleeper answers unknown ids with 200 and a literal ``null`` body.
                    if data is None:
                        raise NotFoundError(f"Sleeper has nothing at {shown}")
                    outside.good(outside.SLEEPER)
                    return data

            if attempt < self._max_attempts:
                delay = self._backoff_seconds * 2 ** (attempt - 1)
                log.warning(
                    "Sleeper GET %s failed (%s); retry %d/%d in %.1fs",
                    shown, last_error, attempt, self._max_attempts - 1, delay,
                )  # fmt: skip
                await self._sleep(delay)

        outside.bad(outside.SLEEPER)
        raise PlatformUnavailableError(
            f"Sleeper GET {shown} failed after {self._max_attempts} attempts: {last_error}"
        )


def _note_status(status: int) -> None:
    """Sleeper's fault (a refusal or its own error), not an odd id's."""
    if status in (401, 403) or status >= 500:
        outside.bad(outside.SLEEPER)


def _parse_stat_rows(data: Any) -> list[SleeperStatRow]:
    """Parse, then share the field sets (see :func:`share_field_sets`), in one go."""
    return share_field_sets(_parse_list(STAT_ROWS, data, "projections"))


async def _stat_rows(data: Any) -> list[SleeperStatRow]:
    """A projections (or stats) payload as rows; a longer list than any real one, or
    rows that don't parse, are :class:`UnexpectedPayloadError`."""
    if isinstance(data, list) and len(data) > MAX_ROWS:
        raise UnexpectedPayloadError(f"Sleeper sent {len(data)} projection rows")
    # Thousands of rows take tens of milliseconds to check: not on the event loop,
    # where every live draft would wait for it.
    return await asyncio.to_thread(_parse_stat_rows, data)


def _unparsable(what: str, exc: ValidationError, private: bool) -> UnexpectedPayloadError:
    """The validation error quotes the payload, ids included. For an account's own
    data, and inside :func:`redacting_logs`, the message keeps only where the problems
    are and of what kind (field names and error types, never a value)."""
    if not (private or _REDACT_ALL.get()):
        return UnexpectedPayloadError(f"could not parse Sleeper {what}: {exc}")
    errors = exc.errors(include_input=False, include_url=False, include_context=False)
    shown = "; ".join(
        " ".join([".".join(str(part) for part in error["loc"]), error["type"]]).strip()
        for error in errors[:3]
    )
    count = len(errors)
    return UnexpectedPayloadError(
        f"could not parse Sleeper {what} "
        f"({count} problem{'' if count == 1 else 's'}: {redact_ids(shown)})"
    )


def _parse_one[M: BaseModel](model: type[M], data: Any, what: str, *, private: bool = False) -> M:
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        error = _unparsable(what, exc, private)
    # Raised outside the handler: a chained cause would print the payload in a traceback.
    raise error


def _bare_league(entry: Any, season: str) -> SleeperLeague | None:
    """An odd league entry reduced to the fields a list needs, or ``None`` with no id."""
    if not isinstance(entry, dict):
        return None

    def text(key: str) -> str | None:
        value = entry.get(key)
        return value if isinstance(value, str) else None

    try:
        return SleeperLeague(
            league_id=entry.get("league_id"),  # type: ignore[arg-type]  # validated below
            season=text("season") or season,
            name=text("name"),
            status=text("status"),
            sport=text("sport"),
        )
    except ValidationError:
        return None


def _parse_list[T](
    adapter: TypeAdapter[list[T]], data: Any, what: str, *, private: bool = False
) -> list[T]:
    try:
        return adapter.validate_python(data)
    except ValidationError as exc:
        error = _unparsable(what, exc, private)
    raise error
