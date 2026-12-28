"""An ESPN league's side of the touchdown alerts: Sleeper's stats of a player, in the
league's own scoring, by our running count (:mod:`ontheclock.lineups.espn_count`)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from ontheclock.adapters.espn.mapping import defense_team
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.alerts_push.score_plays import Scorer, Stats
from ontheclock.alerts_push.scores import EspnView
from ontheclock.lineups.espn_count import (
    FRESH,
    counted_week,
    league_pay,
    matched_ids,
    row_points,
    running_count,
)
from ontheclock.lineups.league import LineupWeek
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.matchup import WeekLines


def espn_score_view(
    snapshot: EspnWaiverSnapshot, index: SleeperIndex | None, games: WeekLines | None
) -> EspnView:
    """Without the league's rules, the plays are still told, with no points."""
    ids = matched_ids({str(p.id): p for p in snapshot.players}, index)
    defenses = {ids[e] for e in ids if defense_team(int(e)) is not None}
    pay = league_pay(snapshot)
    score: Scorer | None = None
    if pay is not None:

        def score(sleeper_id: str, stats: Stats) -> float:
            row = {"stats": dict(stats)}
            return row_points(row, pay, defense=sleeper_id in defenses) or 0.0

    def totals(
        week: LineupWeek, rows: Mapping[str, Stats], now: datetime
    ) -> Mapping[str, float] | None:
        read_at = week.scored_at
        if pay is None or week.scored is None or read_at is None:
            return None
        if now - read_at <= FRESH:
            return week.scored
        raw = {p: {"stats": dict(stats)} for p, stats in rows.items()}
        count = running_count(week, snapshot, index, raw, games, now)
        return None if count is None else counted_week(week, count).scored

    return EspnView(ids, score, totals)
