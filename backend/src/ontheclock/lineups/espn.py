"""An ESPN league's week from the extension's snapshot (the waiver helper's, with each
team's starters and the person's opponent added). Kept in memory, like the trade
analyzer's copy."""

from __future__ import annotations

from datetime import datetime

from fastapi import FastAPI

from ontheclock.lineups.league import Knockout, LineupTeam, LineupWeek
from ontheclock.trades.store import CallerLeagues
from ontheclock.waivers.elimination import elimination_state
from ontheclock.waivers.espn import (
    EspnSnapshotTeam,
    EspnWaiverSnapshot,
    live_player,
    roster_positions,
)
from ontheclock.waivers.replay import lineup_seats

NO_OPPONENT = "No opponent found for this week."
LONG_MATCHUP = (
    "This matchup lasts more than one week, and the projections cover one, so there are "
    "no win odds."
)


class LineupStore(CallerLeagues[LineupWeek]):
    """The ESPN weeks kept for the Lineup tab."""

    def forget(self, caller: str) -> int:
        """Drop everything kept for ``caller`` (their account was deleted)."""
        return super().forget(caller)


def get_lineup_store_of(app: FastAPI) -> LineupStore:
    store: LineupStore | None = getattr(app.state, "espn_lineups", None)
    if store is None:
        store = LineupStore()
        app.state.espn_lineups = store
    return store


def keep_espn_week(
    app: FastAPI,
    caller: str,
    league_id: str,
    snapshot: EspnWaiverSnapshot,
    read_at: datetime,
    age: float = 0.0,
) -> None:
    """Keep the league for the Lineup tab; a snapshot no lineup can be read from is left
    out rather than failing the waivers."""
    try:
        week = espn_week(snapshot, read_at)
    except ValueError:
        return
    get_lineup_store_of(app).put(caller, league_id, week, age=age)


def espn_week(snapshot: EspnWaiverSnapshot, read_at: datetime) -> LineupWeek:
    seats = lineup_seats(roster_positions(snapshot.lineup_slot_counts))
    players = {str(p.id): live_player(p, snapshot.period) for p in snapshot.players}

    def team(t: EspnSnapshotTeam) -> LineupTeam:
        away = set(t.reserve)
        starters = None
        if t.starters is not None:
            # A player in a slot the advice doesn't know (an IDP seat) is left out.
            starters = tuple(
                str(p)
                for p in t.starters
                if (known := players.get(str(p))) is not None
                and known.position is not None
                and any(known.position in s.eligible for s in seats)
            )
        return LineupTeam(
            str(t.id),
            (t.name or "").strip() or f"Team {t.id}",
            tuple(str(p) for p in t.players if p not in away),
            starters,
        )

    mine = next(t for t in snapshot.teams if t.id == snapshot.team_id)
    state = elimination_state(snapshot)
    if state is not None:
        alive = {t.team_id for t in state.alive}
        return LineupWeek(
            week=snapshot.period,
            seats=seats,
            players=players,
            mine=team(mine),
            opponent=None,
            projections_at=read_at,
            knockout=Knockout(
                rivals=tuple(team(t) for t in snapshot.teams if t.id in alive and t.id != mine.id),
                out=mine.id not in alive,
                out_in_week=state.out.get(mine.id),
            ),
        )
    other = next(
        (
            t
            for t in snapshot.teams
            if t.id == snapshot.opponent_team_id and t.id != snapshot.team_id
        ),
        None,
    )
    no_odds = None
    if (snapshot.matchup_weeks or 1) > 1:
        no_odds = LONG_MATCHUP
    elif other is None:
        no_odds = NO_OPPONENT
    return LineupWeek(
        week=snapshot.period,
        seats=seats,
        players=players,
        mine=team(mine),
        opponent=None if other is None else team(other),
        no_odds=no_odds,
        projections_at=read_at,
    )
