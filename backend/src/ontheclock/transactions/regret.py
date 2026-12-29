"""Lineup regret: the points a team left on its bench.

Each week a team's best legal lineup, in hindsight, from the players it really held is
compared with the lineup it started. The gap is that week's **regret**. A **lost win** is
a week the team lost but would have won had it started its best lineup (the opponent's
real score stands). Bye-week and injured starters are not special cases: whoever scored
nothing simply is not in the best lineup.

This is a hindsight bound, so it is generous: it ignores that a game locks at kickoff
(a manager could not swap a Sunday player after his game started) and that nobody knows
who will score. It is a picture of what was on the roster, not a judgement of each pick.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace

from ontheclock.backtest.scoring import _assign
from ontheclock.domain.enums import Position
from ontheclock.transactions.defenders import seated_as
from ontheclock.transactions.grade import SeasonData
from ontheclock.transactions.whatif import Schedule, weeks_of
from ontheclock.waivers.rules import IDP_SLOTS

MAX_NAMES = 4
TOP_BLUNDERS = 8
NOT_REGRET = 0.05
"""Gaps smaller than this are rounding noise (equal-scoring players)."""


@dataclass(frozen=True)
class WeekRegret:
    week: int
    actual: float
    best: float
    regret: float
    opponent: int | None
    lost_win: bool


@dataclass(frozen=True)
class BestMan:
    """The player who scored the most while in a team's starting lineup."""

    player_id: str
    name: str
    points: float
    starts: int
    position: str | None = None
    team: str | None = None


@dataclass(frozen=True)
class TeamRegret:
    team: int
    weeks: tuple[WeekRegret, ...]
    best_man: BestMan | None = None

    @property
    def regret(self) -> float:
        return sum(w.regret for w in self.weeks)

    @property
    def actual(self) -> float:
        return sum(w.actual for w in self.weeks)

    @property
    def best(self) -> float:
        return sum(w.best for w in self.weeks)

    @property
    def wins_lost(self) -> int:
        return sum(1 for w in self.weeks if w.lost_win)


@dataclass(frozen=True)
class RegretPlayer:
    """A player of a blunder as the page draws him: his id finds his picture."""

    player_id: str
    name: str
    points: float
    position: str | None = None
    team: str | None = None


About = Callable[[str], tuple[str | None, str | None]]
"""A player's position and NFL team."""


@dataclass(frozen=True)
class Blunder:
    team: int
    week: int
    regret: float
    benched: tuple[str, ...]
    """The best-lineup players who sat, best first, with their points."""
    started: tuple[str, ...]
    """The started players who were not in the best lineup, with their points."""
    lost_win: bool
    benched_players: tuple[RegretPlayer, ...] = ()
    started_players: tuple[RegretPlayer, ...] = ()
    """The same players in the same order, with what draws them."""


@dataclass(frozen=True)
class RegretCard:
    teams: tuple[TeamRegret, ...]
    """Most points left on the bench first."""
    blunders: tuple[Blunder, ...]
    """The biggest single weeks, biggest first."""
    weeks: int
    opponents_known: bool
    best_ball: bool = False
    """A best ball league: Sleeper counts each team's best lineup, so there is no set
    lineup to regret."""


def pairings(games: Iterable[tuple[int, int, int]]) -> dict[int, dict[int, int]]:
    """``(week, team, team)`` games -> week -> team -> opponent."""
    out: dict[int, dict[int, int]] = defaultdict(dict)
    for week, a, b in games:
        out[week][a] = b
        out[week][b] = a
    return dict(out)


def regret_of(
    data: SeasonData,
    names: Mapping[str, str],
    schedule: Schedule,
    matchup_weeks: Mapping[int, tuple[int, ...]] | None = None,
    about: About = lambda _player: (None, None),
) -> RegretCard:
    """Regret over the regular season (the playoffs leave out the teams that missed
    them, whose lineups no longer matter), with each week's opponent from the schedule."""
    opponents = pairings(
        (week, g.home, g.away) for g in schedule.games for week in weeks_of(matchup_weeks, g.week)
    )
    last = max(weeks_of(matchup_weeks, schedule.regular_weeks))
    card = lineup_regret(data, names, opponents, [w for w in data.weeks if w <= last], about)
    return _lost_by_matchup(card, schedule, matchup_weeks) if matchup_weeks else card


def _lost_by_matchup(
    card: RegretCard, schedule: Schedule, matchup_weeks: Mapping[int, tuple[int, ...]]
) -> RegretCard:
    """A matchup of several weeks is one game: it was lost by the bench only if the
    points left over all its weeks made the difference, and it counts once, in the week
    that left the most. A matchup not all played yet is not judged."""
    rows = {(t.team, w.week): w for t in card.teams for w in t.weeks}
    lost: set[tuple[int, int]] = set()
    for game in schedule.games:
        weeks = weeks_of(matchup_weeks, game.week)
        for team, rival in ((game.home, game.away), (game.away, game.home)):
            mine = [rows.get((team, w)) for w in weeks]
            theirs = [rows.get((rival, w)) for w in weeks]
            played = [r for r in mine if r is not None]
            other = [r for r in theirs if r is not None]
            if len(played) < len(weeks) or len(other) < len(weeks):
                continue
            score = sum(r.actual for r in other)
            if sum(r.actual for r in played) < score < sum(r.best for r in played):
                lost.add((team, max(played, key=lambda r: (r.regret, -r.week)).week))
    teams = tuple(
        replace(t, weeks=tuple(replace(w, lost_win=(t.team, w.week) in lost) for w in t.weeks))
        for t in card.teams
    )
    blunders = tuple(replace(b, lost_win=(b.team, b.week) in lost) for b in card.blunders)
    return replace(card, teams=teams, blunders=blunders)


