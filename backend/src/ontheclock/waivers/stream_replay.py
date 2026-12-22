"""The K and DEF stream (:mod:`ontheclock.waivers.matchup`) in the waiver backtest: the
helper's own moves, then the stream's swaps as $0 claims (which lose to any rival claim
in the same run). The pick is the live one; a replay knows no injury reports, so a kicker
counts as his team's if he played the week before."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timedelta

from ontheclock.domain.enums import Position
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.matchup import Candidate, Game, WeekLines, parse_week, picks
from ontheclock.waivers.replay import Claim, SeatView

WEEKS = range(1, 19)


def season_lines(rows: Iterable[Mapping[str, str]], season: int) -> dict[int, dict[str, Game]]:
    """Every week of a season that the schedule file has in full."""
    kept = [r for r in rows if r.get("season") == str(season)]
    return {w: games for w in WEEKS if (games := parse_week(kept, season, w))}


@dataclass
class StreamingHelper:
    lines: Mapping[int, Mapping[str, Game]]
    base: Helper = field(default_factory=Helper)
    name: str = "stream"

    def claims(self, view: SeatView) -> Sequence[Claim]:
        claims = list(self.base.claims(view))
        games = self.lines.get(view.week)
        knowledge = view.knowledge
        if not games or not isinstance(knowledge, Knowledge):
            return claims
        stats = knowledge.stats
        roster = set(view.roster)
        for c in claims:
            roster.add(c.add)
            roster.discard(c.drop or "")
        free = view.free - roster - {c.drop for c in claims}

        def candidates(players: Iterable[str]) -> list[Candidate]:
            out = []
            for player in sorted(players):
                position = view.positions.get(player)
                if position not in (Position.K, Position.DEF):
                    continue
                ready = (
                    position is Position.DEF
                    or (view.week == 1 and stats.preseason.get(player, 0.0) > 0)
                    or player in stats.week_points(view.week - 1)
                )
                team = stats.team_before(player, view.week)
                out.append(Candidate(player, position, team, ready))
            return out

        slots = {p: n for p in (Position.K, Position.DEF) if (n := _seats(view, p))}
        # Claims run before the week's first game.
        before = min(g.kickoff for g in games.values()) - timedelta(days=1)
        week = WeekLines(games, before)
        for swap in picks(week, slots, candidates(roster), candidates(free), before):
            drop = swap.drop
            if drop is None and len(roster) >= view.roster_cap:
                continue
            claims.append(Claim(swap.add, drop, 0, swap.add_points - swap.current_points))
            roster.add(swap.add)
            roster.discard(drop or "")
        return claims


def _seats(view: SeatView, position: Position) -> int:
    return sum(1 for s in view.seats if s.value == position.value)
