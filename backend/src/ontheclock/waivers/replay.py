"""Replay a real league season with one team's waivers and lineups run by a strategy.

Every other team (a "rival") does exactly what it really did: its real roster each
week, its real lineup, its real claims and bids. Only these change, each in the
rival's disfavour never more than the real league would have:

* A player the seat holds is not on any rival's roster that week. If he was one of the
  rival's real starters, the rival starts its best bench player of the same position
  instead (chosen with hindsight, which flatters the rival, not the seat).
* A contested claim is settled by the rival's real claim in that waiver run: in a FAAB
  league the seat wins only with a higher bid (it loses ties); in a waiver-order league
  the seat never wins a player a rival claimed in the same run.

In ``reports`` news the seat also has the league's IR slots, under the rules the live
page follows (:mod:`ontheclock.waivers.ir_slots`): only a player whose official status
allows it goes there (Wednesday reads last week's status, the second look and the lineup
this week's), only to make room for an add, and once his status no longer allows it he
takes a roster spot again. Other news modes know no official status and use no IR slot.

A player is free at a week's waiver run when no rival held him at the end of the week
before (for week 1, after the draft) and the seat does not hold him. The seat starts
from its real draft (so the test is about the season, not the draft) and never trades.

With a second look, the strategy runs again after Wednesday's claims, on what is known
before Sunday (:meth:`~ontheclock.waivers.knowledge.Knowledge.before_sunday`). It may
add only players no team held at the end of the week before or of this week (the seat's
real manager included), nobody claimed in this week's run, and whose team plays on
Sunday or Monday, so no rival could have wanted them then. It bids nothing.

Lineups: the seat starts the best lineup by expected points (what the strategy's
:class:`~ontheclock.waivers.knowledge.Knowledge` allows), scored with the real week's
points in the league's scoring.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Protocol

from ontheclock.backtest.scoring import _assign
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.inseason.seasons import (
    LeagueSeason,
    TeamWeek,
    TransactionStatus,
    TransactionType,
)
from ontheclock.waivers.claim_week import place
from ontheclock.waivers.ir_slots import (
    activate,
    may_reserve,
    official_status,
    reserve_spots,
)
from ontheclock.waivers.knowledge import Knowledge, News, Outlook
from ontheclock.waivers.reports import SeasonReports
from ontheclock.waivers.stats import SeasonStats

NOT_ROSTER = frozenset({"IR", "TAXI"})
"""Slots that hold players off the active roster."""
DEFAULT_PLAYOFF_TEAMS = 6
EMPTY_SLOT = "0"
"""Sleeper's player id for a starting slot left empty."""


class ReplayError(ValueError):
    """The season can't be replayed (unknown slot, missing weeks, no draft roster)."""


@dataclass(frozen=True)
class Claim:
    add: str
    drop: str | None = None
    bid: int = 0
    gain: float = 0.0
    """What the strategy expects the move to add (its own units; shown, not used)."""
    to_ir: str | None = None
    """A player to move to an open IR slot, which makes the room instead of a drop."""


@dataclass(frozen=True)
class SeatView:
    """What a strategy sees at one week's waiver run."""

    week: int
    remaining: tuple[int, ...]
    """This week and the regular-season weeks after it."""
    roster: frozenset[str]
    free: frozenset[str]
    budget: int | None
    """FAAB dollars left; ``None`` in a waiver-order league."""
    roster_cap: int
    seats: tuple[RosterSlot, ...]
    positions: Mapping[str, Position]
    knowledge: Outlook
    budget_total: int | None = None
    """The league's full FAAB budget, not what is left (sets the size of bids)."""
    stash: tuple[str, ...] = ()
    """Players of ``roster`` who may move to an open IR slot now, one for each open
    slot at most, in the order to move them."""
    locked: Mapping[str, RosterSlot] = field(default_factory=dict)
    """Starters whose game this week has started, by the slot each holds: they can't be
    moved or dropped, and the slot is taken for this week (the backtest decides before
    any game, so it has none)."""

    played: tuple[str, ...] = ()
    """Free players with nothing more this week (played, or off) who may still be worth a
    claim."""

    frozen: frozenset[str] = frozenset()
    """Players whose roster spot is locked for now (ESPN, once their game starts): never
    offered as a drop."""

    def open_seats(self) -> tuple[RosterSlot, ...]:
        """This week's starting slots no locked player holds."""
        seats = list(self.seats)
        for slot in self.locked.values():
            if slot in seats:
                seats.remove(slot)
        return tuple(seats)

    position_limits: Mapping[Position, int] = field(default_factory=dict)
    """The most players the league lets a team hold at a position (live Sleeper)."""


