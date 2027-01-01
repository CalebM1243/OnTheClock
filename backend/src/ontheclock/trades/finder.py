"""Trades worth offering (docs/TRADES.md, "Trade ideas"). Read-only: nothing is sent.

Of every 1-for-1, 2-for-1 and 1-for-2 of quarterbacks, running backs, receivers and
tight ends between the person's team and each other team, keep those that look at least
as much like completed trades as the median real one (:mod:`lookalike`), rank them by a
quick one-typical-week value, and run the trade analyzer's own value on the best
:data:`EVALUATED`. A trade is suggested only if it helps the person and costs the other
team at most :data:`OTHER_TEAM_COST` points a week by that value.

This is the method that was measured, and the constants are the measured ones. What it
does **not** show: that the other manager gains (on average they lose about a point a
week), or how likely an offer is to be accepted.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime

import numpy as np

from ontheclock.domain.enums import Position
from ontheclock.trades.analysis import SUM_WEIGHT, SideResult, TradeError, trade_sides
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.lineup import WIRE_DEPTH, Lineups
from ontheclock.trades.lookalike import (
    NOTHING,
    POSITIONS,
    TRADED_POSITIONS,
    Board,
    Bools,
    Floats,
    Ints,
    Model,
    load_model,
    swapped_totals,
)
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers.knowledge import Knowledge, Outlook
from ontheclock.waivers.live_form import LiveForm
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.swapped import SwappedKnowledge

FIRST_WEEK = 4
"""The first week ideas are shown: the earliest one the method was measured in."""
MIN_WEEKS_LEFT = 2
"""Fewest regular-season weeks left for a suggestion."""
MIN_ROSTER = 8
"""A team with fewer players the projections know is left out."""
OTHER_TEAM_COST = 2.0
"""Most points a week a suggestion may cost the other team, by the analyzer's value (the
median worse-off side of completed trades)."""
OTHER_TEAM_QUICK_COST = 2.25
"""The same for the quick value, a little looser: the analyzer's value decides."""
EVALUATED = 60
"""Most trades the analyzer's value is run on, best quick value first."""
ENOUGH = 25
"""... stopping once this many of them passed."""
PER_TEAM_ASKED = 2
"""Ideas one team may have when a position is asked for."""
IDEAS_SHOWN = 3
"""Ideas returned, each with a different team (:data:`PER_TEAM_ASKED`). The second and
third were measured on the tune part only (docs/TRADES.md)."""

_ORDER = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF)
_INDEX = {position: i for i, position in enumerate(_ORDER)}


@dataclass(frozen=True)
class Idea:
    team_id: str
    label: str
    sides: tuple[SideResult, SideResult]
    """The analyzer's two sides: the person's team first."""
    weeks: int

    @property
    def gives(self) -> tuple[str, ...]:
        return self.sides[0].gives

    @property
    def gets(self) -> tuple[str, ...]:
        return self.sides[0].gets

    @property
    def mine_per_week(self) -> float:
        """The planned gain for the person's team, points a week, as the page shows it
        (the change in the best lineup)."""
        return self.sides[0].value / self.weeks

    @property
    def theirs_per_week(self) -> float:
        return self.sides[1].value / self.weeks

    @property
    def finder_mine_per_week(self) -> float:
        """What the finder ranks by and limits on: the old blend (``finder_value``)."""
        return self.sides[0].finder_value / self.weeks

    @property
    def finder_theirs_per_week(self) -> float:
        return self.sides[1].finder_value / self.weeks


def hidden(league: TradeLeague) -> bool:
    """Whether the page shouldn't offer ideas for this league at all."""
    return (
        not league.redraft
        or _closed(league)
        or league.regular_weeks - league.week + 1 < MIN_WEEKS_LEFT
    )


def _closed(league: TradeLeague) -> bool:
    """Whether trades have closed (Sleeper gives a week, ESPN a time, Yahoo a day)."""
    if league.deadline_week is not None and league.week > league.deadline_week:
        return True
    return league.deadline_at is not None and datetime.now(UTC) > league.deadline_at


def blocked(league: TradeLeague) -> str | None:
    """Why the league itself can't have ideas now, before any stats are looked at."""
    if not league.redraft:
        return "Trade ideas are only for redraft leagues."
    if _closed(league):
        return "The trade deadline has passed."
    if league.regular_weeks - league.week + 1 < MIN_WEEKS_LEFT:
        return "The regular season is nearly over."
    if league.week < FIRST_WEEK:
        return f"Trade ideas start in week {FIRST_WEEK}, once there are games to go on."
    return None


