"""One team's season run by a version of the waiver helper while every real move of the
league happens at the minute it went through.

Wednesday noon: the free players are those no team held just before this week's run,
and every real claim competes. Sunday noon: those free at that minute, not on waivers
and not yet kicked off. A starter is locked once his game has started. The lineup of
both sides, ours and nobody's moves alike, is set by Sleeper's number at kickoff."""

from __future__ import annotations

import bisect
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache

from ontheclock.backtest.in_season.version.tables import EASTERN, NEVER, Table, minutes
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.inseason.seasons import (
    LeagueSeason,
    Transaction,
    TransactionStatus,
    TransactionType,
)
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Outlook
from ontheclock.waivers.matchup import Candidate, Game, WeekLines, picks
from ontheclock.waivers.replay import Claim, ReplayLeague, SeatView
from ontheclock.waivers.reports import SeasonReports, Status

LOOKS = ("wed", "sun")
PLACED = 1e6
"""A started player's worth, so the lineup keeps him."""
_WAIVABLE = frozenset(Position(p) for p in ("QB", "RB", "WR", "TE", "K", "DEF"))


# ------------------------------------------------------------------ the lineup


@cache
def _fits(seats: tuple[RosterSlot, ...], counts: tuple[tuple[Position, int], ...]) -> bool:
    """Can players of these positions all start at once?"""
    need = [p for p, n in counts for _ in range(n)]
    owner: list[int | None] = [None] * len(seats)

    def place(k: int, seen: set[int]) -> bool:
        for j, seat in enumerate(seats):
            if need[k] in seat.eligible and j not in seen:
                seen.add(j)
                held = owner[j]
                if held is None or place(held, seen):
                    owner[j] = k
                    return True
        return False

    return len(need) <= len(seats) and all(place(k, set()) for k in range(len(need)))


def pick(seats: Sequence[RosterSlot], items: Iterable[tuple[float, str, Position]]) -> set[str]:
    """The best lineup of ``(worth, player, position)``: best first, each kept while
    the kept set still fits the seats. Worth of 0 or less never starts."""
    held: dict[Position, int] = {}
    out: set[str] = set()
    shape = tuple(seats)
    for worth, player, position in sorted(items, key=lambda t: (-t[0], t[1])):
        if worth <= 0 or len(out) == len(shape):
            break
        more = held | {position: held.get(position, 0) + 1}
        if _fits(shape, tuple(sorted(more.items(), key=lambda x: x[0].value))):
            held = more
            out.add(player)
    return out


# ------------------------------------------------------------------ the league


