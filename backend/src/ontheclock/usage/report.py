"""The numbers of the usage page (#1158), worked out from the kept rows. Totals only.

A period is the last N days, today included; "before" is the N days before it, and is
``None`` until counting has been running since that period's first day.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from ontheclock.usage.features import COUNTED, PLATFORMS, Feature, name_of
from ontheclock.usage.store import ACTIVE, ACTIVE_7, ACTIVE_30, TRY_STEPS, Kept

PERIODS = (7, 30, 90, 365)
DEFAULT_PERIOD = 30
TRY_PERIODS = (7, 30)
DAILY_UP_TO = 30
"""Longer periods get one bar a week."""
LOOK_BACK = 30
"""The "what people used" count, whatever period is chosen."""
NEWCOMER_AGE = (8, 35)
"""Accounts made this many days ago (both ends) are newcomers."""
REFUSALS = ("full", "full_today", "not_invited")
SHOWN = tuple(
    feature
    for feature in Feature
    if feature is Feature.CLAUDE_CONNECTOR or any(feature & used for used in COUNTED.values())
)
"""The parts with something that can mark them."""


@dataclass(frozen=True)
class Now:
    """A number and the same length of time just before (``None``: not known yet)."""

    now: int
    before: int | None


@dataclass(frozen=True)
class Bar:
    first: date
    last: date
    value: int
    so_far: bool
    """Holds today, which isn't over."""


@dataclass(frozen=True)
class Part:
    feature: Feature
    people: int
    """Different people in the last :data:`LOOK_BACK` days."""
    average: float
    average_before: float | None


@dataclass(frozen=True)
class UsageNumbers:
    days: int
    new_7: Now
    active_7: Now
    active_30: Now
    newcomers: int
    newcomers_still: int
    new_bars: list[Bar]
    active_bars: list[Bar]
    weekly: bool
    parts: list[Part]
    platforms: dict[str, int]
    sources: list[tuple[str, int]]
    refused: dict[str, int]
    tries: dict[int, list[int]]
    """Days of a period -> the count of each of :data:`TRY_STEPS`."""
    broke: list[tuple[str, str, str, str, str, int]] = field(default_factory=list)
    """Pages that broke in the last 7 days: page, type, place, build, device, times."""
    shared: list[tuple[str, int, int, int]] = field(default_factory=list)
    """Per kind of card in the last 30 days: shared, copied, saved."""


def _tries(kept: Kept, today: date) -> dict[int, list[int]]:
    found = {days: [0] * len(TRY_STEPS) for days in TRY_PERIODS}
    for text, step, times in kept.tries:
        age = (today - date.fromisoformat(text)).days
        for days, counts in found.items():
            if 0 <= age < days and step in TRY_STEPS:
                counts[TRY_STEPS.index(step)] += times
    return found


def _span(last: date, length: int) -> list[date]:
    return [last - timedelta(days=n) for n in range(length - 1, -1, -1)]


class _Rows:
    def __init__(self, kept: Kept, today: date) -> None:
        self.today = today
        self.marks: dict[date, dict[int, int]] = {}
        for day, who, bits in kept.marks:
            self.marks.setdefault(date.fromisoformat(day), {})[who] = bits
        self.totals: dict[tuple[date, str], int] = {
            (date.fromisoformat(day), name): people for day, name, people in kept.totals
        }
        self.signups = [(date.fromisoformat(d), source, n) for d, source, n in kept.signups]
        self.refused = [(date.fromisoformat(d), reason, n) for d, reason, n in kept.refused]
        known = [day for day, _ in self.totals] + list(self.marks)
        known += [when for when, _, _ in self.signups] + [when for when, _, _ in self.refused]
        self.first = min(known, default=today)
        self.made = Counter[date]()
        for when, _, n in self.signups:
            self.made[when] += n

    def since(self, days: Sequence[date]) -> dict[int, int]:
        """account -> the parts used on any of these days."""
        found: dict[int, int] = {}
        for day in days:
            for who, bits in self.marks.get(day, {}).items():
                found[who] = found.get(who, 0) | bits
        return found

    def new(self, last: date, length: int) -> int:
        return sum(self.made[day] for day in _span(last, length))

    def counted_since(self, start: date) -> bool:
        return self.first <= start

    def window(self, length: int, name: str) -> Now:
        """People active in the last ``length`` days, and in the ``length`` before."""
        start_before = self.today - timedelta(days=2 * length - 1)
        before = None
        if self.counted_since(start_before):
            before = self.totals.get((self.today - timedelta(days=length), name), 0)
        return Now(len(self.since(_span(self.today, length))), before)

    def average(self, last: date, length: int, name: str) -> float:
        """People on an average day of the period, over the days counted so far."""
        days = [day for day in _span(last, length) if day >= self.first]
        if not days:
            return 0.0
        return sum(self.totals.get((day, name), 0) for day in days) / len(days)


