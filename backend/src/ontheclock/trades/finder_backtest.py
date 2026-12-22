"""Do suggested trades pay off? (docs/TRADES.md, "Trade ideas")

For one team picked at random in one decision week of a crawled league season, the
finder (:mod:`finder`) suggests its best trade from what was known before that week.
The trade is then paid off with real points over the regular-season weeks left: each
week both rosters, with and without the trade, start the best lineup by that week's own
estimate among the players who played, open seats filled from the waiver wire. Rosters
stay as they were: no later waiver moves or trades.
"""

from __future__ import annotations

import zlib
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from dataclasses import dataclass
from functools import partial
from multiprocessing import get_context
from typing import Protocol

import numpy as np

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.sealed import in_tune_part, is_left_out
from ontheclock.trades.finder import IDEAS_SHOWN, MIN_ROSTER, Idea, find_trades
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.lineup import WIRE_DEPTH
from ontheclock.trades.sleeper import adp_of
from ontheclock.transactions.season import season_input
from ontheclock.waivers.cli import _StatsCache
from ontheclock.waivers.form import FormWeights
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.replay import NOT_ROSTER
from ontheclock.waivers.stats import SeasonStats

DECISION_WEEKS = (4, 6, 8, 10)
ONE_IN = 4
"""One decision week in this many is looked at (by a hash of league and week)."""
MIN_TEAMS_KNOWN = 6
MIN_TEAMS, MAX_TEAMS = 8, 14
MIN_REGULAR_WEEKS = 11
FREE_PER_POSITION = 15
"""Free agents kept at each position, best projected first."""
_PENDING = 3
"""Seasons handed to each worker ahead of time."""


class Estimate(Protocol):
    def __call__(self, player_id: str, week: int) -> float:
        """Points per game as known before ``week``."""
        ...


@dataclass(frozen=True)
class Outcome:
    league: str
    week: int
    offered: bool
    planned_mine: float = 0.0
    planned_theirs: float = 0.0
    real_mine: float = 0.0
    """Real points a week the suggested trade gained the team it was made for."""
    real_theirs: float = 0.0
    team: str = ""
    other: str = ""
    gives: tuple[str, ...] = ()
    gets: tuple[str, ...] = ()
    later: tuple[tuple[float, float], ...] = ()
    """``(real_mine, real_theirs)`` of the second and third ideas, where there were."""


def regular_weeks(season: LeagueSeason) -> int:
    return min(int(season.settings.get("playoff_week_start") or 15) - 1, 17)


def usable(season: LeagueSeason, year: str) -> bool:
    return (
        season.kind == "redraft"
        and season.season == year
        and not season.best_ball
        and MIN_TEAMS <= season.teams <= MAX_TEAMS
        and regular_weeks(season) >= MIN_REGULAR_WEEKS
    )


def decisions(league: str, regular: int) -> list[tuple[int, int]]:
    """``(week, seed)`` of the decision weeks looked at in one league."""
    found = []
    for week in DECISION_WEEKS:
        if week >= regular:
            continue
        seed = zlib.crc32(f"{league}{week}".encode())
        if seed % ONE_IN == 0:
            found.append((week, seed))
    return found


def select(
    seasons: Iterable[LeagueSeason], year: str, part: str, leagues: int
) -> Iterator[LeagueSeason]:
    """The first ``leagues`` usable seasons in order, of them those in ``part``; the
    sealed ones are never read."""
    kept = 0
    for season in seasons:
        if not usable(season, year):
            continue
        key = _Key(season.league_hash)
        if is_left_out(season.season, season.league_hash):
            continue
        kept += 1
        if in_tune_part(key) == (part == "tune"):
            yield season
        if kept >= leagues:
            return


@dataclass(frozen=True)
class _Key:
    draft_hash: str


def payoff(
    league: TradeLeague,
    stats: SeasonStats,
    estimate: Estimate,
    before: Collection[str],
    after: Collection[str],
) -> float:
    """Real points a week the roster ``after`` gained on ``before`` from the decision
    week to the end of the regular season. ``estimate(player, week)``: points per game
    as known before that week."""
    positions = {p: x.position for p, x in league.players.items() if x.position is not None}
    seats = sorted(league.seats, key=lambda s: len(s.eligible))
    total, weeks = 0.0, 0
    for week in range(league.week, league.regular_weeks + 1):
        real = stats.week_points(week)
        believed, got = _wire(league.free, positions, real, partial(estimate, week=week))
        worth = {p: estimate(p, week) for p in {*before, *after} if p in real and p in positions}
        total += _started(seats, after, positions, worth, real, believed, got)
        total -= _started(seats, before, positions, worth, real, believed, got)
        weeks += 1
    return total / max(1, weeks)