class World:
    """Who holds whom minute by minute in the real league, and its real claims."""

    def __init__(self, season: LeagueSeason, table: Table) -> None:
        owner: dict[str, int] = {}
        assert season.draft is not None  # noqa: S101 - checked before
        for p in season.draft.picks:
            if p.roster_id is not None:
                owner[p.player_id] = p.roster_id
        self.claims: defaultdict[str, list[tuple[int, int, int, bool]]] = defaultdict(list)
        """player -> ``(minute, team, bid, won)``"""
        self.clear = int(season.settings.get("waiver_clear_days") or 0) * 1440
        done, hours, late = self._read(season)
        done.sort(key=lambda e: e[0])
        self.hour = hours.most_common(1)[0][0] if hours else 3
        """The hour Eastern most claims go through."""
        self.claims_only = late[TransactionType.WAIVER] >= 5 and late[
            TransactionType.FREE_AGENT
        ] < 0.1 * sum(late.values())
        """A late pickup in this league is a claim too."""
        self.history: dict[str, tuple[list[int], list[int | None]]] = {
            p: ([-1], [t]) for p, t in owner.items()
        }
        self.drops: defaultdict[str, list[int]] = defaultdict(list)
        for minute, move in done:
            for player in move.drops:
                if player not in move.adds:
                    self._record(player, minute, None)
                    self.drops[player].append(minute)
            for player, team in move.adds.items():
                self._record(player, minute, team)
        for found in self.claims.values():
            found.sort()
        self._at: dict[int, dict[str, int]] = {}
        self._waiting: dict[int, set[str]] = {}

    def _read(
        self, season: LeagueSeason
    ) -> tuple[list[tuple[int, Transaction]], Counter[int], Counter[TransactionType]]:
        """Note each claim once. Returns the moves that went through, the hours claims ran
        at, and the moves made from Thursday morning on."""
        seen: set[tuple[object, ...]] = set()
        done: list[tuple[int, Transaction]] = []
        hours: Counter[int] = Counter()
        late: Counter[TransactionType] = Counter()
        for week in season.weeks:
            for move in week.transactions:
                minute = move.processed_min
                if not minute:
                    continue
                key = (
                    minute, move.type, tuple(sorted(move.adds.items())),
                    tuple(sorted(move.drops.items())), move.status, move.roster_ids,
                )  # fmt: skip
                if key in seen:
                    continue
                seen.add(key)
                complete = move.status is TransactionStatus.COMPLETE
                if move.type is TransactionType.WAIVER:
                    for player, team in move.adds.items():
                        self.claims[player].append((minute, team, move.bid or 0, complete))
                    hours[datetime.fromtimestamp(minute * 60, EASTERN).hour] += 1
                if complete:
                    done.append((minute, move))
                if move.adds and complete and move.type is not TransactionType.TRADE:
                    at = datetime.fromtimestamp(minute * 60, EASTERN)
                    if (at.weekday(), at.hour) >= (3, 6):  # Thursday 6 AM on
                        late[move.type] += 1
        return done, hours, late

    def _record(self, player: str, minute: int, team: int | None) -> None:
        times, owners = self.history.setdefault(player, ([-1], [None]))
        times.append(minute)
        owners.append(team)

    def at(self, minute: int) -> dict[str, int]:
        """Who holds whom at ``minute`` (moves before it)."""
        if (found := self._at.get(minute)) is None:
            found = self._at[minute] = {
                p: x
                for p, (times, owners) in self.history.items()
                if (x := owners[bisect.bisect_left(times, minute) - 1]) is not None
            }
        return found

    def waiting(self, minute: int) -> set[str]:
        """Dropped too recently to be added at once."""
        if (found := self._waiting.get(minute)) is None:
            found = self._waiting[minute] = (
                {
                    p
                    for p, times in self.drops.items()
                    if any(minute - self.clear < x < minute for x in times)
                }
                if self.clear
                else set()
            )
        return found

    def bids(
        self, player: str, start: int, end: int, seat: int
    ) -> list[tuple[int, int, int, bool]]:
        """Other teams' claims on him from ``start`` up to ``end``."""
        return [c for c in self.claims.get(player, ()) if start <= c[0] < end and c[1] != seat]


# ------------------------------------------------------------------ one season


@dataclass(frozen=True)
class Version:
    """A version of the advice: when it looks, how, and what it reads at each look."""

    name: str
    helper: Helper
    wed: Outlook | None
    """``None``: it never looks."""
    sun: Outlook | None = None
    """``None``: no Sunday look."""