def unavailable(league: TradeLeague, board: Outlook | None = None) -> str | None:
    """Why there are no ideas for this league, or ``None``. ``board``: see
    :func:`find_trades`."""
    if (why := blocked(league)) is not None:
        return why
    if _season(_boarded(league, board)) is None:
        return "Trade ideas need this season's game stats, which couldn't be read. Try later."
    return None


def _boarded(league: TradeLeague, board: Outlook | None) -> TradeLeague:
    """``league`` as the look-alike model reads it."""
    return league if board is None else replace(league, outlook=board)


def _season(league: TradeLeague) -> tuple[SeasonStats, Callable[[str], float]] | None:
    """This season's games and each player's chance to play this week."""
    outlook = league.outlook
    if isinstance(outlook, LiveForm):
        return outlook.knowledge.stats, outlook.play_chance
    if isinstance(outlook, Knowledge | SwappedKnowledge):
        return outlook.stats, lambda p: outlook.plays(p, league.week)
    return None


@dataclass(frozen=True)
class _Table:
    """The board the look-alike model reads, and the numbers for the quick value."""

    ids: list[str]
    board: Board
    expected: Floats
    """Expected points in a typical week left."""
    wire: Floats
    """Replacement level per position in a typical week left."""


def _table(
    league: TradeLeague,
    points: PlayerPoints,
    lineups: Lineups,
    board_outlook: Outlook | None = None,
) -> _Table:
    read = _boarded(league, board_outlook)
    season, outlook = _season(read), read.outlook
    if season is None or outlook is None:
        raise TradeError("no game stats for this league")
    stats, chance_now = season
    week = league.week
    rostered = {p for t in league.teams for p in t.players}
    positions = {
        p: player.position
        for p in rostered | league.free
        if (player := league.players.get(p)) is not None and player.position in _INDEX
    }
    ids = sorted(positions)
    index = {p: i for i, p in enumerate(ids)}
    pos = np.array(
        [_INDEX[position] for p in ids if (position := positions[p]) is not None], dtype=np.int64
    )
    per_game = np.array([outlook.per_game(p, week) for p in ids], dtype=np.float64)
    played = [stats.week_points(w) for w in range(1, week)]
    average = [
        float(np.mean(got)) if (got := [w[p] for w in played if p in w]) else 0.0 for p in ids
    ]
    last = [played[-1].get(p, 0.0) if played else 0.0 for p in ids]
    soon = range(week + 1, min(week + 3, league.regular_weeks + 1))
    chance = []
    for i, p in enumerate(ids):
        rate = per_game[i]
        if rate <= 0:
            chance.append(0.0)
            continue
        later = (min(1.0, outlook.outlook(p, x, week) / rate) for x in soon)
        chance.append(max([chance_now(p), *later]))
    free = np.array([p not in rostered for p in ids], dtype=bool)
    seats = sorted(
        ([position in seat.eligible for position in _ORDER] for seat in league.seats), key=sum
    )
    board = Board(
        week=week,
        pos=pos,
        per_game=per_game,
        preseason=np.array([stats.preseason.get(p, 0.0) for p in ids], dtype=np.float64),
        average=np.array(average, dtype=np.float64),
        last=np.array(last, dtype=np.float64),
        adp=np.array([league.adp.get(p, 0.0) for p in ids], dtype=np.float64),
        chance=np.array(chance, dtype=np.float64),
        free=free,
        rosters={
            t.team_id: np.array(sorted(index[p] for p in t.players if p in index), dtype=np.int64)
            for t in league.teams
        },
        seats=np.array([s for s in seats if any(s)], dtype=bool).reshape(-1, POSITIONS),
        wire_per_game=_wire_rates(pos, per_game, free),
    )
    window = points.window()
    expected = np.array([np.mean(points.weekly(p)[:window]) for p in ids], dtype=np.float64)
    wire = np.array(
        [float(np.mean(lineups.wire.get(position, (0.0,)))) for position in _ORDER],
        dtype=np.float64,
    )
    return _Table(ids, board, expected, wire)


def _wire_rates(pos: Ints, per_game: Floats, free: Bools) -> Floats:
    rates = np.zeros(POSITIONS)
    for q in range(POSITIONS):
        best = np.sort(per_game[free & (pos == q)])[::-1][:WIRE_DEPTH]
        if len(best):
            rates[q] = best.mean()
    return rates


