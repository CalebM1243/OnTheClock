"""Answers to "should I drop A for B?" and "how does this player look?" for one team.

Both read what the waiver page reads: the same players, the same numbers and the same
roster value (:meth:`~ontheclock.waivers.helper.Helper.roster_value`, which every move on
the page is priced by), so a pair the page suggests gets the gain the page shows. Nothing
here changes the page's advice; it only asks it a question about two named players.

:class:`Context` is everything one league gives these answers, built once per read by
:mod:`ontheclock.waivers.swap_sleeper` and :mod:`ontheclock.waivers.swap_espn`. An ESPN
Knockout league whose bids come from the guillotine rule
(:mod:`ontheclock.waivers.guillotine_bids`) is valued by that rule's own weeks instead.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

from ontheclock.waivers.addable import Add
from ontheclock.waivers.guillotine_bids import lineup_total, safe_drop
from ontheclock.waivers.helper import TIE, Helper
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.replay import SeatView
from ontheclock.waivers.rules import droppable, over_limit

MAX_CHOICES = 8
MIN_PART = 3
"""How long one word of part of a name must be before it is looked for."""
"""The most players listed when a name fits several."""
MAX_QUERY = 80
GUILLOTINE_WEEKS = 4
"""Weeks a later-weeks list shows in a league valued by the guillotine rule."""

Basis = Literal["helper", "guillotine"]


class PlayerNotFoundError(LookupError):
    """No player in this league's numbers answers to the name or id."""


class PlayerAmbiguousError(LookupError):
    """The name fits more than one player."""

    def __init__(self, query: str, choices: list[LivePlayer]) -> None:
        super().__init__(f"{query!r} fits {len(choices)} players")
        self.query = query
        self.choices = choices


@dataclass(frozen=True)
class Context:
    """One team's league, read once: what both answers are worked out from."""

    view: SeatView
    """The view the waiver page prices moves on (after players leave IR)."""
    players: Mapping[str, LivePlayer]
    mine: frozenset[str]
    """Everyone on the team, IR and taxi slots included."""
    reserve: frozenset[str]
    """Who of them is in an IR or taxi slot."""
    owners: Mapping[str, str]
    """Everyone else's players, by the name of the team that has him."""
    addable: Mapping[str, Add]
    helper: Helper | None
    """What prices a roster; ``None``: the guillotine rule's weeks (:attr:`basis`)."""
    week_source: str
    later_source: str
    notes: tuple[str, ...] = ()
    """What the numbers are valued with, in words (the Wednesday forecast, a season
    estimate in place of Sleeper's week)."""
    out: str | None = None
    """Why this team has no moves at all (it has been knocked out)."""
    bench_locked: frozenset[str] = frozenset()
    """Bench players the platform won't let go until the games are over; a claim, which
    runs after them, may still drop them."""
    claims: frozenset[str] = frozenset()
    """The free players the page's claim run is for (they can't be added now): a swap
    adding one of them may drop a ``bench_locked`` player."""
    keep: frozenset[str] = frozenset()
    """Players worth keeping for later seasons: the page never drops them."""
    read_at: datetime | None = None
    """When the projections behind the numbers were read."""
    season: int | None = None
    """A Sleeper league's season, for the numbers its pages print."""

    @property
    def basis(self) -> Basis:
        return "guillotine" if self.helper is None else "helper"


@dataclass(frozen=True)
class Swap:
    add: LivePlayer
    drop: LivePlayer | None
    week: int
    weeks: int
    """How many weeks :attr:`gain` counts."""
    basis: Basis
    sources: tuple[str, str]
    """Where this week's numbers and the later weeks' come from."""
    free: bool
    """Nobody in this league has him."""
    owner: str | None
    addable: Add | None
    allowed: bool = False
    reasons: tuple[str, ...] = ()
    """Why the swap can't be made (empty when it can)."""
    notes: tuple[str, ...] = ()
    drop_chosen: bool = False
    """``drop`` is the best one, picked because none was asked for."""
    best_drop: LivePlayer | None = None
    """Who the page would drop for ``add`` (``None``: nobody has to go)."""
    best_drop_gain: float | None = None
    to_ir: LivePlayer | None = None
    """Who goes to an open IR slot to make room instead of a drop."""
    gain: float | None = None
    """Points added over :attr:`weeks` weeks, this one counting most (as a page move's)."""
    gain_this_week: float | None = None
    floor: float | None = None
    """What a move must gain for the page to suggest it (``None``: the rule has none)."""
    clears_floor: bool | None = None
    over_limit: int | None = None


