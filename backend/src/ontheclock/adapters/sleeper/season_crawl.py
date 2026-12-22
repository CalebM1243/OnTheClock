"""Snowball crawler that collects finished public Sleeper league *seasons* for the
waiver helper's backtest (docs/WAIVERS.md).

The draft crawler (:mod:`ontheclock.adapters.sleeper.crawler`) stores league ids only
as hashes, so its corpus can't be used to look leagues up again. This crawl walks the
same graph of people, but per league season: start from seed users, list each user's
leagues for the chosen seasons, and for every finished league that is wanted read its
rosters, its draft, and each week's lineups (``matchups``) and moves
(``transactions``). Managers met in a kept league are visited next.

**Cost.** One user-leagues call per user and season, then per kept league about
``4 + 2 x weeks`` calls (rosters, draft, picks, and two per week): 40 for a full
18-week season. At the default 600 calls a minute that is about 15 seasons a minute.
A league is dropped as early as its list entry allows (unfinished, wrong kind, wrong
size, best ball), before any call is spent on it.

**Privacy**, as in the draft crawl: raw account and league ids are held in memory only,
to know whom to visit next and what to read; everything written goes through
:func:`ontheclock.adapters.sleeper.seasons.to_league_season`, which hashes them. Log
lines and the stop reason have ids redacted. Leagues and accounts on the forgotten list
are never kept.

**Failed calls.** A season is only stored whole: if its rosters, draft, picks or any
week's call failed, it is skipped (``incomplete``) and a later run reads it again,
since a missing week would read as a week with no claims.

**Stop conditions.** The crawl always ends, at the first of: the seasons target
reached, the request budget spent, the time budget spent, too many consecutive
failures, the queue of users exhausted, or a cancel from the caller.
"""

from __future__ import annotations

import logging
import re
import time
from collections import Counter, deque
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.client import SleeperClient, redact_ids, redacting_logs
from ontheclock.adapters.sleeper.crawler import MAX_PROBLEM_KINDS, problem_kind
from ontheclock.adapters.sleeper.seasons import (
    Hasher,
    SeasonProblems,
    last_week,
    league_kind,
    log_guillotine_shape,
    obj,
    to_league_season,
)
from ontheclock.inseason.seasons import MAX_WEEK, LeagueKindCode, LeagueSeason, season_hashes

log = logging.getLogger(__name__)

MAX_SEED_DRAFTS = 50
"""Most of a seed's drafts (per season) whose drafters are visited: a handful of mock
rooms already gives dozens of people, each with their own leagues."""

WALK_PAST_QUEUE = 200
"""Below this many queued people a guillotine-only crawl reads others' managers."""

_SLEEPER_ID = re.compile(r"\d{1,30}")
"""Sleeper's account, league and draft ids are digits; anything else never reaches a
URL path."""


@dataclass(frozen=True, slots=True)
class SeasonCrawlFilter:
    seasons: tuple[str, ...]
    kinds: frozenset[LeagueKindCode] = frozenset({LeagueKindCode.REDRAFT, LeagueKindCode.KEEPER})
    min_teams: int = 8
    max_teams: int = 16
    include_best_ball: bool = False
    """Best ball leagues set lineups by themselves: no start/sit, and waivers matter
    differently. Left out unless asked for."""
    max_week: int = MAX_WEEK
    seed_draft_seasons: tuple[str, ...] = ()
    """Seasons of the seed users' own drafts (mock rooms included) whose drafters are
    visited too. A seed with no league in the crawl's seasons (someone who only ran
    mocks) would otherwise end the crawl at once."""

    def __post_init__(self) -> None:
        if not self.seasons or not all(re.fullmatch(r"20\d{2}", s) for s in self.seasons):
            raise ValueError("need at least one season like 2025")
        if not all(re.fullmatch(r"20\d{2}", s) for s in self.seed_draft_seasons):
            raise ValueError("seed draft seasons look like 2026")
        if not self.kinds:
            raise ValueError("need at least one league kind")
        if not 2 <= self.min_teams <= self.max_teams <= 32:
            raise ValueError("need 2 <= min_teams <= max_teams <= 32")
        if not 1 <= self.max_week <= MAX_WEEK:
            raise ValueError(f"max_week must be 1 to {MAX_WEEK}")


