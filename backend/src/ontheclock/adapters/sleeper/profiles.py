"""Cross-league profiles: how this draft's managers drafted in their other leagues.

Many Sleeper players draft in several leagues a year, so an opponent's other drafts can
show their style better than one season of one league. Sleeper lists every draft an
account was in (``/user/<user_id>/drafts/nfl/<season>``). For each manager of the draft
being predicted this reads a few of their recent finished drafts and returns them in the
corpus format, ready for :func:`ontheclock.prediction.priors.starting_points`, which
turns them into a capped nudge on that manager's starting style.

What is read, per manager: finished snake or linear league drafts of this season and
the one before, newest first. Left out: mock drafts, auctions, dynasty leagues (startup
and rookie drafts are a different game), drafts outside the team sizes the model was
trained on, and drafts where most teams had no manager. A best-ball league or a
different scoring group is kept but counts as a different format (the smallest weight).
A draft that most of this league's managers were in counts as this league's own history:
that is a league that was created afresh instead of renewed.

Privacy rules, enforced here and not left to the caller:

* **Only the managers of a draft one of our users is in, and only around draft time.**
  The function takes that draft's context and refuses unless the draft is running, or
  is scheduled to start within a week. It is not a way to look people up.
* **Only tendencies come out of this.** A past draft is kept just long enough to be
  replayed into style probabilities. Nothing is written to disk and nothing logs an
  id: this module's log lines carry counts and exception types only, and its Sleeper
  calls run inside :func:`~ontheclock.adapters.sleeper.client.redacting_logs`, which
  keeps ids out of the client's retry warnings, its error messages and httpx's request
  log, however the caller built the client or set up logging.
* **Other people are dropped on the way in.** The other managers of those leagues are
  not this draft's business: their account ids are discarded when the draft is
  converted, and the draft and league ids are replaced by local labels.
* **A player-level lean is kept for the length of the draft.** With the "own guys"
  weights on (:mod:`ontheclock.prediction.leans`), what a manager took in his other
  drafts of this season (which players, which clubs, where he passed on a player) is
  also kept, in memory only, as a per-player lean for that draft's predictions. It is
  never written to disk or logged, holds no other manager's account, and an excluded
  account gets none. Drafts that were this league's own are not used for it.
* **Excluded accounts are never looked up** (see :mod:`ontheclock.privacy`), and the
  user's own account is skipped because their picks are not predicted.
* Mock drafts get no profiles (a public mock lobby is full of strangers), and the user
  can turn the whole thing off.

Cost: per manager one call per season for the list, then up to three per draft read
(draft, league, picks). With the defaults that is at most 11 calls per manager, about
120 for a 12-team league, and never more than ``max_calls``. Everything is bounded: the
number of seasons, drafts and attempts per manager, the calls, and the time.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.adapters.sleeper.client import SleeperClient, redacting_logs
from ontheclock.adapters.sleeper.corpus import NO_LEAGUE_IDS, to_corpus_draft
from ontheclock.adapters.sleeper.mapping import map_league_kind
from ontheclock.adapters.sleeper.schemas import SleeperDraft, SleeperDraftSummary, SleeperLeague
from ontheclock.domain.enums import DraftStatus, LeagueKind, Platform
from ontheclock.domain.models import DraftContext
from ontheclock.prediction.corpus import scoring_bucket
from ontheclock.prediction.dataset import DatasetConfig
from ontheclock.prediction.priors import PastDraft, closeness, unusable_reason

log = logging.getLogger(__name__)

MAX_SEASONS = 3
CALLS_PER_DRAFT = 3
"""The draft, its league and its picks."""
_DRAFT_TYPES = frozenset({"snake", "linear"})


@dataclass(frozen=True)
class ProfileLimits:
    seasons: int = 2
    """This season and the ones before it, counted together."""
    drafts_per_manager: int = 3
    """Usable drafts wanted per manager."""
    tries_per_manager: int = 6
    """Drafts read per manager before giving up (some turn out to be unusable)."""
    max_calls: int = 250
    max_seconds: float = 45.0
    concurrency: int = 4
    days_before_start: int = 7
    """A draft that has not started gets profiles only this close to its start."""
    min_claimed_share: float = 0.5
    """A past draft where fewer of the teams had a manager is left out."""

    def __post_init__(self) -> None:
        if not 1 <= self.seasons <= MAX_SEASONS:
            raise ValueError(f"seasons must be in 1..{MAX_SEASONS}")
        if not 1 <= self.drafts_per_manager <= self.tries_per_manager <= 20:
            raise ValueError("need 1 <= drafts_per_manager <= tries_per_manager <= 20")
        if self.max_calls < 1 or self.max_seconds <= 0 or self.concurrency < 1:
            raise ValueError("max_calls, max_seconds and concurrency must be positive")
        if self.days_before_start < 0 or not 0 <= self.min_claimed_share <= 1:
            raise ValueError("days_before_start >= 0 and min_claimed_share in [0, 1]")


@dataclass(frozen=True)
class OtherDrafts:
    drafts: tuple[PastDraft, ...] = ()
    """Newest first. ``team_managers`` holds raw Sleeper user ids, but only of this
    draft's managers. For use in memory only: never write it to disk or a log."""
    notes: tuple[str, ...] = ()
    """What was left out and why, for the report shown to the user. No ids or names."""
    managers_looked_up: int = 0
    calls: int = 0


