"""How each player moved through a league this season (issue #2308): drafted, claimed,
dropped and traded, and what he did for each team that held him.

The weekly rosters are the truth and the moves explain them: a stay is what the rosters
show, in finished weeks only, and one that no move accounts for (a commissioner's change)
is just "joined". A player added and dropped within a week is on no roster: the steps
show, a stay doesn't.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from ontheclock.transactions.draft import DraftPick
from ontheclock.transactions.grade import Move, MoveKind, SeasonData

StepKind = Literal["drafted", "kept", "claimed", "added", "dropped", "traded", "joined"]
Bids = Mapping[tuple[int, int, str], int]
"""(week, team, player) -> what the winning waiver claim bid."""


@dataclass(frozen=True)
class Step:
    kind: StepKind
    week: int
    """0: the draft."""
    team: int
    """The team that got him, or that dropped him."""
    other: int | None = None
    """A trade: the team that gave him."""
    round: int | None = None
    pick: int | None = None
    price: int | None = None
    """An auction price, or a waiver bid."""


@dataclass(frozen=True)
class Stay:
    team: int
    first: int
    last: int
    started: int
    """Weeks in the lineup."""
    points: float
    """His points in those weeks."""
    bench: float
    """His points in the weeks he sat."""


@dataclass(frozen=True)
class PlayerPath:
    steps: tuple[Step, ...]
    stays: tuple[Stay, ...]


def _drafted(picks: Iterable[DraftPick], auction: bool) -> dict[str, Step]:
    return {
        p.player: Step(
            "kept" if p.keeper else "drafted",
            0,
            p.team,
            round=None if auction else p.round,
            pick=None if auction else p.pick_no,
            price=p.amount if auction else None,
        )
        for p in picks
    }


def _steps_of(move: Move, bids: Bids) -> Iterable[tuple[str, Step]]:
    teams = [side.team for side in move.sides]
    for side in move.sides:
        for player in side.gets:
            if move.kind is MoveKind.TRADE:
                other = next((t for t in teams if t != side.team), None)
                yield player, Step("traded", move.week, side.team, other=other)
                continue
            kind: StepKind = "claimed" if move.kind is MoveKind.WAIVER else "added"
            price = bids.get((move.week, side.team, player))
            yield player, Step(kind, move.week, side.team, price=price)
        if move.kind is not MoveKind.TRADE:
            for player in side.gives:
                yield player, Step("dropped", move.week, side.team)


def _order(steps: list[Step]) -> list[Step]:
    """By week. In one week a drop comes first (the other team then picks him up), unless
    the same team took him that week too."""
    took = {(s.week, s.team) for s in steps if s.kind in ("claimed", "added")}

    def key(step: Step) -> tuple[int, int]:
        if step.kind != "dropped":
            return step.week, 0 if step.kind == "joined" else 1
        return step.week, 2 if (step.week, step.team) in took else 0

    return sorted(steps, key=key)


def _held(data: SeasonData) -> dict[str, dict[int, int]]:
    """Player -> week -> the team he was on."""
    held: dict[str, dict[int, int]] = defaultdict(dict)
    for week, teams in data.rosters.items():
        for team, players in teams.items():
            for player in players:
                held[player][week] = team
    return held


def _spans(data: SeasonData, weeks: Mapping[int, int]) -> list[tuple[int, list[int]]]:
    """His stays: (team, weeks). A week the team didn't play doesn't end one."""
    spans: list[tuple[int, list[int]]] = []
    open_team: int | None = None
    for week in sorted(data.rosters):
        team = weeks.get(week)
        if team is None:
            if open_team is not None and open_team in data.rosters[week]:
                open_team = None
            continue
        if team == open_team:
            spans[-1][1].append(week)
        else:
            spans.append((team, [week]))
            open_team = team
    return spans


def _stay(data: SeasonData, player: str, team: int, weeks: list[int]) -> Stay:
    started = [w for w in weeks if player in data.starters.get(w, {}).get(team, ())]
    scored = {w: data.points.get(w, {}).get(player, 0.0) for w in weeks}
    return Stay(
        team,
        weeks[0],
        weeks[-1],
        len(started),
        round(sum(scored[w] for w in started), 1),
        round(sum(v for w, v in scored.items() if w not in started), 1),
    )


def _unexplained(stays: list[Stay], steps: list[Step]) -> list[Step]:
    """A "joined" step for each stay that no draft pick, claim, add or trade accounts for."""
    found: list[Step] = []
    ended = 0
    for stay in stays:
        explained = any(
            s.kind != "dropped" and s.team == stay.team and ended <= s.week <= stay.first
            for s in steps
        )
        if not explained:
            found.append(Step("joined", stay.first, stay.team))
        ended = stay.last
    return found


def paths_of(
    data: SeasonData,
    moves: Iterable[Move],
    picks: Iterable[DraftPick] = (),
    *,
    bids: Bids | None = None,
    auction: bool = False,
) -> dict[str, PlayerPath]:
    """Every player who was drafted, moved or on a team, by his number."""
    steps: dict[str, list[Step]] = defaultdict(list)
    for player, step in _drafted(picks, auction).items():
        steps[player].append(step)
    for move in sorted(moves, key=lambda m: m.week):
        for player, step in _steps_of(move, bids or {}):
            steps[player].append(step)
    held = _held(data)
    paths: dict[str, PlayerPath] = {}
    for player in steps.keys() | held.keys():
        stays = [_stay(data, player, t, w) for t, w in _spans(data, held.get(player, {}))]
        known = steps.get(player, [])
        all_steps = _order([*known, *_unexplained(stays, known)])
        paths[player] = PlayerPath(tuple(all_steps), tuple(stays))
    return paths
