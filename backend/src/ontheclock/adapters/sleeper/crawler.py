"""Snowball crawler that collects finished public Sleeper drafts for training.

Sleeper has no list of all drafts, so the crawl walks the graph of people: start from
seed users, list each user's drafts for the chosen seasons, fetch every new draft and
its picks, and queue the other managers in that draft as new users to visit.

Per draft that is kept that costs three calls (draft, league, picks) plus a share of
one user-drafts call. At the default 600 calls a minute that is roughly 190 drafts a
minute. A draft that will not be kept is dropped as early as what is known allows: from
the user's list alone (no call) if the list already shows it is unfinished, a mock, run
on dynasty rankings, or a board of the wrong size; after the draft call for anything its
settings show (including a board with fewer rounds than starting slots, such as a
dynasty league's rookie draft, unless dynasty drafts are wanted); after the league call
if the league is of a kind that is not wanted. Picks, the largest answer, are only read
for drafts that passed all of that.

**Dynasty crawls** (``CrawlFilter.dynasty_only``) keep the drafts redraft crawls drop:
startups (full boards in dynasty leagues, or rooms on dynasty rankings) and rookie
drafts (short boards, kept only when the league is a dynasty league). The summary
counts kept dynasty drafts by shape, so the next crawl can learn which signs in a
user's list are safe to skip on.

**Who is visited first.** Managers met in a draft that was kept are visited before
managers met only in drafts that were skipped. People mostly play with the same kind
of league, so this keeps the crawl among redraft leagues instead of spending its calls
on dynasty communities, where most drafts are skipped. Nobody is dropped: the second
queue is visited once the first runs out.

**Rate limit.** Requests are spaced by :class:`RateLimiter` at the HTTP layer, so
retries count too; the limiter refuses settings above 900 a minute.

**Privacy.** Raw user ids are held in memory only, to know whom to visit next. Nothing
written to disk contains one: managers and leagues are stored as salted hashes, and log
lines and the stop reason have ids redacted (pair this with a client created with
``redact_logs=True``, as the CLI does).

**Why something was skipped.** The summary counts skips by reason, and for answers
that could not be read ("bad payload") and drafts that could not be converted
("unusable") it also counts the distinct problems, as field names and error kinds with
every number and value removed, so a crawl's log says what Sleeper sends that we do not
expect without holding anything from a payload.

**Resuming.** A draft already in the corpus is never fetched whole or written again.
While the queue of users is short (:data:`RESUME_QUEUE_FLOOR`) one call reads who was
in it, so a crawl resumed from the same seeds walks through what it has and on to
drafts it never reached.

**Stop conditions.** The crawl always ends, at the first of: the drafts target reached,
the request budget spent, the time budget spent, too many consecutive failures, the
queue of users exhausted, or a cancel from the caller. Each is tested.
"""

from __future__ import annotations

import functools
import logging
import re
import time
from collections import Counter, deque
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import date

