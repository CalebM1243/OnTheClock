"""A made-up league for the story tests: round-robin games, nine seats, six bench players."""

from __future__ import annotations

import random
from dataclasses import dataclass

from ontheclock.domain.enums import Position
from ontheclock.transactions.grade import SeasonData
from ontheclock.transactions.whatif import Game, Schedule
from ontheclock.waivers.replay import lineup_seats

SEATS = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"]
ROSTER = ["QB", "RB", "RB", "WR", "WR", "TE", "RB", "K", "DEF", "QB", "RB", "WR", "WR", "TE", "RB"]
"""The first nine start (the RB at index 6 fills the flex seat); the rest sit."""
POSITION = {p.value: p for p in Position}


@dataclass
class League:
    data: SeasonData
    schedule: Schedule
    names: dict[str, str]
    team_names: dict[int, str]


def round_robin(teams: int, weeks: int, rng: random.Random) -> list[list[tuple[int, int]]]:
    ring = list(range(1, teams + 1))
    rounds = []
    for _ in range(teams - 1):
        rounds.append([(ring[i], ring[teams - 1 - i]) for i in range(teams // 2)])
        ring = [ring[0], ring[-1], *ring[1:-1]]
    rng.shuffle(rounds)
    return [rounds[w % len(rounds)] for w in range(weeks)]


def league(
    seed: int,
    *,
    teams: int = 8,
    weeks: int = 6,
    regular_weeks: int | None = None,
    playoff_teams: int | None = 4,
    games: bool = True,
    median: bool = False,
    ties: bool = False,
) -> League:
    rng = random.Random(seed)  # noqa: S311
    positions: dict[str, Position] = {}
    names: dict[str, str] = {}
    rosters: dict[int, dict[int, frozenset[str]]] = {}
    started: dict[int, dict[int, frozenset[str]]] = {}
    points: dict[int, dict[str, float]] = {}
    nxt = 0
    owned: dict[int, list[tuple[str, bool]]] = {}
    for team in range(1, teams + 1):
        rows = []
        for k, pos in enumerate(ROSTER):
            nxt += 1
            pid = str(nxt)
            positions[pid] = POSITION[pos]
            names[pid] = f"Player {pid}"
            rows.append((pid, k < 9))
        owned[team] = rows
    scored: dict[int, dict[int, float]] = {}
    pairs = round_robin(teams, weeks, rng) if games else []
    for week in range(1, weeks + 1):
        points[week] = {}
        rosters[week], started[week] = {}, {}
        for team, rows in owned.items():
            rosters[week][team] = frozenset(p for p, _ in rows)
            started[week][team] = frozenset(p for p, s in rows if s)
            for p, _ in rows:
                points[week][p] = round(rng.uniform(0, 30), 1)
                if ties:
                    points[week][p] = float(int(points[week][p] // 10) * 10)
        scored[week] = {t: round(sum(points[week][p] for p in started[week][t]), 1) for t in owned}
    sched = [
        Game(w, a, b, scored[w][a], scored[w][b])
        for w, round_ in enumerate(pairs, start=1)
        for a, b in round_
    ]
    medians = scored if median else {}
    schedule = Schedule(
        tuple(sched),
        regular_weeks if regular_weeks is not None else weeks,
        playoff_teams,
        median,
        medians,
    )
    data = SeasonData(
        lineup_seats(SEATS), positions, rosters, points, {w: {} for w in rosters}, started
    )
    return League(data, schedule, names, {})
