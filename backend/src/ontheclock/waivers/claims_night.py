"""How the whole league's waiver claims went in one week (issue #2203). Pure: no I/O.

Sleeper sends every finished claim, the failed ones with their bids, to everyone in the
league. A claim still waiting is never shown: only ``complete`` and ``failed`` ones are read
(:func:`ontheclock.waivers.claims.claim_of`). A report, with no advice on bids.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from ontheclock.inseason.seasons import finite_numbers
from ontheclock.waivers.claims import TAKEN, Claim, claim_of

OUTBID = "outbid"
ORDER = "order"
"""The bids were equal, or the league has none: the order in line decided."""
OTHER = "other"
"""Sleeper's own reason, in :attr:`Bid.note`."""
MAX_NOTE = 160


@dataclass(frozen=True)
class Bid:
    """A claim that didn't get him."""

    team: int
    bid: int | None
    reason: str
    note: str | None = None


@dataclass(frozen=True)
class Claimed:
    player_id: str
    winner: int | None
    """``None``: every claim for him failed."""
    bid: int | None
    dropped: str | None
    others: tuple[Bid, ...]


@dataclass(frozen=True)
class Run:
    ran_at: datetime
    players: tuple[Claimed, ...]
    """The dearest first, then the most wanted."""


def runs_of(moves: Sequence[object], *, bids: bool) -> tuple[Run, ...]:
    """The runs in one week's transactions, newest first. ``bids``: a FAAB league."""
    claims = [c for c in map(claim_of, moves) if c is not None]
    times = sorted({c.at for c in claims}, reverse=True)
    return tuple(
        Run(
            datetime.fromtimestamp(at / 1000, UTC),
            _players([c for c in claims if c.at == at], bids),
        )
        for at in times
    )


def _players(claims: Sequence[Claim], bids: bool) -> tuple[Claimed, ...]:
    by_player: dict[str, list[Claim]] = {}
    for claim in claims:
        by_player.setdefault(claim.player, []).append(claim)
    found = [_claimed(player, their, bids) for player, their in by_player.items()]
    return tuple(sorted(found, key=lambda p: (-(p.bid or 0), -len(p.others), p.player_id)))


def _claimed(player: str, claims: Sequence[Claim], bids: bool) -> Claimed:
    ordered = sorted(claims, key=lambda c: (not c.complete, -(c.bid or 0), c.order, c.roster))
    won = next((c for c in ordered if c.complete), None)
    others: dict[int, Bid] = {}
    for claim in ordered:
        # One line a team: it may have claimed him twice, with another player to drop.
        if claim.complete or (won is not None and claim.roster == won.roster):
            continue
        others.setdefault(claim.roster, _lost(claim, won, bids))
    return Claimed(
        player_id=player,
        winner=None if won is None else won.roster,
        bid=won.bid if won is not None and bids else None,
        dropped=None if won is None else won.dropped,
        others=tuple(others.values()),
    )


def _lost(claim: Claim, won: Claim | None, bids: bool) -> Bid:
    bid = claim.bid if bids else None
    if won is None or TAKEN not in claim.note:
        return Bid(claim.roster, bid, OTHER, claim.note[:MAX_NOTE] if claim.note != TAKEN else None)
    level = not bids or claim.bid == won.bid
    return Bid(claim.roster, bid, ORDER if level else OUTBID)


def would_have_won(claimed: Claimed, mine: int, money: int | None) -> int | None:
    """The smallest bid that beats the winner's, for a claim of team ``mine`` that lost
    to it; ``None`` when something else stopped the claim, or ``money`` doesn't cover it."""
    lost = next((b for b in claimed.others if b.team == mine), None)
    if lost is None or lost.reason == OTHER or claimed.bid is None or money is None:
        return None
    need = claimed.bid + 1
    return need if need <= money else None


def money_after(
    left_now: Mapping[int, int], later: Sequence[object], ran_at: datetime
) -> dict[int, int]:
    """Each team's money after the run at ``ran_at``: what it has now, with the later claims
    it won given back and the later money in trades undone. ``later``: the transactions of
    that week and every week since."""
    left = dict(left_now)
    since = round(ran_at.timestamp() * 1000)
    for move in later:
        if not isinstance(move, dict) or move.get("status") != "complete":
            continue
        at = move.get("status_updated")
        if type(at) is not int or at <= since:
            continue
        claim = claim_of(move)
        if claim is not None and claim.roster in left:
            left[claim.roster] += claim.bid or 0
        _undo_traded(left, move.get("waiver_budget"))
    return left


def _undo_traded(left: dict[int, int], sent: object) -> None:
    for move in sent if isinstance(sent, list) else []:
        numbers: Mapping[str, float] = finite_numbers(move)
        sender, receiver = numbers.get("sender"), numbers.get("receiver")
        amount = int(numbers.get("amount", 0))
        if sender in left:
            left[int(sender)] += amount
        if receiver in left:
            left[int(receiver)] -= amount
