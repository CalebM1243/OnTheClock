"""Whom each manager took first in the league's past drafts: the facts beside the habits.

The same people count as for the habits (by owner, never anyone who asked not to be
profiled). Auction drafts say nothing about habits but are shown here, by price. Kept
players aren't picks the manager made, and a pick with no name is left out."""

from __future__ import annotations

from collections.abc import Collection, Sequence

from ontheclock.domain.enums import DraftType, Position
from ontheclock.domain.models import DomainModel
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick

MAX_FIRST_SEASONS = 5
FIRSTS = 3
"""Picks shown per season."""


class FirstPick(DomainModel):
    season: str
    pick_no: int
    round: int
    player_id: str
    name: str
    position: Position | None = None
    price: int | None = None
    """What he cost in an auction (``None``: not an auction)."""


def first_picks(
    drafts: Sequence[CorpusDraft], excluded: Collection[str]
) -> dict[str, tuple[FirstPick, ...]]:
    """Per account: the first (in an auction, the most expensive) picks of each past
    season, newest season first. One draft per season."""
    out: dict[str, list[FirstPick]] = {}
    seasons: set[str] = set()
    for draft in sorted(drafts, key=lambda d: (d.season, d.start_week or ""), reverse=True):
        if len(seasons) >= MAX_FIRST_SEASONS:
            break
        if draft.season in seasons or not draft.is_complete:
            continue
        found = False
        for slot, account in draft.team_managers.items():
            if not account or account in excluded:
                continue
            picks = _firsts(draft, slot)
            if picks:
                found = True
                out.setdefault(account, []).extend(picks)
        if found:
            seasons.add(draft.season)
    return {account: tuple(picks) for account, picks in out.items()}


def _firsts(draft: CorpusDraft, slot: int) -> list[FirstPick]:
    auction = draft.draft_type is DraftType.AUCTION
    mine = [p for p in draft.picks if p.team == slot and not p.is_keeper]
    if auction:
        mine = sorted((p for p in mine if p.amount is not None), key=_dearest)
    return [
        FirstPick(
            season=draft.season,
            pick_no=p.pick_no,
            round=p.round,
            player_id=p.player_id,
            name=p.name,
            position=p.position,
            price=p.amount if auction else None,
        )
        for p in mine[:FIRSTS]
        if p.name.strip()
    ]


def _dearest(pick: CorpusPick) -> tuple[int, int]:
    return -(pick.amount or 0), pick.pick_no
