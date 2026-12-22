"""Which waiver rule wins made-up guillotine leagues on real NFL seasons?

Twelve teams draft on preseason projections, then from week 5 the lowest score each week
is out, its players go to a blind-bid run, and two teams play week 15. One seat tries an
"arm" (no claims, today's helper, the simple rule of
:mod:`ontheclock.waivers.guillotine_bids`); rivals follow habits of their own. Every arm
knows only what was known before each week.

Weeks are scored with real results, *dealt* anew in each world: each player's season goes
to one of the six nearest players by preseason projection at his position. Leagues on one
season share its luck; the deals let a range see it.

Run (weekly stats and preseason projections as Sleeper's payloads, ``{season}-wNN.json``
and ``pre-{season}.json``)::

    python -m ontheclock.waivers.guillotine_backtest --data DIR --season 2023 \\
        --phase late --deals 10 --leagues 60 --out results.jsonl

The pass rule is in issue #554; results in docs/WAIVERS.md.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.backtest.scoring import league_scoring, points_by_player
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.cli import _payload, _weekly
from ontheclock.waivers.guillotine_bids import (
    MOST_TEAMS,
    best_adds,
    drop_for,
    rest_of_season,
    simple_claims,
)
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Knowledge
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
DEAL = 6
STYLES = ("low", "helper", "big", "steady")
ARMS = ("none", "today", "simple")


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
        add = max(released, key=lambda p: (rest_of_season(view, p), p))
        return [Claim(add, drop_for(view, sorted(view.roster)), round(money * (0.2 + 0.3 * share)))]
    found = best_adds(view, 1)
    if not found:
        return []
    bid = 1 if style == "low" else max(1, round(money * (0.05 + 0.1 * share)))
    return [Claim(found[0][1], drop_for(view, sorted(view.roster)), bid)]


def arm_claims(arm: str, season: Season, state: State, seat: int) -> list[Claim]:
    if arm == "none":
        return []
    view = _view(season, state, seat)
    return list(Helper().claims(view)) if arm == "today" else simple_claims(view)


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
        drop = drop_for(_view(season, state, team), roster)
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

    def week(self, state: State, seat: int | None, arm: str) -> None:
        claims = {}
        for team in state.living:
            if team == seat:
                claims[team] = arm_claims(arm, self.season, state, team)
            else:
                claims[team] = self.rival(state, team)
        play_week(self.season, state, claims)


def play(table: Table, start: State, seat: int, arm: str, phase: str) -> int:
    """One arm from ``start``: whether the seat won the league."""
    state = start.copy()
    while state.alive[seat] and len(state.living) > 1:
        late = len(state.living) <= MOST_TEAMS
        table.week(state, seat, "today" if phase == "early" and late else arm)
    return int(state.alive[seat])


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
        while len(state.living) > MOST_TEAMS:
            table.week(state, None, "none")
        seat = int(rng.choice(state.living))
    else:
        seat = int(rng.integers(TEAMS))
    return {
        "seat": seat,
        "style": styles[seat],
        "won": {arm: play(table, state, seat, arm, phase) for arm in arms},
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
    if unknown := set(arms) - set(ARMS):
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
