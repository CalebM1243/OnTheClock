"""Sleeper reads shared between everyone the server serves.

On a Sunday morning half of the calls the season pages and the phone alerts make ask for
something the server was just told: the current week, a username's id, the same league's
roster for the second person or the second page. :class:`SharedSleeperClient` is the
season pages' client with one change: for the answers listed in :data:`RULES` it keeps
what it was told for a short time, and requests for the same thing that arrive while a
call is out wait for that one call.

Not for live drafts, the crawlers or the dated captures: they build a plain
:class:`~ontheclock.adapters.sleeper.client.SleeperClient` and read straight.
"""

from __future__ import annotations

import asyncio
import copy
import json
import re
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from ontheclock.adapters.errors import NotFoundError, RequestBudgetExceededError
from ontheclock.adapters.fair import ALERT, current_account
from ontheclock.adapters.ratelimit import Limiter
from ontheclock.adapters.sleeper.whole import SeasonSleeperClient

STATE_SECONDS = 60.0
"""``/state/nfl``: what Sleeper's own cache does (``s-maxage=60``, checked 24 Dec 2026)."""
USER_SECONDS = 3600.0
"""A username's id hardly ever changes."""
MEMBERS_SECONDS = 86400.0
"""League members, as the waiver page already keeps them."""
LEAGUE_SECONDS = 20.0
"""Rosters, matchups, transactions, a user's league list, and a league that isn't playing
yet: long enough for Lineup then Waivers, or two people in one league, to share one read;
short enough that an alert just before kickoff never goes by a roster older than this."""
SETTLED_LEAGUE_SECONDS = 600.0
"""A league in its season: its scoring, lineup spots and rules, which hardly ever change
once games are played (a Refresh reads them again). Nobody's roster is in it."""
LEAGUE_PARTS = ("league_id", "status", "settings", "scoring_settings", "roster_positions")
"""What an entry of a user's league list must hold to stand for the league itself: Sleeper
sends the same object in both."""
BRACKET_SECONDS = 600.0
"""A league's playoff bracket: it changes once a week, when a round's games are final."""
UNKNOWN_LEAGUES = 20
UNKNOWN_WINDOW_SECONDS = 600.0
"""An account that asks for this many league numbers Sleeper doesn't know within this
long is refused further reads of leagues it hasn't asked about before, until the oldest
miss is out of the window. A person who mistypes a few numbers never gets near it."""
MAX_KEPT_BYTES = 32_000_000
"""The JSON of all kept answers at most; the oldest go first. They are kept as that text,
not parsed (6 to 8 times as large), so this is the memory they take."""
SWEEP_SECONDS = 1.0
MAX_KEPT = 20_000
"""Answers held at most; the oldest go first."""


@dataclass(frozen=True)
class Rule:
    pattern: re.Pattern[str]
    seconds: float
    kind: str


RULES: tuple[Rule, ...] = (
    Rule(re.compile(r"/state/nfl"), STATE_SECONDS, "state"),
    Rule(re.compile(r"/user/[^/?#]+"), USER_SECONDS, "user"),
    Rule(re.compile(r"/user/[^/?#]+/leagues/nfl/\d{4}"), LEAGUE_SECONDS, "user leagues"),
    Rule(re.compile(r"/league/\d+/users"), MEMBERS_SECONDS, "members"),
    Rule(re.compile(r"/league/\d+"), LEAGUE_SECONDS, "league"),
    Rule(re.compile(r"/league/\d+/rosters"), LEAGUE_SECONDS, "rosters"),
    Rule(re.compile(r"/league/\d+/matchups/\d{1,2}"), LEAGUE_SECONDS, "matchups"),
    Rule(re.compile(r"/league/\d+/transactions/\d{1,2}"), LEAGUE_SECONDS, "transactions"),
    Rule(re.compile(r"/league/\d+/winners_bracket"), BRACKET_SECONDS, "bracket"),
)

_FRESH: ContextVar[bool] = ContextVar("ontheclock_sleeper_read_fresh", default=False)


@contextmanager
def reading_fresh() -> Iterator[None]:
    """Inside this (and the tasks it starts), nothing is answered from what was kept and
    nothing waits for another caller's call: a person's Refresh. What it reads is kept
    for the next caller."""
    token = _FRESH.set(True)
    try:
        yield
    finally:
        _FRESH.reset(token)


