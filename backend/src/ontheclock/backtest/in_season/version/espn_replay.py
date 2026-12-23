"""The replay of #795's ESPN waiver package: one team's season on ESPN's stock rules,
played by two versions of the advice (today's, and the package) and by the manager's own
moves, in leagues that were really played on Sleeper.

It builds on question 7's replay (:mod:`~ontheclock.backtest.in_season.version.replay`)
and changes four things the research behind #795 changed too (issue #795, "Reference"):

* **ESPN's rules.** One-day waivers (a dropped player waits for the first run, 4 AM
  Eastern, 24 hours after the drop), no claim-by-claim bidding, and a player whose game
  has started can't be dropped, by the helper or by the defense stream.
* **Who wins a contested claim.** A rival who claimed the same player wins if he stands
  below us in the table (worse record first, points as the tie-break). After one claim of
  ours went through in a week we are last in line for the rest of it.
* **The managers' own moves are not ours to take back (rules A, B and C).** A: his
  completed trades happen on our side too, at their minute, if we still hold everyone he
  gave. B: a player he picked up in an earlier week may still be in the pool, unless a
  rival claimed him too or, week by week, leagues of the same kind would have taken him.
  C: a player he added between the Wednesday and the Sunday look is taken off our Sunday
  pool with the chance that leagues of the same kind added him in those days. The chances
  of B and C see later adds, so they shape the pool only and never reach the advice.
* **The package's advice** (:class:`EspnHelper`): backup claims, and a drop price.

Where this and the research code differ, the research code is right; the quirks that were
copied on purpose are named where they are.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from ontheclock.adapters.espn.mapping import map_scoring
from ontheclock.backtest.in_season.version.replay import Seat, Version, World
from ontheclock.backtest.in_season.version.tables import EASTERN, NEVER, WEEKS, Table, minutes
from ontheclock.inseason.seasons import LeagueSeason, Transaction, TransactionType
from ontheclock.sanity.espn_scoring import standard_mock_items
from ontheclock.waivers.helper import TIE, Helper, _Hold, _Worth
from ontheclock.waivers.replay import Claim, ReplayLeague, SeatView
from ontheclock.waivers.rules import droppable
from ontheclock.waivers.strategies import top_free

ESPN_SLOTS = ("QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF", *("BN",) * 7, "IR")
"""ESPN's stock lineup: seven bench spots and one IR spot."""
ESPN_TEAMS = (10, 12)
ESPN_ROUNDS = (13, 17)
CLAIM_HOUR = 4
"""ESPN's daily waiver run, Eastern time."""
BACKUP_ROUNDS = 6
"""A look asks again after lost claims at most this many times."""
BUSY_SIZES = (150, 170)
"""Draft sizes (picks) that split leagues into three kinds for rules B and C."""
MIN_KIND = 15
"""Fewest leagues of a kind a week's chance is read from; below it all kinds count."""


def espn_scoring() -> dict[str, float]:
    """ESPN's standard scoring, in Sleeper's stat keys."""
    return dict(map_scoring(standard_mock_items())[0].raw)


def fits(league: LeagueSeason) -> bool:
    """A league ESPN's stock rules can be played on: one quarterback and no superflex, 10
    or 12 teams and 13 to 17 draft rounds."""
    draft = league.draft
    if draft is None or not draft.picks:
        return False
    teams = len({p.roster_id for p in draft.picks})
    slots = league.roster_positions
    return (
        "SUPER_FLEX" not in slots
        and slots.count("QB") == 1
        and teams in ESPN_TEAMS
        and ESPN_ROUNDS[0] <= len(draft.picks) / teams <= ESPN_ROUNDS[1]
    )


def as_espn(league: LeagueSeason) -> LeagueSeason:
    """The same league, played with ESPN's standard scoring and lineup, one IR spot, no
    bids and one-day waivers."""
    settings = {
        **league.settings,
        "reserve_slots": 1.0,
        "waiver_type": 0.0,
        "waiver_clear_days": 1.0,
        "waiver_budget": 0.0,
    }
    return league.model_copy(
        update={
            "roster_positions": ESPN_SLOTS,
            "scoring": espn_scoring(),
            "settings": settings,
        }
    )


