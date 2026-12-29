"""An ESPN league's week from the extension's snapshot (the waiver helper's, with each
team's starters and the person's opponent added). Kept in memory, like the trade
analyzer's copy."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime

from fastapi import FastAPI

from ontheclock.adapters.espn.mapping import LINEUP_SLOTS
from ontheclock.lineups.around import espn_games
from ontheclock.lineups.league import EMPTY, LONG_MATCHUP, Knockout, LineupTeam, LineupWeek
from ontheclock.trades.store import CallerLeagues
from ontheclock.waivers.elimination import elimination_state, is_guillotine
from ontheclock.waivers.espn import (
    EspnSnapshotTeam,
    EspnWaiverSnapshot,
    SleeperStatus,
    espn_players,
    roster_positions,
)
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import WeekLines
from ontheclock.waivers.replay import lineup_seats

NO_OPPONENT = "No opponent found for this week."
GUILLOTINE = (
    "A guillotine league has no opponent: this is the lineup with the most projected points."
)
KNOCKED_OUT = "Your team is out of this guillotine league, so there's no lineup to set."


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
    statuses: Mapping[int, SleeperStatus] | None = None,
    byes: Mapping[str, int] | None = None,
    games: WeekLines | None = None,
    sleeper: Mapping[int, float] | None = None,
) -> None:
    """Keep the league for the Lineup tab; a snapshot no lineup can be read from is left
    out rather than failing the waivers."""
    try:
        week = espn_week(snapshot, read_at, statuses, byes, games, sleeper)
    except ValueError:
        return
    alive = None
    if is_guillotine(snapshot):
        state = elimination_state(snapshot)
        alive = frozenset(() if state is None else (str(t.team_id) for t in state.alive))
    week = replace(week, around=espn_games(snapshot, read_at, alive=alive))
    get_lineup_store_of(app).put(caller, league_id, week, age=age)


def espn_week(
    snapshot: EspnWaiverSnapshot,
    read_at: datetime,
    statuses: Mapping[int, SleeperStatus] | None = None,
    byes: Mapping[str, int] | None = None,
    games: WeekLines | None = None,
    sleeper: Mapping[int, float] | None = None,
    *,
    as_team: int | None = None,
    players: Mapping[str, LivePlayer] | None = None,
) -> LineupWeek:
    """The week of the person's own team, or, with ``as_team``, as that team's own Lineup
    tab would read it (no opponent, no seats of its own). ``players``: what
    :func:`espn_players` made, when it is already at hand for another team."""
    if as_team is not None:
        snapshot = snapshot.model_copy(
            update={"team_id": as_team, "opponent_team_id": None, "lineup": None}
        )
    seats = lineup_seats(roster_positions(snapshot.lineup_slot_counts))
    if players is None:
        players = espn_players(snapshot, statuses, byes, games, read_at, sleeper)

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
            ir=tuple(str(p) for p in t.reserve),
        )

    mine = next(t for t in snapshot.teams if t.id == snapshot.team_id)

    def seated(t: LineupTeam) -> LineupTeam:
        """My own starters in the seats ESPN has them in."""
        if snapshot.lineup is None:
            return t
        left = [
            (str(s.player_id), LINEUP_SLOTS.get(s.slot_id))
            for s in snapshot.lineup
            if str(s.player_id) in (t.starters or ())
        ]
        by_seat = []
        for seat in seats:
            found = next((x for x in left if x[1] is seat), None)
            if found is not None:
                left.remove(found)
            by_seat.append(EMPTY if found is None else found[0])
        # A starter in a slot these seats don't have would be lost: keep the list as sent.
        return t if left else replace(t, starters=tuple(by_seat), in_slot_order=True)

    other = next(
        (
            t
            for t in snapshot.teams
            if t.id == snapshot.opponent_team_id and t.id != snapshot.team_id
        ),
        None,
    )
    no_odds = None
    out = False
    out_week = None
    knockout = None
    if is_guillotine(snapshot):
        # Only the lowest score goes out, so beating any one team is the wrong goal,
        # whatever the schedule pairs.
        state = elimination_state(snapshot)
        out = state is not None and snapshot.team_id in state.out
        out_week = state.out.get(snapshot.team_id) if state is not None else None
        other, no_odds = None, KNOCKED_OUT if out else GUILLOTINE
        if state is not None and not out:
            # The chance to survive takes the place of win odds.
            no_odds = None
            alive = {t.team_id for t in state.alive}
            still_in = [t for t in snapshot.teams if t.id in alive]
            knockout = Knockout(
                tuple(team(t) for t in still_in if t.id != mine.id),
                last_week=state.week >= state.final_week,
                all_known=all(
                    len(t.starters or ()) == len(team(t).starters or ()) for t in still_in
                ),
            )
    elif (snapshot.matchup_weeks or 1) > 1:
        no_odds = LONG_MATCHUP
    elif other is None:
        no_odds = NO_OPPONENT
    return LineupWeek(
        week=snapshot.period,
        seats=seats,
        players=players,
        mine=seated(team(mine)),
        opponent=None if other is None else team(other),
        no_odds=no_odds,
        projections_at=read_at,
        out=out,
        out_week=out_week,
        knockout=knockout,
        teams=() if as_team is not None else tuple(team(t) for t in snapshot.teams),
        long_matchup=knockout is None and (snapshot.matchup_weeks or 1) > 1,
        season=snapshot.season,
        scored={str(p.id): p.actual or 0.0 for p in snapshot.players} if snapshot.actuals else None,
        scored_at=read_at,
        locked=frozenset(str(s.player_id) for s in snapshot.lineup or () if s.locked),
    )
