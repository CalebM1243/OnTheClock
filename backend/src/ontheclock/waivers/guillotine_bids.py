"""Waiver bids in a guillotine league: the rule that won the most made-up leagues.

Add the free player who lifts the best lineup most over the weeks left, bid a quarter of
the money left if he adds two or more points a week (else $1), and repeat up to three
times. In the test (docs/WAIVERS.md, "Guillotine leagues") it took more titles than
today's helper, no claims, and a season-simulating engine.

With :data:`MOST_TEAMS` or fewer teams left the lift is counted over every week left; with
more, over this week and the next three only (:data:`EARLY_WEEKS`), as tested in #920.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass, replace
from datetime import datetime
from itertools import combinations
from typing import TYPE_CHECKING

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.espn import (
    NFL_WEEKS,
    EspnWaiverSnapshot,
    SleeperStatus,
    espn_players,
    roster_positions,
)
from ontheclock.waivers.knowledge import Outlook
from ontheclock.waivers.live import (
    AfterKickoff,
    IrReturn,
    LiveKnowledge,
    LiveMove,
    LiveOutlook,
    LivePlayer,
)
from ontheclock.waivers.matchup import WeekLines
from ontheclock.waivers.replay import NOT_ROSTER, Claim, SeatView, best_lineup, lineup_seats
from ontheclock.waivers.resting import LAST_WEEK

if TYPE_CHECKING:
    from ontheclock.waivers.elimination import EliminationState

MOST_TEAMS = 6
"""Most teams still in for the whole-season horizon; with more, :data:`EARLY_WEEKS`."""
EARLY_WEEKS = 4
"""Weeks a free player's lift is counted over while more than :data:`MOST_TEAMS` are in."""
MOST_CLAIMS = 3
MOST_LOOKED_AT = 20
"""How many free players are looked at for them, best first: each look works out the lineups
of every week left again."""
BID_SHARE = 0.25
WORTH_A_SHARE = 2.0
"""Points a week a player must add to be bid a share of the money rather than $1."""
TRIED_PER_POSITION = 4
DROPS_TRIED = 5
RESTED_SHARE = 0.28
"""What a regular of a club with a settled seed keeps of his usual week-18 points: they
lost 72% of them beyond injuries (2013-2025, issue #591)."""
REGULAR_POINTS = 10.0
"""Points a game from which that was measured. Below it a player is left alone: a
backup plays more when the starters sit."""
RESTABLE = frozenset({Position.QB, Position.RB, Position.WR, Position.TE})


@dataclass(frozen=True)
class Resting:
    """An outlook in which ``players`` are likely to sit week 18."""

    inner: Outlook
    players: frozenset[str]

    def _share(self, player_id: str, week: int) -> float:
        return RESTED_SHARE if week == LAST_WEEK and player_id in self.players else 1.0

    def per_game(self, player_id: str, week: int) -> float:
        return self.inner.per_game(player_id, week)

    def expected(self, player_id: str, week: int) -> float:
        return self._share(player_id, week) * self.inner.expected(player_id, week)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return self._share(player_id, week) * self.inner.outlook(player_id, week, now)


def _likely_to_sit(players: Mapping[str, LivePlayer], settled: frozenset[str]) -> frozenset[str]:
    return frozenset(
        i
        for i, p in players.items()
        if p.team in settled and p.position in RESTABLE and p.per_game >= REGULAR_POINTS
    )


def lineup_total(view: SeatView, roster: Sequence[str], week: int) -> float:
    """The best lineup's points. This week a locked starter's slot is taken, and his own
    points are left out: no claim changes them."""
    seats = view.seats
    if week == view.week and view.locked:
        seats, roster = view.open_seats(), [p for p in roster if p not in view.locked]
    worth = {p: view.knowledge.outlook(p, week, view.week) for p in roster}
    return sum(worth[p] for p in best_lineup(seats, roster, view.positions, worth))


def rest_of_season(view: SeatView, player: str) -> float:
    """His expected points over the weeks left."""
    return sum(view.knowledge.outlook(player, w, view.week) for w in view.remaining)


def drop_for(view: SeatView, roster: Sequence[str]) -> str | None:
    """Nobody with a spot free; else the player the lineups over the weeks left miss least."""
    if len(roster) < view.roster_cap:
        return None
    weeks = view.remaining[:4]
    total = {p: rest_of_season(view, p) for p in roster}
    lowest = sorted(roster, key=lambda p: (total[p], p))[:DROPS_TRIED]

    def cost(player: str) -> tuple[float, float, str]:
        others = [p for p in roster if p != player]
        return (-sum(lineup_total(view, others, w) for w in weeks), total[player], player)

    return min(lowest, key=cost)