def lineup_regret(
    data: SeasonData,
    names: Mapping[str, str],
    opponents: Mapping[int, Mapping[int, int]] | None = None,
    weeks: Iterable[int] | None = None,
    about: About = lambda _player: (None, None),
) -> RegretCard:
    """Regret for every team and week in ``data`` (or only ``weeks``)."""
    opponents = opponents or {}
    wanted = set(weeks) if weeks is not None else None
    per_team: dict[int, list[WeekRegret]] = defaultdict(list)
    found: list[Blunder] = []
    for_you: dict[int, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    """Team -> player -> what he scored in each week it started him."""
    played = 0
    for week in data.weeks:
        if wanted is not None and week not in wanted:
            continue
        played += 1
        points = data.points.get(week, {})
        started = data.starters.get(week, {})
        # An empty lineup is one the platform didn't give us, not one the manager left
        # empty: that week is not judged (the Managers tab reads the same weeks).
        started = {team: lineup for team, lineup in started.items() if lineup}
        actual = {team: sum(points.get(p, 0.0) for p in lineup) for team, lineup in started.items()}
        best: dict[int, tuple[float, frozenset[str]]] = {}
        for team, roster in data.rosters[week].items():
            if team in started:  # a starter missing from the roster list still counts
                best[team] = best_lineup(data, week, roster | started[team], started[team])
        for team, (best_points, best_set) in best.items():
            real = actual[team]
            # A week's best is never less than what was started (a starter whose position
            # isn't known can't be in the best lineup but did score).
            best_points = max(best_points, real)
            regret = max(0.0, best_points - real)
            if regret < NOT_REGRET:
                regret = 0.0
            rival = opponents.get(week, {}).get(team)
            lost = False
            if rival is not None and rival in actual and regret > 0:
                lost = real < actual[rival] < best_points
            per_team[team].append(WeekRegret(week, real, best_points, regret, rival, lost))
            for player in started[team]:
                for_you[team][player].append(points.get(player, 0.0))
            if regret > 0:
                found.append(
                    _blunder(
                        team, week, regret, lost, best_set, started[team], points, names, about
                    )
                )
    teams = tuple(
        sorted(
            (
                TeamRegret(team, tuple(rows), _best_man(for_you[team], names, about))
                for team, rows in per_team.items()
            ),
            key=lambda t: (-t.regret, t.team),
        )
    )
    found.sort(key=lambda b: (-b.regret, b.week, b.team))
    return RegretCard(teams, tuple(found[:TOP_BLUNDERS]), played, opponents_known=bool(opponents))


def _best_man(
    started: Mapping[str, list[float]], names: Mapping[str, str], about: About
) -> BestMan | None:
    """Ties go to the fewer starts, then the lower id, so the answer never wavers."""
    if not started:
        return None
    player = min(started, key=lambda p: (-sum(started[p]), len(started[p]), p))
    total = sum(started[player])
    if total <= 0:
        return None
    name = names.get(player, "Unknown player")
    return BestMan(player, name, round(total, 1), len(started[player]), *about(player))


def best_lineup(
    data: SeasonData, week: int, roster: frozenset[str], started: frozenset[str]
) -> tuple[float, frozenset[str]]:
    """The best lineup of ``roster``, individual defenders included. In a league that starts
    them, a starter whose position we don't know is one, as far as there are seats left: he
    keeps his, with what he scored (issue #1537). So does a defender who started in a seat
    that isn't his listed position's (some play two). With more of them than seats, some are
    no defenders: the lowest scores count, so the best is never more than the true one."""
    points = data.points.get(week, {})
    ids = sorted(roster)
    players: list[tuple[Position | None, float]] = [
        (seated_as(data, p), points.get(p, 0.0)) for p in ids
    ]
    seated = _assign(data.seats, players)
    chosen = [i for i, _ in seated]
    free = sum(s in IDP_SLOTS for s in data.seats) - sum(s in IDP_SLOTS for _, s in seated)
    unknown = [
        i for i, p in enumerate(ids) if p in started and p not in data.positions and i not in chosen
    ]
    chosen += sorted(unknown, key=lambda i: players[i][1])[: max(free, 0)]
    return float(sum(players[i][1] for i in chosen)), frozenset(ids[i] for i in chosen)


def _blunder(
    team: int,
    week: int,
    regret: float,
    lost: bool,
    best_set: frozenset[str],
    started: frozenset[str],
    points: Mapping[str, float],
    names: Mapping[str, str],
    about: About,
) -> Blunder:
    benched = _listed(best_set - started, points, names, about, biggest=True)
    out = _listed(started - best_set, points, names, about, biggest=False)
    return Blunder(
        team,
        week,
        round(regret, 1),
        tuple(f"{p.name} {p.points:.1f}" for p in benched),
        tuple(f"{p.name} {p.points:.1f}" for p in out),
        lost,
        benched,
        out,
    )


def _listed(
    ids: Iterable[str],
    points: Mapping[str, float],
    names: Mapping[str, str],
    about: About,
    *,
    biggest: bool,
) -> tuple[RegretPlayer, ...]:
    ranked = sorted(ids, key=lambda p: (-points.get(p, 0.0) if biggest else points.get(p, 0.0), p))
    return tuple(
        RegretPlayer(p, names.get(p, "Unknown player"), round(points.get(p, 0.0), 1), *about(p))
        for p in ranked[:MAX_NAMES]
    )
