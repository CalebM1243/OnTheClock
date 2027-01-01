"""Which one player brings a lopsided trade closer to even (issue #2951). Read-only.

A trade is lopsided when it costs one side more than :data:`THEIR_LIMIT` points a week by
the shown number and does not cost the other anything. The side ahead adds one player of
its own; a player is named when the person is then at 0 or better and the other side's loss
is small enough. Closer is not accepted: nothing here says how anyone will answer.
"""

from __future__ import annotations

import time
from collections.abc import Collection
from dataclasses import dataclass

from ontheclock.domain.enums import Position
from ontheclock.trades.analysis import (
    MAX_TRADE_PLAYERS,
    SideResult,
    TradeResult,
    analyze_trade,
    shown,
    trade_sides,
)
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.points import PlayerPoints

THEIR_LIMIT = 2.0
"""Points a week past which a trade is a lot to ask (the page's ``THEIR_LIMIT``)."""
MAX_CHECKED = 20
"""Most players the trade is valued again for."""
NAMED = 3
"""Most players named."""
STARTS = 0.5
"""A player in the best lineup in this share of the weeks counted, or more, is a starter."""

_ADDED = (Position.QB, Position.RB, Position.WR, Position.TE)


@dataclass(frozen=True)
class Closer:
    player_id: str
    from_team: str
    result: TradeResult
    """The trade with him in it, as the trade check answers it."""


def weekly(side: SideResult, weeks: int) -> float:
    """A side's change a week, as the page shows it."""
    return round(round(shown(side.value), 1) / max(weeks, 1), 1)


def _sides(result: TradeResult, mine: str) -> tuple[SideResult, SideResult]:
    """The person's side, then the other."""
    first, second = result.sides
    return (first, second) if first.team_id == mine else (second, first)


def _ahead(result: TradeResult, mine: str) -> str | None:
    """The team that should add a player: the person's when the other side loses a lot,
    the other when the person does. ``None``: the trade isn't lopsided."""
    me, them = _sides(result, mine)
    weeks = result.weeks_counted
    if -weekly(them, weeks) > THEIR_LIMIT and weekly(me, weeks) >= 0:
        return me.team_id
    if -weekly(me, weeks) > THEIR_LIMIT and weekly(them, weeks) >= 0:
        return them.team_id
    return None


def _closer(before: TradeResult, after: TradeResult, mine: str, asking: bool) -> bool:
    """``asking``: the person asks for more, so the other side's loss must stay small."""
    me, them = _sides(after, mine)
    weeks = after.weeks_counted
    if weekly(me, weeks) < 0:
        return False
    loss = -weekly(them, weeks)
    was = -weekly(_sides(before, mine)[1], weeks)
    if asking:
        return loss <= THEIR_LIMIT
    return loss <= THEIR_LIMIT or loss <= was / 2


def closer(
    league: TradeLeague,
    team_a: str,
    team_b: str,
    a_gives: Collection[str],
    b_gives: Collection[str],
    *,
    mine: str,
    keep: Collection[str] = (),
    until: float | None = None,
) -> list[Closer]:
    """At most :data:`NAMED` players, the smallest cost to the person first. ``mine``: the
    person's team, one of the two. ``keep``: the person's players never named. ``until``: a
    :func:`time.monotonic` time to give up at (:class:`TimeoutError`)."""
    before = analyze_trade(league, team_a, team_b, a_gives, b_gives)
    ahead = _ahead(before, mine)
    if ahead is None:
        return []
    gives = {team_a: frozenset(a_gives), team_b: frozenset(b_gives)}
    if len(gives[ahead]) >= MAX_TRADE_PLAYERS:
        return []
    a, b = league.team(team_a), league.team(team_b)
    if a is None or b is None:  # analyze_trade has checked both
        return []
    giver, taker = (a, b) if a.team_id == ahead else (b, a)
    lineups = Lineups(PlayerPoints(league))
    left_out = gives[ahead] | (frozenset(keep) if ahead == mine else frozenset())
    found: list[tuple[float, str, TradeResult]] = []
    for player in _candidates(lineups, giver, left_out, before, mine):
        if until is not None and time.monotonic() > until:
            raise TimeoutError("looking for a player took too long")
        more = {**gives, ahead: gives[ahead] | {player}}
        sides = trade_sides(lineups, a, b, more[team_a], more[team_b])
        after = TradeResult(before.week, before.weeks_counted, sides)
        if not _closer(before, after, mine, ahead != mine) or _drops_starter(
            lineups, taker, before, after
        ):
            continue
        me, them = _sides(after, mine)
        cost = -me.value if ahead == mine else -them.value
        found.append((cost, player, after))
    found.sort(key=lambda f: (f[0], f[1]))
    # Valued again in full, so a row's numbers are the check's own.
    return [
        Closer(
            player,
            ahead,
            analyze_trade(
                league,
                team_a,
                team_b,
                gives[team_a] | ({player} if ahead == team_a else set()),
                gives[team_b] | ({player} if ahead == team_b else set()),
            ),
        )
        for _, player, _ in found[:NAMED]
    ]


def _candidates(
    lineups: Lineups,
    giver: TradeTeam,
    left_out: frozenset[str],
    before: TradeResult,
    mine: str,
) -> list[str]:
    """The giver's players who could be added, at most :data:`MAX_CHECKED`: those whose
    expected points are nearest the gap to close (a guess at which to value first)."""
    points = lineups.players
    known = points.league.players
    able = [
        p
        for p in giver.active
        if p not in left_out and (player := known.get(p)) is not None and player.position in _ADDED
    ]
    me, them = _sides(before, mine)
    behind = them if giver.team_id == mine else me
    needed = -behind.value
    return sorted(able, key=lambda p: (abs(points.of(p) - needed), p))[:MAX_CHECKED]


def _drops_starter(
    lineups: Lineups, taker: TradeTeam, before: TradeResult, after: TradeResult
) -> bool:
    """Whether the added player makes the other side drop one of its starters."""

    def dropped(result: TradeResult) -> set[str]:
        return {p for s in result.sides if s.team_id == taker.team_id for p in s.dropped}

    new = dropped(after) - dropped(before)
    if not new:
        return False
    weeks = max(lineups.players.window(), 1)
    starts = lineups.detail(frozenset(taker.active)).starts
    return any(starts.get(p, 0.0) / weeks >= STARTS for p in new)
