"""Snowball crawler that collects finished public Sleeper drafts for training.

Sleeper has no list of all drafts, so the crawl walks the graph of people: start from
seed users, list each user's drafts for the chosen seasons, fetch every new draft and
its picks, and queue the other managers in that draft as new users to visit.

Per draft that costs about three calls (draft, picks, league) plus a share of one
user-drafts call. At the default 600 calls a minute that is roughly 190 drafts a minute.

**Rate limit.** Requests are spaced by :class:`RateLimiter` at the HTTP layer, so
retries count too; the limiter refuses settings above 900 a minute.

**Privacy.** Raw user ids are held in memory only, to know whom to visit next. Nothing
written to disk contains one: managers and leagues are stored as salted hashes, and log
lines and the stop reason have ids redacted (pair this with a client created with
``redact_logs=True``, as the CLI does).

**Stop conditions.** The crawl always ends, at the first of: the drafts target reached,
the request budget spent, the time budget spent, too many consecutive failures, the
queue of users exhausted, or a cancel from the caller. Each is tested.
"""

from __future__ import annotations

import functools
import logging
import time
from collections import Counter, deque
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.client import SleeperClient, redact_ids
from ontheclock.adapters.sleeper.corpus import Hasher, is_mock, to_corpus_draft
from ontheclock.adapters.sleeper.schemas import SleeperDraftSummary
from ontheclock.domain.enums import DraftType, LeagueKind
from ontheclock.prediction.corpus import CorpusDraft

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CrawlFilter:
    seasons: tuple[str, ...]
    draft_types: frozenset[str] = frozenset({"snake", "linear", "auction"})
    include_mocks: bool = False
    league_kinds: frozenset[LeagueKind] = frozenset(
        {LeagueKind.REDRAFT, LeagueKind.KEEPER, LeagueKind.MOCK}
    )
    """Dynasty is excluded by default: its yearly drafts are rookie-only and behave
    nothing like redraft. Mocks still need ``include_mocks``."""
    min_teams: int = 4
    max_teams: int = 32

    def __post_init__(self) -> None:
        if not self.seasons:
            raise ValueError("need at least one season")
        if not 2 <= self.min_teams <= self.max_teams:
            raise ValueError("need 2 <= min_teams <= max_teams")


@dataclass(frozen=True, slots=True)
class CrawlLimits:
    max_drafts: int = 1_000
    max_requests: int = 50_000
    max_seconds: float = 6 * 3600
    max_consecutive_failures: int = 20
    max_queued_users: int = 500_000
    """Cap on users ever queued, so memory stays bounded on a huge crawl."""
    log_every: int = 100

    def __post_init__(self) -> None:
        for name in ("max_drafts", "max_requests", "max_consecutive_failures", "max_queued_users"):
            if getattr(self, name) < 1:
                raise ValueError(f"{name} must be >= 1")
        if self.max_seconds <= 0:
            raise ValueError("max_seconds must be > 0")


@dataclass(slots=True)
class CrawlStats:
    users_visited: int = 0
    users_queued: int = 0
    drafts_written: int = 0
    calls: int = 0
    failures: int = 0
    skipped: Counter[str] = field(default_factory=Counter)
    stop_reason: str = ""

    def summary(self) -> str:
        skipped = ", ".join(f"{k} {v}" for k, v in self.skipped.most_common()) or "none"
        return (
            f"stopped: {self.stop_reason}. {self.drafts_written} drafts written, "
            f"{self.users_visited} users visited ({self.users_queued} queued), "
            f"{self.calls} calls, {self.failures} failures. Skipped: {skipped}."
        )


