"""An ESPN league's snapshot (from the extension) as a
:class:`~ontheclock.trades.league.TradeLeague`.

ESPN needs the person's login, so the server never reads it: the extension sends the
snapshot the waiver helper already uses (docs/WAIVERS.md), with each team's record and
the league's season length added. Teams go by the name ESPN shows (``Team N`` from an
older extension that sends none); never a manager's name. The person's own is marked.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime

from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.waivers.espn import (
    EspnWaiverSnapshot,
    SleeperStatus,
    espn_players,
    roster_positions,
    season_shape,
)
from ontheclock.waivers.matchup import WeekLines
from ontheclock.waivers.replay import NOT_ROSTER, lineup_seats


def deadline_at(snapshot: EspnWaiverSnapshot) -> datetime | None:
    """When the league's trades close; ``None``: no deadline, or not known."""
    at = snapshot.trade_deadline
    return datetime.fromtimestamp(at / 1000, UTC) if at else None


def espn_trade_league(
    snapshot: EspnWaiverSnapshot,
    read_at: datetime,
    news: Mapping[int, SleeperStatus] | None = None,
    byes: Mapping[str, int] | None = None,
    games: WeekLines | None = None,
    sleeper: Mapping[int, float] | None = None,
) -> TradeLeague:
    positions = roster_positions(snapshot.lineup_slot_counts)
    players = espn_players(snapshot, news, byes, games, read_at, sleeper)
    teams = tuple(
        TradeTeam(
            team_id=str(t.id),
            label=(t.name or "").strip() or f"Team {t.id}",
            players=tuple(str(p) for p in t.players),
            reserve=tuple(str(p) for p in t.reserve),
            wins=(t.wins or 0) + 0.5 * t.ties,
            losses=(t.losses or 0) + 0.5 * t.ties,
            ties=t.ties,
            points_for=t.points_for or 0.0,
            mine=t.id == snapshot.team_id,
        )
        for t in snapshot.teams
    )
    regular, playoff_teams, playoffs = season_shape(snapshot)
    rostered = frozenset(p for t in teams for p in t.players)
    return TradeLeague(
        week=snapshot.period,
        season=snapshot.season,
        regular_weeks=regular,
        playoff_teams=playoff_teams,
        playoff_weeks=playoffs,
        seats=lineup_seats(positions),
        roster_cap=sum(1 for p in positions if p not in NOT_ROSTER),
        players=players,
        teams=teams,
        free=frozenset(players) - rostered,
        projections_at=read_at,
        deadline_at=deadline_at(snapshot),
    )
