"""Every team's waiver money and place in the claim order, and the biggest winning bids
(issue #2075). Read-only and pure: it works out no bid and no advice.

Money left is the league's budget less what the site counts as used, never below zero.
Money traded between teams is netted into that count, so it can be above the budget.
ESPN's history carries no bid amounts, so the biggest bids are Sleeper's only.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from ontheclock.domain.models import DomainModel
from ontheclock.transactions.activity import Activity
from ontheclock.waivers.espn import EspnWaiverSnapshot

FAAB = 2
ORDER_RULES: Mapping[int, Literal["rolling", "standings"]] = {0: "rolling", 1: "standings"}
"""Sleeper's ``waiver_type`` for leagues without money."""
MAX_BIDS = 5

OrderRule = Literal["rolling", "standings"]


class TeamMoney(DomainModel):
    team: int
    name: str
    left: int | None = None
    """Money left to bid; ``None`` in a league without money, or where it isn't known."""
    place: int | None = None
    """Place in the claim order, 1 first; ``None`` where the site gives none."""


class BidPlayer(DomainModel):
    player_id: str
    name: str
    position: str | None = None
    team: str | None = None


class BigBid(DomainModel):
    player: BidPlayer
    amount: int
    week: int
    team: int


class WaiverMoney(DomainModel):
    mine: int
    """Your team's number."""
    budget: int | None = None
    """The league's budget; ``None``: claims go by the order, not by bids."""
    order: OrderRule | None = None
    """What sets the order, where the site says."""
    teams: list[TeamMoney] = Field(default_factory=list)
    """Most money first; without money, the claim order."""
    biggest: list[BigBid] = Field(default_factory=list)
    """The highest winning bids of the season, highest first."""
    read_at: datetime | None = None
    """When an ESPN league was last read there."""


def _whole(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def ordered(teams: Sequence[TeamMoney], budget: int | None) -> list[TeamMoney]:
    """Most money first (unknown last), then the claim order; without money, the order."""

    def place(t: TeamMoney) -> tuple[bool, int, int]:
        return (t.place is None, t.place or 0, t.team)

    if budget is None:
        return sorted(teams, key=place)
    return sorted(teams, key=lambda t: (t.left is None, -(t.left or 0), *place(t)))


def _place(value: Any) -> int | None:
    number = _whole(value)
    return number if number is not None and number > 0 else None


def sleeper_money(
    settings: Mapping[str, Any],
    rosters: Sequence[Any],
    names: Mapping[int, str],
    mine: int,
) -> WaiverMoney | None:
    """A Sleeper league's teams that are still in. ``None``: a league with neither money
    nor a claim order."""
    kind = _whole(settings.get("waiver_type"))
    budget = _whole(settings.get("waiver_budget")) if kind == FAAB else None
    rule = ORDER_RULES.get(kind) if kind is not None else None
    if budget is None and rule is None:
        return None
    teams = []
    for roster in rosters:
        if not isinstance(roster, dict) or (number := _whole(roster.get("roster_id"))) is None:
            continue
        kept = roster.get("settings")
        of: Mapping[str, Any] = kept if isinstance(kept, dict) else {}
        if _whole(of.get("eliminated")) is not None:
            continue
        used = _whole(of.get("waiver_budget_used")) or 0
        teams.append(
            TeamMoney(
                team=number,
                name=names.get(number) or f"Team {number}",
                left=None if budget is None else max(0, budget - used),
                place=_place(of.get("waiver_position")),
            )
        )
    return WaiverMoney(mine=mine, budget=budget, order=rule, teams=ordered(teams, budget))


def espn_money(
    snapshot: EspnWaiverSnapshot, read_at: datetime, names: Mapping[int, str]
) -> WaiverMoney | None:
    """An ESPN league's teams that are still in, from its kept read (which holds no team
    ``names``: they are passed in). Your own figure is the one the Waivers tab shows.
    ``None``: a league with neither money nor an order."""
    budget = snapshot.faab_budget
    teams = []
    for team in snapshot.teams:
        if team.eliminated_in_week:
            continue
        spent = snapshot.faab_spent if team.id == snapshot.team_id else team.faab_spent
        left = None if budget is None or spent is None else max(0, budget - spent)
        teams.append(
            TeamMoney(
                team=team.id,
                name=names.get(team.id) or f"Team {team.id}",
                left=left,
                place=team.waiver_rank,
            )
        )
    if budget is None and all(t.place is None for t in teams):
        return None
    return WaiverMoney(
        mine=snapshot.team_id, budget=budget, teams=ordered(teams, budget), read_at=read_at
    )


def biggest_bids(moves: Sequence[Activity]) -> list[BigBid]:
    """The highest winning claims, the earlier first where two paid the same."""
    paid = [
        (m.paid, m, side)
        for m in moves
        if m.paid is not None and m.paid > 0
        for side in m.sides
        if side.gets
    ]
    paid.sort(key=lambda row: (-row[0], row[1].week, row[1].at_ms or 0, row[2].team))
    return [
        BigBid(
            player=BidPlayer(
                player_id=side.gets[0].player_id,
                name=side.gets[0].name,
                position=side.gets[0].position,
                team=side.gets[0].team,
            ),
            amount=amount,
            week=move.week,
            team=side.team,
        )
        for amount, move, side in paid[:MAX_BIDS]
    ]
