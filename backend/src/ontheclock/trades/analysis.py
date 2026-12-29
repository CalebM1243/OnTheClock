"""Analyze one proposed trade between two or three teams of a league (docs/TRADES.md).

A side's number (``value``) is the change in its best-lineup points over the weeks
counted (:mod:`lineup`) and nothing else. Adding a quarter of the players' points
(the number before 23 Dec 2026) charged the side giving more players for the part of
each extra player any free agent would replace: 1.95 points a week too low on held-out
real trades, against 0.62 for the lineup change alone (docs/TRADES.md). The trade
finder still chooses by that old blend (:attr:`SideResult.finder_value`). Sleeper and
ESPN share this code; ESPN has no measurement of its own."""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.points import PlayerPoints

MAX_TRADE_PLAYERS = 10
"""Most players one side may give: a trade bigger than this is a typo."""
SUM_WEIGHT = 0.25
"""The trade FINDER's weight of the players' points added up, next to the lineup change
(:attr:`SideResult.finder_value`). Not part of the number the page shows. Picked on the
tune part of the 2025 trade check. The finder keeps choosing by it: choosing by the
lineup change gained 1.3 a week more but cost the other team 1.2 more (docs/TRADES.md)."""
SHOWN_SCALE = 0.71
"""Share of a gap in lineup points that real trades delivered (8,701 redraft trades of
the 2025 tune part, docs/TRADES.md). Points are shown scaled by it; winners, confidence
and which trades are suggested are worked out from the unscaled numbers."""
CONFIDENCE_SLOPE = 0.1466
"""How fast :func:`confidence` rises with the gap per week per root player. The one
number fitted on the tune part of the 2025 trade check (docs/TRADES.md)."""
CONFIDENCE_MAX = 0.95
"""Never surer than this: few real trades are more lopsided than the ones checked."""
CONFIDENCE_MIN_WEEKS = 2
"""Fewest weeks :func:`confidence` was checked on; with one week left it reads as two."""


class TradeError(ValueError):
    """The proposed trade can't be analyzed (unknown team, player not on the team, ...)."""


START_CHANGE = 0.1
"""Smallest change in the share of weeks a player starts that is reported."""


@dataclass(frozen=True)
class StartShare:
    player_id: str
    before: float
    """Share of the weeks counted (0 to 1) in which he is in the team's best lineup."""
    after: float


@dataclass(frozen=True)
class SideResult:
    team_id: str
    label: str
    gives: tuple[str, ...]
    gets: tuple[str, ...]
    dropped: tuple[str, ...]
    """Players the team has to drop to fit its roster after the trade."""
    points_given: float
    """Expected points of the players given, over the weeks counted."""
    points_got: float
    lineup_before: float
    """Best-lineup points over the weeks counted, before and after the trade."""
    lineup_after: float
    weekly: tuple[float, ...] = ()
    """The lineup change in each week counted, raw: adds up to :attr:`lineup_delta`.
    Empty unless the analysis asked for detail."""
    starts: tuple[StartShare, ...] = ()
    """Players whose share of the weeks counted in the best lineup changes by
    :data:`START_CHANGE` or more and whose weeks started, rounded as the page shows them,
    differ (before the trade, after it)."""

    @property
    def points_delta(self) -> float:
        """The players' expected points added up: gets minus gives."""
        return self.points_got - self.points_given

    @property
    def lineup_delta(self) -> float:
        return self.lineup_after - self.lineup_before

    @property
    def value(self) -> float:
        """The side's number: the change in its best lineup's points, nothing else."""
        return self.lineup_delta

    @property
    def finder_value(self) -> float:
        """What the trade finder chooses by: lineup change plus :data:`SUM_WEIGHT` x
        points added up. Never shown."""
        return self.lineup_delta + SUM_WEIGHT * self.points_delta


@dataclass(frozen=True)
class TradeResult:
    week: int
    weeks_counted: int
    sides: tuple[SideResult, SideResult]

    @property
    def gap(self) -> float:
        """How far the side ahead on ``value`` is ahead."""
        a, b = self.sides
        return abs(a.value - b.value)

    @property
    def favoured(self) -> SideResult:
        a, b = self.sides
        return a if a.value >= b.value else b

    @property
    def confidence(self) -> float:
        """How often trades like this one went the favoured side's way."""
        a, b = self.sides
        return confidence(self.gap, self.weeks_counted, len(a.gives) + len(b.gives))


def confidence(gap: float, weeks: int, players: int) -> float:
    """How often the side ahead by ``gap`` really came out ahead, in real trades with
    ``weeks`` left and ``players`` changing teams (both sides together).

    The same gap says less with more weeks left (a player's level is misjudged by about
    as much every week, so the error grows with the weeks) and with more players in the
    trade (each adds his own error). Held-out check: docs/TRADES.md."""
    spread = max(weeks, CONFIDENCE_MIN_WEEKS) * math.sqrt(max(players, 1))
    rate = 1.0 / (1.0 + math.exp(-CONFIDENCE_SLOPE * abs(gap) / spread))
    return min(rate, CONFIDENCE_MAX)


def shown(points: float) -> float:
    """A change in points as the page shows it (:data:`SHOWN_SCALE`)."""
    return SHOWN_SCALE * points