def _wire(
    free: Collection[str],
    positions: dict[str, Position],
    real: Mapping[str, float],
    estimate: Callable[[str], float],
) -> tuple[dict[Position, float], dict[Position, float]]:
    """What the best free agents who played were believed worth, and really scored."""
    by_position: dict[Position, list[tuple[float, str]]] = {}
    for player in sorted(free):
        if player in real and player in positions:
            by_position.setdefault(positions[player], []).append((estimate(player), player))
    believed, got = {}, {}
    for position, players in by_position.items():
        top = sorted(players, key=lambda x: -x[0])[:WIRE_DEPTH]
        believed[position] = sum(v for v, _ in top) / len(top)
        got[position] = sum(real[p] for _, p in top) / len(top)
    return believed, got


def _started(
    seats: Sequence[RosterSlot],
    roster: Collection[str],
    positions: dict[str, Position],
    worth: Mapping[str, float],
    real: Mapping[str, float],
    believed: Mapping[Position, float],
    got: Mapping[Position, float],
) -> float:
    """Real points of the lineup ``roster`` would have started on ``worth``."""
    left = sorted(p for p in roster if p in worth)
    total = 0.0
    for seat in seats:
        eligible = [p for p in Position if p in seat.eligible]
        if not eligible:
            continue
        wire = max(eligible, key=lambda p: believed.get(p, 0.0))
        best, chosen = believed.get(wire, 0.0), None
        for player in left:
            if positions[player] in seat.eligible and worth[player] > best:
                best, chosen = worth[player], player
        if chosen is None:
            total += got.get(wire, 0.0)
        else:
            left.remove(chosen)
            total += real[chosen]
    return total


@dataclass(frozen=True)
class Past:
    """One season ready to decide in: what is the same for every decision week."""

    season: LeagueSeason
    stats: SeasonStats
    knowledge: Knowledge
    universe: Sequence[str]
    """Everyone ever rostered, and the best projected free agents at each position."""


def _past(
    season: LeagueSeason,
    stats: SeasonStats,
    form_weights: Mapping[Position, FormWeights] | None = None,
) -> Past:
    knowledge = Knowledge(stats, form_weights=form_weights)
    ever = {p for week in season.weeks for t in week.teams for p in t.players}
    free: dict[Position, list[tuple[float, str]]] = {}
    for player, position in stats.positions.items():
        if player not in ever:
            rate = max(knowledge.per_game(player, 5), knowledge.per_game(player, 9))
            free.setdefault(position, []).append((rate, player))
    universe = [p for p in ever if p in stats.positions]
    for found in free.values():
        universe += [p for _, p in sorted(found, reverse=True)[:FREE_PER_POSITION]]
    return Past(season, stats, knowledge, sorted(universe))


def decide(
    season: LeagueSeason,
    stats: SeasonStats,
    preseason_rows: Sequence[SleeperStatRow],
) -> list[Outcome]:
    """The finder's suggestions in one league season, each paid off."""
    return [_pay(*found) for found in decision_points(season, stats, preseason_rows)]


def decision_points(
    season: LeagueSeason,
    stats: SeasonStats,
    preseason_rows: Sequence[SleeperStatRow],
    form_weights: Mapping[Position, FormWeights] | None = None,
) -> list[tuple[TradeLeague, Past, str]]:
    """The league as it stood before each decision week looked at, what is known then,
    and the team the suggestion is for."""
    regular = regular_weeks(season)
    looked = decisions(season.league_hash, regular)
    if not looked:
        return []
    try:
        data, _ = season_input(season, stats.positions)
    except ValueError:
        return []
    if min(data.rosters, default=9) > 1:
        return []
    past = _past(season, stats, form_weights)
    superflex = sum(p in ("QB", "SUPER_FLEX") for p in season.roster_positions) > 1
    adp = adp_of(preseason_rows, ppr=stats.points_per_reception, superflex=superflex)
    players = {
        p: LivePlayer(p, p, stats.positions[p], None, None, 0.0, stats.preseason.get(p, 0.0))
        for p in past.universe
    }
    cap = sum(1 for p in season.roster_positions if p not in NOT_ROSTER)
    found = []
    for week, seed in looked:
        if week - 1 not in data.rosters:
            continue
        rosters = data.rosters[week - 1]
        known = sorted(t for t, r in rosters.items() if sum(p in players for p in r) >= MIN_ROSTER)
        if len(known) < MIN_TEAMS_KNOWN:
            continue
        team = str(np.random.default_rng(seed).choice(known))
        league = TradeLeague(
            week=week,
            regular_weeks=regular,
            playoff_teams=0,
            playoff_weeks=0,
            seats=data.seats,
            roster_cap=cap,
            players=players,
            teams=tuple(
                TradeTeam(str(t), f"Team {t}", tuple(sorted(rosters[t]))) for t in sorted(rosters)
            ),
            free=frozenset(players) - {p for r in rosters.values() for p in r},
            outlook=past.knowledge,
            adp=adp,
        )
        found.append((league, past, team))
    return found


