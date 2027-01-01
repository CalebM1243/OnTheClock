"""A trade checked without a league (issue #2143, docs/TRADES.md): the players named on
both sides, the league's size, scoring and lineup spots, and if wanted the rest of the
asker's team.

Nobody says who is a free agent, so it is a guess: at each position the players with the
most points still to come count as taken, as many as make the free level match real
leagues of that shape. The rest are free, and they set the replacement level."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.trades.analysis import TradeError, analyze_trade, shown
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.lineup import Lineups
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers.knowledge import Outlook
from ontheclock.waivers.live import LivePlayer

REGULAR_WEEKS = 14
PLAYOFF_WEEKS = 3
"""The common season: fourteen weeks, then playoffs in weeks 15 to 17."""
YOU, THEM = "1", "2"
_SKILL = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF)


@dataclass(frozen=True)
class Spots:
    """Each team's lineup spots and bench."""

    qb: int = 1
    rb: int = 2
    wr: int = 2
    te: int = 1
    flex: int = 1
    superflex: int = 0
    k: int = 1
    dst: int = 1
    bench: int = 6

    @property
    def seats(self) -> tuple[RosterSlot, ...]:
        counted = (
            (RosterSlot.QB, self.qb),
            (RosterSlot.RB, self.rb),
            (RosterSlot.WR, self.wr),
            (RosterSlot.TE, self.te),
            (RosterSlot.FLEX, self.flex),
            (RosterSlot.SUPER_FLEX, self.superflex),
            (RosterSlot.K, self.k),
            (RosterSlot.DEF, self.dst),
        )
        return tuple(seat for seat, n in counted for _ in range(n))

    @property
    def cap(self) -> int:
        return len(self.seats) + self.bench


@dataclass(frozen=True)
class Asked:
    teams: int
    spots: Spots
    give: tuple[str, ...]
    get: tuple[str, ...]
    team: tuple[str, ...] = ()
    """The asker's other players (not the ones given)."""


@dataclass(frozen=True)
class Read:
    """What the numbers come from, as Trades reads them for a league."""

    week: int
    players: Mapping[str, LivePlayer]
    outlook: Outlook | None
    projections_at: datetime | None


@dataclass(frozen=True)
class Checked:
    week: int
    weeks_counted: int
    change: float
    """Points gained over the weeks counted, as the Trades tab shows a change."""
    with_team: bool
    worth: Mapping[str, float]
    """Each traded player's points above a free player at his position, scaled alike."""
    dropped: tuple[str, ...]


def check_trade(asked: Asked, read: Read) -> Checked:
    """The answer for ``asked``. Raises :class:`TradeError` with words for the page."""
    _check_names(asked, read.players)
    league = _league(asked, read)
    points = PlayerPoints(league)
    lineups = Lineups(points)
    weeks = points.window()
    worth = {p: shown(_above_free(lineups, p, weeks)) for p in (*asked.give, *asked.get)}
    if not asked.team:
        change = sum(worth[p] for p in asked.get) - sum(worth[p] for p in asked.give)
        return Checked(league.week, weeks, change, False, worth, ())
    mine = analyze_trade(league, YOU, THEM, asked.give, asked.get).sides[0]
    return Checked(league.week, weeks, shown(mine.value), True, worth, mine.dropped)


def free_worths(teams: int, read: Read, spots: Spots = Spots()) -> tuple[dict[str, float], int]:
    """Every quarterback's, running back's, receiver's and tight end's points above a free
    player at his position, as :func:`check_trade` works them out, and the weeks counted."""
    league = _league(Asked(teams, spots, (), ()), read)
    points = PlayerPoints(league)
    lineups = Lineups(points)
    weeks = points.window()
    charted = (Position.QB, Position.RB, Position.WR, Position.TE)
    return {
        player_id: _above_free(lineups, player_id, weeks)
        for player_id, player in read.players.items()
        if player.position in charted
    }, weeks


def _check_names(asked: Asked, players: Mapping[str, LivePlayer]) -> None:
    if not asked.give or not asked.get:
        raise TradeError("name at least one player on each side")
    named = [*asked.give, *asked.get, *asked.team]
    if len(named) != len(set(named)):
        raise TradeError("a player is named twice")
    for player_id in named:
        known = players.get(player_id)
        if known is None:
            raise TradeError("there are no numbers for one of those players")
        if known.position not in _SKILL:
            raise TradeError("this check doesn't cover defensive players: see Dynasty")


def _league(asked: Asked, read: Read) -> TradeLeague:
    teams = (
        TradeTeam(YOU, "You", (*asked.team, *asked.give), mine=True),
        TradeTeam(THEM, "Them", asked.get),
    )
    league = TradeLeague(
        week=read.week,
        regular_weeks=REGULAR_WEEKS,
        playoff_teams=min(6, asked.teams),
        playoff_weeks=PLAYOFF_WEEKS,
        seats=asked.spots.seats,
        roster_cap=asked.spots.cap,
        players=read.players,
        teams=teams,
        free=frozenset(),
        projections_at=read.projections_at,
        outlook=read.outlook,
    )
    named = {*asked.give, *asked.get, *asked.team}
    taken = rostered(PlayerPoints(league), asked.teams, asked.spots) | named
    return replace(league, free=frozenset(read.players) - taken)


def rostered(points: PlayerPoints, teams: int, spots: Spots) -> frozenset[str]:
    """Who counts as taken in a league of ``teams`` teams: at each position the players with
    the most points still to come, as many as make the free level match real leagues."""
    wanted = _wanted(teams, spots)
    by_position: dict[Position, list[str]] = defaultdict(list)
    for player_id, player in points.league.players.items():
        if player.position in wanted:
            by_position[player.position].append(player_id)
    taken: set[str] = set()
    for position, ids in by_position.items():
        best = sorted(ids, key=lambda p: (-points.of(p), p))
        taken.update(best[: wanted[position]])
    return frozenset(taken)


def _wanted(teams: int, spots: Spots) -> dict[Position, int]:
    """Players a team takes off the list at each position. Fitted to the free level of 469
    real 2025 Sleeper leagues at week 9 (docs/TRADES.md). Fewer than real teams keep at
    running back and receiver: they leave good players free that a list by points takes."""
    bench, flex = spots.bench, spots.flex
    per_team = {
        Position.QB: spots.qb + 0.7 * spots.superflex + 0.08 * bench * min(1, spots.qb),
        Position.RB: spots.rb + 0.4 * flex + 0.14 * bench,
        Position.WR: 2.0 + 0.5 * spots.wr + 0.3 * flex + 0.1 * bench,
        Position.TE: spots.te + 0.12 * bench,
        Position.K: float(spots.k),
        Position.DEF: spots.dst * (0.5 + 0.1 * bench),
    }
    return {position: round(teams * max(0.0, n)) for position, n in per_team.items()}


def _above_free(lineups: Lineups, player_id: str, weeks: int) -> float:
    """The player's points above the replacement level, week by week; a week below it
    counts nothing, as he would sit."""
    position = lineups.league.players[player_id].position
    wire: Sequence[float] = lineups.wire.get(position, ()) if position else ()
    weekly = lineups.players.weekly(player_id)[:weeks]
    return sum(max(0.0, x - (wire[i] if wire else 0.0)) for i, x in enumerate(weekly))