def candidates(mine: Ints, theirs: Ints) -> tuple[Ints, Ints]:
    """Every 1-for-1, 2-for-1 and 1-for-2 of two lists of players: ``(gives, gets)``,
    each ``(trades, 2)`` padded with :data:`NOTHING`."""

    def sets(players: Ints) -> tuple[Ints, Ints]:
        one = np.column_stack([players, np.full(len(players), NOTHING)])
        i, j = np.triu_indices(len(players), 1)
        return one.astype(np.int64), np.column_stack([players[i], players[j]]).astype(np.int64)

    (one_mine, two_mine), (one_theirs, two_theirs) = sets(mine), sets(theirs)
    gives, gets = [], []
    for a, b in ((one_mine, one_theirs), (two_mine, one_theirs), (one_mine, two_theirs)):
        i, j = np.meshgrid(np.arange(len(a)), np.arange(len(b)), indexing="ij")
        gives.append(a[i.ravel()])
        gets.append(b[j.ravel()])
    return np.vstack(gives), np.vstack(gets)


@dataclass(frozen=True)
class _Quick:
    """One candidate that helps the person by the quick value and looks real."""

    value: float
    team: TradeTeam
    gives: tuple[str, ...]
    gets: tuple[str, ...]


def _named(get: str | None, give: str | None) -> tuple[str, str] | None:
    if get is not None and give is not None:
        raise ValueError("name a player to get or to give, not both")
    if get is not None:
        return ("get", get)
    return None if give is None else ("give", give)


def _named_index(
    named: tuple[str, str] | None, ids: Sequence[str], mine: Ints, tradeable: Bools
) -> int | None:
    """Where the named player is in ``ids`` (-1: nobody is named), or ``None`` when he can't
    be part of such a trade: unknown, not tradeable, or (to give him) not on my team."""
    if named is None:
        return -1
    kind, player = named
    if player not in ids:
        return None
    wanted = list(ids).index(player)
    if not tradeable[wanted] or (kind == "give" and wanted not in mine):
        return None
    return wanted


def _with_named(
    named: tuple[str, str] | None, wanted: int, gives: Ints, gets: Ints
) -> tuple[Ints, Ints]:
    """Only the candidates that get (or give) the named player."""
    if named is None:
        return gives, gets
    rows = ((gets if named[0] == "get" else gives) == wanted).any(axis=1)
    return gives[rows], gets[rows]


def _holds(named: tuple[str, str] | None, idea: Idea) -> bool:
    """Whether the idea still has the named player (a stand-in for a trade that drops a
    player must name him too)."""
    return named is None or named[1] in (idea.gets if named[0] == "get" else idea.gives)


def _shortlist(
    league: TradeLeague,
    table: _Table,
    me: TradeTeam,
    model: Model,
    until: float | None,
    untradeable: frozenset[str] = frozenset(),
    named: tuple[str, str] | None = None,
    wants: Position | None = None,
    keep_mine: frozenset[str] = frozenset(),
) -> list[_Quick]:
    """Every candidate that passes the quick value and looks real, best first.
    ``named``: ``("get", player)`` or ``("give", player)``: only candidates that get (or
    give) that player, taken out before anything is valued. ``wants``: only candidates
    that get a player of that position. ``keep_mine``: players never given."""
    board, expected = table.board, table.expected
    mine = board.rosters[me.team_id]
    tradeable = np.array([p not in untradeable for p in table.ids], dtype=bool)
    tradeable &= board.pos < TRADED_POSITIONS
    wanted = _named_index(named, table.ids, mine, tradeable)
    if wanted is None:
        return []
    nobody = np.full((1, 1), NOTHING)
    offered = tradeable & np.array([p not in keep_mine for p in table.ids], dtype=bool)

    def now(roster: Ints) -> float:
        return float(
            swapped_totals(expected, board.pos, roster, nobody, nobody, table.wire, board.seats)[0]
        )

    def added(players: Ints) -> Floats:
        return np.asarray(np.where(players >= 0, expected[players], 0.0).sum(1))

    found: list[_Quick] = []
    base = now(mine)
    for team in sorted(league.teams, key=_team_order):
        _in_time(until)
        theirs = board.rosters[team.team_id]
        if team.team_id == me.team_id or len(theirs) < MIN_ROSTER:
            continue
        if named is not None and named[0] == "get" and wanted not in theirs:
            continue
        gives, gets = candidates(mine[offered[mine]], theirs[tradeable[theirs]])
        gives, gets = _with_named(named, wanted, gives, gets)
        if wants is not None:
            rows = ((gets >= 0) & (board.pos[gets] == _INDEX[wants])).any(axis=1)
            gives, gets = gives[rows], gets[rows]
        if not len(gives):
            continue
        sums = SUM_WEIGHT * (added(gets) - added(gives))
        lineup = swapped_totals(expected, board.pos, mine, gives, gets, table.wire, board.seats)
        value = lineup - base + sums
        lineup = swapped_totals(expected, board.pos, theirs, gets, gives, table.wire, board.seats)
        cost = lineup - now(theirs) - sums
        keep = (value > 0) & (cost >= -OTHER_TEAM_QUICK_COST)
        if not keep.any():
            continue
        gives, gets, value = gives[keep], gets[keep], value[keep]
        real = model.score(board, me.team_id, team.team_id, gives, gets) >= model.floor
        for row in np.flatnonzero(real):
            found.append(
                _Quick(
                    float(value[row]),
                    team,
                    tuple(table.ids[i] for i in gives[row] if i >= 0),
                    tuple(table.ids[i] for i in gets[row] if i >= 0),
                )
            )
    found.sort(key=lambda c: -c.value)  # stable: ties stay in team and player order
    return found