def not_allowed_reason(
    context: DraftContext, now: datetime, limits: ProfileLimits | None = None
) -> str | None:
    """Why profiles may not be built for this draft right now, or ``None`` if they may."""
    limits = limits or ProfileLimits()
    if context.platform is not Platform.SLEEPER:
        return "only Sleeper lists a manager's other drafts"
    if context.league_id is None or context.league_kind is LeagueKind.MOCK:
        return "mock drafts get no profiles"
    if context.league_kind is LeagueKind.DYNASTY:
        return "dynasty leagues are not supported yet"
    if context.status is DraftStatus.COMPLETE:
        return "the draft is over"
    if context.status is DraftStatus.PRE_DRAFT:
        if context.start_time is None:
            return "the draft has no start time yet"
        if context.start_time - now > timedelta(days=limits.days_before_start):
            return f"the draft is more than {limits.days_before_start} days away"
    return None


def _seasons(current: str, count: int) -> list[str]:
    if not current.isdecimal():
        return [current]
    return [str(int(current) - back) for back in range(count)]


@dataclass
class _Run:
    client: SleeperClient
    context: DraftContext
    limits: ProfileLimits
    dataset: DatasetConfig
    known: frozenset[str]
    """Accounts of this draft's managers that may be profiled. Only these ids survive."""
    everyone: frozenset[str]
    """Every account in this draft, those who asked to be left out included. Only
    counted, to tell "the same league" from "two leaguemates met elsewhere"."""
    skip_draft_ids: frozenset[str]
    skip_league_ids: frozenset[str]
    calls: int = 0
    stopped: str | None = None
    left_out: Counter[str] = field(default_factory=Counter)
    results: dict[str, PastDraft | None] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)
    leagues: dict[str, SleeperLeague | None] = field(default_factory=dict)
    looked_up: int = 0
    not_looked_up: int = 0

    def __post_init__(self) -> None:
        self.gate = asyncio.Semaphore(self.limits.concurrency)
        self.bucket = scoring_bucket(
            self.context.scoring.points_per_reception, self.context.roster.is_superflex
        )
        self.mentioned: set[str] = set()

    # ------------------------------------------------------------------- lists

    async def _list(self, account: str, season: str) -> list[SleeperDraftSummary]:
        async with self.gate:
            if self.stopped:
                return []
            self.calls += 1
            try:
                return await self.client.get_user_drafts(account, season)
            except NotFoundError:
                return []
            except UnexpectedPayloadError:
                self.left_out["list that could not be read"] += 1
                return []
            except PlatformUnavailableError as exc:
                self._stop("Sleeper could not be reached", exc)
                return []

    def _stop(self, reason: str, exc: Exception | None = None) -> None:
        if self.stopped is None:
            self.stopped = reason
            # Never the error text: it holds the path, and the path holds an account id.
            log.warning(
                "profiles: stopped early (%s%s)",
                reason,
                f", {type(exc).__name__}" if exc is not None else "",
            )

    def _leave_out(self, draft_id: str, why: str) -> None:
        """Count a draft that is not used, once, however many managers were in it."""
        if draft_id not in self.mentioned:
            self.mentioned.add(draft_id)
            self.left_out[why] += 1

    def _wanted(self, summary: SleeperDraftSummary) -> bool:
        """Whether a listed draft is worth reading at all."""
        # A field the list leaves out is checked on the draft itself (``_problem``).
        if summary.status not in (None, "complete") or summary.sport not in (None, "nfl"):
            return False
        if summary.draft_id == self.context.draft_id or summary.draft_id in self.skip_draft_ids:
            return False
        if summary.league_id is None or summary.league_id in NO_LEAGUE_IDS:
            self._leave_out(summary.draft_id, "mock")
            return False
        if summary.league_id == self.context.league_id or summary.league_id in self.skip_league_ids:
            return False
        if summary.type is not None and summary.type not in _DRAFT_TYPES:
            self._leave_out(summary.draft_id, "auction")
            return False
        return True

    # ------------------------------------------------------------------ drafts

    def _problem(self, draft: SleeperDraft) -> str | None:
        """Why a draft is not used, from the draft alone (before its other calls)."""
        if draft.status != "complete":
            return "unfinished"
        if draft.type not in _DRAFT_TYPES:
            return "auction"
        if draft.league_id is None or draft.league_id in NO_LEAGUE_IDS:
            return "mock"
        teams = draft.settings.teams
        if not self.dataset.min_teams <= teams <= self.dataset.max_teams:
            return "with an unusual number of teams"
        deepest = self.dataset.max_rounds
        if deepest is not None and draft.settings.rounds > deepest:
            # Said here, before its picks are read: it would be dropped afterwards.
            return "with a deeper board than the model was trained on"
        order = draft.draft_order or {}
        if len(set(order.values())) < self.limits.min_claimed_share * teams:
            return "with mostly unclaimed teams"
        if not self.known.intersection(order):
            return "that does not say who drafted where"
        scoring_type = (draft.metadata.scoring_type if draft.metadata else None) or ""
        if "dynasty" in scoring_type:
            return "dynasty"
        return None

    async def _league(self, league_id: str) -> SleeperLeague | None:
        if league_id not in self.leagues:
            self.calls += 1
            try:
                self.leagues[league_id] = await self.client.get_league(league_id)
            except NotFoundError:
                self.leagues[league_id] = None
        return self.leagues[league_id]

    async def _read(self, draft_id: str) -> None:
        """Read one draft into ``results`` (``None`` when it is not used)."""
        async with self.gate:
            if self.stopped:
                return
            self.results[draft_id] = None
            label = self.labels[draft_id]
            try:
                self.calls += 1
                draft = await self.client.get_draft(draft_id)
                problem = self._problem(draft)
                league = None
                if problem is None and draft.league_id is not None:
                    league = await self._league(draft.league_id)
                    if league is not None and map_league_kind(league) is LeagueKind.DYNASTY:
                        problem = "dynasty"
                if problem is not None:
                    self._leave_out(draft_id, problem)
                    return
                self.calls += 1
                picks = await self.client.get_draft_picks(draft_id)

                def keep(raw: str | None) -> str | None:
                    """Stands in for the corpus hasher: this draft's managers keep their
                    account id (it has to match the live draft); the draft gets a local
                    label; everyone and everything else is dropped."""
                    if raw == draft_id:
                        return label
                    return raw if raw in self.known else None

                corpus = to_corpus_draft(draft, picks, league=league, hasher=keep)
            except (NotFoundError, UnexpectedPayloadError, ValueError, KeyError) as exc:
                log.warning("profiles: a draft could not be read (%s)", type(exc).__name__)
                self._leave_out(draft_id, "that could not be read")
                return
            except PlatformUnavailableError as exc:
                del self.results[draft_id]
                self._stop("Sleeper could not be reached", exc)
                return
            if unusable_reason(corpus, self.dataset) is not None:
                self._leave_out(draft_id, "of a kind the model was not trained on")
                return
            best_ball = league is not None and bool(league.settings.best_ball)
            # A guillotine room drafts a redraft league's lineup: past redraft drafts
            # stay its own format.
            wanted = self.context.league_kind
            if wanted is LeagueKind.GUILLOTINE:
                wanted = LeagueKind.REDRAFT
            same_format = (
                corpus.scoring_bucket == self.bucket
                and corpus.league_kind is wanted
                and not best_ball
            )
            # Against the whole league, not only those who may be profiled: with most
            # of a league left out, two leaguemates sharing another league would
            # otherwise count as "half of the league was there".
            kind = closeness(self.everyone, corpus.team_managers.values(), same_format=same_format)
            self.results[draft_id] = PastDraft(corpus, kind)

    def _has(self, draft_id: str, account: str) -> bool:
        found = self.results.get(draft_id)
        return found is not None and account in found.draft.team_managers.values()

    # --------------------------------------------------------------------- run

    async def go(self, lookups: list[str]) -> None:
        limits = self.limits
        seasons = _seasons(self.context.season, limits.seasons)
        affordable = limits.max_calls // len(seasons)
        if affordable < len(lookups):
            self.not_looked_up = len(lookups) - affordable
            lookups = lookups[:affordable]
        self.looked_up = len(lookups)
        candidates = await self._candidates(lookups, seasons)
        await self._read_in_rounds(lookups, candidates)

    async def _candidates(self, lookups: list[str], seasons: list[str]) -> dict[str, list[str]]:
        """Each manager's drafts worth reading, from their draft lists of ``seasons``:
        newest first."""
        listed = await asyncio.gather(
            *(self._list(account, season) for account in lookups for season in seasons)
        )
        candidates: dict[str, list[str]] = {}
        for i, account in enumerate(lookups):
            mine: dict[str, SleeperDraftSummary] = {}
            for j, season in enumerate(seasons):
                for summary in listed[i * len(seasons) + j]:
                    if self._wanted(summary):
                        mine.setdefault(
                            summary.draft_id,
                            summary.model_copy(update={"season": summary.season or season}),
                        )
            newest_first = sorted(
                mine.values(),
                key=lambda s: (s.season or "", s.start_time or 0, s.draft_id),
                reverse=True,
            )
            candidates[account] = [s.draft_id for s in newest_first]
        return candidates

    async def _read_in_rounds(self, lookups: list[str], candidates: dict[str, list[str]]) -> None:
        """Read the managers' candidate drafts in rounds: each round, the next unread
        draft of every manager who still needs one (a draft two managers share is read
        once), until each has enough usable drafts or has had its tries, or the call
        budget is spent."""
        limits = self.limits
        position = dict.fromkeys(lookups, 0)
        usable = dict.fromkeys(lookups, 0)
        tried = dict.fromkeys(lookups, 0)

        def next_unread(account: str) -> str | None:
            """Move past drafts already read (for another manager, perhaps) and return
            the next one this manager still needs read, if any."""
            mine = candidates[account]
            while position[account] < len(mine) and usable[account] < limits.drafts_per_manager:
                draft_id = mine[position[account]]
                if draft_id not in self.results:
                    return draft_id if tried[account] < limits.tries_per_manager else None
                usable[account] += self._has(draft_id, account)
                position[account] += 1
            return None

        for _ in range(limits.tries_per_manager):
            if self.stopped:
                break
            batch: list[str] = []
            for account in lookups:
                draft_id = next_unread(account)
                if draft_id is None:
                    continue
                tried[account] += 1
                if draft_id not in batch:
                    batch.append(draft_id)
            if not batch:
                break
            affordable = (limits.max_calls - self.calls) // CALLS_PER_DRAFT
            out_of_budget = affordable < len(batch)
            batch = batch[: max(affordable, 0)]
            for draft_id in batch:
                self.labels.setdefault(draft_id, f"other-{len(self.labels) + 1}")
            await asyncio.gather(*(self._read(draft_id) for draft_id in batch))
            if out_of_budget:
                self._stop("the call budget for profiles was used up")

    def result(self) -> OtherDrafts:
        drafts = sorted(
            (found for found in self.results.values() if found is not None),
            key=lambda found: (
                found.draft.season,
                found.draft.start_week or "",
                found.draft.draft_hash,
            ),
            reverse=True,
        )
        notes = []
        if self.stopped is not None:
            notes.append(f"other leagues: stopped early ({self.stopped})")
        if self.not_looked_up:
            notes.append(
                f"other leagues: {self.not_looked_up} managers not looked up (call budget)"
            )
        if self.left_out:
            parts = ", ".join(f"{n} {why}" for why, n in sorted(self.left_out.items()))
            notes.append(f"other leagues, drafts left out: {parts}")
        return OtherDrafts(tuple(drafts), tuple(notes), self.looked_up, self.calls)