class Strategy(Protocol):
    @property
    def name(self) -> str: ...

    def claims(self, view: SeatView) -> Sequence[Claim]:
        """Claims for this run, most wanted first."""
        ...


@dataclass(frozen=True)
class SeatSeason:
    strategy: str
    points: tuple[float, ...]
    """Per regular-season week."""
    wins: float
    """Against the real schedule, ties counting a half."""
    all_play: float
    """Share of the other teams outscored, averaged over the weeks (no schedule luck)."""
    made_playoffs: bool
    spent: int = 0
    adds: int = 0
    started: Mapping[str, float] = field(default_factory=dict)
    """Points each starter scored for the seat over the season (sums to the total)."""
    starts: Mapping[str, int] = field(default_factory=dict)
    """How many weeks each player started for the seat, weeks he scored 0 included."""

    @property
    def total(self) -> float:
        return sum(self.points)


@dataclass(frozen=True)
class ReplayLeague:
    season: LeagueSeason
    stats: SeasonStats
    seats: tuple[RosterSlot, ...]
    roster_cap: int
    weeks: tuple[int, ...]
    initial: Mapping[int, frozenset[str]]
    claims_by_run: Mapping[int, Mapping[str, tuple[tuple[int, int], ...]]]
    """Run week -> player -> every real waiver claim on him that run, as
    ``(roster_id, bid)``, won or lost: those of the main run (up to Wednesday, which
    the seat's own run competes with)."""
    _team_weeks: dict[tuple[int, int], TeamWeek] = field(repr=False)
    late_claims_by_run: Mapping[int, Mapping[str, tuple[tuple[int, int], ...]]] = field(
        default_factory=dict
    )
    """The same for runs on Thursday or later in the week: the seat's main run doesn't
    meet them, but a second look must treat those players as gone."""

    @classmethod
    def build(
        cls, season: LeagueSeason, stats: SeasonStats, *, leg_offset: int = 0
    ) -> ReplayLeague:
        """``leg_offset``: added to a transaction's filed week to get the week whose
        games its waiver run comes before, for a claim with no usable time (checked on
        real data by :func:`~ontheclock.waivers.checks.leg_offset_check`); a claim with
        a time is placed by it (:mod:`ontheclock.waivers.claim_week`)."""
        seats = lineup_seats(season.roster_positions)
        cap = sum(1 for p in season.roster_positions if p not in NOT_ROSTER)
        last = int(season.settings.get("playoff_week_start", 15)) - 1
        first = _first_played(season)
        weeks = tuple(w.week for w in season.weeks if first <= w.week <= min(last, stats.weeks))
        if not weeks or weeks != tuple(range(first, first + len(weeks))):
            raise ReplayError("regular-season weeks are missing")
        team_weeks = {(t.roster_id, w.week): t for w in season.weeks for t in w.teams}
        main, late = _claims(season, leg_offset)
        return cls(
            season, stats, seats, cap, weeks, _initial(season, team_weeks, first),
            main, team_weeks, late,
        )  # fmt: skip

    @property
    def teams(self) -> tuple[int, ...]:
        return tuple(r.roster_id for r in self.season.rosters)

    def team_week(self, roster_id: int, week: int) -> TeamWeek | None:
        return self._team_weeks.get((roster_id, week))

    def held_before(self, roster_id: int, week: int) -> frozenset[str]:
        """The team's real roster at the end of the week before (after the draft for
        week 1).

        A league that started later (Sleeper's ``start_week``) lists no players in the
        weeks before its first: for that first week the draft roster and the team's
        roster at the end of the first week both count as taken, so nobody a rival
        picked up before the start is free (it also takes that run's real claims off
        the board: in the rivals' favour, the safe side)."""
        if week <= 1:
            return self.initial.get(roster_id, frozenset())
        team = self.team_week(roster_id, week - 1)
        if (team is None or not team.players) and week <= self.weeks[0]:
            start = self.team_week(roster_id, week)
            return self.initial.get(roster_id, frozenset()) | frozenset(
                start.players if start is not None else ()
            )
        return frozenset(team.players) if team is not None else frozenset()

    def opponent(self, roster_id: int, week: int) -> int | None:
        mine = self.team_week(roster_id, week)
        if mine is None or mine.matchup_id is None:
            return None
        for team in self.teams:
            other = self.team_week(team, week)
            if team != roster_id and other is not None and other.matchup_id == mine.matchup_id:
                return team
        return None