@dataclass(frozen=True, slots=True)
class SeasonCrawlLimits:
    max_seasons: int = 500
    max_requests: int = 50_000
    max_seconds: float = 6 * 3600
    max_consecutive_failures: int = 20
    max_queued_users: int = 500_000
    log_every: int = 50

    def __post_init__(self) -> None:
        for name in ("max_seasons", "max_requests", "max_consecutive_failures", "max_queued_users"):
            if getattr(self, name) < 1:
                raise ValueError(f"{name} must be >= 1")
        if self.max_seconds <= 0:
            raise ValueError("max_seconds must be > 0")
        if self.log_every < 1:
            raise ValueError("log_every must be >= 1")


@dataclass(slots=True)
class SeasonCrawlStats:
    users_visited: int = 0
    users_queued: int = 0
    leagues_listed: int = 0
    seasons_written: int = 0
    weeks_written: int = 0
    transactions_written: int = 0
    calls: int = 0
    failures: int = 0
    skipped: Counter[str] = field(default_factory=Counter)
    problems: Counter[str] = field(default_factory=Counter)
    """What was left out inside kept seasons, and why answers could not be read, with
    every value removed (at most :data:`MAX_PROBLEM_KINDS` kinds)."""
    stop_reason: str = ""

    def note_problem(self, kind: str, count: int = 1) -> None:
        if kind not in self.problems and len(self.problems) >= MAX_PROBLEM_KINDS:
            kind = "other"
        self.problems[kind] += count

    def summary(self) -> str:
        skipped = ", ".join(f"{k} {v}" for k, v in self.skipped.most_common()) or "none"
        text = (
            f"stopped: {self.stop_reason}. {self.seasons_written} seasons written "
            f"({self.weeks_written} weeks, {self.transactions_written} transactions), "
            f"{self.users_visited} users visited ({self.users_queued} queued), "
            f"{self.leagues_listed} leagues listed, {self.calls} calls, "
            f"{self.failures} failures. Skipped: {skipped}."
        )
        if self.problems:
            top = "; ".join(f"{n} x {kind}" for kind, n in self.problems.most_common(6))
            text += f" Most common problems: {top}."
        return text


class _StopError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


Sink = Callable[[LeagueSeason], None]


