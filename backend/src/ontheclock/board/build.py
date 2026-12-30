"""The prep board from one season's projections (what ``GET /api/v1/board`` serves)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date

from ontheclock.adapters.sleeper.projections import LIST_FIELDS, listed_places
from ontheclock.board.adp_history import AdpHistory, Move
from ontheclock.board.own_calls import Call, with_calls, without_called
from ontheclock.board.tiers import Row, build_rows
from ontheclock.domain.enums import RosterSlot
from ontheclock.domain.models import RosterRequirements, ScoringSettings
from ontheclock.prediction.corpus import scoring_bucket
from ontheclock.sessions.advice import Inputs, Payload
from ontheclock.valuation.replacement import Demand
from ontheclock.valuation.value import adjust, value_board

LINEUP = [
    RosterSlot.QB,
    RosterSlot.RB,
    RosterSlot.RB,
    RosterSlot.WR,
    RosterSlot.WR,
    RosterSlot.TE,
    RosterSlot.FLEX,
    RosterSlot.K,
    RosterSlot.DEF,
]
"""The usual redraft lineup; a bench of ``BENCH`` spots follows."""
BENCH = 6


def roster_for(superflex: bool, own: Sequence[RosterSlot] | None = None) -> RosterRequirements:
    """``own``: the league's lineup and bench, spot by spot, instead of the usual one."""
    if own is not None:
        return RosterRequirements.from_slot_list(list(own))
    slots = list(LINEUP)
    if superflex:
        slots.append(RosterSlot.SUPER_FLEX)
    slots += [RosterSlot.BENCH] * BENCH
    return RosterRequirements.from_slot_list(slots)


def scoring_for(ppr: float, pass_td: int, te_premium: float = 0.0) -> ScoringSettings:
    return ScoringSettings(
        points_per_reception=ppr,
        passing_td_points=float(pass_td),
        te_reception_bonus=te_premium,
    )


@dataclass(frozen=True)
class Board:
    rows: list[Row]
    listed_points: dict[str, float]
    """The listed points of the players the person has a call on."""
    moves: dict[str, Move]
    history_days: int
    list_field: str
    list_season: str
    """The season of the list the average picks are from."""
    season: str | None
    stands_in_for: str | None
    unread: bool
    source: str | None
    research_used: bool
    replacement: dict[str, float]


def make_board(
    inputs: Inputs,
    *,
    season: str,
    ppr: float,
    pass_td: int,
    superflex: bool,
    teams: int,
    history: AdpHistory,
    today: date,
    te_premium: float = 0.0,
    slots: Sequence[RosterSlot] | None = None,
    listed: Payload | None = None,
    calls: Mapping[str, Call] | None = None,
) -> Board:
    """Value every projected player in the format and tier the list. The format's own
    draft list gives each player's ADP; ``history`` gives how it has moved. ``listed``:
    the payload that list is read from when it isn't the points' own
    (:func:`~ontheclock.sessions.room_list.listed_payload`). Average picks of one year say
    nothing about points of another, so then nobody is labelled a bargain or overpriced.
    ``calls``: the person's own (:mod:`~ontheclock.board.own_calls`), for their board only."""
    scoring = scoring_for(ppr, pass_td, te_premium)
    projected = inputs.store.board(inputs.payload, scoring)
    roster = roster_for(superflex, slots)
    findings = inputs.researched.findings if inputs.researched is not None else ()
    calls = calls or {}
    valued = value_board(
        with_calls(projected.baselines, calls),
        without_called(findings, calls),
        Demand.before_the_draft(roster, teams),
    )
    called, _ = adjust([b for b in projected.baselines if b.player_id in calls], findings)
    field = LIST_FIELDS[scoring_bucket(ppr, superflex)]
    listed = listed or inputs.payload
    adp = {f"sleeper:{pid}": place for pid, place in listed_places(listed.rows, field).items()}
    team_of = {b.player_id: b.nfl_team for b in projected.baselines}
    injuries = {b.player_id: b.injury for b in projected.baselines}
    # Statuses of a season standing in for the drafted one are about a season that is
    # over (a star on injured reserve in December may be back in August): badge only.
    stands_in = inputs.payload.season != season
    rows = build_rows(
        valued.players,
        adp,
        team_of,
        injuries=injuries,
        demote=not stands_in,
        called=calls,
    )
    if listed.season != inputs.payload.season:
        rows = [replace(row, adp_gap=None, label=None) for row in rows]
    return Board(
        rows=rows,
        listed_points={player: one.points for player, one in called.items()},
        moves=history.moves(listed.season, field, today),
        history_days=history.days_kept(listed.season),
        list_field=field,
        list_season=listed.season,
        season=projected.season,
        stands_in_for=season if stands_in else None,
        unread=inputs.payload.unread,
        source=projected.source,
        research_used=bool(findings),
        replacement={p.value: v for p, v in valued.replacement.items()},
    )
