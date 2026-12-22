"""Does the survival engine help? Made-up guillotine leagues on real NFL seasons.

Twelve teams draft on preseason projections, then from week 5 the lowest score each week
is out, its players go to a blind-bid run, and two teams play week 15. One seat tries an
"arm" (no claims, today's helper, a simple rule, the engine); rivals follow habits the
engine knows nothing of. Every arm knows only what was known before each week.

Weeks are scored with real results, *dealt* anew in each world: each player's season goes
to one of the six nearest players by preseason projection at his position. Leagues on one
season share its luck; the deals let a range see it.

Run (weekly stats and preseason projections as Sleeper's payloads, ``{season}-wNN.json``
and ``pre-{season}.json``)::

    python -m ontheclock.waivers.survival_backtest --data DIR --season 2023 \\
        --phase late --deals 10 --leagues 60 --out results.jsonl

The pass rule is in issue #554; results in docs/WAIVERS.md.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.backtest.scoring import league_scoring, points_by_player
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers import survival as sv
from ontheclock.waivers.cli import _payload, _weekly
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Knowledge, Outlook
from ontheclock.waivers.replay import Claim, SeatView, best_lineup
from ontheclock.waivers.stats import SeasonStats

SEATS = tuple(
    RosterSlot(x) for x in ("QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "FLEX")
)  # ESPN's Knockout lineup
CAP = 13
TEAMS = 12
BUDGET = 1000
FIRST_WEEK = 5
LAST_WEEK = 15
LATE_TEAMS = 6
DEAL = 6
STYLES = ("low", "helper", "big", "steady")
ARMS = ("none", "today", "simple", "engine")
CHECKS = ("shuffled", "random", "cheat")
TEST_SETTINGS = sv.Settings(
    check_assumptions=False,  # reporting only: neither changes the claims
    money_points=False,
    time_limit=60.0,  # never binds: a result must not depend on the machine
)


def deal(
    weekly: Sequence[Sequence[SleeperStatRow]],
    preseason: Sequence[SleeperStatRow],
    rng: np.random.Generator,
) -> tuple[list[list[SleeperStatRow]], list[SleeperStatRow]]:
    """Each player takes the season (results and team) of one of the :data:`DEAL`
    players nearest him by preseason projection at his position, one to one."""
    points = points_by_player(preseason, ppr=1.0)
    by_position: dict[str, list[SleeperStatRow]] = {}
    for row in preseason:
        if row.player is not None and row.player.position and row.player_id in points:
            by_position.setdefault(row.player.position, []).append(row)
    takes: dict[str, SleeperStatRow] = {}
    """Donor id -> who gets his season."""
    teams: dict[str, str | None] = {}
    for position in sorted(by_position):
        rows = sorted(by_position[position], key=lambda r: (-points[r.player_id], r.player_id))
        for start in range(0, len(rows), DEAL):
            block = rows[start : start + DEAL]
            for donor, taker in zip(block, rng.permutation(len(block)), strict=True):
                takes[donor.player_id] = block[taker]
                teams[block[taker].player_id] = donor.player.team if donor.player else None

    def moved(row: SleeperStatRow) -> SleeperStatRow:
        taker = takes.get(row.player_id)
        if taker is None:
            return row
        return row.model_copy(update={"player_id": taker.player_id, "player": taker.player})

    new_preseason = []
    for row in preseason:
        team = teams.get(row.player_id)
        if row.player is not None and team is not None:
            row = row.model_copy(
                update={"player": row.player.model_copy(update={"team": team}), "team": team}
            )
        new_preseason.append(row)
    return [[moved(r) for r in rows] for rows in weekly], new_preseason


@dataclass(frozen=True)
class Season:
    stats: SeasonStats
    knowledge: Knowledge

    @classmethod
    def build(
        cls,
        weekly: Sequence[Sequence[SleeperStatRow]],
        preseason: Sequence[SleeperStatRow],
    ) -> Season:
        stats = SeasonStats.build(weekly, preseason, league_scoring(1.0))
        return cls(stats, Knowledge(stats))

    def known_players(self) -> frozenset[str]:
        p = self.stats.positions
        lineup = {Position.QB, Position.RB, Position.WR, Position.TE}
        return frozenset(i for i, q in p.items() if q in lineup)


def draft(season: Season, rng: np.random.Generator) -> list[list[str]]:
    """A snake draft by preseason points over replacement, each team's taste a bit off."""
    stats = season.stats
    ranked: dict[Position, list[tuple[float, str]]] = {}
    for player, points in stats.preseason.items():
        position = stats.positions.get(player)
        if position in (Position.QB, Position.RB, Position.WR, Position.TE) and points > 0:
            ranked.setdefault(position, []).append((points, player))
    starters = {Position.QB: 1, Position.RB: 3, Position.WR: 3, Position.TE: 1}
    value: dict[str, float] = {}
    for position, players in ranked.items():
        players.sort(reverse=True)
        replacement = players[min(len(players) - 1, TEAMS * starters[position])][0]
        for points, player in players:
            value[player] = points - replacement
    board = sorted(value, key=lambda p: (-value[p], p))[:300]
    rank = {p: i + 1 for i, p in enumerate(board)}
    most = {Position.QB: 2, Position.RB: 6, Position.WR: 7, Position.TE: 2}
    rosters: list[list[str]] = [[] for _ in range(TEAMS)]
    taken: set[str] = set()
    for rnd in range(CAP):
        for team in range(TEAMS) if rnd % 2 == 0 else reversed(range(TEAMS)):
            held = [stats.positions[p] for p in rosters[team]]
            missing = [q for q in (Position.QB, Position.TE) if q not in held]
            pool = [
                p
                for p in board
                if p not in taken
                and held.count(stats.positions[p]) < most[stats.positions[p]]
                and (len(missing) < CAP - rnd or stats.positions[p] in missing)
            ][:30]
            scores = [rank[p] * float(np.exp(rng.normal(0, 0.2))) for p in pool]
            pick = pool[int(np.argmin(scores))]
            rosters[team].append(pick)
            taken.add(pick)
    return rosters


