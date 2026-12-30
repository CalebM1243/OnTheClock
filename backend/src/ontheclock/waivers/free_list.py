"""The free players of one league, to browse: the best at a position (or the best few at
every position), each with what he is expected to score and what adding him would be
worth to this team.

Nothing here is advice of its own. Every number is the waiver page's: a player's points
are the outlook the page counts him for, and the gain is :func:`ontheclock.waivers.swap.swap`
with the page's own drop, so a player the page suggests shows the gain the page shows.
The list only lets a person look past the few moves the page names.

A list is the ``limit`` free players expected to score most over the weeks the page
counts; the swap is priced for those alone, which bounds the work of one read.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

from ontheclock.domain.enums import Position
from ontheclock.waivers.addable import Add
from ontheclock.waivers.helper import TIE, Helper, _Hold, _Worth
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.matchup import WeekLines
from ontheclock.waivers.replay import SeatView
from ontheclock.waivers.rules import over_limit
from ontheclock.waivers.swap import GUILLOTINE_WEEKS, Context, swap

MAX_LIMIT = 40
"""The most players one list holds."""
EACH = 3
"""How many of each position the list without a position holds."""
ORDER = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF)
"""The positions a list may be asked for, in the order their tabs stand."""
GAIN_STEP = 0.05
"""Gains closer than this rank as equal (they print the same): points then decide."""


GameState = Literal["ahead", "started", "bye", "unknown"]
"""His game this week: still to come, kicked off, none, or no schedule to say."""


@dataclass(frozen=True)
class FreePlayer:
    player: LivePlayer
    this_week: float
    """What the page counts him for this week (0 on a bye or ruled out)."""
    ahead: float
    """The same, summed over the weeks :attr:`FreeList.weeks` counts."""
    addable: Add | None
    gain: float | None = None
    """What adding him adds to this team over those weeks, with :attr:`drop` gone
    (``None``: no number can be given, or the league doesn't allow the move)."""
    drop: LivePlayer | None = None
    """Who the page would drop for him (``None``: nobody has to go)."""
    to_ir: LivePlayer | None = None
    """Who goes to an open IR slot to make room instead."""
    clears_floor: bool | None = None
    """The gain is enough for the page to suggest the move."""
    kickoff: datetime | None = None
    """His game this week; ``None`` on a bye or with no schedule."""
    state: GameState = "unknown"
    reserve: bool = False
    """He is in an IR or taxi slot (your own players only)."""


@dataclass(frozen=True)
class FreeList:
    week: int
    weeks: int
    """How many weeks ``ahead`` and ``gain`` count, this one included."""
    position: Position | None
    players: tuple[FreePlayer, ...]
    positions: tuple[Position, ...]
    """The positions with a free player to list, in :data:`ORDER`."""
    in_play: bool = False
    """Some of this week's games have kicked off and some have not."""
    mine: tuple[FreePlayer, ...] = ()
    """Your own players in the same numbers (only with no position asked for)."""
    best: tuple[FreePlayer, ...] = ()
    """Of each position you have, the free player expected to score most this week and
    the one over the weeks counted, to set beside yours."""


def _game(
    player: LivePlayer, games: WeekLines | None, now: datetime | None
) -> tuple[GameState, datetime | None]:
    if games is None or now is None or player.team is None:
        return "unknown", None
    game = games.games.get(player.team)
    if game is None:
        return "bye", None
    return ("started" if game.kickoff <= now else "ahead"), game.kickoff


def _in_play(games: WeekLines | None, now: datetime | None) -> bool:
    if games is None or now is None:
        return False
    begun = {game.kickoff <= now for game in games.games.values()}
    return begun == {True, False}


def _weeks(ctx: Context) -> tuple[int, ...]:
    view = ctx.view
    if ctx.helper is None:
        return view.remaining[:GUILLOTINE_WEEKS]
    return view.remaining[: ctx.helper.horizon]


def _free(ctx: Context) -> list[LivePlayer]:
    """Everyone nobody has whom the league's numbers can place and its lineup can start: no
    kickers in a league without a kicker spot."""
    positions = ctx.view.positions
    startable: set[Position] = set().union(*(slot.eligible for slot in ctx.view.seats))
    return [
        player
        for pid, player in ctx.players.items()
        if pid not in ctx.mine
        and pid not in ctx.owners
        and player.position in ORDER
        and player.position in startable
        and pid in positions
    ]


def _row(ctx: Context, player: LivePlayer, weeks: tuple[int, ...]) -> FreePlayer:
    view = ctx.view
    points = [view.knowledge.outlook(player.player_id, w, view.week) for w in weeks]
    return FreePlayer(
        player=player,
        this_week=points[0] if points else 0.0,
        ahead=sum(points),
        addable=ctx.addable.get(player.player_id),
    )


def _timed(row: FreePlayer, games: WeekLines | None, now: datetime | None) -> FreePlayer:
    state, kickoff = _game(row.player, games, now)
    return replace(row, state=state, kickoff=kickoff)


class _Pricer:
    """:meth:`Helper.add_value` for many adds to one roster. The helper reads the roster's
    worth and the free agents' level afresh for every add it is asked about; a list asks
    about dozens, so here both are read once per view and shared. The numbers are the
    helper's own (a test compares each with ``add_value``). It lives here and not on
    :class:`Helper` so the helper, which January's test reads, stays as it is."""

    def __init__(self, helper: Helper) -> None:
        self._helper = helper
        self._shared: dict[int, tuple[SeatView, _Worth, _Hold]] = {}
        self._eased: SeatView | None = None

    def view_for(self, ctx: Context, add: str) -> SeatView:
        """The view a move for ``add`` is priced on: a claim runs after the games, so (as on
        the page) it may drop a bench player whose spot is locked until then."""
        if not ctx.bench_locked or add not in ctx.claims:
            return ctx.view
        if self._eased is None:
            self._eased = replace(ctx.view, frozen=ctx.view.frozen - ctx.bench_locked)
        return self._eased

    def add_value(self, view: SeatView, add: str) -> tuple[float, str | None]:
        helper = self._helper
        if id(view) not in self._shared:
            worth = _Worth(view, view.remaining[: helper.horizon], helper.discount)
            self._shared[id(view)] = (view, worth, _Hold(view))
        _, worth, hold = self._shared[id(view)]
        best = helper._best_move(
            view, set(view.roster), {add}, worth, hold, {add: float("-inf")}, set()
        )
        return (0.0, None) if best is None else (best[0], best[2])


def _priced(ctx: Context, row: FreePlayer, pricer: _Pricer | None) -> FreePlayer:
    """``row`` with what the move is worth, when the league allows it: the answer
    :func:`~ontheclock.waivers.swap.swap` gives when no drop is named, without the parts of
    it a list doesn't show (a test holds the two together)."""
    helper, add = ctx.helper, row.player.player_id
    if (
        helper is None or pricer is None
    ):  # a league valued by the guillotine rule: few, and swap knows how
        answer = swap(ctx, row.player)
        if not answer.allowed or answer.gain is None:
            return row
        return replace(row, gain=answer.gain, drop=answer.drop, clears_floor=answer.clears_floor)
    view = pricer.view_for(ctx, add)
    gain, drop = pricer.add_value(view, add)
    full = len(view.roster) >= view.roster_cap
    to_ir = helper.ir_room(view) if full else None
    if to_ir is not None:
        drop = None
    elif full and drop is None:
        return row  # nobody may be dropped
    if drop is not None and drop in ctx.keep:
        return row
    if over_limit(view, set(view.roster) - {to_ir or ""}, add, drop) is not None:
        return row
    return replace(
        row,
        gain=gain,
        drop=None if drop is None else ctx.players.get(drop),
        to_ir=None if to_ir is None else ctx.players.get(to_ir),
        clears_floor=gain >= helper.floor(view, add) - TIE,
    )


def _by_points(row: FreePlayer) -> tuple[float, float, str]:
    return (-row.ahead, -row.this_week, row.player.player_id)


def _by_gain(row: FreePlayer) -> tuple[float, int, float, float, str]:
    """Who helps this team most first. Those who don't help (or can't be added) follow by
    points, position after position where the list holds several."""
    gain = 0.0 if row.gain is None or row.gain < GAIN_STEP else row.gain
    position = row.player.position
    place = ORDER.index(position) if gain == 0.0 and position in ORDER else 0
    return (-round(gain / GAIN_STEP), place, *_by_points(row))


def _picked(rows: list[FreePlayer], limit: int, in_play: bool) -> list[FreePlayer]:
    """The rows to price of one position, best by points first. While games are on, also
    the best of those still to play, so the list isn't filled with men who have played."""
    chosen = rows[:limit]
    if in_play:
        later = [row for row in rows[limit:] if row.state == "ahead"]
        chosen += later[: limit - sum(row.state == "ahead" for row in chosen)]
    return chosen


def _still_first(rows: list[FreePlayer], limit: int) -> list[FreePlayer]:
    """While games are on: those who don't help and can still play come before those
    who don't help and can't; then at most ``limit`` of each position."""
    ordered = sorted(
        rows,
        key=lambda row: (_by_gain(row)[0], _by_gain(row)[0] == 0 and row.state != "ahead"),
    )
    held: dict[Position | None, int] = {}
    kept: list[FreePlayer] = []
    for row in ordered:
        held[row.player.position] = held.get(row.player.position, 0) + 1
        if held[row.player.position] <= limit:
            kept.append(row)
    return kept


def _mine(
    ctx: Context, weeks: tuple[int, ...], games: WeekLines | None, now: datetime | None
) -> list[FreePlayer]:
    """Your roster priced by the list's own :func:`_row`."""
    return [
        replace(
            _timed(_row(ctx, player, weeks), games, now),
            addable=None,
            reserve=pid in ctx.reserve,
        )
        for pid in sorted(ctx.mine)
        if (player := ctx.players.get(pid)) is not None
    ]


def _best(
    by_position: dict[Position, list[FreePlayer]], mine: list[FreePlayer]
) -> list[FreePlayer]:
    """Per position of yours: the free player with the most over the weeks, and the one
    with the most this week who can still play. Nobody the league keeps from being added."""
    chosen: dict[str, FreePlayer] = {}
    for position in ORDER:
        if not any(row.player.position is position for row in mine):
            continue
        found = [row for row in by_position.get(position, []) if row.addable is not Add.NO]
        if not found:
            continue
        this_week = [row for row in found if row.state not in ("started", "bye")]
        for row in (found[0], max(this_week or found, key=lambda row: row.this_week)):
            chosen[row.player.player_id] = row
    return list(chosen.values())


def free_players(
    ctx: Context,
    position: Position | None = None,
    limit: int = 25,
    games: WeekLines | None = None,
    now: datetime | None = None,
) -> FreeList:
    """The free players to show: of ``position`` the ``limit`` expected to score most, or
    with no position the best :data:`EACH` of every one. They stand in the order of what
    each adds to this team, then of points. A team with no moves (``ctx.out``) gets the
    players and their points, with no gains. ``games``: this week's schedule, for each
    row's kickoff."""
    limit = max(1, min(limit, MAX_LIMIT))
    weeks = _weeks(ctx)
    rows = [_row(ctx, player, weeks) for player in _free(ctx)]
    in_play = _in_play(games, now)
    by_position: dict[Position, list[FreePlayer]] = {}
    for row in sorted(rows, key=_by_points):
        if row.player.position is not None:
            by_position.setdefault(row.player.position, []).append(row)
    for pos, found in by_position.items():
        by_position[pos] = [_timed(row, games, now) for row in found]
    each = EACH if position is None else limit
    wanted = ORDER if position is None else (position,)
    chosen = [row for pos in wanted for row in _picked(by_position.get(pos, []), each, in_play)]
    if ctx.out is None:
        pricer = None if ctx.helper is None else _Pricer(ctx.helper)
        chosen = [_priced(ctx, row, pricer) for row in chosen]
    ordered = sorted(chosen, key=_by_gain)
    mine = _mine(ctx, weeks, games, now) if position is None else []
    if in_play:
        ordered = _still_first(ordered, each)
    return FreeList(
        week=ctx.view.week,
        weeks=len(weeks),
        position=position,
        players=tuple(ordered[:MAX_LIMIT]),
        positions=tuple(pos for pos in ORDER if by_position.get(pos)),
        in_play=in_play,
        mine=tuple(mine),
        best=tuple(_best(by_position, mine)),
    )