from ontheclock.adapters.epoch import from_epoch_ms
from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.client import SleeperClient, redact_ids, redacting_logs
from ontheclock.adapters.sleeper.corpus import (
    Hasher,
    has_dynasty_label,
    is_mock,
    league_kind_of,
    to_corpus_draft,
)
from ontheclock.adapters.sleeper.mapping import starting_slots
from ontheclock.adapters.sleeper.schemas import SleeperDraft, SleeperDraftSummary
from ontheclock.domain.enums import DraftType, LeagueKind
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import DEEP_BOARD, DYNASTY_RANKINGS

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CrawlFilter:
    seasons: tuple[str, ...]
    draft_types: frozenset[str] = frozenset({"snake", "linear", "auction"})
    include_mocks: bool = False
    league_kinds: frozenset[LeagueKind] = frozenset(
        {LeagueKind.REDRAFT, LeagueKind.KEEPER, LeagueKind.GUILLOTINE, LeagueKind.MOCK}
    )
    """Dynasty is excluded by default: its yearly drafts are rookie-only and behave
    nothing like redraft. Mocks still need ``include_mocks``."""
    min_teams: int = 4
    max_teams: int = 32
    max_rounds: int | None = None
    """Boards with more rounds are skipped (``None``: no limit). Training leaves boards
    over :data:`~ontheclock.prediction.dataset.MAX_ROUNDS` out, so the CLI passes that."""
    dynasty_only: bool = False
    """Keep only dynasty drafts: drafts of dynasty leagues (startups and the yearly
    rookie drafts) and drafts whose room ran on dynasty rankings (startups set up in a
    league of another type). Needs ``LeagueKind.DYNASTY`` in ``league_kinds``."""

    window: tuple[tuple[int, int], tuple[int, int]] | None = None
    """``((month, day), (month, day))``: keep only drafts that started between these
    days (both included, UTC) of the season's own year. A draft with no start time is
    left out. ``None``: any date."""

    def __post_init__(self) -> None:
        if self.window is not None:
            first, last = (date(2000, month, day) for month, day in self.window)
            if first > last:
                raise ValueError("the date window ends before it starts")
        if not self.seasons:
            raise ValueError("need at least one season")
        if self.dynasty_only and LeagueKind.DYNASTY not in self.league_kinds:
            raise ValueError("dynasty_only needs the dynasty league kind")
        if not 2 <= self.min_teams <= self.max_teams:
            raise ValueError("need 2 <= min_teams <= max_teams")
        if self.max_rounds is not None and self.max_rounds < 1:
            raise ValueError("max_rounds must be >= 1 (or None for no limit)")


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
    users_set_back: int = 0
    """Users met only in skipped drafts, queued behind everyone met in a kept draft."""
    listed_drafts: int = 0
    listed_with_size: int = 0
    """Of the drafts in users' lists, how many carried teams and rounds (so a board of
    the wrong size cost no call)."""
    drafts_written: int = 0
    calls: int = 0
    failures: int = 0
    skipped: Counter[str] = field(default_factory=Counter)
    kept_dynasty: Counter[str] = field(default_factory=Counter)
    """Dynasty drafts kept, by what they looked like (board, league kind, rankings
    label, the room's player type), so a crawl's log shows which signs can be trusted
    to drop drafts earlier next time."""
    problems: Counter[str] = field(default_factory=Counter)
    """What was wrong with the answers behind the "bad payload" and "unusable" skips,
    with every number and value removed (at most :data:`MAX_PROBLEM_KINDS` kinds)."""
    stop_reason: str = ""

    def note_problem(self, exc: Exception) -> None:
        kind = problem_kind(exc)
        if kind not in self.problems and len(self.problems) >= MAX_PROBLEM_KINDS:
            kind = "other"
        self.problems[kind] += 1

    def summary(self) -> str:
        skipped = ", ".join(f"{k} {v}" for k, v in self.skipped.most_common()) or "none"
        per_thousand = 1000 * self.drafts_written / self.calls if self.calls else 0.0
        text = (
            f"stopped: {self.stop_reason}. {self.drafts_written} drafts written, "
            f"{self.users_visited} users visited ({self.users_queued} queued, "
            f"{self.users_set_back} of them behind), {self.calls} calls "
            f"({per_thousand:.0f} drafts per 1,000), {self.failures} failures. "
            f"Board size in the list for {self.listed_with_size} of "
            f"{self.listed_drafts} listed drafts. Skipped: {skipped}."
        )
        if self.kept_dynasty:
            shapes = ", ".join(f"{k} {v}" for k, v in self.kept_dynasty.most_common())
            text += f" Dynasty drafts kept: {shapes}."
        if self.problems:
            top = self.problems.most_common(TOP_PROBLEMS_SHOWN)
            text += " Most common problems: " + "; ".join(f"{n} x {kind}" for kind, n in top) + "."
        return text


MAX_PROBLEM_KINDS = 40
TOP_PROBLEMS_SHOWN = 6
_NUMBER = re.compile(r"\d+")
_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")


def problem_kind(exc: Exception) -> str:
    """What went wrong, with nothing from the payload in it: quoted values and numbers
    are blanked, so two drafts with the same problem give the same text. The crawl runs
    inside ``redacting_logs()``, where the client's parse errors already carry only
    field names and error kinds; this also covers every other message."""
    text = str(exc).split("\n", 1)[0]
    text = _NUMBER.sub("N", _QUOTED.sub("'...'", redact_ids(text)))
    return f"{type(exc).__name__}: {text[:160]}"


OUTSIDE_WINDOW = "outside the date window"
SHORT_BOARD = "fewer rounds than starters"
NOT_DYNASTY = "not dynasty"


def _dynasty_shape(kind: LeagueKind, *, short: bool, labelled: bool, pool: int | None) -> str:
    """A kept dynasty draft described by its signs, e.g. ``short dynasty labelled
    pool 1`` (a rookie draft, as far as the signs go)."""
    board = "short" if short else "full"
    label = "labelled" if labelled else "unlabelled"
    return f"{board} {kind} {label} pool {'?' if pool is None else pool}"


RESUME_QUEUE_FLOOR = 50
"""A resumed crawl meets drafts it already has. Skipping them outright would leave it
with nobody to visit (from the same seeds every draft is known), so while fewer users
than this are waiting, a known draft is read once to queue its managers, as if it had
been kept. With a longer queue the call is saved: the walk is not about to run dry, and
the managers of the drafts skipped then are reached through the next known drafts once
the queue is short again."""