@dataclass
class State:
    week: int
    rosters: list[list[str]]
    cash: list[int]
    order: list[int]
    """Waiver order, best first."""
    alive: list[bool]
    released: frozenset[str] = frozenset()

    def copy(self) -> State:
        return State(
            self.week,
            [list(r) for r in self.rosters],
            list(self.cash),
            list(self.order),
            list(self.alive),
            self.released,
        )

    @property
    def living(self) -> list[int]:
        return [t for t in range(TEAMS) if self.alive[t]]


def _view(season: Season, state: State, team: int) -> SeatView:
    held = frozenset(p for r in state.rosters for p in r)
    return SeatView(
        week=state.week,
        remaining=tuple(range(state.week, LAST_WEEK + 1)),
        roster=frozenset(state.rosters[team]),
        free=season.known_players() - held,
        budget=state.cash[team],
        roster_cap=CAP,
        seats=SEATS,
        positions=season.stats.positions,
        knowledge=season.knowledge,
    )


def _lineup_total(view: SeatView, roster: Sequence[str], week: int) -> float:
    worth = {p: view.knowledge.outlook(p, week, view.week) for p in roster}
    return sum(worth[p] for p in best_lineup(view.seats, roster, view.positions, worth))


def _rest(view: SeatView, player: str) -> float:
    return sum(view.knowledge.outlook(player, w, view.week) for w in view.remaining)


def _drop(view: SeatView, roster: Sequence[str]) -> str | None:
    """Nobody with a spot free; else the player the lineups over the weeks left miss least."""
    if len(roster) < view.roster_cap:
        return None
    weeks = view.remaining[:4]
    total = {p: _rest(view, p) for p in roster}
    lowest = sorted(roster, key=lambda p: (total[p], p))[:5]

    def cost(player: str) -> tuple[float, float, str]:
        others = [p for p in roster if p != player]
        return (-sum(_lineup_total(view, others, w) for w in weeks), total[player], player)

    return min(lowest, key=cost)


def best_adds(view: SeatView, count: int) -> list[tuple[float, str]]:
    """Free players by points a week they add to the best lineup over the weeks left."""
    top = sorted(view.free, key=lambda p: (-_rest(view, p), p))
    seen: dict[Position, int] = {}
    pool = []
    for player in top:
        position = view.positions[player]
        if seen.get(position, 0) < 4 and _rest(view, player) > 0:
            seen[position] = seen.get(position, 0) + 1
            pool.append(player)
    roster = sorted(view.roster)
    base = sum(_lineup_total(view, roster, w) for w in view.remaining)
    out = []
    for player in pool:
        lift = sum(_lineup_total(view, [*roster, player], w) for w in view.remaining) - base
        if lift > 0:
            out.append((lift / len(view.remaining), player))
    return sorted(out, key=lambda x: (-x[0], x[1]))[:count]