_Key = tuple[str, tuple[str, ...], tuple[str, ...]]


def _key(quick: _Quick) -> _Key:
    return quick.team.team_id, quick.gives, quick.gets


def _team_order(team: TradeTeam) -> tuple[int, str]:
    return len(team.team_id), team.team_id


def _in_time(until: float | None) -> None:
    if until is not None and time.monotonic() > until:
        raise TimeoutError("looking for trades took too long")


def find_trades(
    league: TradeLeague,
    team_id: str,
    *,
    until: float | None = None,
    model: Model | None = None,
    board: Outlook | None = None,
    untradeable: frozenset[str] = frozenset(),
    exclude: Collection[tuple[frozenset[str], frozenset[str]]] = (),
    get: str | None = None,
    give: str | None = None,
    wants: Position | None = None,
    keep: frozenset[str] = frozenset(),
) -> list[Idea]:
    """The trades worth offering for ``team_id``, best first: at most
    :data:`IDEAS_SHOWN`, each with a different team. Empty when none passes or when
    :func:`unavailable`. ``until``: a :func:`time.monotonic` time to give up at
    (:class:`TimeoutError`). ``board``: what the look-alike model reads, where that
    differs from the league's ``outlook`` (ESPN). ``untradeable``: players no idea may
    name. ``exclude``: ideas the person marked (players given, players got): never
    shown, the next one that passes takes the place (:mod:`ontheclock.trades.offers`);
    empty, the result is as it was before. ``get`` or ``give`` (not both): only ideas that
    get, or give, that player, up to :data:`IDEAS_SHOWN` different offers even when they
    are all with one team; every other rule is the same, and a simpler trade standing in
    for one that drops a player you receive must still hold him. ``wants``: only ideas
    that get a player of that position who would start for the person, up to
    :data:`PER_TEAM_ASKED` a team (a named player wins over it). ``keep``: players no
    idea may give away or drop. Both only narrow what is looked at."""
    named = _named(get, give)
    wants = None if named is not None else wants
    me = league.team(team_id)
    if me is None:
        raise TradeError("that team is not in the league")
    if unavailable(league, board) is not None:
        return []
    points = PlayerPoints(league)
    lineups = Lineups(points)
    table = _table(league, points, lineups, board)
    if len(table.board.rosters[me.team_id]) < MIN_ROSTER:
        return []
    weeks = points.window()
    model = model or load_model()
    found = _shortlist(league, table, me, model, until, untradeable, named, wants, keep)
    if exclude:
        marked = set(exclude)
        found = [c for c in found if (frozenset(c.gives), frozenset(c.gets)) not in marked]
    cleared = {_key(c): c for c in found}
    tried: set[_Key] = set()
    passed: list[Idea] = []

    def sides_of(quick: _Quick) -> tuple[SideResult, SideResult]:
        _in_time(until)
        tried.add(_key(quick))
        return trade_sides(lineups, me, quick.team, frozenset(quick.gives), frozenset(quick.gets))

    for quick in found[:EVALUATED]:
        if _key(quick) in tried:
            continue
        sides = sides_of(quick)
        # Nobody offers for a player only to drop them: offer the trade without that
        # player instead, if it passes on its own.
        if set(quick.gets) & set(sides[0].dropped):
            kept = tuple(p for p in quick.gets if p not in sides[0].dropped)
            simpler = cleared.get((quick.team.team_id, quick.gives, kept))
            if simpler is None or _key(simpler) in tried:
                continue
            quick, sides = simpler, sides_of(simpler)
            if set(quick.gets) & set(sides[0].dropped):
                continue
        idea = Idea(quick.team.team_id, quick.team.label, sides, weeks)
        if not _holds(named, idea) or not keep.isdisjoint(sides[0].dropped):
            continue
        if wants is not None and not _would_start(lineups, me, sides[0], wants):
            continue
        if (
            idea.finder_mine_per_week > 0
            and idea.mine_per_week > 0  # the number shown for the user must be a gain
            and idea.finder_theirs_per_week >= -OTHER_TEAM_COST
            and not (untradeable and not untradeable.isdisjoint(sides[0].dropped))
        ):
            passed.append(idea)
            if len(passed) == ENOUGH:
                break
    return _shown(passed, named, wants)