def _buckets(today: date, days: int, first: date) -> list[list[date]]:
    """The bars' days, oldest first: single days, or weeks ending today. Bars from before
    counting began are left out."""
    size = 1 if days <= DAILY_UP_TO else 7
    count = -(-days // size)
    found = [_span(today - timedelta(days=size * n), size) for n in range(count - 1, -1, -1)]
    return [bucket for bucket in found if bucket[-1] >= first] or [found[-1]]


def _broke(kept: Kept, today: date) -> list[tuple[str, str, str, str, str, int]]:
    first = (today - timedelta(days=6)).isoformat()
    found: Counter[tuple[str, str, str, str, str]] = Counter()
    for day, page, kind, place, build, device, times in kept.broke:
        if day >= first:
            found[(page, kind, place, build, device)] += times
    return [(*key, times) for key, times in found.most_common()]


def _shared(kept: Kept, today: date) -> list[tuple[str, int, int, int]]:
    first = (today - timedelta(days=29)).isoformat()
    found: dict[str, Counter[str]] = {}
    for day, card, how, times in kept.shares:
        if day >= first:
            found.setdefault(card, Counter())[how] += times
    return [(card, n["share"], n["copy"], n["save"]) for card, n in sorted(found.items())]


def build(
    kept: Kept,
    created: Mapping[int, date],
    today: date,
    days: int,
) -> UsageNumbers:
    """``created``: each account (not the operator's) -> the day it was made."""
    rows = _Rows(kept, today)
    week = _span(today, 7)
    active_lately = rows.since(week)
    newcomers = [
        who
        for who, day in created.items()
        if NEWCOMER_AGE[0] <= (today - day).days <= NEWCOMER_AGE[1]
    ]

    buckets = _buckets(today, days, rows.first)
    new_bars = [Bar(b[0], b[-1], sum(rows.made[day] for day in b), today in b) for b in buckets]
    weekly = days > DAILY_UP_TO

    def active(bucket: list[date]) -> int:
        if today in bucket:
            return len(rows.since(bucket))
        return rows.totals.get((bucket[-1], ACTIVE_7 if weekly else ACTIVE), 0)

    active_bars = [Bar(b[0], b[-1], active(b), today in b) for b in buckets]

    length = days if days > 7 else 7
    before_known = rows.counted_since(today - timedelta(days=2 * length - 1))
    used = rows.since(_span(today, LOOK_BACK))
    parts = [
        Part(
            feature,
            sum(1 for bits in used.values() if bits & feature),
            rows.average(today, length, name_of(feature)),
            rows.average(today - timedelta(days=length), length, name_of(feature))
            if before_known
            else None,
        )
        for feature in SHOWN
    ]
    parts.sort(key=lambda part: -part.people)  # stable: ties keep the list's order

    chosen = set(_span(today, days))
    sources: Counter[str] = Counter()
    for day, source, n in rows.signups:
        if day in chosen:
            sources[source] += n
    refused = {reason: 0 for reason in REFUSALS}
    for day, reason, n in rows.refused:
        if day in chosen and reason in refused:
            refused[reason] += n

    new_before = (
        rows.new(today - timedelta(days=7), 7)
        if rows.counted_since(today - timedelta(days=13))
        else None
    )
    return UsageNumbers(
        days=days,
        broke=_broke(kept, today),
        shared=_shared(kept, today),
        new_7=Now(rows.new(today, 7), new_before),
        active_7=rows.window(7, ACTIVE_7),
        active_30=rows.window(30, ACTIVE_30),
        newcomers=len(newcomers),
        newcomers_still=sum(1 for who in newcomers if who in active_lately),
        new_bars=new_bars,
        active_bars=active_bars,
        weekly=weekly,
        parts=parts,
        platforms={
            name: sum(1 for bits in used.values() if bits & flag)
            for name, flag in PLATFORMS.items()
        },
        sources=sources.most_common(),
        refused=refused,
        tries=_tries(kept, today),
    )