def simple_claims(view: SeatView) -> list[Claim]:
    money, out = view.budget or 0, []
    roster = list(view.roster)
    for _ in range(3):
        found = best_adds(replace(view, roster=frozenset(roster)), 1)
        if not found or money <= 0:
            break
        lift, add = found[0]
        bid = max(1, round(money * 0.25)) if lift >= 2 else 1
        drop = _drop(view, roster)
        out.append(Claim(add, drop, bid, lift))
        money -= bid
        roster = [p for p in roster if p != drop] + [add]
        view = replace(view, free=view.free - {add})
    return out


def rival_claims(
    style: str, season: Season, state: State, team: int, rng: np.random.Generator
) -> list[Claim]:
    if rng.random() < 0.25 or state.cash[team] <= 0:
        return []
    view = _view(season, state, team)
    money = state.cash[team]
    share = float(rng.random())
    if style == "helper":
        return list(Helper().claims(view))
    if style == "big":
        released = [p for p in state.released if p in view.free]
        if not released:
            return []
        add = max(released, key=lambda p: (_rest(view, p), p))
        return [Claim(add, _drop(view, sorted(view.roster)), round(money * (0.2 + 0.3 * share)))]
    found = best_adds(view, 1)
    if not found:
        return []
    bid = 1 if style == "low" else max(1, round(money * (0.05 + 0.1 * share)))
    return [Claim(found[0][1], _drop(view, sorted(view.roster)), bid)]


class Shuffled:
    """A dummy that must fail: each player's outlook is another's at his position."""

    def __init__(self, base: Knowledge, seed: int) -> None:
        rng = np.random.default_rng(seed)
        by_position: dict[Position, list[str]] = {}
        for player in sorted(base.stats.preseason):
            if (position := base.stats.positions.get(player)) is not None:
                by_position.setdefault(position, []).append(player)
        self.base = base
        self.swap: dict[str, str] = {}
        for players in by_position.values():
            for player, other in zip(players, rng.permutation(players), strict=True):
                self.swap[player] = str(other)

    def per_game(self, player_id: str, week: int) -> float:
        return self.base.per_game(self.swap.get(player_id, player_id), week)

    def expected(self, player_id: str, week: int) -> float:
        return self.base.expected(self.swap.get(player_id, player_id), week)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return self.base.outlook(self.swap.get(player_id, player_id), week, now)


class Cheat:
    """Told the coming scores: the test must see this help, or it can see nothing."""

    def __init__(self, stats: SeasonStats) -> None:
        self.stats = stats

    def per_game(self, player_id: str, week: int) -> float:
        return self.stats.week_points(week).get(player_id, 0.0)

    def expected(self, player_id: str, week: int) -> float:
        return self.per_game(player_id, week)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        return self.per_game(player_id, week)


def engine_state(season: Season, state: State, seat: int) -> sv.Elimination:
    teams = tuple(
        sv.AliveTeam(t, state.cash[t], state.order.index(t) + 1, tuple(state.rosters[t]))
        for t in state.living
    )
    held = frozenset(p for r in state.rosters for p in r)
    return sv.Elimination(
        state.week, LAST_WEEK, SEATS, CAP, teams, seat,
        season.known_players() - held, season.stats.positions,
    )  # fmt: skip


@dataclass
class Odds:
    """One forecast of going out this week, and what happened."""

    week: int
    teams: int
    said: dict[int, float] = field(default_factory=dict)