def analyze_trade(
    league: TradeLeague,
    team_a: str,
    team_b: str,
    a_gives: Collection[str],
    b_gives: Collection[str],
) -> TradeResult:
    if league.week > league.last_week:
        raise TradeError("the season is over")
    a, b = _team(league, team_a), _team(league, team_b)
    if a is b:
        raise TradeError("a trade needs two different teams")
    give_a, give_b = _gives(a, a_gives), _gives(b, b_gives)
    if not give_a and not give_b:
        raise TradeError("pick at least one player to trade")
    points = PlayerPoints(league)
    sides = trade_sides(Lineups(points), a, b, give_a, give_b, detail=True)
    return TradeResult(league.week, points.window(), sides)


def trade_sides(
    lineups: Lineups,
    a: TradeTeam,
    b: TradeTeam,
    give_a: frozenset[str],
    give_b: frozenset[str],
    detail: bool = False,
) -> tuple[SideResult, SideResult]:
    """Both sides of a swap already checked (:func:`analyze_trade`). Passing the same
    ``lineups`` for many swaps of one league works each roster out once. ``detail``:
    also each side's lineup week by week and who starts more or less (the finder does
    not need it)."""
    return (
        _side(lineups, a, give_a, give_b, detail),
        _side(lineups, b, give_b, give_a, detail),
    )


def _side(
    lineups: Lineups,
    team: TradeTeam,
    gives: frozenset[str],
    gets: frozenset[str],
    detail: bool,
) -> SideResult:
    """What one team's lineup does when it gives ``gives`` and gets ``gets``."""
    points = lineups.players
    active = frozenset(team.active)
    limit = max(lineups.league.roster_cap, len(active))
    after, dropped = lineups.fit((active - gives) | gets, limit)
    weekly, starts = _detail(lineups, active, after) if detail else ((), ())
    return SideResult(
        team.team_id,
        team.label,
        tuple(sorted(gives)),
        tuple(sorted(gets)),
        tuple(dropped),
        sum(points.of(p) for p in gives),
        sum(points.of(p) for p in gets),
        lineups.points(active),
        lineups.points(after),
        weekly,
        starts,
    )


@dataclass(frozen=True)
class ThreeResult:
    week: int
    weeks_counted: int
    sides: tuple[SideResult, ...]


def analyze_three(
    league: TradeLeague, gives: Sequence[tuple[str, Mapping[str, str]]]
) -> ThreeResult:
    """A trade between three teams: for each, its number and where each player it gives
    goes. Each side is valued as a side of a two-team trade is; there is no
    :func:`confidence`, which was only measured between two teams."""
    if league.week > league.last_week:
        raise TradeError("the season is over")
    teams = [_team(league, team_id) for team_id, _ in gives]
    if len({t.team_id for t in teams}) != 3 or len(teams) != 3:
        raise TradeError("a three-team trade needs three different teams")
    given = [_gives(team, moves) for team, (_, moves) in zip(teams, gives, strict=True)]
    got: dict[str, set[str]] = {t.team_id: set() for t in teams}
    for team, (_, moves) in zip(teams, gives, strict=True):
        for player, to in moves.items():
            if to == team.team_id or to not in got:
                raise TradeError("each player goes to one of the other two teams")
            got[to].add(player)
    if not all(given) or not all(got.values()):
        raise TradeError("every team has to give a player and get one")
    points = PlayerPoints(league)
    lineups = Lineups(points)
    sides = tuple(
        _side(lineups, team, out, frozenset(got[team.team_id]), False)
        for team, out in zip(teams, given, strict=True)
    )
    return ThreeResult(league.week, points.window(), sides)


def _whole(weeks: float) -> int:
    """Whole weeks as the page rounds them (halves up)."""
    return math.floor(weeks + 0.5)


def _detail(
    lineups: Lineups, before: Collection[str], after: Collection[str]
) -> tuple[tuple[float, ...], tuple[StartShare, ...]]:
    """The lineup change each week counted, and who starts more or less."""
    was, now = lineups.detail(before), lineups.detail(after)
    weeks = max(len(now.weekly), 1)
    weekly = tuple(b - a for a, b in zip(was.weekly, now.weekly, strict=True))
    shares = []
    for player in sorted(set(was.starts) | set(now.starts)):
        old, new = was.starts.get(player, 0.0) / weeks, now.starts.get(player, 0.0) / weeks
        # Shown as whole weeks of the weeks counted: a change that rounds to none isn't one.
        if abs(new - old) >= START_CHANGE - 1e-9 and _whole(new * weeks) != _whole(old * weeks):
            shares.append(StartShare(player, old, new))
    return weekly, tuple(shares)


def _team(league: TradeLeague, team_id: str) -> TradeTeam:
    team = league.team(team_id)
    if team is None:
        raise TradeError("that team is not in the league")
    return team


def _gives(team: TradeTeam, players: Collection[str]) -> frozenset[str]:
    chosen = frozenset(players)
    if len(chosen) > MAX_TRADE_PLAYERS:
        raise TradeError(f"at most {MAX_TRADE_PLAYERS} players from one team")
    if not chosen <= set(team.players):
        raise TradeError("a player offered is not on that team")
    return chosen