class _Frontier:
    """Users still to visit: everyone met in a kept draft first, in the order met,
    then everyone met only in skipped drafts."""

    def __init__(self) -> None:
        self._first: deque[str] = deque()
        self._behind: deque[str] = deque()

    def add(self, user_id: str, *, behind: bool) -> None:
        (self._behind if behind else self._first).append(user_id)

    def __len__(self) -> int:
        return len(self._first) + len(self._behind)

    def pop(self) -> str | None:
        if self._first:
            return self._first.popleft()
        if self._behind:
            return self._behind.popleft()
        return None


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
        forgotten: Callable[[CorpusDraft], bool] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        should_stop: Callable[[], bool] = lambda: False,
    ) -> None:
        """``forgotten``: drafts it says yes to are never kept (someone in them, or
        their league, asked to be taken out of the corpus; see
        :mod:`ontheclock.prediction.forget`)."""
        self._client = client
        self._hasher = hasher
        self._forgotten = forgotten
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
        frontier = _Frontier()
        queued: set[str] = set()
        seen_drafts: set[str] = set()
        done_hashes = set(skip_draft_hashes)

        def enqueue(user_ids: Iterable[str | None], *, behind: bool = False) -> None:
            for user_id in user_ids:
                if not user_id or user_id in queued:
                    continue
                if len(queued) >= self._limits.max_queued_users:
                    break
                queued.add(user_id)
                frontier.add(user_id, behind=behind)
                self.stats.users_set_back += behind
            self.stats.users_queued = len(queued)

        enqueue(seed_user_ids)
        # Whatever client the caller built, nothing from a payload reaches a message.
        with redacting_logs():
            await self._walk(frontier, seen_drafts, done_hashes, enqueue, sink)
        log.info("crawl %s", self.stats.summary())
        return self.stats

    async def _walk(
        self,
        frontier: _Frontier,
        seen_drafts: set[str],
        done_hashes: set[str],
        enqueue: Callable[..., None],
        sink: Callable[[CorpusDraft], None],
    ) -> None:
        try:
            while True:
                self._check_limits()
                user_id = frontier.pop()
                if user_id is None:
                    raise _StopCrawlError("no more users to visit")
                self.stats.users_visited += 1
                for season in self._filter.seasons:
                    summaries = await self._call(
                        functools.partial(
                            self._client.get_user_drafts,
                            user_id,
                            season,
                            on_bad_entry=self._bad_entry,
                        )
                    )
                    for summary in summaries or []:
                        self._check_limits()
                        if summary.draft_id in seen_drafts:
                            continue
                        seen_drafts.add(summary.draft_id)
                        self.stats.listed_drafts += 1
                        size = summary.settings
                        if size is not None and size.teams is not None and size.rounds:
                            self.stats.listed_with_size += 1
                        if self._hasher(summary.draft_id) in done_hashes:
                            self.stats.skipped["already collected"] += 1
                            if len(frontier) < RESUME_QUEUE_FLOOR:
                                enqueue(await self._known_managers(summary.draft_id))
                            continue
                        if reason := self._prefilter(summary):
                            self.stats.skipped[reason] += 1
                            continue
                        new_users, kept = await self._crawl_draft(summary.draft_id, sink)
                        enqueue(new_users, behind=not kept)
        except _StopCrawlError as stop:
            self.stats.stop_reason = stop.reason

    # -------------------------------------------------------------------- steps

    async def _known_managers(self, draft_id: str) -> list[str | None]:
        """The accounts in a draft that is already collected: one call, like any other
        (it counts against the budget and the rate), and nothing is written."""
        draft = await self._call(lambda: self._client.get_draft(draft_id))
        return [] if draft is None else list((draft.draft_order or {}).keys())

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
        if self._skips_dynasty and has_dynasty_label(summary.metadata):
            return DYNASTY_RANKINGS
        # The list may leave these out; the draft itself is checked again.
        listed = summary.start_time is not None and summary.season is not None
        if listed and self._date_problem(summary.start_time, summary.season or ""):
            return OUTSIDE_WINDOW
        if summary.settings is not None:
            return self._size_problem(summary.settings.teams, summary.settings.rounds)
        return None

    def _size_problem(self, teams: int | None, rounds: int | None) -> str | None:
        """Why a board of this size is not wanted (``None``: wanted, or not known)."""
        if teams is not None and not self._filter.min_teams <= teams <= self._filter.max_teams:
            return "team count"
        max_rounds = self._filter.max_rounds
        if rounds is not None and max_rounds is not None and rounds > max_rounds:
            return DEEP_BOARD
        return None

    def _date_problem(self, start_ms: int | None, season: str) -> bool:
        if self._filter.window is None:
            return False
        started = from_epoch_ms(start_ms)
        if started is None or str(started.year) != season:
            return True
        first, last = self._filter.window
        return not first <= (started.month, started.day) <= last

    def _bad_entry(self, exc: UnexpectedPayloadError) -> None:
        """One draft in a user's list could not be read; the rest of the list is used."""
        self.stats.skipped["bad list entry"] += 1
        self.stats.note_problem(exc)

    @property
    def _skips_dynasty(self) -> bool:
        return LeagueKind.DYNASTY not in self._filter.league_kinds

    def _draft_problem(self, draft: SleeperDraft, *, short: bool, labelled: bool) -> str | None:
        """Why a draft is not wanted, from what the draft itself shows."""
        if draft.status != "complete":
            return "not complete"
        if draft.type not in self._filter.draft_types:
            return f"type {draft.type}"
        if self._date_problem(draft.start_time, draft.season):
            return OUTSIDE_WINDOW
        if size := self._size_problem(draft.settings.teams, draft.settings.rounds):
            return size
        if short and self._skips_dynasty:
            # A rookie or supplemental draft: there is no full lineup to fill.
            return SHORT_BOARD
        if is_mock(draft) and not self._filter.include_mocks:
            return "mock"
        if self._skips_dynasty and labelled:
            return DYNASTY_RANKINGS
        return None

    def _kind_problem(self, kind: LeagueKind, *, short: bool, labelled: bool) -> str | None:
        """Why a draft of this league kind is not wanted, once the league is known."""
        if kind not in self._filter.league_kinds:
            return f"kind {kind}"
        if short and kind is not LeagueKind.DYNASTY:
            # Only a dynasty league's rookie draft is wanted short; any other short
            # board is a supplemental draft with no lineup to fill.
            return SHORT_BOARD
        if self._filter.dynasty_only and kind is not LeagueKind.DYNASTY and not labelled:
            return NOT_DYNASTY
        return None

    async def _crawl_draft(
        self, draft_id: str, sink: Callable[[CorpusDraft], None]
    ) -> tuple[list[str | None], bool]:
        """Fetch one draft and write it if it is wanted. Returns the accounts seen in
        it, to visit next (also for a draft that is skipped), and whether it was kept."""
        draft = await self._call(lambda: self._client.get_draft(draft_id))
        if draft is None:
            return [], False
        users: list[str | None] = list((draft.draft_order or {}).keys())

        # Everything the draft itself shows, before spending calls on the rest.
        starters = starting_slots(draft.settings)
        short = starters is not None and draft.settings.rounds < starters
        labelled = has_dynasty_label(draft.metadata)
        if reason := self._draft_problem(draft, short=short, labelled=labelled):
            self.stats.skipped[reason] += 1
            return users, False

        league = None
        if self._fetch_league and not is_mock(draft) and draft.league_id is not None:
            league_id = draft.league_id
            league = await self._call(lambda: self._client.get_league(league_id))
        kind = league_kind_of(draft, league)
        if reason := self._kind_problem(kind, short=short, labelled=labelled):
            self.stats.skipped[reason] += 1
            return users, False

        picks = await self._call(lambda: self._client.get_draft_picks(draft_id))
        if picks is None:
            return users, False
        users.extend(p.picked_by for p in picks)
        try:
            corpus = to_corpus_draft(draft, picks, league=league, hasher=self._hasher)
        except (ValueError, UnexpectedPayloadError) as exc:
            log.debug("draft unusable: %s", problem_kind(exc))
            self.stats.skipped["unusable"] += 1
            self.stats.note_problem(exc)
            return users, False
        if corpus.draft_type is not DraftType.AUCTION and not corpus.is_complete:
            self.stats.skipped["incomplete board"] += 1
            return users, False
        if self._forgotten is not None and self._forgotten(corpus):
            self.stats.skipped["forgotten"] += 1
            return users, False

        sink(corpus)
        self.stats.drafts_written += 1
        if kind is LeagueKind.DYNASTY or labelled:
            self.stats.kept_dynasty[
                _dynasty_shape(
                    kind, short=short, labelled=labelled, pool=corpus.platform_player_type
                )
            ] += 1
        if self.stats.drafts_written % self._limits.log_every == 0:
            log.info("crawl progress: %s", self.stats.summary())
        return users, True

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
            log.debug("unexpected payload: %s", problem_kind(exc))
            self.stats.skipped["bad payload"] += 1
            self.stats.note_problem(exc)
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