def arm_claims(
    arm: str, season: Season, state: State, seat: int, seed: int, odds: list[Odds]
) -> list[Claim]:
    if arm == "none" or state.cash[seat] < 0:
        return []
    if arm in ("today", "simple"):
        view = _view(season, state, seat)
        return list(Helper().claims(view)) if arm == "today" else simple_claims(view)
    knowledge: Outlook = season.knowledge
    assumptions = None
    if arm == "shuffled":
        knowledge = Shuffled(season.knowledge, seed)
    elif arm == "cheat":
        knowledge = Cheat(season.stats)
        assumptions = sv.Assumptions(projection_error=0.0, spread_scale=0.05)
    settings = replace(TEST_SETTINGS, seed=seed)
    answer = sv.plan(
        engine_state(season, state, seat), knowledge, assumptions=assumptions, settings=settings
    )
    claims = [Claim(c.add, c.drop, c.bid) for c in answer.claims]
    if arm == "engine":
        odds.append(Odds(state.week, len(state.living), dict(answer.out_this_week)))
    if arm == "random":
        rng = np.random.default_rng([seed, 9])
        view = _view(season, state, seat)
        pool = sorted(view.free, key=lambda p: (-_rest(view, p), p))[:40]
        picks = rng.choice(len(pool), size=len(claims), replace=False)
        claims = [replace(c, add=pool[int(i)]) for c, i in zip(claims, picks, strict=True)]
    return claims


def settle(state: State, claims: Mapping[int, Sequence[Claim]]) -> None:
    """The blind-bid run: highest bid first, ties to the better waiver order; a winner
    goes to the back of the order."""
    queue = [(-c.bid, t, n, c) for t, ours in claims.items() for n, c in enumerate(ours)]
    held = {p for r in state.rosters for p in r}
    while queue:
        best = min(queue, key=lambda x: (x[0], state.order.index(x[1]), x[2]))
        queue.remove(best)
        _, team, _, claim = best
        roster = state.rosters[team]
        if claim.add in held or claim.bid > state.cash[team]:
            continue
        if claim.drop is not None and claim.drop not in roster:
            continue
        if claim.drop is None and len(roster) >= CAP:
            continue
        if claim.drop is not None:
            roster.remove(claim.drop)
            held.discard(claim.drop)
        roster.append(claim.add)
        held.add(claim.add)
        state.cash[team] -= claim.bid
        state.order.remove(team)
        state.order.append(team)


def free_pickups(season: Season, state: State) -> None:
    """Every living team fills this week's worst hole, if a free player lifts its best
    lineup by more than a point."""
    week = state.week
    held = {p for r in state.rosters for p in r}
    worth = {p: season.knowledge.expected(p, week) for p in season.known_players()}
    for team in [t for t in state.order if state.alive[t]]:
        roster = state.rosters[team]
        best: tuple[float, str] | None = None
        base = sum(worth[p] for p in best_lineup(SEATS, roster, season.stats.positions, worth))
        top: dict[Position, str] = {}
        for p in sorted(worth, key=lambda p: (-worth[p], p)):
            if p not in held:
                top.setdefault(season.stats.positions[p], p)
        for player in top.values():
            trial = [*roster, player]
            lift = (
                sum(worth[p] for p in best_lineup(SEATS, trial, season.stats.positions, worth))
                - base
            )
            if lift > 1 and (best is None or lift > best[0]):
                best = (lift, player)
        if best is None:
            continue
        drop = _drop(_view(season, state, team), roster)
        if drop is not None:
            roster.remove(drop)
            held.discard(drop)
        roster.append(best[1])
        held.add(best[1])


def play_week(season: Season, state: State, claims: Mapping[int, Sequence[Claim]]) -> int | None:
    """Run, pickups, lineups, scores. Returns the team knocked out (``None`` in the last
    week, when the best score wins and everyone else is out)."""
    settle(state, claims)
    free_pickups(season, state)
    week = state.week
    points = season.stats.week_points(week)
    scores: dict[int, float] = {}
    for team in state.living:
        roster = state.rosters[team]
        worth = {p: season.knowledge.expected(p, week) for p in roster}
        lineup = best_lineup(SEATS, roster, season.stats.positions, worth)
        scores[team] = sum(points.get(p, 0.0) for p in lineup)
    state.week += 1
    if week >= LAST_WEEK or len(scores) <= 2:
        winner = max(scores, key=lambda t: (scores[t], -state.order.index(t)))
        for team in scores:
            state.alive[team] = team == winner
        return None
    out = min(scores, key=lambda t: (scores[t], -state.order.index(t)))
    state.alive[out] = False
    state.released = frozenset(state.rosters[out])
    state.rosters[out] = []
    return out