@dataclass(frozen=True)
class Look:
    player: LivePlayer
    status: Literal["yours", "free", "taken"]
    owner: str | None
    addable: Add | None
    weeks: tuple[tuple[int, float], ...]
    """Expected points for this week and each later week the page counts."""
    week: int
    sources: tuple[str, str]
    notes: tuple[str, ...]
    in_reserve: bool = False
    chance: float = 1.0


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.casefold()).split())


def _begins(name: str, words: set[str]) -> bool:
    parts = _norm(name).split()
    return all(any(part.startswith(word) for part in parts) for word in words)


def find(players: Mapping[str, LivePlayer], query: str) -> LivePlayer:
    """The player an id or name means. A name fits when it is the whole of his name, else
    when every word of it is in his name, else when every word starts one in his name
    ("gainw"; one of them three letters or more); several fits are
    :class:`PlayerAmbiguousError` with the likeliest first."""
    text = query.strip()
    if not text or len(text) > MAX_QUERY:
        raise PlayerNotFoundError(query)
    if text in players:
        return players[text]
    wanted = _norm(text)
    if not wanted:
        raise PlayerNotFoundError(query)
    exact = [p for p in players.values() if _norm(p.name) == wanted]
    words = set(wanted.split())
    found = exact or [p for p in players.values() if words <= set(_norm(p.name).split())]
    if not found and any(len(word) >= MIN_PART for word in words):
        found = [p for p in players.values() if _begins(p.name, words)]
    if not found:
        raise PlayerNotFoundError(query)
    if len(found) > 1:
        found.sort(key=lambda p: (-p.per_game, p.player_id))
        raise PlayerAmbiguousError(query, found[:MAX_CHOICES])
    return found[0]


def _value(ctx: Context, roster: Iterable[str], weeks: int | None = None) -> float:
    """The roster's expected points over the weeks the page counts (``weeks``: only that
    many of them, from this one)."""
    view = ctx.view
    if ctx.helper is not None:
        helper = ctx.helper if weeks is None else replace(ctx.helper, horizon=weeks)
        return helper.roster_value(view, roster)
    ordered = sorted(roster)
    counted = view.remaining if weeks is None else view.remaining[:weeks]
    return sum(lineup_total(view, ordered, w) for w in counted)


def _weeks(ctx: Context) -> int:
    helper = ctx.helper
    return len(ctx.view.remaining) if helper is None else len(ctx.view.remaining[: helper.horizon])


def _full(ctx: Context) -> bool:
    return len(ctx.view.roster) >= ctx.view.roster_cap


def _ir_room(ctx: Context) -> str | None:
    return None if ctx.helper is None else ctx.helper.ir_room(ctx.view)


def _best_drop(ctx: Context, add: str) -> tuple[float, str | None]:
    """What adding ``add`` is worth with the drop the page would choose, and who."""
    if ctx.helper is not None:
        return ctx.helper.add_value(ctx.view, add)
    if not _full(ctx):
        return _value(ctx, ctx.view.roster | {add}) - _value(ctx, ctx.view.roster), None
    drop = safe_drop(ctx.view, sorted(ctx.view.roster), add)
    after = ctx.view.roster | {add}
    if drop is None:
        return 0.0, None
    return _value(ctx, after - {drop}) - _value(ctx, ctx.view.roster), drop


def _status(
    ctx: Context, player: LivePlayer
) -> tuple[Literal["yours", "free", "taken"], str | None]:
    if player.player_id in ctx.mine:
        return "yours", None
    owner = ctx.owners.get(player.player_id)
    return ("free", None) if owner is None else ("taken", owner)