class SleeperSeasonCrawler:
    def __init__(
        self,
        client: SleeperClient,
        hasher: Hasher,
        *,
        crawl_filter: SeasonCrawlFilter,
        limits: SeasonCrawlLimits | None = None,
        forgotten: frozenset[str] = frozenset(),
        monotonic: Callable[[], float] = time.monotonic,
        should_stop: Callable[[], bool] = lambda: False,
    ) -> None:
        """``forgotten``: hashed account and league ids never kept (people, or leagues,
        that asked to be left out; :mod:`ontheclock.prediction.forget`)."""
        self._client = client
        self._hasher = hasher
        self._filter = crawl_filter
        self._limits = limits or SeasonCrawlLimits()
        self._forgotten = forgotten
        self._monotonic = monotonic
        self._should_stop = should_stop
        self.stats = SeasonCrawlStats()
        self._deadline = 0.0
        self._consecutive_failures = 0
        self._queue: deque[str] = deque()
        self._queued: set[str] = set()

    async def run(
        self,
        seed_user_ids: Iterable[str],
        sink: Sink,
        *,
        skip: Iterable[tuple[str, str]] = (),
    ) -> SeasonCrawlStats:
        """Crawl until a stop condition; ``sink`` receives each kept season. ``skip``:
        ``(league_hash, season)`` already collected (from
        :func:`~ontheclock.inseason.seasons.read_league_hashes`), for resuming."""
        self._deadline = self._monotonic() + self._limits.max_seconds
        done = set(skip)
        seen: set[str] = set()
        seeds = list(seed_user_ids)
        self._enqueue(seeds)
        with redacting_logs():
            try:
                for seed in seeds:
                    await self._drafters_of(seed)
                while True:
                    self._check_limits()
                    if not self._queue:
                        raise _StopError("no more users to visit")
                    user_id = self._queue.popleft()
                    self.stats.users_visited += 1
                    for season in self._filter.seasons:
                        await self._visit(user_id, season, seen, done, sink)
            except _StopError as stop:
                self.stats.stop_reason = stop.reason
        log.info("season crawl %s", self.stats.summary())
        return self.stats

    # -------------------------------------------------------------------- steps

    def _enqueue(self, user_ids: Iterable[str | None]) -> None:
        for user_id in user_ids:
            if not user_id or user_id in self._queued or not _SLEEPER_ID.fullmatch(user_id):
                continue
            if len(self._queued) >= self._limits.max_queued_users:
                break
            self._queued.add(user_id)
            self._queue.append(user_id)
        self.stats.users_queued = len(self._queued)

    async def _drafters_of(self, user_id: str) -> None:
        """Queue the people who drafted with ``user_id`` in the seed draft seasons."""
        if not _SLEEPER_ID.fullmatch(user_id):
            return
        for season in self._filter.seed_draft_seasons:
            self._check_limits()
            drafts = await self._call(f"/user/{user_id}/drafts/nfl/{season}")
            if not isinstance(drafts, list):
                continue
            ids = [str(d.get("draft_id") or "") for d in drafts if isinstance(d, dict)]
            for draft_id in [d for d in ids if _SLEEPER_ID.fullmatch(d)][:MAX_SEED_DRAFTS]:
                self._check_limits()
                picks = await self._call(f"/draft/{draft_id}/picks")
                if isinstance(picks, list):
                    self._enqueue(
                        str(p.get("picked_by") or "") for p in picks if isinstance(p, dict)
                    )

    async def _visit(
        self, user_id: str, season: str, seen: set[str], done: set[tuple[str, str]], sink: Sink
    ) -> None:
        leagues = await self._call(f"/user/{user_id}/leagues/nfl/{season}")
        if not isinstance(leagues, list):
            return
        for league in leagues:
            self._check_limits()
            if not isinstance(league, dict):
                self.stats.skipped["bad list entry"] += 1
                continue
            league_id = str(league.get("league_id") or "")
            if not _SLEEPER_ID.fullmatch(league_id) or league_id in seen:
                continue
            seen.add(league_id)
            self.stats.leagues_listed += 1
            if (self._hasher(league_id), season) in done:
                # One call to learn its managers, so a resumed crawl walks on from
                # where the last run was instead of stopping at what it already has.
                self.stats.skipped["already collected"] += 1
                rosters = await self._call(f"/league/{league_id}/rosters")
                self._enqueue(_owners(rosters) if isinstance(rosters, list) else [])
                continue
            if reason := self._league_problem(league, season):
                self.stats.skipped[reason] += 1
                await self._walk_past(league_id, reason)
                continue
            await self._crawl_league(league_id, league, sink)

    async def _walk_past(self, league_id: str, reason: str) -> None:
        """A crawl for guillotine leagues alone would run out of people (few play them):
        while the queue is short, a league of another kind still gives its managers,
        for one call."""
        kinds = self._filter.kinds
        wanted = LeagueKindCode.GUILLOTINE in kinds and LeagueKindCode.REDRAFT not in kinds
        if wanted and reason.startswith("kind ") and len(self._queue) < WALK_PAST_QUEUE:
            rosters = await self._call(f"/league/{league_id}/rosters")
            self._enqueue(_owners(rosters) if isinstance(rosters, list) else [])

    def _league_problem(self, league: dict[str, Any], season: str) -> str | None:
        """Why a league is not wanted, from its list entry alone (no call)."""
        if league.get("sport") not in (None, "nfl"):
            return "not nfl"
        if league.get("season") != season:
            return "other season"
        if league.get("status") != "complete":
            return "not complete"
        kind = league_kind(league)
        if kind is None or kind not in self._filter.kinds:
            return f"kind {kind or 'unknown'}"
        settings = obj(league.get("settings"))
        teams = league.get("total_rosters") or settings.get("num_teams")
        if not isinstance(teams, int) or not (
            self._filter.min_teams <= teams <= self._filter.max_teams
        ):
            return "team count"
        if settings.get("best_ball") and not self._filter.include_best_ball:
            return "best ball"
        return None

    async def _crawl_league(self, league_id: str, league: dict[str, Any], sink: Sink) -> None:
        rosters = await self._call(f"/league/{league_id}/rosters")
        if not isinstance(rosters, list):
            return
        owners = _owners(rosters)
        self._enqueue(owners)
        if league_kind(league) is LeagueKindCode.GUILLOTINE:
            log_guillotine_shape(league, rosters)
        hashed = {self._hasher(league_id), *(self._hasher(o) for o in owners)}
        if self._forgotten & {h for h in hashed if h}:
            self.stats.skipped["forgotten"] += 1
            return
        read = await self._read_draft(league)
        weeks = None if read is None else await self._read_weeks(league_id, league)
        if read is None or weeks is None:
            # A call failed: storing the season would record a quiet week (or no
            # draft) where there were claims. Left out, so a later run reads it again.
            self.stats.skipped["incomplete"] += 1
            return
        draft, picks = read
        if not any(matchups for matchups, _ in weeks.values()):
            self.stats.skipped["no weeks played"] += 1
            return
        problems = SeasonProblems()
        try:
            season = to_league_season(
                league, rosters, weeks, hasher=self._hasher, draft=draft, picks=picks,
                problems=problems,
            )  # fmt: skip
        except ValueError as exc:
            self.stats.skipped["unusable"] += 1
            self.stats.note_problem(problem_kind(exc))
            return
        for kind, count in problems.items():
            self.stats.note_problem(kind, count)
        if self._forgotten & season_hashes(season):  # e.g. the league's season before
            self.stats.skipped["forgotten"] += 1
            return
        sink(season)
        self.stats.seasons_written += 1
        self.stats.weeks_written += len(season.weeks)
        self.stats.transactions_written += season.transaction_count
        if self.stats.seasons_written % self._limits.log_every == 0:
            log.info("season crawl progress: %s", self.stats.summary())

    async def _read_draft(self, league: dict[str, Any]) -> tuple[Any, Any] | None:
        """``(draft, picks)``; ``(None, None)`` for a league with no draft (or one
        never finished, whose picks are not read); ``None`` if a call failed."""
        draft_id = str(league.get("draft_id") or "")
        if not _SLEEPER_ID.fullmatch(draft_id) or draft_id == "0":
            return None, None
        draft = await self._call(f"/draft/{draft_id}")
        if not isinstance(draft, dict):
            return None
        if draft.get("status") != "complete":
            return None, None
        picks = await self._call(f"/draft/{draft_id}/picks")
        return (draft, picks) if isinstance(picks, list) else None

    async def _read_weeks(
        self, league_id: str, league: dict[str, Any]
    ) -> dict[int, tuple[Any, Any]] | None:
        """Week -> (matchups, transactions); ``None`` if any call failed."""
        weeks: dict[int, tuple[Any, Any]] = {}
        for week in range(1, last_week(league, max_week=self._filter.max_week) + 1):
            matchups = await self._call(f"/league/{league_id}/matchups/{week}")
            if not isinstance(matchups, list):
                return None
            moves = await self._call(f"/league/{league_id}/transactions/{week}")
            if not isinstance(moves, list):
                return None
            weeks[week] = (matchups, moves)
        return weeks

    # ------------------------------------------------------------ guard rails

    def _check_limits(self) -> None:
        if self._should_stop():
            raise _StopError("cancelled")
        if self.stats.seasons_written >= self._limits.max_seasons:
            raise _StopError(f"reached {self._limits.max_seasons} seasons")
        if self.stats.calls >= self._limits.max_requests:
            raise _StopError(f"used the request budget ({self._limits.max_requests})")
        if self._monotonic() >= self._deadline:
            raise _StopError(f"ran for the time budget ({self._limits.max_seconds:.0f}s)")

    async def _call(self, path: str) -> Any:
        """One raw API call with failure accounting. ``None`` means skip this item."""
        self._check_limits()
        self.stats.calls += 1
        try:
            result = await self._fetch(path)
        except NotFoundError:
            self._consecutive_failures = 0
            self.stats.skipped["not found"] += 1
            return None
        except UnexpectedPayloadError as exc:
            self._consecutive_failures = 0
            self.stats.skipped["bad payload"] += 1
            self.stats.note_problem(problem_kind(exc))
            return None
        except PlatformUnavailableError as exc:
            self.stats.failures += 1
            self._consecutive_failures += 1
            message = redact_ids(str(exc))
            log.warning(
                "Sleeper call failed (%d in a row): %s", self._consecutive_failures, message
            )
            if self._consecutive_failures >= self._limits.max_consecutive_failures:
                raise _StopError(
                    f"{self._consecutive_failures} failures in a row: {message}"
                ) from exc
            return None
        self._consecutive_failures = 0
        return result

    def _fetch(self, path: str) -> Awaitable[Any]:
        return self._client.get_raw(path)


def _owners(rosters: list[Any]) -> list[str]:
    owners: list[str] = []
    for roster in rosters:
        if not isinstance(roster, dict):
            continue
        for value in [roster.get("owner_id"), *(roster.get("co_owners") or [])]:
            if value is not None and _SLEEPER_ID.fullmatch(str(value)):
                owners.append(str(value))
    return owners