def has_kicker_and_defense(league: LeagueSeason) -> bool:
    return "K" in league.roster_positions and "DEF" in league.roster_positions


# ------------------------------------------------------------------ the crowd


def kind_of(picks: int) -> int:
    """Leagues by draft size: under 150 picks, 150 to 169, 170 or more."""
    return 0 if picks < BUSY_SIZES[0] else 1 if picks < BUSY_SIZES[1] else 2


class Crowd:
    """What the other leagues of the season did, counted inside the run from their rows
    (:func:`count_league`): the share of leagues that roster a player when a week opens, and
    the chance that a player free at a moment was added by another.

    ``rows`` are the saved counts; ``universe`` every player the dummy deals the shares
    among. Nothing here is read before the run."""

    def __init__(
        self,
        rows: Iterable[Mapping[str, Any]] | Callable[[], Iterable[Mapping[str, Any]]],
        universe: Sequence[str] = (),
    ) -> None:
        """``rows``: the counts, or a function giving them again (read twice, one league at
        a time, so that a season's worth need not sit in memory at once)."""
        again = rows if callable(rows) else (lambda: rows)
        busy_at = _median([r["moves"] for r in again()])
        self.leagues: Counter[int] = Counter()
        self.held: Counter[tuple[int, str]] = Counter()
        self.kinds: Counter[tuple[int, int]] = Counter()
        self.kind_held: Counter[tuple[int, int, str]] = Counter()
        self.kind_added: Counter[tuple[int, int, str]] = Counter()
        self.wed_kinds: Counter[tuple[int, int]] = Counter()
        self.wed_held: Counter[tuple[int, int, str]] = Counter()
        self.wed_added: Counter[tuple[int, int, str]] = Counter()
        for row in again():
            busy = row["moves"] >= busy_at
            kind = kind_of(row["picks"])
            for i in range(row["weeks"]):
                week = i + 1
                self.leagues[week] += 1
                self.held.update((week, p) for p in row["start"][i])
                if not busy:
                    continue
                self.kinds[kind, week] += 1
                self.kind_held.update((kind, week, p) for p in row["start"][i])
                self.kind_added.update((kind, week, p) for p in row["added"][i])
                self.wed_kinds[kind, week] += 1
                self.wed_held.update((kind, week, p) for p in row["wed"][i])
                self.wed_added.update((kind, week, p) for p in row["wed_added"][i])
        self.universe = tuple(sorted(universe))
        self._dealt: dict[int, dict[str, float]] = {}

    def share(self, week: int, player: str) -> float:
        """The share of the season's leagues that rostered him when the week opened."""
        return self.held[week, player] / max(1, self.leagues[week])

    def back(self, picks: int, week: int, player: str) -> float:
        """Rule B's chance that a player free at the start of ``week`` was added in it, by
        busy leagues of the same kind."""
        return _chance(kind_of(picks), week, player, self.kinds, self.kind_held, self.kind_added)

    def wed_to_sun(self, picks: int, week: int, player: str) -> float:
        """Rule C's chance that a player free on Wednesday noon was added by Sunday noon."""
        return _chance(kind_of(picks), week, player, self.wed_kinds, self.wed_held, self.wed_added)

    def dealt(self, week: int, player: str) -> float:
        """The dummy's share: someone else's, dealt by a fixed shuffle among the season's
        players for this week."""
        if (found := self._dealt.get(week)) is None:
            order = sorted(
                self.universe,
                key=lambda p: hashlib.sha256(f"dummy|{week}|{p}".encode()).hexdigest(),
            )
            shares = [self.share(week, p) for p in self.universe]
            found = self._dealt[week] = dict(zip(order, shares, strict=True))
        return found.get(player, 0.0)


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def _chance(
    kind: int,
    week: int,
    player: str,
    leagues: Mapping[tuple[int, int], int],
    held: Mapping[tuple[int, int, str], int],
    added: Mapping[tuple[int, int, str], int],
) -> float:
    kinds = (kind,) if leagues[kind, week] >= MIN_KIND else (0, 1, 2)
    adds = sum(added[k, week, player] for k in kinds)
    free = sum(leagues[k, week] - held[k, week, player] for k in kinds)
    return (adds + 1) / (max(free, adds) + 2)