def wants_fresh() -> bool:
    """Whether this is work for a person's Refresh (:func:`reading_fresh`)."""
    return _FRESH.get()


def seconds_for(rule: Rule, value: Any) -> float:
    """How long this answer is kept: a league that is playing has settled."""
    if rule.kind == "league" and isinstance(value, dict) and value.get("status") == "in_season":
        return SETTLED_LEAGUE_SECONDS
    return rule.seconds


def rule_for(path: str) -> Rule | None:
    for rule in RULES:
        if rule.pattern.fullmatch(path):
            return rule
    return None


_SENT: ContextVar[list[float] | None] = ContextVar("ontheclock_shared_read_sent", default=None)


class _Stamping:
    """Wraps the client's limiter: once a call has had its turn (so it is about to be
    sent), the time is written into the box of the flight it belongs to. An answer's age
    counts from then, not from when it was asked: a call may wait for its turn."""

    def __init__(self, inner: Limiter, clock: Callable[[], float]) -> None:
        self._inner = inner
        self._clock = clock

    async def acquire(self) -> None:
        await self._inner.acquire()
        box = _SENT.get()
        if box is not None:
            box[0] = self._clock()

    def waiting(self) -> int:
        return getattr(self._inner, "waiting", lambda: 0)()


class SharedSleeperClient(SeasonSleeperClient):
    """A :class:`SeasonSleeperClient` that shares the answers in :data:`RULES`.

    - An error is never kept; everyone waiting on a failed call gets that error, and
      the next ask calls again.
    - The call belongs to no caller: when the person who started it goes away, the
      others still get their answer.
    - Everyone gets their own copy, so no caller changes what another will be given.
    """

    def __init__(
        self,
        *args: Any,
        clock: Callable[[], float] = time.monotonic,
        max_kept: int = MAX_KEPT,
        max_kept_bytes: int = MAX_KEPT_BYTES,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._clock = clock
        if self._limiter is not None:
            self._limiter = _Stamping(self._limiter, clock)
        self._max_kept = max_kept
        self._max_bytes = max_kept_bytes
        self._bytes = 0
        self._swept = clock()
        self._seq = 0
        self._latest: dict[str, int] = {}
        self._seqs: dict[str, int] = {}
        self._kept: OrderedDict[str, tuple[float, str, int]] = OrderedDict()
        self._flights: dict[str, asyncio.Task[Any]] = {}
        self._unknown: dict[str, deque[float]] = {}
        self.calls: dict[str, int] = {}
        """Calls actually made, by kind (``"other"`` for unshared reads), for tests and
        the load measurement."""
        self.shared: dict[str, int] = {}
        """Reads answered without a call of their own, by kind."""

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
        rule = None if base_url is not None else rule_for(path)
        # A Refresh of a league must get past Sleeper's own copy too, kept for minutes.
        past_cdn = fresh or (_FRESH.get() and path.startswith("/league/"))

        async def call() -> Any:
            return await super(SharedSleeperClient, self)._get_json(
                path,
                base_url=base_url,
                max_bytes=max_bytes,
                off_loop=off_loop,
                fresh=past_cdn,
                fields=fields,
            )

        if rule is None:
            self._count(self.calls, "other")
            return await call()
        key = path.lower() if rule.kind == "user" else path
        if rule.kind == "league":
            return await self._league(key, rule, call)
        return await self._shared(key, rule, call)

    async def _league(self, key: str, rule: Rule, call: Callable[[], Any]) -> Any:
        """A league read: an account that keeps asking for league numbers Sleeper doesn't
        know has its further first reads refused for a while."""
        account = current_account()
        if (
            account is not None
            and not account.startswith(ALERT)  # the limit is for people's pages
            and key not in self._kept
            and self._over_limit(account)
        ):
            raise RequestBudgetExceededError("too many unknown leagues asked for; try later")
        try:
            return await self._shared(key, rule, call)
        except NotFoundError:
            if account is not None and not account.startswith(ALERT):
                self._unknown.setdefault(account, deque()).append(self._clock())
            raise

    def _over_limit(self, account: str) -> bool:
        misses = self._unknown.get(account)
        if misses is None:
            return False
        horizon = self._clock() - UNKNOWN_WINDOW_SECONDS
        while misses and misses[0] <= horizon:
            misses.popleft()
        if not misses:
            del self._unknown[account]
            return False
        return len(misses) >= UNKNOWN_LEAGUES

    async def _shared(self, key: str, rule: Rule, call: Callable[[], Any]) -> Any:
        if _FRESH.get():
            return copy.deepcopy(await self._fly(key, rule, call, join=False))
        self._sweep()
        now = self._clock()
        kept = self._kept.get(key)
        if kept is not None and now < kept[0]:
            self._count(self.shared, rule.kind)
            return json.loads(kept[1])
        flight = self._flights.get(key)
        if flight is not None:
            self._count(self.shared, rule.kind)
        return copy.deepcopy(await self._fly(key, rule, call, join=True))

    async def _fly(self, key: str, rule: Rule, call: Callable[[], Any], *, join: bool) -> Any:
        flight = self._flights.get(key) if join else None
        if flight is None:
            self._count(self.calls, rule.kind)
            self._seq += 1
            seq, started = self._seq, [self._clock()]
            self._latest[key] = seq
            _SENT.set(started)  # the flight's task copies this box; the limiter fills it
            flight = asyncio.ensure_future(call())
            _SENT.set(None)
            self._flights[key] = flight
            flight.add_done_callback(lambda done: self._landed(key, rule, done, seq, started))
        # Shielded: a caller that leaves must not cancel the call the others wait on.
        return await asyncio.shield(flight)

    def _landed(
        self, key: str, rule: Rule, flight_of: asyncio.Future[Any], seq: int, sent: list[float]
    ) -> None:
        if self._flights.get(key) is flight_of:
            del self._flights[key]
        newest = self._latest.get(key) == seq
        if newest:
            del self._latest[key]
        if flight_of.cancelled() or flight_of.exception() is not None:
            return  # never kept; the exception is read here so it is not left unread
        value = flight_of.result()
        # Kept only if no later call for this key has started or been kept (a slow older
        # call must not overwrite what a Refresh just read), and not for longer than its
        # age counted from when it was asked.
        if not newest or seq < self._seqs.get(key, 0):
            return
        if rule.kind == "members" and not value:
            return  # an empty list of members is more likely a bad answer than the truth
        self._keep(key, rule, value, seq, sent[0])
        if rule.kind == "user leagues" and isinstance(value, list):
            self._keep_listed(value, seq, sent[0])
        self._sweep()
        while self._kept and (len(self._kept) > self._max_kept or self._bytes > self._max_bytes):
            self._drop(next(iter(self._kept)))

    def _keep(self, key: str, rule: Rule, value: Any, seq: int, started: float) -> None:
        until = started + seconds_for(rule, value)
        if self._clock() >= until:
            return
        text = json.dumps(value, separators=(",", ":"))  # ASCII: a character is a byte
        self._drop(key)
        self._seqs[key] = seq
        self._kept[key] = (until, text, len(text))
        self._bytes += len(text)

    def _keep_listed(self, leagues: list[Any], seq: int, started: float) -> None:
        """A user's league list holds each league whole: the ones that are playing need no
        call of their own when the person opens one, or their alerts read it."""
        for league in leagues:
            if not isinstance(league, dict) or league.get("status") != "in_season":
                continue
            key = f"/league/{league.get('league_id')}"
            rule = rule_for(key)
            if (
                rule is not None
                and all(league.get(part) for part in LEAGUE_PARTS)
                and key not in self._latest  # it is being read by itself right now
                and seq > self._seqs.get(key, 0)
            ):
                self._keep(key, rule, league, seq, started)

    def _drop(self, key: str) -> None:
        gone = self._kept.pop(key, None)
        if gone is not None:
            self._bytes -= gone[2]
            self._seqs.pop(key, None)

    def _sweep(self) -> None:
        """Forget answers past their time (at most once a second: it looks at all)."""
        now = self._clock()
        if now - self._swept < SWEEP_SECONDS:
            return
        self._swept = now
        for key in [k for k, kept in self._kept.items() if now >= kept[0]]:
            self._drop(key)

    @staticmethod
    def _count(table: dict[str, int], kind: str) -> None:
        table[kind] = table.get(kind, 0) + 1
