"""Runs the live news checks between picks (:mod:`ontheclock.research.live`).

**Advice never waits for a check.** :meth:`NewsChecks.observe` is told each piece of
advice the channel sends; it starts the checks it needs as background tasks and
returns at once. A check comes back in its own time, and the channel sends what it
found the next time it looks (:meth:`NewsChecks.flags`). A check not back within
``timeout_seconds`` is dropped and charged its whole reservation: the provider may
have billed it.

**Every check is paid for before it is sent**: its ceiling is reserved under the
draft's, the day's and the month's cap (:class:`~ontheclock.research.live.LiveBudget`)
and settled with what it really cost. A check whose cost is unknown (a timeout, a
failure without usage, the server shutting down) is charged in full. A check that
reports more use than its limits stops all checks until the server restarts, as a
research run stops.

**Each finding is written down** in a log (one JSON line per check, with what it
cost), so that what the checks said can be read against what happened (#239). The
log names a draft by a tag made with a key this run of the server draws at random
(:meth:`NewsChecks.draft_tag`): one draft's lines read together, but the log on the
volume never holds a Sleeper draft id (data audit, December 2026).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import secrets
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING

from ontheclock.config import Settings
from ontheclock.recommend.live import DraftAdvice
from ontheclock.research.anthropic_client import AnthropicResearchClient, ClientSettings
from ontheclock.research.client import ModelCallError, ModelClient, ModelRequest, ReplyError
from ontheclock.research.costs import LIST_PRICES, BudgetExceededError, PriceList, dollars
from ontheclock.research.live import (
    Hold,
    LiveBudget,
    LiveSettings,
    NewsFlag,
    NewsTarget,
    SpendFileError,
    label_for,
    news_prompt,
    parse_news,
    pick_targets,
)
from ontheclock.research.plan import StepKind
from ontheclock.sessions.tasks import stop_tasks

# The SDK is some 50 MB of memory: it is imported only by the code that calls it.
if TYPE_CHECKING:
    pass

log = logging.getLogger(__name__)

MAX_PRICE_AGE_DAYS = 45
"""As for a paid research run (``research run``): stale prices make the caps wrong."""
MAX_LOG_BYTES = 5_000_000
"""The findings log is moved aside (``.1``) when it grows past this."""


@dataclass
class _Draft:
    asked: set[str] = field(default_factory=set)
    """Players checked or being checked in this draft."""
    found: dict[str, NewsFlag] = field(default_factory=dict)
    """Flags found (no-news results are not kept here)."""
    version: int = 0


@dataclass(frozen=True)
class DraftNews:
    version: int
    """Goes up with every flag found in the draft (0: none yet)."""
    flags: tuple[NewsFlag, ...]


NO_DRAFT_NEWS = DraftNews(0, ())


class NewsChecks:
    """The checks of one server. ``client=None`` or ``budget=None``: off."""

    def __init__(
        self,
        client: ModelClient | None,
        settings: LiveSettings,
        budget: LiveBudget | None,
        prices: PriceList,
        *,
        log_file: Path | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.settings = settings
        self.prices = prices
        self._client = client
        self._budget = budget
        self._log_file = log_file
        self._clock = clock
        self._tag_key = secrets.token_bytes(32)
        self._drafts: OrderedDict[str, _Draft] = OrderedDict()
        self._tasks: set[asyncio.Task[None]] = set()
        self.halted: str | None = None
        """Why the checks stopped for good (``None``: they have not)."""
        prices.ceiling(settings.model, settings.limits)  # a model without a price: refuse now

    def draft_tag(self, key: str) -> str:
        """How the findings log names the draft ``key`` (``platform:id``): the platform
        and a keyed hash of the id under this run's random key, so the log can't be
        turned back into a draft id, even by trying every one."""
        platform, _, _draft = key.partition(":")
        digest = hmac.new(self._tag_key, key.encode(), hashlib.sha256).hexdigest()[:12]
        return f"{platform}:{digest}"

    @property
    def on(self) -> bool:
        return self._client is not None and self._budget is not None and self.halted is None

    @property
    def out(self) -> int:
        """Checks under way."""
        return len(self._tasks)

    def observe(self, key: str, advice: DraftAdvice, who: str) -> int:
        """Start the checks this advice calls for (``key``: the draft, with its
        platform; ``who``: the caller's key, an account or a client address, whose
        day cap the checks count against). Returns how many were started. Never
        waits and never raises."""
        if not self.on:
            return 0
        try:
            return self._observe(key, advice, who)
        except Exception:  # a fault here must not reach the advice
            log.exception("live news: checks were not started")
            return 0

    def flags(self, key: str) -> DraftNews:
        draft = self._drafts.get(key)
        if draft is None or not draft.found:
            return NO_DRAFT_NEWS
        return DraftNews(draft.version, tuple(draft.found.values()))

    async def close(self) -> None:
        """Stop the checks under way (each is charged in full)."""
        tasks, self._tasks = set(self._tasks), set()
        await stop_tasks(*tasks)

    # ------------------------------------------------------------------ pieces

    def _observe(self, key: str, advice: DraftAdvice, who: str) -> int:
        assert self._budget is not None  # noqa: S101 - observe checked `on`
        draft = self._draft(key)
        room = min(
            self.settings.per_turn,
            self.settings.concurrency - len(self._tasks),
            self._budget.checks_left(key),
        )
        # No room (count 0) gives no targets.
        targets = pick_targets(
            advice.advice.options,
            skip=draft.asked,
            count=room,
            min_chance=self.settings.min_chance,
        )
        started = 0
        for target in targets:
            hold = self._reserve(key, target, who)
            if hold is None:
                break
            draft.asked.add(target.player_id)
            task = asyncio.create_task(self._check(key, draft, target, hold), name="live-news")
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
            started += 1
        return started

    def _draft(self, key: str) -> _Draft:
        draft = self._drafts.get(key)
        if draft is None:
            draft = self._drafts[key] = _Draft()
        self._drafts.move_to_end(key)
        while len(self._drafts) > self.settings.max_drafts:
            self._drafts.popitem(last=False)
        return draft

    def _reserve(self, key: str, target: NewsTarget, who: str) -> Hold | None:
        assert self._budget is not None  # noqa: S101
        most = self.prices.ceiling(self.settings.model, self.settings.limits)
        try:
            return self._budget.reserve(key, most, label_for(target), who=who)
        except BudgetExceededError as exc:
            log.info("live news: no check (%s)", exc)
        except SpendFileError as exc:
            self.halted = str(exc)
            log.warning("live news: stopped (%s)", exc)
        return None

    async def _check(self, key: str, draft: _Draft, target: NewsTarget, hold: Hold) -> None:
        assert self._client is not None  # noqa: S101 - started only while on
        settings = self.settings
        request = ModelRequest(
            kind=StepKind.GATHER,  # a small gather: low effort, searches allowed
            model=settings.model,
            prompt=news_prompt(target, self._clock().date(), settings.lookback_days),
            limits=settings.limits,
        )
        cost: Decimal | None = None
        try:
            reply = await asyncio.wait_for(self._client.complete(request), settings.timeout_seconds)
        except TimeoutError:
            self._done(key, target, hold, None, "timed out")
            return
        except ModelCallError as exc:
            if exc.usage is not None:
                cost = self.prices.cost(settings.model, exc.usage)
            self._done(key, target, hold, cost, "failed")
            return
        except asyncio.CancelledError:
            self._done(key, target, hold, None, "stopped")
            raise
        except Exception:
            log.exception("live news: a check failed")
            self._done(key, target, hold, None, "failed")
            return
        cost = self.prices.cost(settings.model, reply.usage)
        if not reply.usage.within(settings.limits):
            self.halted = "a check used more than its limits"
        try:
            flag = parse_news(reply, target, self._clock())
        except ReplyError as exc:
            self._done(key, target, hold, cost, f"unusable reply: {exc}")
            return
        if flag.flagged:
            draft.found[target.player_id] = flag
            draft.version += 1
        self._done(key, target, hold, cost, "ok", flag)

    def _done(
        self,
        key: str,
        target: NewsTarget,
        hold: Hold,
        cost: Decimal | None,
        outcome: str,
        flag: NewsFlag | None = None,
    ) -> None:
        assert self._budget is not None  # noqa: S101
        over = self._budget.settle(hold, cost)
        if over > 0:
            self.halted = "a check cost more than its reservation"
        if self.halted is not None:
            log.warning("live news: stopped (%s)", self.halted)
        charged = cost if cost is not None else hold.draft.amount
        self._write_log(key, target, outcome, charged, cost is not None, flag)

    def _write_log(
        self,
        key: str,
        target: NewsTarget,
        outcome: str,
        charged: Decimal,
        known: bool,
        flag: NewsFlag | None,
    ) -> None:
        line = {
            "at": self._clock().isoformat(),
            "draft": self.draft_tag(key),
            "player": target.player_id,
            "chance": target.chance,
            "outcome": outcome,
            "cost": str(charged),
            "costKnown": known,
            "finding": flag.model_dump(mode="json") if flag is not None else None,
        }
        log.info("live news: %s %s, %s", label_for(target), outcome, dollars(charged))
        if self._log_file is None:
            return
        try:
            if self._log_file.exists() and self._log_file.stat().st_size > MAX_LOG_BYTES:
                self._log_file.replace(self._log_file.with_name(self._log_file.name + ".1"))
            with self._log_file.open("a", encoding="utf-8") as out:
                out.write(json.dumps(line) + "\n")
        except OSError:
            log.warning("live news: the findings log could not be written")


KEY_VARIABLE = "ANTHROPIC_API_KEY"
SPEND_FILE = "spend.json"
FINDINGS_LOG = "findings.jsonl"


def checks_from_settings(settings: Settings, today: date | None = None) -> NewsChecks | None:
    """The server's checks, or ``None`` (off, and why is logged): off unless
    ``live_news`` is on, ``live_news_dir`` is set and readable, the key variable is
    set and the price list is under :data:`MAX_PRICE_AGE_DAYS` old (the caps are
    dollars worked out from it). The key is the SDK's to read; only its presence is
    looked at here."""
    import anthropic

    if not settings.live_news:
        return None
    age = ((today or datetime.now(UTC).date()) - LIST_PRICES.as_of).days
    if age > MAX_PRICE_AGE_DAYS:
        log.warning(
            "live news is off: the price list is %d days old; read the prices again "
            "(research/costs.py) before turning it on",
            age,
        )
        return None
    folder = settings.live_news_dir
    if folder is None or not os.environ.get(KEY_VARIABLE):
        log.warning("live news is off: it needs ONTHECLOCK_LIVE_NEWS_DIR and %s", KEY_VARIABLE)
        return None
    try:
        live = LiveSettings(
            draft_cap=settings.live_news_draft_cap,
            account_day_cap=settings.live_news_account_day_cap,
            day_cap=settings.live_news_day_cap,
            month_cap=settings.live_news_month_cap,
        )
        folder.mkdir(parents=True, exist_ok=True)
        budget = LiveBudget(live, spend_file=folder / SPEND_FILE)
    except (ValueError, OSError, SpendFileError) as exc:
        log.warning("live news is off: %s", exc)
        return None
    client = AnthropicResearchClient(
        anthropic.AsyncAnthropic(),
        ClientSettings(
            request_timeout_seconds=live.timeout_seconds,
            busy_retries=1,
            max_busy_wait_seconds=5.0,
            max_resumes=1,
        ),
    )
    log.warning(
        "live news is ON: checks cost money (caps %s a draft, %s an account a day, "
        "%s a day, %s a month)",
        dollars(live.draft_cap),
        dollars(live.account_day_cap),
        dollars(live.day_cap),
        dollars(live.month_cap),
    )
    return NewsChecks(client, live, budget, LIST_PRICES, log_file=folder / FINDINGS_LOG)


__all__ = ["NO_DRAFT_NEWS", "DraftNews", "NewsChecks", "checks_from_settings"]