def count_league(league: LeagueSeason, table: Table, regular: int) -> dict[str, Any]:
    """One league's contribution to the crowd: for each regular-season week the players
    held when it opened and at Wednesday noon, those added during the week and those added
    between the two looks (who was not held at the start of the window). ``moves`` is the
    league's busy-ness: moves per team that were not trades."""
    world = EspnWorld(league, table)
    assert league.draft is not None  # noqa: S101 - checked by the caller
    teams = len({p.roster_id for p in league.draft.picks})
    moves = sum(1 for _, move in world.done if move.type is not TransactionType.TRADE)
    opens = {w: table.moments[w - 1].last + 240 if w > 1 else 0 for w in range(1, WEEKS + 2)}
    start: list[list[str]] = []
    added: list[list[str]] = []
    wed: list[list[str]] = []
    wed_added: list[list[str]] = []
    for week in range(1, min(regular, WEEKS) + 1):
        moments = table.moments[week]
        before, held = world.at(opens[week]), world.at(moments.wed)
        start.append(sorted(before))
        wed.append(sorted(held))
        end = opens[week + 1] if week < WEEKS else None
        added.append(sorted(_added(world, opens[week], end, before, after_draft=True)))
        wed_added.append(sorted(_added(world, moments.wed, moments.sun, held)))
    return {
        "picks": len(league.draft.picks),
        "moves": moves / max(1, teams),
        "weeks": len(start),
        "start": start,
        "added": added,
        "wed": wed,
        "wed_added": wed_added,
    }


def _added(
    world: World,
    begin: int,
    end: int | None,
    held: Mapping[str, int],
    *,
    after_draft: bool = False,
) -> set[str]:
    """Players that came to a team in ``[begin, end)`` without being held at ``begin``.
    ``after_draft``: the draft itself (minute 0 and before) doesn't count."""
    out = set()
    for player, (times, owners) in world.history.items():
        if player in held:
            continue
        for minute, owner in zip(times, owners, strict=True):
            if owner is None or (after_draft and minute <= 0):
                continue
            if minute >= begin and (end is None or minute < end):
                out.add(player)
                break
    return out


# ------------------------------------------------------------------ the league


class EspnWorld(World):
    """The real league minute by minute, with ESPN's waiting rule and each team's rank."""

    def __init__(self, season: LeagueSeason, table: Table) -> None:
        self.done: list[tuple[int, Transaction]] = []
        super().__init__(season, table)
        self.claims_only = False
        self.league = season
        self._ranks: dict[tuple[int, ...], dict[int, dict[int, int]]] = {}
        self._wait: dict[int, set[str]] = {}

    def _read(
        self, season: LeagueSeason
    ) -> tuple[list[tuple[int, Transaction]], Counter[int], Counter[TransactionType]]:
        done, hours, late = super()._read(season)
        self.done = done
        return done, hours, late

    def waiting(self, minute: int) -> set[str]:
        """Dropped less than a day ago, or not yet through the first 4 AM run after it."""
        if (found := self._wait.get(minute)) is None:
            found = set()
            for player, times in self.drops.items():
                for dropped in times:
                    if dropped >= minute:
                        continue
                    at = datetime.fromtimestamp((dropped + 1440) * 60, EASTERN)
                    run = at.replace(hour=CLAIM_HOUR, minute=0, second=0)
                    run = run if run >= at else run + timedelta(days=1)
                    if minutes(run) > minute:
                        found.add(player)
                        break
            self._wait[minute] = found
        return found

    def ranks(self, teams: Iterable[int], weeks: int) -> dict[int, dict[int, int]]:
        """Week -> team -> place before the week, 0 the worst: real wins, then points."""
        ids = tuple(sorted(teams))
        if (found := self._ranks.get(ids)) is None:
            record: dict[int, tuple[float, float]] = {}
            found = {}
            held = {w.week: w for w in self.league.weeks}
            for week in range(1, weeks + 1):
                order = sorted(
                    ids, key=lambda x: (record.get(x, (0.0, 0.0))[0], record.get(x, (0.0, 0.0))[1])
                )
                found[week] = {x: i for i, x in enumerate(order)}
                if (this := held.get(week)) is None:
                    continue
                matches: dict[int | None, list[Any]] = {}
                for team in this.teams:
                    matches.setdefault(team.matchup_id, []).append(team)
                for group in matches.values():
                    for team in group:
                        mine = team.points or 0.0
                        other = next((z.points or 0.0 for z in group if z is not team), None)
                        wins, total = record.get(team.roster_id, (0.0, 0.0))
                        if other is not None:
                            wins += (mine > other) + 0.5 * (mine == other)
                        record[team.roster_id] = (wins, total + mine)
            self._ranks[ids] = found
        return found


