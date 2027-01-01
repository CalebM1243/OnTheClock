"""Who else could go for one free player: what adding him is worth with each player of the
roster dropped in turn, so a person who would rather keep the page's drop sees what the
other choices cost.

Nothing here is advice of its own. Each line is the answer
:func:`ontheclock.waivers.swap.swap` gives for that add and that drop (a test holds the
two together); the list only saves asking once per player, and the work the answers share
(the page's own drop, the roster's worth now) is done once.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.rules import over_limit
from ontheclock.waivers.swap import Context, Swap, _drop_reasons, _known, _value, swap

GAIN_STEP = 0.05
"""Gains closer than this rank as equal (they print the same): the page's own drop, then
the name, decides."""


@dataclass(frozen=True)
class DropChoice:
    player: LivePlayer
    gain: float | None
    """What the add is worth with him gone, over :attr:`DropChoices.weeks` weeks
    (``None``: he can't be dropped for this player)."""
    reason: str | None
    """Why he can't be dropped; ``None`` when he can."""
    pages: bool
    """He is the drop the page itself would choose."""


@dataclass(frozen=True)
class DropChoices:
    add: LivePlayer
    week: int
    weeks: int
    reasons: tuple[str, ...]
    """Why there are no choices at all (the player can't be added to this team)."""
    choices: tuple[DropChoice, ...]
    """Everyone on the roster: who costs least to drop first (the page's own drop before its
    equals), those who can't go last."""


def _limit_reason(add: LivePlayer, over: int) -> str:
    kind = add.position.value if add.position else "such"
    return (
        f"Your league lets a team hold at most {over} {kind} players, and that would make one more."
    )


def _order(choice: DropChoice) -> tuple[int, float, bool, str, str]:
    """Who costs least first; among equals the page's own drop, then by name."""
    name = (choice.player.name, choice.player.player_id)
    if choice.gain is None:
        return (1, 0.0, False, *name)
    return (0, -round(choice.gain / GAIN_STEP), not choice.pages, *name)


def drop_choices(ctx: Context, add: LivePlayer) -> DropChoices:
    """Every player of the roster as the drop for ``add``."""
    first: Swap = swap(ctx, add)
    blank = DropChoices(add=add, week=first.week, weeks=first.weeks, reasons=(), choices=())
    if first.gain is None:
        # The question doesn't fit this team (he is taken, already here, the team is out).
        return replace(blank, reasons=first.reasons)
    if ctx.bench_locked and add.player_id in ctx.claims:
        # As swap: a claim runs after the games, so it may drop a locked bench player.
        ctx = replace(ctx, view=replace(ctx.view, frozen=ctx.view.frozen - ctx.bench_locked))
    view = ctx.view
    roster = set(view.roster)
    now = _value(ctx, roster)
    pages = first.best_drop.player_id if first.best_drop is not None else None
    choices = []
    for pid in sorted(roster):
        player = _known(ctx, pid)
        reasons = _drop_reasons(ctx, player)
        if ctx.helper is not None:
            over = over_limit(view, roster, add.player_id, pid)
            if over is not None:
                reasons.append(_limit_reason(add, over))
        if reasons:
            choices.append(DropChoice(player, None, reasons[0], pid == pages))
            continue
        gain = _value(ctx, (roster | {add.player_id}) - {pid}) - now
        choices.append(DropChoice(player, gain, None, pid == pages))
    return replace(blank, choices=tuple(sorted(choices, key=_order)))