def lineup_seats(positions: Sequence[str]) -> tuple[RosterSlot, ...]:
    seats = []
    for name in positions:
        if name in NOT_ROSTER or name == RosterSlot.BENCH.value:
            continue
        try:
            seats.append(RosterSlot(name))
        except ValueError:
            raise ReplayError(f"unknown lineup slot {name!r}") from None
    if not seats:
        raise ReplayError("no starting slots")
    return tuple(seats)


def _first_played(season: LeagueSeason) -> int:
    """The league's first week with a lineup: a league started later in the NFL season
    (Sleeper's ``start_week``) lists the weeks before with no starters, and replaying
    them would score the draft roster against a real team that scored nothing."""
    for week in sorted(season.weeks, key=lambda w: w.week):
        if any(p != EMPTY_SLOT for team in week.teams for p in team.starters):
            return week.week
    raise ReplayError("no week was played")


def _initial(
    season: LeagueSeason, team_weeks: Mapping[tuple[int, int], TeamWeek], first: int
) -> dict[int, frozenset[str]]:
    """Each team's roster right after the draft; the first week's roster where the
    draft does not say who picked."""
    drafted: dict[int, set[str]] = {}
    if season.draft is not None:
        for pick in season.draft.picks:
            if pick.roster_id is not None:
                drafted.setdefault(pick.roster_id, set()).add(pick.player_id)
    out: dict[int, frozenset[str]] = {}
    for team in season.rosters:
        if team.roster_id in drafted:
            out[team.roster_id] = frozenset(drafted[team.roster_id])
        elif (start := team_weeks.get((team.roster_id, first))) is not None:
            out[team.roster_id] = frozenset(start.players)
    return out


def _claims(season: LeagueSeason, leg_offset: int) -> tuple[_Runs, _Runs]:
    """Every real waiver claim by the week whose games its run came before: the runs up
    to Wednesday, and the later ones."""
    year = int(season.season)
    main: dict[int, dict[str, list[tuple[int, int]]]] = {}
    late: dict[int, dict[str, list[tuple[int, int]]]] = {}
    for week in season.weeks:
        for move in week.transactions:
            if move.type is not TransactionType.WAIVER:
                continue
            where = place(year, move, leg_offset)
            run = (late if where.late else main).setdefault(where.week, {})
            for player, roster_id in move.adds.items():
                run.setdefault(player, []).append((roster_id, move.bid or 0))
    return _freeze(main), _freeze(late)


_Runs = dict[int, dict[str, tuple[tuple[int, int], ...]]]


def _freeze(runs: dict[int, dict[str, list[tuple[int, int]]]]) -> _Runs:
    return {w: {p: tuple(c) for p, c in run.items()} for w, run in runs.items()}


# ------------------------------------------------------------------- lineups