def _would_start(lineups: Lineups, me: TradeTeam, side: SideResult, wants: Position) -> bool:
    """Whether a player of ``wants`` got in the trade is in the best lineup after it in at
    least half of the weeks counted."""
    after = (frozenset(me.active) - set(side.gives)) | set(side.gets)
    starts = lineups.detail(after - set(side.dropped)).starts
    weeks = lineups.players.window()
    return any(
        (player := lineups.league.players.get(p)) is not None
        and player.position == wants
        and starts.get(p, 0.0) * 2 >= weeks
        for p in side.gets
    )


def _shown(
    passed: list[Idea], named: tuple[str, str] | None, wants: Position | None = None
) -> list[Idea]:
    """The ideas shown, best first: one per team, or (a player named) the best few of any
    team."""
    best = sorted(passed, key=lambda i: -i.finder_mine_per_week)
    if named is not None:
        return best[:IDEAS_SHOWN]
    most = 1 if wants is None else PER_TEAM_ASKED
    taken: Counter[str] = Counter()
    shown: list[Idea] = []
    for idea in best:
        if taken[idea.team_id] < most:
            taken[idea.team_id] += 1
            shown.append(idea)
    return shown[:IDEAS_SHOWN]


def random_lookalike(
    league: TradeLeague, team_id: str, rng: np.random.Generator, *, model: Model | None = None
) -> Idea | None:
    """The comparison the finder is measured against: any one of the trades that look as
    real as :func:`find_trades` asks for, picked at random with no value rule. ``None``
    when there is none, or ideas are :func:`unavailable`."""
    me = league.team(team_id)
    if me is None:
        raise TradeError("that team is not in the league")
    if unavailable(league) is not None:
        return None
    points = PlayerPoints(league)
    lineups = Lineups(points)
    table = _table(league, points, lineups)
    board = table.board
    mine = board.rosters[me.team_id]
    if len(mine) < MIN_ROSTER:
        return None
    model = model or load_model()
    found: list[tuple[TradeTeam, Ints, Ints]] = []
    for team in sorted(league.teams, key=_team_order):
        theirs = board.rosters[team.team_id]
        if team.team_id == me.team_id or len(theirs) < MIN_ROSTER:
            continue
        gives, gets = candidates(
            mine[board.pos[mine] < TRADED_POSITIONS], theirs[board.pos[theirs] < TRADED_POSITIONS]
        )
        real = model.score(board, me.team_id, team.team_id, gives, gets) >= model.floor
        if real.any():
            found.append((team, gives[real], gets[real]))
    total = sum(len(gives) for _, gives, _ in found)
    if not total:
        return None
    pick = int(rng.integers(total))
    at = 0
    while pick >= len(found[at][1]):
        pick -= len(found[at][1])
        at += 1
    team, gives, gets = found[at]
    give = frozenset(table.ids[i] for i in gives[pick] if i >= 0)
    get = frozenset(table.ids[i] for i in gets[pick] if i >= 0)
    sides = trade_sides(lineups, me, team, give, get)
    return Idea(team.team_id, team.label, sides, points.window())
