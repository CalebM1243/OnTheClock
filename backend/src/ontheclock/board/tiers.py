"""Value tiers and ADP comparisons for the prep board (pure functions, no I/O).

A **tier** is a run of players the value model cannot separate in any way that matters
when drafting: the next tier starts where the value drops by more than a gap. The gap
is a share of the list's own range (with a floor), so a position with a short list and
a long one both come out as a handful of tiers, and no tier is longer than ``MAX_TIER``
(a long flat stretch is cut anyway: nobody wants "tier 4: 30 players").

**ADP against value.** A player's *value rank* is his place on the board by value; his
*ADP* is his place on the platform's list for the format (what managers, and the
autopick, draft by). ``gap = ADP - value rank``: positive means the room takes him
later than the model would (a *sleeper*), negative earlier (*overvalued*). A gap only
counts when it is both big in picks and big relative to where he goes, because 8 picks
is a lot at pick 20 and nothing at pick 120. Kickers and defenses get no label.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from ontheclock.valuation.value import PlayerValue, is_unavailable

GAP_SHARE = 0.08
"""A tier break needs a drop of at least this share of the list's top-to-bottom range."""
MIN_GAP = 3.0
"""...and at least this many points of value, so tiny differences never split a tier."""
MAX_TIER = 10
"""Players in one tier at most."""
MIN_PICKS = 10
"""A sleeper/overvalued label needs a gap of at least this many picks..."""
MIN_SHARE = 0.2
"""...and at least this share of the player's ADP."""
NO_LABEL_FOR = frozenset({"K", "DEF"})
"""Kickers and defenses get no sleeper/overvalued label: everyone drafts them last
whatever they are worth, so a kicker 200 picks "late" says nothing useful (on the real
2026 payload, they were most of the sleepers list without this)."""
MAX_ROWS = 220
"""Players on the board by value (more than any draft reaches), plus anyone the room
drafts inside this many picks."""

Label = Literal["sleeper", "overvalued"]


def tier_breaks(values: Sequence[float]) -> list[int]:
    """The tier (from 1) of each value in ``values``, which are in best-first order."""
    if not values:
        return []
    span = values[0] - values[-1]
    gap = max(MIN_GAP, GAP_SHARE * span)
    tiers: list[int] = []
    tier, size = 1, 0
    for n, value in enumerate(values):
        if n and (values[n - 1] - value >= gap or size >= MAX_TIER):
            tier += 1
            size = 0
        tiers.append(tier)
        size += 1
    return tiers


def adp_label(adp: float | None, value_rank: int) -> tuple[float | None, Label | None]:
    """``(gap, label)`` for a player whose ADP is ``adp`` and whose place by value is
    ``value_rank``; ``(None, None)`` when the list does not place him."""
    if adp is None:
        return None, None
    gap = adp - value_rank
    if abs(gap) >= MIN_PICKS and abs(gap) >= MIN_SHARE * adp:
        return gap, "sleeper" if gap > 0 else "overvalued"
    return gap, None


@dataclass(frozen=True)
class Row:
    player_id: str
    name: str
    position: str | None
    team: str | None
    points: float
    value: float
    value_rank: int
    overall_tier: int
    position_tier: int
    adp: float | None
    adp_gap: float | None
    label: Label | None
    injury: str | None = None
    """His injury status as the source lists it, for a badge."""


def build_rows(
    players: Sequence[PlayerValue],
    adp: Mapping[str, float],
    teams: Mapping[str, str | None],
    limit: int = MAX_ROWS,
    injuries: Mapping[str, str | None] | None = None,
    demote: bool = True,
    called: Collection[str] = (),
) -> list[Row]:
    """The board's rows, best value first. ``players`` are in value order (a
    :class:`~ontheclock.valuation.value.ValueBoard`'s); ``adp`` and ``teams`` are by
    player id.

    ``injuries`` gives injury statuses by player id. A player whose status is in
    :data:`~ontheclock.valuation.value.UNAVAILABLE` is not tiered with the healthy
    players: his rows come last with tier 0 (ranked after every healthy player), and the tiers
    are made from the healthy rows alone. With ``demote`` false the status is only
    carried for a badge and nobody is moved.

    ``called``: players the person has a call of their own on. The call says how much he
    will play, so his status moves him nowhere, and he is always listed."""
    injuries = injuries or {}
    out = {
        pid
        for pid, status in injuries.items()
        if demote and is_unavailable(status) and pid not in called
    }
    # Healthy first, then the unavailable, each in value order: the ranks run on without a
    # gap, and an injured star does not take a place among the healthy.
    players = [p for p in players if p.player_id not in out] + [
        p for p in players if p.player_id in out
    ]
    # The best ``limit`` by value, and anyone the room drafts inside ``limit`` picks
    # however low he values: those are the most overvalued players of all.
    top = [
        p
        for n, p in enumerate(players)
        if n < limit or (p.player_id in adp and adp[p.player_id] <= limit) or p.player_id in called
    ]
    rank_of = {p.player_id: n + 1 for n, p in enumerate(players)}
    fit = sum(1 for p in top if p.player_id not in out)
    overall = tier_breaks([p.value for p in top[:fit]]) + [0] * (len(top) - fit)
    by_position: dict[str | None, list[int]] = {}
    for n, player in enumerate(top[:fit]):
        key = player.position.value if player.position is not None else None
        by_position.setdefault(key, []).append(n)
    position_tier = [1] * fit + [0] * (len(top) - fit)
    for indexes in by_position.values():
        for n, tier in zip(indexes, tier_breaks([top[i].value for i in indexes]), strict=True):
            position_tier[n] = tier
    rows = []
    for n, player in enumerate(top):
        place = adp.get(player.player_id)
        gap, label = adp_label(place, rank_of[player.player_id])
        if player.player_id in out or (
            player.position is not None and player.position.value in NO_LABEL_FOR
        ):
            label = None
        rows.append(
            Row(
                player_id=player.player_id,
                name=player.name,
                position=player.position.value if player.position is not None else None,
                team=teams.get(player.player_id),
                points=player.adjusted_points,
                value=player.value,
                value_rank=rank_of[player.player_id],
                overall_tier=overall[n],
                position_tier=position_tier[n],
                adp=place,
                adp_gap=gap,
                label=label,
                injury=injuries.get(player.player_id),
            )
        )
    return rows