def _seats_filled(view: SeatView, roster: Set[str]) -> int:
    """How many starting seats ``roster`` can put a player in."""
    worth = dict.fromkeys(roster, 1.0)
    return len(best_lineup(view.seats, sorted(roster), view.positions, worth))


def _covering(view: SeatView, sure: Sequence[str], add: str, earlier: Sequence[Claim]) -> list[str]:
    """Who of ``sure`` can go for ``add``: however the ``earlier`` claims end, the roster
    still fills as many seats as today's. A player with no known position never goes, nor
    one of ``view.frozen``."""
    today = _seats_filled(view, view.roster)
    ends = [
        (view.roster - {c.drop for c in won}) | {c.add for c in won}
        for count in range(len(earlier) + 1)
        for won in combinations(earlier, count)
    ]
    return [
        p
        for p in sure
        if p in view.positions
        and p not in view.frozen
        and all(_seats_filled(view, (r - {p}) | {add}) >= today for r in ends)
    ]


def safe_drop(
    view: SeatView, sure: Sequence[str], add: str, earlier: Sequence[Claim] = ()
) -> str | None:
    """The drop for one claim, good even if claims above it lose. ``sure``: the roster
    less the ``earlier`` claims' drops, with none of their adds. ``None`` when nobody can
    safely go."""
    weeks = view.remaining[:4]
    safe = _covering(view, sure, add, earlier)
    total = {p: rest_of_season(view, p) for p in safe}
    lowest = sorted(safe, key=lambda p: (total[p], p))[:DROPS_TRIED]

    def cost(player: str) -> tuple[float, float, str]:
        others = [p for p in sure if p != player] + [add]
        return (-sum(lineup_total(view, others, w) for w in weeks), total[player], player)

    return min(lowest, key=cost, default=None)


def best_adds(view: SeatView, count: int) -> list[tuple[float, str]]:
    """Free players by points a week they add to the best lineup over the weeks left."""
    top = sorted(view.free, key=lambda p: (-rest_of_season(view, p), p))
    seen: dict[Position, int] = {}
    pool = []
    for player in top:
        position = view.positions[player]
        if seen.get(position, 0) < TRIED_PER_POSITION and rest_of_season(view, player) > 0:
            seen[position] = seen.get(position, 0) + 1
            pool.append(player)
    roster = sorted(view.roster)
    base = sum(lineup_total(view, roster, w) for w in view.remaining)
    out = []
    for player in pool:
        lift = sum(lineup_total(view, [*roster, player], w) for w in view.remaining) - base
        if lift > 0:
            out.append((lift / len(view.remaining), player))
    return sorted(out, key=lambda x: (-x[0], x[1]))[:count]


def _worth_its_drop(view: SeatView, roster: Sequence[str], add: str, drop: str | None) -> bool:
    """Whether the lineups over the weeks left gain by the claim, its drop counted, both if
    the claims above it win (``roster``) and if they lose. Only once games have started:
    then the players free to go may all be good ones."""
    if drop is None or not view.frozen:
        return True

    def total(held: Set[str]) -> float:
        return sum(lineup_total(view, sorted(held), w) for w in view.remaining)

    return all(total((held - {drop}) | {add}) > total(held) for held in (set(roster), view.roster))


def horizon(view: SeatView, teams_left: int | None) -> SeatView:
    """``view`` over the weeks the rule counts: all left, or only the first
    :data:`EARLY_WEEKS` while more than :data:`MOST_TEAMS` teams are in."""
    if teams_left is None or teams_left <= MOST_TEAMS:
        return view
    return replace(view, remaining=view.remaining[:EARLY_WEEKS])


def simple_claims(view: SeatView, teams_left: int | None = None) -> list[Claim]:
    """The claims, most wanted first. Each add assumes those before it won; each drop
    does not (:func:`safe_drop`). ``gain`` is points a week. ``teams_left``: how many are
    still in; more than :data:`MOST_TEAMS` counts the lift over four weeks only."""
    view = horizon(view, teams_left)
    money = view.budget or 0
    out: list[Claim] = []
    roster = list(view.roster)
    sure = list(view.roster)
    for _ in range(MOST_LOOKED_AT):
        if len(out) == MOST_CLAIMS:
            break
        found = best_adds(replace(view, roster=frozenset(roster)), 1)
        if not found or money <= 0:
            break
        lift, add = found[0]
        drop = safe_drop(view, sure, add, out) if len(roster) >= view.roster_cap else None
        if drop is None and len(roster) >= view.roster_cap:
            break
        view = replace(view, free=view.free - {add})
        if not _worth_its_drop(view, roster, add, drop):
            continue
        bid = max(1, round(money * BID_SHARE)) if lift >= WORTH_A_SHARE else 1
        out.append(Claim(add, drop, bid, lift))
        money -= bid
        sure = [p for p in sure if p != drop]
        roster = [p for p in roster if p != drop] + [add]
    return out