async def load_other_drafts(
    client: SleeperClient,
    context: DraftContext,
    *,
    own_account: str | None = None,
    exclude: Collection[str] = (),
    skip_draft_ids: Collection[str] = (),
    skip_league_ids: Collection[str] = (),
    limits: ProfileLimits | None = None,
    dataset: DatasetConfig | None = None,
    now: datetime | None = None,
) -> OtherDrafts:
    """Recent drafts of ``context``'s managers in their other leagues.

    ``own_account`` (the user we predict for) and the accounts in ``exclude`` (people
    who asked not to be profiled) are not looked up, and excluded accounts are dropped
    from any draft that is read for someone else. ``skip_draft_ids`` and
    ``skip_league_ids`` name what the league-history reader already covers. ``dataset``
    holds the filters the model was trained with.

    Never raises for Sleeper being slow, unreachable or odd: it returns what it has,
    with a note. A draft that may not get profiles returns nothing, with the reason.
    """
    limits = limits or ProfileLimits()
    reason = not_allowed_reason(context, now or datetime.now(UTC), limits)
    if reason is not None:
        return OtherDrafts(notes=(f"other leagues not read: {reason}",))
    drafting = set(context.slot_to_manager_id.values())
    accounts = {
        m.user_id
        for m in context.managers
        if m.user_id and (not drafting or m.platform_id in drafting)
    }
    known = frozenset(accounts - set(exclude))
    lookups = sorted(known - {own_account})
    if not lookups:
        return OtherDrafts(notes=("other leagues not read: no manager account to look up",))
    run = _Run(
        client,
        context,
        limits,
        dataset or DatasetConfig(),
        known,
        frozenset(accounts),
        frozenset(skip_draft_ids),
        frozenset(skip_league_ids),
    )
    # Whatever client and logging the caller set up, no id from these calls is logged.
    with redacting_logs():
        try:
            async with asyncio.timeout(limits.max_seconds):
                await run.go(lookups)
        except TimeoutError:
            run._stop("it took too long")
    return run.result()
