"""The part of the waiver answer that says what became of your claims (issue #1715)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from pydantic import Field

from ontheclock.domain.models import DomainModel
from ontheclock.waivers.claims import ClaimResult
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.team_advice import ClaimNews


class ClaimPlayerOut(DomainModel):
    player_id: str
    name: str
    position: str | None
    team: str | None


class ClaimResultOut(DomainModel):
    player: ClaimPlayerOut
    won: bool
    bid: int | None
    """Your bid; ``None`` in a league without bids."""
    dropped: ClaimPlayerOut | None
    """Won: who was dropped for him."""
    winner: str | None
    """Lost: the team that got him, by the name its manager gave it, else "Team 7"."""
    winner_bid: int | None


class ClaimResultsOut(DomainModel):
    ran_at: datetime
    until: datetime
    """When this is no longer news: 36 hours after the run, or the next kickoff."""
    claims: list[ClaimResultOut] = Field(min_length=1)
    """Won first. A claim that failed for another reason than a rival's isn't listed."""


def _player(player_id: str, players: Mapping[str, LivePlayer]) -> ClaimPlayerOut:
    p = players.get(player_id)
    if p is None:  # the id for a name: the route puts the listed one in its place
        return ClaimPlayerOut(player_id=player_id, name=player_id, position=None, team=None)
    position = None if p.position is None else p.position.value
    return ClaimPlayerOut(player_id=player_id, name=p.name, position=position, team=p.team)


def _claim(claim: ClaimResult, news: ClaimNews) -> ClaimResultOut:
    winner = claim.winner
    return ClaimResultOut(
        player=_player(claim.player_id, news.players),
        won=claim.won,
        bid=claim.bid,
        dropped=None if claim.dropped is None else _player(claim.dropped, news.players),
        winner=None if winner is None else news.team_names.get(winner, f"Team {winner}"),
        winner_bid=claim.winner_bid,
    )


def claim_results_out(news: ClaimNews | None) -> ClaimResultsOut | None:
    if news is None:
        return None
    claims = [_claim(c, news) for c in news.results.claims]
    return ClaimResultsOut(ran_at=news.results.ran_at, until=news.until, claims=claims)