def best_lineup(
    seats: Sequence[RosterSlot],
    roster: Sequence[str],
    positions: Mapping[str, Position],
    worth: Mapping[str, float],
) -> list[str]:
    """The starters the best lineup by ``worth`` would play."""
    ordered = sorted(roster)
    players = [(positions.get(p), worth.get(p, 0.0)) for p in ordered]
    return [ordered[i] for i, _ in _assign(seats, players)]


def seated_lineup(
    seats: Sequence[RosterSlot],
    roster: Sequence[str],
    positions: Mapping[str, Position],
    worth: Mapping[str, float],
) -> list[tuple[str, RosterSlot]]:
    """The starters of :func:`best_lineup`, each with the slot he fills. Nobody worth 0 or
    less starts, so a seat no one is named for has nobody who can fill it."""
    ordered = sorted(roster)
    players = [(positions.get(p), worth.get(p, 0.0)) for p in ordered]
    return [(ordered[i], slot) for i, slot in _assign(seats, players)]


def expected_lineup(
    seats: Sequence[RosterSlot], roster: Sequence[str], knowledge: Knowledge, week: int
) -> list[str]:
    worth = {p: knowledge.expected(p, week) for p in roster}
    return best_lineup(seats, roster, knowledge.stats.positions, worth)


# -------------------------------------------------------------------- replay


@dataclass
class _Seat:
    roster: set[str]
    budget: int | None
    spent: int = 0
    adds: int = 0
    reserve: set[str] = field(default_factory=set)
    """Players in an IR slot: the team's, but not on ``roster``."""


SITS_BELOW = 0.5
"""A player not on reserve may go to IR only if less likely than this to play this week:
the backtest's stand-in for the live page's rule that only a player
projected nothing is moved there."""


def replay(
    league: ReplayLeague,
    seat: int,
    strategy: Strategy,
    knowledge: Knowledge,
    *,
    second_look: bool = False,
) -> SeatSeason:
    """The seat's season with ``strategy`` running its waivers and lineups.
    ``second_look`` needs ``reports`` news (its schedule says who plays late)."""
    if seat not in league.initial:
        raise ReplayError("the seat has no starting roster")
    reports = knowledge.reports
    if second_look and reports is None:
        raise ReplayError("a second look needs the reports news mode")
    from ontheclock.waivers.helper import Helper  # (helper imports this module)

    late_look = knowledge.before_sunday()
    spots = reserve_spots(league.season) if knowledge.news is News.REPORTS else 0
    settings = league.season.settings

    def reserve_moves(view: SeatView, now: Knowledge, read: int) -> SeatView:
        """Bring back who may no longer sit in IR, and say who may go there, by the
        official status of week ``read``."""
        if not spots or reports is None:
            return view
        returning = [p for p in state.reserve if not may_reserve(reports, p, read, settings)]
        stash = [p for p in view.roster if may_reserve(reports, p, read, settings)]
        view, done = activate(
            view,
            returning,
            stash,
            spots - len(state.reserve),
            lambda p: (
                official_status(reports, p, read) == "ir" or now.plays(p, view.week) < SITS_BELOW
            ),
            Helper().cheapest_drop,
        )
        for move in done:
            state.reserve.discard(move.player)
            if move.to_ir is not None:
                state.reserve.add(move.to_ir)
        state.roster = set(view.roster)
        return view

    state = _Seat(set(league.initial[seat]), league.season.faab_budget)
    pool = frozenset(league.stats.positions)
    held: dict[int, frozenset[str]] = {}
    points: list[float] = []
    started: dict[str, float] = {}
    starts: Counter[str] = Counter()
    for week in league.weeks:
        # Rivals' real rosters, and also whom the seat's real manager held going into
        # this run: no rival ever claimed those (the real manager had them), so leaving
        # them free would let the replay wait for proof and add them later for nothing.
        taken = frozenset().union(*(league.held_before(t, week) for t in league.teams))
        free = pool - taken - state.roster - state.reserve
        view = SeatView(
            week, tuple(w for w in league.weeks if w >= week), frozenset(state.roster), free,
            None if state.budget is None else state.budget - state.spent, league.roster_cap,
            league.seats, league.stats.positions, knowledge, league.season.faab_budget,
        )  # fmt: skip
        view = reserve_moves(view, knowledge, week - 1)
        for claim in strategy.claims(view):
            _settle(league, seat, week, claim, state, free)
        if second_look and reports is not None:
            left = _left_over(league, reports, week, taken | state.roster | state.reserve)
            again = replace(
                view,
                roster=frozenset(state.roster),
                free=left,
                budget=None if state.budget is None else state.budget - state.spent,
                knowledge=late_look.for_claims(),
            )
            again = reserve_moves(again, late_look, week)
            for claim in strategy.claims(again):
                _settle(league, seat, week, replace(claim, bid=0), state, left)
        # Before the lineup: who this week's status no longer lets sit in IR comes out.
        reserve_moves(
            replace(view, roster=frozenset(state.roster), knowledge=late_look), late_look, week
        )
        lineup = expected_lineup(league.seats, sorted(state.roster), late_look, week)
        scored = league.stats.week_points(week)
        points.append(_score(lineup, scored, started, starts))
        held[week] = frozenset(state.roster | state.reserve)
    return _season(
        league, seat, strategy.name, points, held, state.spent, state.adds, started, starts
    )


