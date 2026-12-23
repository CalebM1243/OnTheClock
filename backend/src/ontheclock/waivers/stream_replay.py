"""The defense stream (:mod:`ontheclock.waivers.matchup`) in the waiver backtest: the
helper's own moves, then the stream's swaps as $0 claims (which lose to any rival claim
in the same run). The pick is the live one."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timedelta

from ontheclock.domain.enums import Position, RosterSlot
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
            roster.discard(c.to_ir or "")
        free = view.free - roster - {c.drop for c in claims} - {c.to_ir for c in claims}

        def defenses(players: Iterable[str]) -> list[Candidate]:
            return [
                Candidate(p, stats.team_before(p, view.week))
                for p in sorted(players)
                if view.positions.get(p) is Position.DEF
            ]

        spots = sum(1 for s in view.seats if s is RosterSlot.DEF)
        # Claims run before the week's first game.
        before = min(g.kickoff for g in games.values()) - timedelta(days=1)
        week = WeekLines(games, before)
        for swap in picks(week, spots, defenses(roster), defenses(free), before):
            drop = swap.drop
            if drop is None and len(roster) >= view.roster_cap:
                continue
            claims.append(Claim(swap.add, drop, 0, swap.add_points - swap.current_points))
            roster.add(swap.add)
            roster.discard(drop or "")
        return claims