def paid(league: TradeLeague, past: Past, idea: Idea) -> tuple[float, float]:
    """Real points a week the trade gained the team it was made for, and the other."""
    rosters = {t.team_id: frozenset(t.players) for t in league.teams}
    gains = []
    for side, gives, gets in (
        (idea.sides[0], idea.gives, idea.gets),
        (idea.sides[1], idea.gets, idea.gives),
    ):
        before = rosters[side.team_id]
        after = ((before - set(gives)) | set(gets)) - set(side.dropped)
        gains.append(payoff(league, past.stats, past.knowledge.per_game, before, after))
    return gains[0], gains[1]


def _pay(league: TradeLeague, past: Past, team: str) -> Outcome:
    ideas = find_trades(league, team)
    name, week = past.season.league_hash, league.week
    if not ideas:
        return Outcome(name, week, offered=False, team=team)
    idea = ideas[0]
    gains = paid(league, past, idea)
    return Outcome(
        name,
        week,
        True,
        idea.mine_per_week,
        idea.theirs_per_week,
        gains[0],
        gains[1],
        team,
        idea.team_id,
        idea.gives,
        idea.gets,
        tuple(paid(league, past, other) for other in ideas[1:]),
    )


_worker: tuple[_StatsCache, Sequence[SleeperStatRow]] | None = None


def _start(weekly: list[list[SleeperStatRow]], preseason: list[SleeperStatRow]) -> None:
    global _worker
    _worker = _StatsCache(weekly, preseason), preseason


def _work(season: LeagueSeason) -> list[Outcome]:
    if _worker is None:
        raise RuntimeError("the worker was not started")
    stats_for, preseason = _worker
    return decide(season, stats_for(season), preseason)


def run_finder_backtest(
    seasons: Iterable[LeagueSeason],
    weekly: list[list[SleeperStatRow]],
    preseason: list[SleeperStatRow],
    *,
    workers: int = 1,
) -> list[Outcome]:
    """Every decision of ``seasons`` (:func:`select` them first), in a fixed order."""
    if workers <= 1:
        _start(weekly, preseason)
        found = [o for s in seasons for o in _work(s)]
    else:
        found = []
        with ProcessPoolExecutor(
            workers,
            mp_context=get_context("fork"),
            initializer=_start,
            initargs=(weekly, preseason),
        ) as pool:
            pending: set[Future[list[Outcome]]] = set()
            for season in seasons:
                pending.add(pool.submit(_work, season))
                if len(pending) >= workers * _PENDING:
                    done, pending = wait(pending, return_when=FIRST_COMPLETED)
                    found += [o for f in done for o in f.result()]
            found += [o for f in pending for o in f.result()]
    return sorted(found, key=lambda o: (o.league, o.week))


def summary(outcomes: Sequence[Outcome], *, draws: int = 1000) -> str:
    """Means per week over the suggestions, with 95% ranges that resample leagues."""
    offered = [o for o in outcomes if o.offered]
    lines = [f"team-weeks {len(outcomes)}, with a suggestion {len(offered)}"]
    if not offered:
        return lines[0]
    for name, values in (
        ("planned, you", [o.planned_mine for o in offered]),
        ("planned, other team", [o.planned_theirs for o in offered]),
        ("real, you", [o.real_mine for o in offered]),
        ("real, other team", [o.real_theirs for o in offered]),
    ):
        lines.append(_line(name, offered, values, draws))
    for rank in range(2, IDEAS_SHOWN + 1):
        found = [o for o in offered if len(o.later) >= rank - 1]
        if not found:
            break
        lines.append(f"idea {rank}: {len(found)} team-weeks had one")
        for name, side in (("you", 0), ("other team", 1)):
            values = [o.later[rank - 2][side] for o in found]
            lines.append(_line(f"idea {rank} real, {name}", found, values, draws))
    return "\n".join(lines)


def _line(name: str, rows: Sequence[Outcome], values: Sequence[float], draws: int) -> str:
    """The mean of ``values`` (one a row) with its range over leagues."""
    _, league = np.unique([o.league for o in rows], return_inverse=True)
    weights = np.random.default_rng(0).exponential(size=(draws, league.max() + 1))[:, league]
    x = np.array(values)
    low, high = np.percentile(weights @ x / weights.sum(1), [2.5, 97.5])
    return f"{name}: {x.mean():+.2f} points a week [{low:+.2f}, {high:+.2f}]"