def _score(
    lineup: Sequence[str],
    scored: Mapping[str, float],
    started: dict[str, float],
    starts: Counter[str],
) -> float:
    """The lineup's points, added to each starter's in ``started``; ``starts`` counts him."""
    starts.update(lineup)
    for player in lineup:
        if points := scored.get(player, 0.0):
            started[player] = started.get(player, 0.0) + points
    return sum(scored.get(p, 0.0) for p in lineup)


def _left_over(
    league: ReplayLeague,
    reports: SeasonReports,
    week: int,
    taken: frozenset[str],
) -> frozenset[str]:
    """Who a second look in ``week`` may still add."""
    held = set(taken)
    for team in league.teams:
        if (now := league.team_week(team, week)) is not None:
            held |= set(now.players)
    held |= set(league.claims_by_run.get(week, {})) | set(league.late_claims_by_run.get(week, {}))
    late = reports.late_teams[week - 1] if week <= len(reports.late_teams) else frozenset()
    return frozenset(
        p for p in league.stats.positions if p not in held and reports.team(p, week) in late
    )


def _settle(
    league: ReplayLeague, seat: int, week: int, claim: Claim, state: _Seat, free: frozenset[str]
) -> bool:
    if claim.add not in free or claim.add in state.roster or claim.bid < 0:
        return False
    if claim.drop is not None and claim.drop not in state.roster:
        return False
    if claim.to_ir is not None and (claim.drop is not None or claim.to_ir not in state.roster):
        return False
    if claim.drop is None and claim.to_ir is None and len(state.roster) >= league.roster_cap:
        return False
    rivals = [c for c in league.claims_by_run.get(week, {}).get(claim.add, ()) if c[0] != seat]
    if state.budget is not None:
        if claim.bid > state.budget - state.spent:
            return False
        if rivals and claim.bid <= max(bid for _, bid in rivals):
            return False
        state.spent += claim.bid
    elif rivals:
        return False
    state.roster.add(claim.add)
    if claim.drop is not None:
        state.roster.discard(claim.drop)
    if claim.to_ir is not None:
        state.roster.discard(claim.to_ir)
        state.reserve.add(claim.to_ir)
    state.adds += 1
    return True


def real_season(league: ReplayLeague, seat: int) -> SeatSeason:
    """What the real manager did, scored the same way as a replay (the real starters'
    points in the league's scoring from the same stats)."""
    points = []
    started: dict[str, float] = {}
    starts: Counter[str] = Counter()
    for week in league.weeks:
        team = league.team_week(seat, week)
        starters = team.starters if team is not None else ()
        filled = [p for p in starters if p != EMPTY_SLOT]
        points.append(_score(filled, league.stats.week_points(week), started, starts))
    return _season(league, seat, "real", points, {}, 0, 0, started, starts)


