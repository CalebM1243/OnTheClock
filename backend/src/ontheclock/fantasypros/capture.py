"""One capture run: the calls to make, the guards, and the loop.

A run reads a *set* of calls (``draft``: projections, expert consensus rank and ADP;
``news``: all news and injury news), a few calls in all, well inside the free key's 100 a
day. It is run by hand (or by a task Caleb registers on a paid key); it is never
scheduled by default.

Guards, because a mistake here spends a quota or breaks a licence:

* the whole run is refused, before any call, if the day's quota would be passed
  (``max_calls_per_day`` counts every call started in the last 24 hours from the manifest;
  it can never be set above the key's 100);
* a call whose last copy is younger than its ``min_gap`` is skipped, so running the
  command twice costs nothing;
* one call a second at most (``pause`` seconds between calls, and before a run's first
  call until ``pause`` after the newest call in the manifest, so two runs cannot overlap);
* a call is counted (a ``started`` line) *before* it is sent, so a call that dies in
  flight or whose answer cannot be saved still uses quota in the count;
* a 401/403 or 429 stops the run at once (nothing more is sent), the exit code is 1;
* an answer that is not the expected shape is not saved (it is logged as failed, which
  still counts as quota);
* one lock, so two runs cannot overlap; a whole run has a deadline.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from ontheclock.fantasypros.client import AuthError, FantasyProsError, QuotaError
from ontheclock.fantasypros.store import FantasyProsStore, StoreError

DAILY_KEY_LIMIT = 100
DEFAULT_MAX_PER_DAY = 40
PAUSE_SECONDS = 1.2
"""At least this long between two calls, inside a run and across runs."""
RUN_DEADLINE_SECONDS = 300.0
POSITIONS = "QB:RB:WR:TE:K:DST"


class Reader(Protocol):
    async def get(self, path: str, params: dict[str, str]) -> Any: ...


@dataclass(frozen=True)
class Call:
    name: str
    path: str
    params: dict[str, str]
    list_key: str
    """The key of the answer that must hold a non-empty list."""
    min_gap: timedelta
    season: str


def calls_for(
    selection: str, season: str, scoring: str = "PPR", *, year: int | None = None
) -> list[Call]:
    """The calls of a set. ``selection`` is ``draft``, ``news`` or ``all``.

    Parameters follow FantasyPros' published v2 docs (a stored copy; the first real run
    on a key is what proves them: a shape that does not match is logged as failed)."""
    if selection not in ("draft", "news", "all"):
        raise ValueError(f"unknown set: {selection!r}")
    if len(season) != 4 or not season.isdecimal():
        raise ValueError(f"not a season: {season!r}")
    this_year = datetime.now(UTC).year if year is None else year
    if abs(int(season) - this_year) > 1:
        # Rankings and projections of older seasons are the archive the terms call
        # historical; a season far ahead has nothing to read.
        raise ValueError(f"season {season} is more than a year from {this_year}")
    if scoring not in ("STD", "PPR", "HALF"):
        raise ValueError(f"not a scoring: {scoring!r}")
    six_hours = timedelta(hours=6)
    quarter = timedelta(minutes=15)
    draft = [
        Call(
            "projections",
            f"json/nfl/{season}/projections",
            {"week": "0", "positions": POSITIONS, "scoring": scoring},
            "players",
            six_hours,
            season,
        ),
        Call(
            "ecr",
            f"json/nfl/{season}/consensus-rankings",
            {"position": "ALL", "scoring": scoring, "week": "0"},
            "players",
            six_hours,
            season,
        ),
        Call(
            "adp",
            f"json/nfl/{season}/consensus-rankings",
            {"position": "ALL", "scoring": scoring, "type": "ADP", "week": "0"},
            "players",
            six_hours,
            season,
        ),
    ]
    news = [
        Call("news", "json/nfl/news", {"limit": "100"}, "items", quarter, season),
        Call(
            "news-injury",
            "json/nfl/news",
            {"limit": "100", "category": "injury"},
            "items",
            quarter,
            season,
        ),
    ]
    return {"draft": draft, "news": news, "all": draft + news}[selection]


@dataclass(frozen=True)
class Outcome:
    name: str
    status: str  # saved | unchanged | failed | too soon | not sent
    detail: str = ""
    stop: bool = False
    """The run must send nothing more (the key was refused or a limit was hit)."""

    def line(self) -> str:
        return f"{self.name}: {self.status}" + (f" ({self.detail})" if self.detail else "")


def check_shape(call: Call, body: Any) -> None:
    if not isinstance(body, dict):
        raise FantasyProsError(f"expected an object, got {type(body).__name__}")
    items = body.get(call.list_key)
    if not isinstance(items, list) or not items:
        raise FantasyProsError(f"no {call.list_key} in the answer")
    if not all(isinstance(i, dict) for i in items):
        raise FantasyProsError(f"{call.list_key} is not a list of objects")


async def run_capture(
    reader: Reader,
    store: FantasyProsStore,
    calls: list[Call],
    now: datetime,
    *,
    max_calls_per_day: int = DEFAULT_MAX_PER_DAY,
    pause: float = PAUSE_SECONDS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    deadline: float = RUN_DEADLINE_SECONDS,
    clock: Callable[[], datetime] | None = None,
) -> list[Outcome]:
    """Make each call that is due, within the guards. ``now`` is the run's start; ``clock``
    (default: the real clock) stamps each copy."""
    if not 1 <= max_calls_per_day <= DAILY_KEY_LIMIT:
        raise ValueError(f"max calls per day must be 1 to {DAILY_KEY_LIMIT}")
    if now.tzinfo is None:
        raise ValueError("times must carry a time zone")
    stamp = clock or (lambda: datetime.now(UTC))
    outcomes: list[Outcome] = []
    with store.locked():
        due = []
        for call in calls:
            last = store.last_sent(call.name, call.season)
            if last is not None and now - last.taken_at < call.min_gap:
                outcomes.append(Outcome(call.name, "too soon", f"last {last.taken_at:%H:%M} UTC"))
            else:
                due.append(call)
        used = store.calls_in_last_day(now)
        if used + len(due) > max_calls_per_day:
            raise StoreError(
                f"{used} calls in the last 24 hours and {len(due)} due: over the "
                f"{max_calls_per_day} a day this run is allowed (the free key's limit is 100)"
            )
        inflight: list[Call] = []
        try:
            async with asyncio.timeout(deadline):
                if due:
                    await _wait_for_gap(store, stamp, pause, sleep)
                stopped = False
                for index, call in enumerate(due):
                    if stopped:
                        outcomes.append(Outcome(call.name, "not sent", "run stopped"))
                        continue
                    if index:
                        await sleep(pause)
                    inflight[:] = [call]
                    outcomes.append(await _one(reader, store, call, stamp))
                    inflight.clear()
                    stopped = outcomes[-1].stop
        except TimeoutError:
            for call in inflight:  # started, so counted; the answer never came
                note = "run deadline (the call may have been sent)"
                with contextlib.suppress(StoreError, OSError):
                    store.record_failure(call.name, call.season, note, stamp())
                outcomes.append(Outcome(call.name, "failed", note))
            done = {o.name for o in outcomes}
            outcomes += [
                Outcome(c.name, "not sent", "run deadline") for c in due if c.name not in done
            ]
    return outcomes


async def _wait_for_gap(
    store: FantasyProsStore,
    stamp: Callable[[], datetime],
    pause: float,
    sleep: Callable[[float], Awaitable[None]],
) -> None:
    """Hold the first call of a run until ``pause`` after the newest call of any run."""
    last = store.last_call_at()
    if last is None:
        return
    wait = (last + timedelta(seconds=pause) - stamp()).total_seconds()
    if wait > 0:
        await sleep(wait)


async def _one(
    reader: Reader,
    store: FantasyProsStore,
    call: Call,
    stamp: Callable[[], datetime],
) -> Outcome:
    taken = stamp()
    store.record_started(call.name, call.season, taken)  # counted before it is sent
    try:
        body = await reader.get(call.path, call.params)
        check_shape(call, body)
        entry = store.record_answer(call.name, call.season, call.params, body, taken)
    except (AuthError, QuotaError) as exc:
        _log_failure(store, call, str(exc), taken)
        return Outcome(call.name, "failed", str(exc), stop=True)
    except (FantasyProsError, StoreError, OSError) as exc:
        note = str(exc) if isinstance(exc, FantasyProsError | StoreError) else type(exc).__name__
        _log_failure(store, call, note, taken)
        return Outcome(call.name, "failed", note)
    return Outcome(call.name, entry.status, f"{entry.count} rows, {entry.file}")


def _log_failure(store: FantasyProsStore, call: Call, note: str, taken: datetime) -> None:
    """Best effort: the call is already counted by its started line."""
    with contextlib.suppress(StoreError, OSError):
        store.record_failure(call.name, call.season, note, taken)