def swap(ctx: Context, add: LivePlayer, drop: LivePlayer | None = None) -> Swap:
    """What adding ``add`` and dropping ``drop`` is worth to this team. ``drop`` left out:
    the page's own drop for ``add`` when the roster is full, else nobody."""
    if ctx.bench_locked and add.player_id in ctx.claims:
        # A claim runs after the games, so (as on the page) it may drop a locked bench player.
        eased = replace(ctx.view, frozen=ctx.view.frozen - ctx.bench_locked)
        ctx = replace(ctx, view=eased)
    view = ctx.view
    status, owner = _status(ctx, add)
    state = ctx.addable.get(add.player_id) if status == "free" else None
    blank = Swap(
        add=add,
        drop=drop,
        week=view.week,
        weeks=_weeks(ctx),
        basis=ctx.basis,
        sources=(ctx.week_source, ctx.later_source),
        free=status == "free",
        owner=owner,
        addable=state,
    )
    refused = _refusal(ctx, add, status, owner, drop)
    if refused:
        return replace(blank, reasons=refused)
    reasons: list[str] = []
    notes: list[str] = []
    best_gain, best = _best_drop(ctx, add.player_id)
    best_player = None if best is None else _known(ctx, best)
    chosen = False
    full = _full(ctx)
    to_ir: str | None = None
    if drop is None:
        if full:
            to_ir = _ir_room(ctx)
            if to_ir is None and best is None:
                reasons.append(
                    "Your roster is full and nobody on it can be dropped (everyone is "
                    "locked, or one we can't value)."
                )
            elif to_ir is None:
                drop, chosen = best_player, True
    elif not full:
        notes.append("You have an open roster spot, so you don't have to drop anyone for him.")
    drop_id = None if drop is None else drop.player_id
    if drop is not None:
        reasons.extend(_drop_reasons(ctx, drop))
    over = None
    if ctx.helper is not None:
        over = over_limit(view, set(view.roster) - {to_ir or ""}, add.player_id, drop_id)
        if over is not None:
            kind = add.position.value if add.position else "such"
            reasons.append(
                f"Your league lets a team hold at most {over} {kind} players, and that "
                "would make one more."
            )
    if state is Add.NO:
        notes.append("The league's daily waivers lock adds today.")
    elif state is Add.CLAIM:
        notes.append("He's on waivers: this is a claim, not an add.")
    after = (set(view.roster) | {add.player_id}) - {drop_id or ""}
    gain = _value(ctx, after) - _value(ctx, view.roster)
    floor = None if ctx.helper is None else ctx.helper.floor(view, add.player_id)
    return replace(
        blank,
        drop=drop,
        allowed=not reasons,
        reasons=tuple(reasons),
        notes=tuple(notes),
        drop_chosen=chosen,
        best_drop=best_player,
        best_drop_gain=best_gain,
        to_ir=None if to_ir is None else _known(ctx, to_ir),
        gain=gain,
        gain_this_week=_value(ctx, after, 1) - _value(ctx, view.roster, 1),
        floor=floor,
        clears_floor=None if floor is None else gain >= floor - TIE,
        over_limit=over,
    )


def _known(ctx: Context, player_id: str) -> LivePlayer:
    return ctx.players.get(player_id) or LivePlayer(
        player_id, player_id, None, None, None, 0.0, 0.0
    )


def _refusal(
    ctx: Context, add: LivePlayer, status: str, owner: str | None, drop: LivePlayer | None
) -> tuple[str, ...]:
    """Why no numbers can be given at all: the question doesn't fit this team."""
    if ctx.out is not None:
        return (ctx.out,)
    if status == "yours":
        where = " in an IR slot" if add.player_id in ctx.reserve else ""
        return (f"{add.name} is already on your team{where}.",)
    if add.position is None or add.player_id not in ctx.view.positions:
        return (f"We have no position for {add.name}, so we can't value him.",)
    if status == "taken":
        return (f"{add.name} is on {owner}, so he can't be added.",)
    if drop is not None and drop.player_id not in ctx.mine:
        return (f"{drop.name} is not on your team.",)
    if drop is not None and drop.player_id == add.player_id:
        return ("The player to add and the one to drop are the same.",)
    return ()


def _drop_reasons(ctx: Context, drop: LivePlayer) -> list[str]:
    view = ctx.view
    pid = drop.player_id
    if pid in ctx.reserve and pid not in view.roster:
        return [
            f"{drop.name} is in an IR slot, which is not a roster spot: dropping him "
            "opens none. The page never suggests it."
        ]
    if pid in view.locked:
        return [f"{drop.name} is a starter whose game has started: he is locked."]
    if pid in ctx.keep:
        return [f"{drop.name} is worth keeping for later seasons, so the page never drops him."]
    if pid in view.frozen:
        return [f"{drop.name}'s roster spot is locked now (his game has started)."]
    if ctx.helper is not None and not droppable(view, pid):
        return [
            f"{drop.name} is one we can't value (a position this league's numbers don't "
            "cover), so the page never suggests dropping him."
        ]
    return []


def look(ctx: Context, player: LivePlayer) -> Look:
    """One player: his team and status here, who has him, and what he is expected to score
    this week and in the later weeks the page counts."""
    view = ctx.view
    status, owner = _status(ctx, player)
    count = _weeks(ctx) if ctx.helper is not None else min(GUILLOTINE_WEEKS, len(view.remaining))
    weeks = tuple(
        (w, view.knowledge.outlook(player.player_id, w, view.week)) for w in view.remaining[:count]
    )
    return Look(
        player=player,
        status=status,
        owner=owner,
        addable=ctx.addable.get(player.player_id) if status == "free" else None,
        weeks=weeks,
        week=view.week,
        sources=(ctx.week_source, ctx.later_source),
        notes=ctx.notes,
        in_reserve=player.player_id in ctx.reserve,
        chance=player.chance,
    )