ACTIVE_ADDS = 10
ACTIVE_EMPTY = 3


def is_active_manager(league: ReplayLeague, seat: int) -> bool:
    """Whether the seat's real manager kept playing: at least :data:`ACTIVE_ADDS` adds
    (claims and free agents) and at most :data:`ACTIVE_EMPTY` empty starting slots over
    the weeks replayed."""
    empty = sum(
        player == EMPTY_SLOT
        for week in league.weeks
        if (team := league.team_week(seat, week)) is not None
        for player in team.starters
    )
    return adds_made(league, seat) >= ACTIVE_ADDS and empty <= ACTIVE_EMPTY


def adds_made(league: ReplayLeague, seat: int) -> int:
    """Players the seat's real manager added (claims and free agents) over the weeks
    replayed."""
    return sum(
        1
        for week in league.season.weeks
        if week.week in league.weeks
        for move in week.transactions
        if move.status is TransactionStatus.COMPLETE
        and move.type is not TransactionType.TRADE
        and seat in move.adds.values()
    )


# ------------------------------------------------------------------ standings


def rival_points(league: ReplayLeague, rival: int, week: int, seat_roster: frozenset[str]) -> float:
    """The rival's real points that week, less any starter the seat holds, plus his
    best bench player of the same position in his place."""
    team = league.team_week(rival, week)
    if team is None:
        return 0.0
    total = team.points or 0.0
    lost = [p for p in team.starters if p in seat_roster]
    if not lost:
        return total
    bench = [p for p in team.players if p not in team.starters and p not in seat_roster]
    positions = league.stats.positions
    for player in lost:
        total -= team.player_points.get(player, 0.0)
        same = [b for b in bench if positions.get(b) == positions.get(player)]
        if same:
            sub = max(same, key=lambda b: team.player_points.get(b, 0.0))
            total += max(0.0, team.player_points.get(sub, 0.0))
            bench.remove(sub)
    return total


def _season(
    league: ReplayLeague,
    seat: int,
    name: str,
    points: Sequence[float],
    held: Mapping[int, frozenset[str]],
    spent: int,
    adds: int,
    started: Mapping[str, float],
    starts: Mapping[str, int],
) -> SeatSeason:
    weekly: dict[int, list[float]] = {}
    for i, week in enumerate(league.weeks):
        roster = held.get(week, frozenset())
        for team in league.teams:
            score = points[i] if team == seat else rival_points(league, team, week, roster)
            weekly.setdefault(team, []).append(score)
    wins = _wins(league, weekly)
    all_play = []
    for i in range(len(league.weeks)):
        others = [weekly[t][i] for t in league.teams if t != seat]
        beaten = sum(
            1.0 if weekly[seat][i] > o else 0.5 if weekly[seat][i] == o else 0.0 for o in others
        )
        all_play.append(beaten / len(others) if others else 0.0)
    playoff_teams = int(league.season.settings.get("playoff_teams", DEFAULT_PLAYOFF_TEAMS))
    order = sorted(league.teams, key=lambda t: (-wins[t], -sum(weekly[t]), t))
    return SeatSeason(
        strategy=name,
        points=tuple(points),
        wins=wins[seat],
        all_play=sum(all_play) / len(all_play) if all_play else 0.0,
        made_playoffs=seat in order[:playoff_teams],
        spent=spent,
        adds=adds,
        started=started,
        starts=starts,
    )


def _wins(league: ReplayLeague, weekly: Mapping[int, list[float]]) -> dict[int, float]:
    wins = dict.fromkeys(league.teams, 0.0)
    for i, week in enumerate(league.weeks):
        for team in league.teams:
            other = league.opponent(team, week)
            if other is None or other not in weekly:
                continue
            mine, theirs = weekly[team][i], weekly[other][i]
            wins[team] += 1.0 if mine > theirs else 0.5 if mine == theirs else 0.0
    return wins