# ------------------------------------------------------------------ the advice


class _Priced(_Hold):
    """What a player is worth to hold, with the share of leagues that roster him first, so
    that of equal moves the least held player is dropped."""

    def __init__(self, view: SeatView, share: Callable[[str, int], float]) -> None:
        super().__init__(view)
        self._share = share

    def of(self, player: str) -> tuple[float, float]:
        return (self._share(player, self._view.week), *super().of(player))  # type: ignore[return-value]


@dataclass(frozen=True)
class EspnHelper(Helper):
    """The helper on ESPN's rules: a player whose game has started can't be dropped, and,
    for the package, a swap's gain is lowered by ``price`` points times the share of
    leagues that roster the dropped player.

    The research's quirks, kept: with a full roster and a drop price, an IR spot is not
    offered as the way to make room (a swap is always the move); and the share leads
    every hold value, also for the player added and for the trim to the roster cap."""

    price: float = 0.0
    share: Callable[[str, int], float] | None = None

    def _hold(self, view: SeatView) -> _Hold:
        if self.price and self.share is not None:
            return _Priced(view, self.share)
        return _Hold(view)

    def _may_drop(self, view: SeatView, player: str) -> bool:
        started = getattr(view.knowledge, "started", None)
        return droppable(view, player) and not (started is not None and started(player, view.week))

    def claims(self, view: SeatView) -> Sequence[Claim]:
        weeks = view.remaining[: self.horizon]
        worth = _Worth(view, weeks, self.discount)
        hold = self._hold(view)
        roster = set(view.roster)
        free = set(top_free(view, self.candidates_per_position)) | set(view.played)
        budget = view.budget
        floors = {p: self.floor(view, p) for p in free}
        stashed: set[str] = set()
        out: list[Claim] = []
        for _ in range(self.max_moves):
            best = self._best_move(view, roster, free, worth, hold, floors, stashed)
            if best is None:
                break
            gain, add, drop = best
            bid = self._bid(gain, budget, view.budget_total)
            to_ir = None if drop else self._stash_for(view, roster, stashed)
            out.append(Claim(add, drop, bid, gain, to_ir))
            if to_ir is not None:
                stashed.add(to_ir)
            roster.add(add)
            roster.discard(drop or "")
            free.discard(add)
            if budget is not None:
                budget -= bid
        return out

    def cheapest_drop(self, view: SeatView, roster: Iterable[str]) -> str | None:
        weeks = view.remaining[: self.horizon]
        worth = _Worth(view, weeks, self.discount)
        held = set(roster)
        base = worth.value(held)
        cost = {
            p: base - worth.value(held - {p})
            for p in held - set(view.locked)
            if self._may_drop(view, p)
        }
        if not cost:
            return None
        least, hold = min(cost.values()), self._hold(view)
        return min((p for p in cost if cost[p] <= least + TIE), key=lambda p: (hold.of(p), p))

    def _best_pair(
        self,
        view: SeatView,
        roster: set[str],
        free: set[str],
        worth: _Worth,
        hold: _Hold,
        floors: Mapping[str, float],
        stashed: set[str],
        base: float,
    ) -> tuple[float, str, str | None] | None:
        priced = bool(self.price and self.share is not None)
        spot = len(roster) - len(stashed) < view.roster_cap
        if spot or (not priced and self._stash_for(view, roster, stashed) is not None):
            best: tuple[float, str, str | None] | None = None
            for add in sorted(free):
                gain = worth.value(roster | {add}) - base
                if gain >= floors[add] and (best is None or gain > best[0]):
                    best = (gain, add, None)
            return best
        drops = [p for p in sorted(roster - stashed - set(view.locked)) if self._may_drop(view, p)]
        moves: list[tuple[float, str, str]] = []
        for add in sorted(free):
            everyone = roster | {add}
            full, starters = worth.value_and_starters(everyone)
            if full - base < floors[add] - TIE:
                continue
            for drop in drops:
                value = worth.value(everyone - {drop}) if drop in starters else full
                gain = value - base
                if priced:
                    assert self.share is not None  # noqa: S101 - `priced` says so
                    gain -= self.price * self.share(drop, view.week)
                if gain >= floors[add]:
                    moves.append((gain, add, drop))
        if not moves:
            return None
        top = max(gain for gain, _, _ in moves)
        return min(
            (m for m in moves if m[0] >= top - TIE),
            key=lambda m: (hold.of(m[2]), tuple(-v for v in hold.of(m[1])), m[1], m[2]),
        )