def guillotine_bids(
    snapshot: EspnWaiverSnapshot,
    state: EliminationState,
    started: frozenset[str] = frozenset(),
    statuses: Mapping[int, SleeperStatus] | None = None,
    byes: Mapping[str, int] | None = None,
    games: WeekLines | None = None,
    read_at: datetime | None = None,
    sleeper: Mapping[int, float] | None = None,
    settled: frozenset[str] = frozenset(),
    returns: Sequence[IrReturn] = (),
    frozen: frozenset[str] = frozenset(),
    locked: Mapping[str, RosterSlot] | None = None,
) -> tuple[LiveMove, ...] | None:
    """This run's claims for the person's team in an ESPN Knockout league.

    ``None`` when the rule has nothing to say, so the usual moves stand: no FAAB money
    known for the team, the season decided, or the person's team out. With more than
    :data:`MOST_TEAMS` teams in, the lift counts over four weeks (:func:`horizon`). A
    player in ``started`` scores nothing more this week;
    ``statuses``: injury news newer than the ESPN read; ``byes``, ``games``, ``read_at``:
    as for :func:`~ontheclock.waivers.espn.espn_players`. ``settled``: the NFL clubs whose
    playoff seed is settled before week 18 (:mod:`ontheclock.waivers.resting`).
    ``returns``: who has to come out of IR first, and who goes for each of them;
    ``frozen``: players who may not be dropped now. ``locked``: the starters whose game has
    started, by the slot each holds this week.
    """
    setup = guillotine_setup(
        snapshot,
        state,
        started,
        statuses,
        byes,
        games,
        read_at,
        sleeper,
        settled,
        returns,
        frozen,
        locked,
    )
    if setup is None:
        return None
    players, view = setup
    weeks = len(view.remaining)
    return tuple(
        LiveMove(
            add=players[c.add],
            drop=players.get(c.drop) if c.drop else None,
            gain=c.gain * weeks,
            bid=c.bid,
            weeks_left=weeks,
            from_next_week=c.add in started,
        )
        for c in simple_claims(view)
    )


def guillotine_setup(
    snapshot: EspnWaiverSnapshot,
    state: EliminationState,
    started: frozenset[str] = frozenset(),
    statuses: Mapping[int, SleeperStatus] | None = None,
    byes: Mapping[str, int] | None = None,
    games: WeekLines | None = None,
    read_at: datetime | None = None,
    sleeper: Mapping[int, float] | None = None,
    settled: frozenset[str] = frozenset(),
    returns: Sequence[IrReturn] = (),
    frozen: frozenset[str] = frozenset(),
    locked: Mapping[str, RosterSlot] | None = None,
) -> tuple[dict[str, LivePlayer], SeatView] | None:
    """The players and the view over the weeks the rule counts, which :func:`guillotine_bids`
    claims on (the same arguments); ``None`` when the rule has nothing to say."""
    mine = next((t for t in state.alive if t.team_id == snapshot.team_id), None)
    if (
        mine is None
        or mine.budget_left is None
        or len(state.alive) < 2
        or snapshot.period > (snapshot.final_scoring_period or NFL_WEEKS)
    ):
        return None
    players = espn_players(snapshot, statuses, byes, games, read_at, sleeper)
    positions = {i: p.position for i, p in players.items() if p.position is not None}
    names = roster_positions(snapshot.lineup_slot_counts)
    held = {str(p) for t in state.alive for p in t.players}
    live: LiveOutlook = LiveKnowledge(state.week, players)
    if started:
        live = AfterKickoff(live, state.week, started)
    sitting = _likely_to_sit(players, settled)
    knowledge: Outlook = Resting(live, sitting) if sitting else live
    roster = {str(p) for p in mine.players if p not in set(mine.reserve)}
    for back in returns:
        roster.add(back.player.player_id)
        roster -= {p.player_id for p in (back.drop, back.to_ir) if p is not None}
    view = SeatView(
        week=state.week,
        remaining=tuple(range(state.week, state.final_week + 1)),
        roster=frozenset(roster),
        free=frozenset(positions) - held,
        budget=mine.budget_left,
        roster_cap=sum(1 for n in names if n not in NOT_ROSTER),
        seats=lineup_seats(names),
        positions=positions,
        knowledge=knowledge,
        frozen=frozen,
        locked=locked or {},
    )
    view = horizon(view, len(state.alive))
    return players, view