class Seat:
    def __init__(
        self,
        table: Table,
        world: World,
        league: ReplayLeague,
        seat: int,
        weeks: tuple[int, ...],
        *,
        reports: SeasonReports,
        lines: Mapping[tuple[int, str], Mapping[str, Game]],
        number: Mapping[int, Mapping[str, float]],
    ) -> None:
        self.table, self.world, self.league, self.seat = table, world, league, seat
        self.weeks, self.reports, self.lines, self.number = weeks, reports, lines, number
        self.positions = league.stats.positions
        self.pool = frozenset(p for p, q in self.positions.items() if q in _WAIVABLE)
        self.seats = league.seats
        self.ir = int(league.season.settings.get("reserve_slots") or 0)
        self.budget = league.season.faab_budget
        self.defenses = sum(x is RosterSlot.DEF for x in self.seats)
        self.start = {w: table.moments[w - 1].last + 240 if w > 1 else 0 for w in weeks}
        self._free: dict[tuple[int, str], tuple[frozenset[str], dict[str, int]]] = {}

    def cap(self, roster: Iterable[str], week: int) -> int:
        spare = (
            sum(self.reports.roster(p, week) is Status.RESERVE for p in roster) if week >= 1 else 0
        )
        return self.league.roster_cap + min(self.ir, spare)

    def free(self, week: int, look: str) -> tuple[frozenset[str], dict[str, int]]:
        """Open to us at this look (before our own roster is taken out), and the best
        bid competing for each."""
        if (found := self._free.get((week, look))) is None:
            found = self._free[week, look] = (
                self._wednesday(week) if look == "wed" else self._sunday(week)
            )
        return found

    def _wednesday(self, week: int) -> tuple[frozenset[str], dict[str, int]]:
        world, start, minute = self.world, self.start[week], self.table.moments[week].wed
        before, now = world.at(start), world.at(minute)
        free, rivals = set(), {}
        for player in self.pool:
            if player in before:
                continue
            holder = now.get(player)
            claims = world.bids(player, start, minute, self.seat)
            if holder is not None and holder != self.seat and not any(c[3] for c in claims):
                continue  # a rival took him as a free agent or by trade first
            free.add(player)
            if claims:
                rivals[player] = max(c[2] for c in claims)
        return frozenset(free), rivals

    def _sunday(self, week: int) -> tuple[frozenset[str], dict[str, int]]:
        world, start, minute = self.world, self.start[week], self.table.moments[week].sun
        before, now, waiting = world.at(start), world.at(minute), world.waiting(minute)
        at = datetime.fromtimestamp(minute * 60, EASTERN)
        run = at.replace(hour=world.hour, minute=0)
        run = run if run > at else run + timedelta(days=1)
        next_run = minutes(run.astimezone(UTC))
        kickoffs = self.table.kickoffs[week - 1]
        free, rivals = set(), {}
        for player in self.pool:
            latest = next_run if world.claims_only else minute
            if player in waiting or kickoffs.get(player, NEVER) <= latest:
                continue
            holder = now.get(player)
            if holder is not None and not (
                holder == self.seat
                and before.get(player) is None
                and not world.bids(player, start, minute, self.seat)
            ):
                continue
            free.add(player)
            if world.claims_only and (
                claims := world.bids(player, minute, next_run + 60, self.seat)
            ):
                rivals[player] = max(c[2] for c in claims)
        return frozenset(free), rivals

    def _view(
        self,
        week: int,
        look: str,
        roster: set[str],
        free: frozenset[str],
        knowledge: Outlook,
        budget: int | None,
        locked: Mapping[str, RosterSlot],
    ) -> SeatView:
        return SeatView(
            week,
            tuple(x for x in self.weeks if x >= week),
            frozenset(roster),
            frozenset(free),
            budget,
            self.cap(roster, week - 1 if look == "wed" else week),
            self.seats,
            self.positions,
            knowledge,
            self.budget,
            (),
            dict(locked),
        )

    def _stream(
        self, week: int, look: str, roster: set[str], free: set[str], minute: int
    ) -> list[Claim]:
        """The defense pick by betting lines, on the lines as they stood."""
        games = self.lines.get((week, look))
        if not games or not self.defenses:
            return []
        now = datetime.fromtimestamp(minute * 60, UTC)
        kickoffs = self.table.kickoffs[week - 1]

        def candidates(players: set[str]) -> list[Candidate]:
            return [
                Candidate(p, self.league.stats.team_before(p, week))
                for p in sorted(players)
                if self.positions.get(p) is Position.DEF
                and (look == "wed" or kickoffs.get(p, NEVER) > minute)
            ]

        found = picks(
            WeekLines(games, now), self.defenses, candidates(roster), candidates(free), now
        )
        return [Claim(q.add, q.drop, 0, q.add_points - q.current_points) for q in found]

    def _number(self, player: str, week: int, minute: int) -> float:
        """What the lineup reads at ``minute``: Sleeper's number, and for a player it
        shows none for who may yet play, his last one."""
        value = self.number[week].get(player, 0.0)
        i = self.table.index.get(player)
        if (
            value <= 0
            and self.table.kickoffs[week - 1].get(player, NEVER) > minute
            and i is not None
            and not self.table.known_out[week - 1, i]
        ):
            value = next(
                (x for w in range(week - 1, 0, -1) if (x := self.number[w].get(player, 0.0)) > 0),
                0.0,
            )
        return value

    def _kick_off(
        self, week: int, roster: set[str], minute: int, placed: set[str], gone: set[str]
    ) -> None:
        """Set the players of the games starting at ``minute``."""
        open_ = (set(roster) | placed) - gone
        chosen = pick(
            self.seats,
            (
                (
                    PLACED if p in placed else self._number(p, week, minute),
                    p,
                    self.positions[p],
                )
                for p in open_
                if p in self.positions
            ),
        )
        kickoffs = self.table.kickoffs[week - 1]
        now = {p for p in set(roster) | placed if kickoffs.get(p, NEVER) == minute}
        placed |= chosen & now
        gone |= now - chosen

    def _locked(self, placed: set[str]) -> dict[str, RosterSlot]:
        """A seat for each started player, the tightest first."""
        out: dict[str, RosterSlot] = {}
        left = list(self.seats)
        order = sorted(
            placed, key=lambda p: (sum(self.positions[p] in x.eligible for x in left), p)
        )
        for player in order:
            fitting = [x for x in left if self.positions[player] in x.eligible]
            if fitting:
                slot = min(fitting, key=lambda x: len(x.eligible))
                out[player] = slot
                left.remove(slot)
        return out

    def lineup(self, week: int, roster: set[str]) -> set[str]:
        """Who the lineup rule starts from ``roster``, game by game."""
        placed: set[str] = set()
        gone: set[str] = set()
        kickoffs = self.table.kickoffs[week - 1]
        for minute in sorted({k for p in roster if (k := kickoffs.get(p, NEVER)) < NEVER}):
            self._kick_off(week, roster, minute, placed, gone)
        return placed

    def play(
        self, version: Version, moved: Callable[[str], None] | None = None
    ) -> dict[int, set[str]]:
        """The starters of each week. ``moved`` hears the look of every move made."""
        roster = {p for p in self.league.initial[self.seat] if p in self.positions}
        spent = 0
        started: dict[int, set[str]] = {}
        looks = [x for x, k in (("wed", version.wed), ("sun", version.sun)) if k is not None]
        for week in self.weeks:
            placed: set[str] = set()
            gone: set[str] = set()
            dropped: set[str] = set()
            moments = self.table.moments[week]
            kickoffs = self.table.kickoffs[week - 1]
            events: list[tuple[int, int, str]] = sorted(
                [(moments.wed if x == "wed" else moments.sun, 0, x) for x in looks]
                + [(k, 1, "") for k in set(self.table.games[week - 1].values())]
            )
            for minute, is_game, look in events:
                if is_game:
                    if any(kickoffs.get(p, NEVER) == minute for p in roster):
                        self._kick_off(week, roster, minute, placed, gone)
                    continue
                knowledge = version.wed if look == "wed" else version.sun
                assert knowledge is not None  # noqa: S101 - `looks` holds only these
                free, rivals = self.free(week, look)
                free = free - roster - dropped
                locked = self._locked(placed) if placed else {}
                budget = None if self.budget is None else max(0, self.budget - spent)
                while len(roster) > self.cap(roster, week - 1 if look == "wed" else week):
                    view = self._view(week, look, roster, free, knowledge, budget, locked)
                    cheapest = version.helper.cheapest_drop(view, roster)
                    if cheapest is None:
                        break
                    roster.discard(cheapest)
                view = self._view(week, look, roster, free, knowledge, budget, locked)
                claims = list(version.helper.claims(view))
                after = set(roster)
                for c in claims:
                    after.add(c.add)
                    after.discard(c.drop or "")
                claims += self._stream(
                    week, look, after - gone, set(free - after - {c.drop for c in claims}), minute
                )
                for c in claims:
                    if (
                        c.add in roster
                        or c.add not in free
                        or (c.drop is not None and (c.drop not in roster or c.drop in placed))
                        or (c.drop is None and len(roster) >= view.roster_cap)
                    ):
                        continue
                    bid = c.bid if look == "wed" or self.world.claims_only else 0
                    if self.budget is not None and bid > self.budget - spent:
                        continue
                    if c.add in rivals and (self.budget is None or bid <= rivals[c.add]):
                        continue  # lost the claim
                    if self.budget is not None:
                        spent += bid
                    roster.add(c.add)
                    if moved is not None:
                        moved(look)
                    if c.drop:
                        roster.discard(c.drop)
                        dropped.add(c.drop)
            started[week] = placed
        return started