@dataclass(frozen=True)
class Package(Version):
    """A version of the advice and whether it asks again after a lost claim."""

    backup: bool = False


# ------------------------------------------------------------------ the seat


class EspnSeat(Seat):
    """One team on ESPN's rules. ``crowd`` gives rules B and C their chances and the
    package its drop price; ``picks`` is the league's draft size."""

    def __init__(
        self,
        table: Table,
        world: EspnWorld,
        league: ReplayLeague,
        seat: int,
        weeks: tuple[int, ...],
        *,
        crowd: Crowd | None = None,
        trades: bool = True,
        returns: bool = True,
        own_wednesday: bool = True,
        **kwargs: Any,
    ) -> None:
        super().__init__(table, world, league, seat, weeks, **kwargs)
        self.espn = world
        self.crowd = crowd
        self.use_trades, self.use_returns, self.use_own = trades, returns, own_wednesday
        self.picks = len(league.season.draft.picks) if league.season.draft else 0
        self.rank = world.ranks(league.initial, max(weeks))
        self._won: int | None = None
        self._derived: dict[tuple[Any, ...], Any] = {}
        self._pickups: dict[str, list[tuple[int, int, bool]]] | None = None
        self.log: list[tuple[int, str, str, str | None, float, bool]] = []
        self.counts: Counter[str] = Counter()

    # -- what the team's manager really did

    def _week_of(self, minute: int) -> int:
        return next((k for k in reversed(self.weeks) if minute >= self.start[k]), 1)

    def _trade_list(self) -> list[tuple[int, frozenset[str], frozenset[str]]]:
        """His completed trades: ``(minute, those he gave, those he got)``."""
        out = []
        for minute, move in self.espn.done:
            if move.type is not TransactionType.TRADE:
                continue
            got = frozenset(
                p for p, x in move.adds.items() if x == self.seat and p in self.positions
            )
            gave = frozenset(
                p for p, x in move.drops.items() if x == self.seat and p in self.positions
            )
            if got or gave:
                out.append((minute, gave, got))
        return out

    def _picked(self) -> dict[str, list[tuple[int, int, bool]]]:
        """His pickups: player -> ``(minute, week, a rival claimed him then too)``."""
        if self._pickups is None:
            found: dict[str, list[tuple[int, int, bool]]] = {}
            for minute, move in self.espn.done:
                if move.type is TransactionType.TRADE:
                    continue
                for player, team in move.adds.items():
                    if team == self.seat and player in self.positions:
                        rivals = bool(self.world.bids(player, minute - 60, minute + 61, self.seat))
                        found.setdefault(player, []).append((minute, self._week_of(minute), rivals))
            self._pickups = found
        return self._pickups

    def _draw(self, player: str, week: int) -> float:
        text = f"{self.espn.league.league_hash}|{self.seat}|{player}|{week}"
        return int(hashlib.sha256(text.encode()).hexdigest()[:8], 16) / 2**32

    # -- who is open to us

    def _minute(self, week: int, look: str) -> int:
        moments = self.table.moments[week]
        return moments.wed if look == "wed" else moments.sun

    def _returned(self, week: int, look: str) -> frozenset[str]:
        """Rule B: players he picked up in an earlier week that nobody would have taken
        since (and no rival claimed with him), so they are in the pool for us."""
        key = ("back", week, look)
        if (found := self._derived.get(key)) is None:
            assert self.crowd is not None  # noqa: S101 - checked where it is asked for
            minute = self._minute(week, look)
            now = self.world.at(minute)
            out: set[str] = set()
            for player, pickups in self._picked().items():
                if now.get(player) != self.seat:
                    continue
                earlier = [x for x in pickups if x[0] < minute]
                if not earlier:
                    continue
                _, when, contested = earlier[-1]
                if when == week:
                    continue
                if contested or (
                    look != "wed" and self.table.kickoffs[week - 1].get(player, NEVER) <= minute
                ):
                    continue
                if all(
                    self._draw(player, u) >= self.crowd.back(self.picks, u, player)
                    for u in range(when, week + 1)
                ):
                    out.add(player)
            found = self._derived[key] = frozenset(out)
        return found

    def _taken(self, week: int, look: str, free: frozenset[str]) -> frozenset[str]:
        """Rule C: those of ``free`` he holds now, that other leagues would have added
        since Wednesday noon."""
        key = ("own", week, look)
        if (found := self._derived.get(key)) is None:
            assert self.crowd is not None  # noqa: S101 - checked where it is asked for
            now = self.world.at(self._minute(week, look))
            found = self._derived[key] = frozenset(
                p
                for p in free
                if now.get(p) == self.seat
                and self._draw(p, week) < self.crowd.wed_to_sun(self.picks, week, p)
            )
        return found

    def _contested(self, week: int, look: str, rivals: dict[str, int]) -> dict[str, int]:
        """The claims we lose: a rival standing below us wins; after a claim of ours went
        through this week we are last."""
        if not rivals or self._won == week:
            return rivals
        begin, end = self.start[week], self._minute(week, look)
        mine = self.rank[week].get(self.seat, 0)
        return {
            p: v
            for p, v in rivals.items()
            if any(
                self.rank[week].get(c[1], -1) < mine
                for c in self.world.bids(p, begin, end, self.seat)
            )
        }

    def free(self, week: int, look: str) -> tuple[frozenset[str], dict[str, int]]:
        found, rivals = super().free(week, look)
        rivals = self._contested(week, look, rivals)
        if self.crowd is not None and self.use_returns:
            found = found | self._returned(week, look)
        if self.crowd is not None and self.use_own and look != "wed":
            found = found - self._taken(week, look, found)
        return found, rivals

    # -- the defense stream may not drop a player who has started

    def _stream(
        self, week: int, look: str, roster: set[str], free: set[str], minute: int
    ) -> list[Claim]:
        kickoffs = self.table.kickoffs[week - 1]
        return [
            c
            for c in super()._stream(week, look, roster, free, minute)
            if not (c.drop is not None and kickoffs.get(c.drop, NEVER) <= minute)
        ]

    # -- the season

    def play(
        self, version: Version, moved: Callable[[str], None] | None = None
    ) -> dict[int, set[str]]:
        backup = isinstance(version, Package) and version.backup
        self.log, self.counts, self._won, self._derived = [], Counter(), None, {}
        roster = {p for p in self.league.initial[self.seat] if p in self.positions}
        trades = self._trade_list() if self.use_trades else []
        started: dict[int, set[str]] = {}
        looks = [x for x, k in (("wed", version.wed), ("sun", version.sun)) if k is not None]
        for week in self.weeks:
            placed: set[str] = set()
            gone: set[str] = set()
            dropped: set[str] = set()
            moments = self.table.moments[week]
            kickoffs = self.table.kickoffs[week - 1]
            events: list[tuple[int, int, Any]] = [
                (moments.wed if x == "wed" else moments.sun, 0, x) for x in looks
            ]
            events += [(k, 1, "") for k in sorted(set(self.table.games[week - 1].values()))]
            events += [
                (minute, -1, j)
                for j, (minute, _, _) in enumerate(trades)
                if self.start[week] <= minute < moments.last + 240
            ]
            for minute, kind, what in sorted(events, key=lambda e: e[:2]):
                if kind == -1:
                    _, gave, got = trades[what]
                    if gave <= roster:
                        roster -= gave
                        roster |= got
                        self.counts["trade"] += 1
                    else:
                        self.counts["trade lost"] += 1
                    continue
                if kind == 1:
                    if any(kickoffs.get(p, NEVER) == minute for p in roster):
                        self._kick_off(week, roster, minute, placed, gone)
                    continue
                self._look(
                    version, backup, week, what, minute, roster, placed, gone, dropped, moved
                )
            started[week] = placed
        return started

    def _look(
        self,
        version: Version,
        backup: bool,
        week: int,
        look: str,
        minute: int,
        roster: set[str],
        placed: set[str],
        gone: set[str],
        dropped: set[str],
        moved: Callable[[str], None] | None,
    ) -> None:
        knowledge = version.wed if look == "wed" else version.sun
        assert knowledge is not None  # noqa: S101 - `looks` holds only these
        free, rivals = self.free(week, look)
        free = free - roster - dropped
        locked = self._locked(placed) if placed else {}
        cap_week = week - 1 if look == "wed" else week
        while len(roster) > self.cap(roster, cap_week):
            view = self._view(week, look, roster, free, knowledge, None, locked)
            cheapest = version.helper.cheapest_drop(view, roster)
            if cheapest is None:
                break
            roster.discard(cheapest)
        did = 0
        for attempt in range(BACKUP_ROUNDS):
            lost: set[str] = set()
            view = self._view(week, look, roster, free, knowledge, None, locked)
            helper = version.helper
            claims = (
                list(
                    (
                        helper if not did else replace(helper, max_moves=helper.max_moves - did)
                    ).claims(view)
                )
                if helper.max_moves > did
                else []
            )
            helpers = len(claims)
            after = set(roster)
            for c in claims:
                after.add(c.add)
                after.discard(c.drop or "")
            claims += self._stream(
                week, look, after - gone, set(free - after - {c.drop for c in claims}), minute
            )
            for j, c in enumerate(claims):
                if (
                    c.add in roster
                    or c.add not in free
                    or (c.drop is not None and (c.drop not in roster or c.drop in placed))
                    or (c.drop is None and len(roster) >= view.roster_cap)
                ):
                    continue
                if c.add in rivals:
                    self.counts[f"{look.upper()} lost"] += 1
                    lost.add(c.add)
                    continue
                roster.add(c.add)
                self._won = week if look == "wed" else self._won
                did += j < helpers
                self.counts[look.upper() + (" def" if j >= helpers else "")] += 1
                self.counts["backup"] += attempt > 0
                self.log.append((week, look.upper(), c.add, c.drop, round(c.gain, 1), j >= helpers))
                if moved is not None:
                    moved(look)
                if c.drop:
                    roster.discard(c.drop)
                    dropped.add(c.drop)
            if not (backup and lost):
                break
            free = free - lost - dropped

    # -- the manager himself

    def manager(self) -> dict[int, set[str]]:
        """His real roster, move by move, with our lineup rule: who starts each week."""
        roster = {p for p in self.league.initial[self.seat] if p in self.positions}
        end_all = self.table.moments[self.weeks[-1]].last + 240
        moves: list[tuple[int, str | None, str | None]] = []
        for minute, move in self.espn.done:
            got = [p for p, x in move.adds.items() if x == self.seat and p in self.positions]
            gave = [p for p, x in move.drops.items() if x == self.seat and p in self.positions]
            if not got and not gave:
                continue
            if minute >= end_all:
                break
            for k in range(max(len(got), len(gave))):
                moves.append(
                    (minute, got[k] if k < len(got) else None, gave[k] if k < len(gave) else None)
                )
        started: dict[int, set[str]] = {}
        i = 0
        for week in self.weeks:
            placed: set[str] = set()
            gone: set[str] = set()
            end = self.table.moments[week].last + 240
            queue: list[tuple[int, int, int | None]] = []
            while i < len(moves) and (moves[i][0] < end or week == self.weeks[-1]):
                queue.append((moves[i][0], 0, i))
                i += 1
            queue += [(k, 1, None) for k in set(self.table.games[week - 1].values())]
            kickoffs = self.table.kickoffs[week - 1]
            for minute, kind, j in sorted(queue, key=lambda z: z[:2]):
                if kind:
                    if any(kickoffs.get(p, NEVER) == minute for p in roster):
                        self._kick_off(week, roster, minute, placed, gone)
                    continue
                assert j is not None  # noqa: S101 - moves carry their index
                _, add, drop = moves[j]
                if add in roster:
                    continue
                if add:
                    roster.add(add)
                if drop is not None and drop in roster:
                    roster.discard(drop)
            started[week] = placed
        return started