@dataclass(frozen=True)
class Table:
    """One league: its habits and its dice, the same for every arm."""

    season: Season
    styles: tuple[str, ...]
    key: tuple[int, ...]

    def rival(self, state: State, team: int) -> list[Claim]:
        rng = np.random.default_rng([*self.key, state.week, team])
        return rival_claims(self.styles[team], self.season, state, team, rng)

    def week(self, state: State, seat: int | None, arm: str, odds: list[Odds]) -> int | None:
        claims = {}
        for team in state.living:
            if team == seat:
                seed = int(np.random.default_rng([*self.key, state.week]).integers(2**31))
                claims[team] = arm_claims(arm, self.season, state, team, seed, odds)
            else:
                claims[team] = self.rival(state, team)
        return play_week(self.season, state, claims)


def play(table: Table, start: State, seat: int, arm: str, phase: str) -> dict[str, object]:
    """One arm from ``start``: did the seat win the league, and the forecasts made."""
    state = start.copy()
    odds: list[Odds] = []
    record = []
    while state.alive[seat] and len(state.living) > 1:
        use = arm
        if phase == "early" and len(state.living) <= LATE_TEAMS:
            use = "today"
        made = len(odds)
        out = table.week(state, seat, use, odds)
        if len(odds) > made:
            forecast = odds[-1]
            # The last week puts out everyone but the winner: it counts too.
            gone = [out] if out is not None else [t for t in forecast.said if not state.alive[t]]
            record.append([forecast.week, forecast.teams, forecast.said, gone])
    return {"won": int(state.alive[seat]), "odds": record}


def league(
    season: Season, key: tuple[int, ...], phase: str, arms: Sequence[str]
) -> dict[str, object]:
    rng = np.random.default_rng(list(key))
    rosters = draft(season, rng)
    styles = tuple(STYLES[i] for i in rng.integers(len(STYLES), size=TEAMS))
    table = Table(season, styles, key)
    state = State(
        FIRST_WEEK,
        rosters,
        [BUDGET] * TEAMS,
        [int(t) for t in rng.permutation(TEAMS)],
        [True] * TEAMS,
    )
    if phase == "late":
        while len(state.living) > LATE_TEAMS:
            table.week(state, None, "none", [])
        seat = int(rng.choice(state.living))
    else:
        seat = int(rng.integers(TEAMS))
    return {
        "seat": seat,
        "style": styles[seat],
        "arms": {arm: play(table, state, seat, arm, phase) for arm in arms},
    }


_WORKER: dict[tuple[int, int], Season] = {}


def _job(job: tuple[str, int, int, int, str, tuple[str, ...]]) -> dict[str, object]:
    folder, year, dealt, number, phase, arms = job
    if (season := _WORKER.get((year, dealt))) is None:
        _WORKER.clear()
        weekly = _weekly(Path(folder), str(year))
        preseason = _payload(Path(folder) / f"pre-{year}.json")
        if dealt >= 0:
            weekly, preseason = deal(weekly, preseason, np.random.default_rng([year, dealt]))
        season = _WORKER[year, dealt] = Season.build(weekly, preseason)
    phase_number = 0 if phase == "late" else 1
    result = league(season, (year, max(dealt, 0), number, phase_number), phase, arms)
    return {"season": year, "deal": dealt, "league": number, "phase": phase, **result}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--data", required=True)
    parser.add_argument("--season", type=int, action="append", required=True)
    parser.add_argument("--phase", choices=("late", "early"), required=True)
    parser.add_argument("--deals", type=int, default=10)
    parser.add_argument("--leagues", type=int, default=60)
    parser.add_argument("--arms", default=",".join(ARMS))
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--out", required=True, help="JSON lines; finished leagues are kept")
    args = parser.parse_args(argv)
    arms = tuple(args.arms.split(","))
    if unknown := set(arms) - {*ARMS, *CHECKS}:
        parser.error(f"unknown arms {sorted(unknown)}")
    out = Path(args.out)
    done = set()
    if out.is_file():
        for line in out.read_text().splitlines():
            row = json.loads(line)
            done.add((row["season"], row["deal"], row["league"], row["phase"]))
    jobs = [
        (args.data, year, d, n, args.phase, arms)
        for year in args.season
        for d in range(args.deals)
        for n in range(args.leagues)
        if (year, d, n, args.phase) not in done
    ]
    with out.open("a") as sink, mp.get_context("spawn").Pool(max(1, args.jobs)) as pool:
        for count, row in enumerate(pool.imap_unordered(_job, jobs, chunksize=1), 1):
            sink.write(json.dumps(row) + "\n")
            sink.flush()
            if count % 20 == 0 or count == len(jobs):
                print(f"{count}/{len(jobs)}", file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