class _StopCrawlError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class SleeperCrawler:
    def __init__(
        self,
        client: SleeperClient,
        hasher: Hasher,
        *,
        crawl_filter: CrawlFilter,
        limits: CrawlLimits | None = None,
        fetch_league: bool = True,
        monotonic: Callable[[], float] = time.monotonic,
        should_stop: Callable[[], bool] = lambda: False,
    ) -> None:
        self._client = client
        self._hasher = hasher
        self._filter = crawl_filter
        self._limits = limits or CrawlLimits()
        self._fetch_league = fetch_league
        self._monotonic = monotonic
        self._should_stop = should_stop
        self.stats = CrawlStats()
        self._deadline = 0.0
        self._consecutive_failures = 0

    async def run(
        self,
        seed_user_ids: Iterable[str],
        sink: Callable[[CorpusDraft], None],
        *,
        skip_draft_hashes: Iterable[str] = (),
    ) -> CrawlStats:
        """Crawl until a stop condition; ``sink`` receives each accepted draft.

        ``skip_draft_hashes`` are hashed draft ids already collected (from
        :func:`~ontheclock.prediction.corpus.read_draft_hashes`), for resuming.
        """
        self._deadline = self._monotonic() + self._limits.max_seconds
        frontier: deque[str] = deque()
        queued: set[str] = set()
        seen_drafts: set[str] = set()
        done_hashes = set(skip_draft_hashes)

        def enqueue(user_ids: Iterable[str | None]) -> None:
            for user_id in user_ids:
                if not user_id or user_id in queued:
                    continue
                if len(queued) >= self._limits.max_queued_users:
                    break
                queued.add(user_id)
                frontier.append(user_id)
            self.stats.users_queued = len(queued)

        enqueue(seed_user_ids)
        try:
            while True:
                self._check_limits()
                if not frontier:
                    raise _StopCrawlError("no more users to visit")
                user_id = frontier.popleft()
                self.stats.users_visited += 1
                for season in self._filter.seasons:
                    summaries = await self._call(
                        functools.partial(self._client.get_user_drafts, user_id, season)
                    )
                    for summary in summaries or []:
                        self._check_limits()
                        if summary.draft_id in seen_drafts:
                            continue
                        seen_drafts.add(summary.draft_id)
                        if self._hasher(summary.draft_id) in done_hashes:
                            self.stats.skipped["already collected"] += 1
                            continue
                        if reason := self._prefilter(summary):
                            self.stats.skipped[reason] += 1
                            continue
                        new_users = await self._crawl_draft(summary.draft_id, sink)
                        enqueue(new_users)
        except _StopCrawlError as stop:
            self.stats.stop_reason = stop.reason
        log.info("crawl %s", self.stats.summary())
        return self.stats

    # -------------------------------------------------------------------- steps

    def _prefilter(self, summary: SleeperDraftSummary) -> str | None:
        if summary.sport not in (None, "nfl"):
            return "not nfl"
        if summary.status not in (None, "complete"):
            return "not complete"
        if summary.type is not None and summary.type not in self._filter.draft_types:
            return f"type {summary.type}"
        no_league = summary.league_id is None or summary.league_id in ("0", "")
        if no_league and not self._filter.include_mocks:
            return "mock"
        return None

    async def _crawl_draft(
        self, draft_id: str, sink: Callable[[CorpusDraft], None]
    ) -> list[str | None]:
        draft = await self._call(lambda: self._client.get_draft(draft_id))
        if draft is None:
            return []
        picks = await self._call(lambda: self._client.get_draft_picks(draft_id))
        if picks is None:
            return []
        users: list[str | None] = [*(draft.draft_order or {}).keys(), *(p.picked_by for p in picks)]

        if draft.status != "complete":
            self.stats.skipped["not complete"] += 1
            return users
        if draft.type not in self._filter.draft_types:
            self.stats.skipped[f"type {draft.type}"] += 1
            return users
        if not self._filter.min_teams <= draft.settings.teams <= self._filter.max_teams:
            self.stats.skipped["team count"] += 1
            return users
        if is_mock(draft) and not self._filter.include_mocks:
            self.stats.skipped["mock"] += 1
            return users

        league = None
        if self._fetch_league and not is_mock(draft) and draft.league_id is not None:
            league_id = draft.league_id
            league = await self._call(lambda: self._client.get_league(league_id))

        try:
            corpus = to_corpus_draft(draft, picks, league=league, hasher=self._hasher)
        except (ValueError, UnexpectedPayloadError) as exc:
            log.debug("draft unusable: %s", redact_ids(str(exc)))
            self.stats.skipped["unusable"] += 1
            return users
        if corpus.league_kind not in self._filter.league_kinds:
            self.stats.skipped[f"kind {corpus.league_kind}"] += 1
            return users
        if corpus.draft_type is not DraftType.AUCTION and not corpus.is_complete:
            self.stats.skipped["incomplete board"] += 1
            return users

        sink(corpus)
        self.stats.drafts_written += 1
        if self.stats.drafts_written % self._limits.log_every == 0:
            log.info("crawl progress: %s", self.stats.summary())
        return users

    # ------------------------------------------------------------ guard rails

    def _check_limits(self) -> None:
        if self._should_stop():
            raise _StopCrawlError("cancelled")
        if self.stats.drafts_written >= self._limits.max_drafts:
            raise _StopCrawlError(f"reached {self._limits.max_drafts} drafts")
        if self.stats.calls >= self._limits.max_requests:
            raise _StopCrawlError(f"used the request budget ({self._limits.max_requests})")
        if self._monotonic() >= self._deadline:
            raise _StopCrawlError(f"ran for the time budget ({self._limits.max_seconds:.0f}s)")

    async def _call[T](self, make: Callable[[], Awaitable[T]]) -> T | None:
        """One API call with failure accounting. ``None`` means skip this item."""
        self._check_limits()
        self.stats.calls += 1
        try:
            result = await make()
        except NotFoundError:
            self._consecutive_failures = 0
            self.stats.skipped["not found"] += 1
            return None
        except UnexpectedPayloadError as exc:
            self._consecutive_failures = 0
            log.debug("unexpected payload: %s", redact_ids(str(exc)))
            self.stats.skipped["bad payload"] += 1
            return None
        except PlatformUnavailableError as exc:
            self.stats.failures += 1
            self._consecutive_failures += 1
            message = redact_ids(str(exc))
            log.warning(
                "Sleeper call failed (%d in a row): %s", self._consecutive_failures, message
            )
            if self._consecutive_failures >= self._limits.max_consecutive_failures:
                raise _StopCrawlError(
                    f"{self._consecutive_failures} failures in a row: {message}"
                ) from exc
            return None
        self._consecutive_failures = 0
        return result
