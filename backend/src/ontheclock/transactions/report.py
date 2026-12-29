"""The report card as shown: graded moves with player names, labelled by team."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from ontheclock.luck.compute import LuckTable
from ontheclock.luck.injuries import InjuryBase
from ontheclock.story.facts import StoryBook
from ontheclock.transactions.all_league import AllLeague
from ontheclock.transactions.built import BuiltCard
from ontheclock.transactions.extras import Extras, move_key
from ontheclock.transactions.grade import Move, MoveGrade, MoveKind, Report, SeasonData, TeamTotal
from ontheclock.transactions.player_path import PlayerPath
from ontheclock.transactions.profiles import Profile, profiles_of
from ontheclock.transactions.regret import RegretCard
from ontheclock.transactions.season_gap import GapTeam
from ontheclock.transactions.whatif import WhatIf
from ontheclock.waivers.rules import IDP_SLOTS

MAX_NAMES_PER_SIDE = 12
MAX_TRAIL = 22


@dataclass(frozen=True)
class CardPlayer:
    """A player as the pages draw him: the site's id finds his picture, and the position
    and NFL team (None for one no longer listed) his colors."""

    player_id: str
    name: str
    position: str | None = None
    team: str | None = None


@dataclass(frozen=True)
class CardSide:
    team: int
    gets: tuple[str, ...]
    gives: tuple[str, ...]
    gain: float
    weeks: int
    gets_players: tuple[CardPlayer, ...] = ()
    gives_players: tuple[CardPlayer, ...] = ()
    """The same players as gets and gives, in the same order, with what draws them."""
    first_week: int | None = None
    trail: tuple[float, ...] = ()
    """Running total of the gain after each week counted from first_week on."""
    trail_weeks: tuple[int, ...] = ()
    """The week of each ``trail`` value."""


@dataclass(frozen=True)
class CardMove:
    kind: MoveKind
    week: int
    sides: tuple[CardSide, ...]
    winner: int | None
    swing: float
    picks: int = 0
    """Draft picks that changed hands too (not in the points)."""
    money: bool = False
    """Waiver money changed hands too."""
    unrated: bool = False
    """A trade of nobody but players we don't rate, in a league that starts individual
    defenders: its points say nothing (issue #1538)."""
    left_out: tuple[str, ...] = ()
    """The players we don't rate in a trade that also moved players we do: half of it
    isn't counted, so it has no winner and adds to no total (issue #1657)."""


@dataclass(frozen=True)
class Card:
    moves: tuple[CardMove, ...]
    """Biggest swing first."""
    teams: tuple[TeamTotal, ...]
    weeks_graded: int
    team_names: Mapping[int, str] = field(default_factory=dict)
    """Real team names where the platform gave them; others show as "Team N"."""
    profiles: tuple[Profile, ...] = ()
    """One per team: how its manager played the market and set lineups."""
    whatif: WhatIf | None = None
    """The standings with and without each trade (:mod:`.whatif`), when the schedule is known."""
    regret: RegretCard | None = None
    """Points left on each team's bench (:mod:`.regret`)."""
    luck: LuckTable | None = None
    """Schedule luck of the regular season (:mod:`ontheclock.luck.compute`)."""
    story: StoryBook | None = None
    """The facts of every finished week (:mod:`ontheclock.story.facts`)."""
    ungraded_trades: int = 0
    """Completed trades with no grade (picks or money only, or three teams or more)."""
    trades_closed: bool = False
    """The league allows no (more) trades this season, as far as the platform says."""
    whatif_extras: tuple[tuple[int, bool], ...] = ()
    """What changed hands besides players in each of the what-if's trades: draft picks,
    and whether waiver money did. Empty where the platform doesn't say."""
    owners: Mapping[str, int] = field(default_factory=dict)
    """Sleeper user id (owner or co-owner) -> roster id; empty for an ESPN league."""
    long_matchups: Mapping[int, tuple[int, int]] = field(default_factory=dict)
    """Sleeper: each week of a two-week matchup, with both its weeks."""
    season: int | None = None
    """The NFL season graded."""
    injuries: InjuryBase | None = None
    """What injury luck counts from (:mod:`ontheclock.luck.injuries`)."""
    built: BuiltCard | None = None
    """Each team's starting points by how the player came (:mod:`.built`)."""
    paths: Mapping[str, PlayerPath] = field(default_factory=dict)
    """Each player's way through the league (:mod:`.player_path`), by the number the
    player view asks with."""
    all_league: AllLeague | None = None
    """The best starter at every spot (:mod:`.all_league`), when the schedule is known."""
    gap: tuple[GapTeam, ...] | None = None
    """Each team's best lineups by how the players came (:mod:`.season_gap`)."""


def card_of(
    report: Report,
    names: Mapping[str, str],
    weeks_graded: int,
    team_names: Mapping[int, str] | None = None,
    data: SeasonData | None = None,
    about: Callable[[str], tuple[str | None, str | None]] = lambda _player: (None, None),
    whatif: WhatIf | None = None,
    regret: RegretCard | None = None,
    *,
    luck: LuckTable | None = None,
    story: StoryBook | None = None,
    extras: Extras | None = None,
    season: int | None = None,
    built: BuiltCard | None = None,
    all_league: AllLeague | None = None,
    gap: tuple[GapTeam, ...] | None = None,
) -> Card:
    extras = extras or Extras()
    moves = tuple(
        sorted(
            (_move(grade, names, about, extras, data) for grade in report.grades),
            key=lambda m: (-abs(m.swing), m.week),
        )
    )
    grades, teams = report.grades, report.teams
    profiles: tuple[Profile, ...] = ()
    if data is not None:
        half = [g for g in grades if _half_rated(g.move, data)]
        grades = tuple(_uncounted(g) if g in half else g for g in grades)
        teams = _totals_without(teams, half)
        profiles = profiles_of(data, grades, names, regret, extras.money)
    return Card(
        moves,
        teams,
        weeks_graded,
        dict(team_names or {}),
        profiles,
        whatif,
        regret,
        luck=luck,
        story=story,
        ungraded_trades=extras.ungraded,
        season=season,
        built=built,
        all_league=all_league,
        gap=gap,
    )


def _move(
    grade: MoveGrade,
    names: Mapping[str, str],
    about: Callable[[str], tuple[str | None, str | None]],
    extras: Extras,
    data: SeasonData | None,
) -> CardMove:
    sides = []
    for side, graded in zip(grade.move.sides, grade.sides, strict=True):
        gets = _players(side.gets, names, about)
        gives = _players(side.gives, names, about)
        sides.append(
            CardSide(
                side.team,
                tuple(p.name for p in gets),
                tuple(p.name for p in gives),
                round(graded.gain, 1),
                graded.weeks,
                gets,
                gives,
                graded.first_week,
                tuple(round(v, 1) for v in graded.trail[:MAX_TRAIL]),
                graded.trail_weeks[:MAX_TRAIL],
            )
        )
    move = CardMove(
        grade.move.kind,
        grade.move.week,
        tuple(sides),
        grade.winner,
        round(grade.swing, 1),
        grade.move.picks,
        move_key(grade.move) in extras.money,
    )
    return move if data is None else _say_unrated(move, grade.move, names, data)


def _say_unrated(
    shown: CardMove, move: Move, names: Mapping[str, str], data: SeasonData
) -> CardMove:
    unrated = _unrated(move, data)
    if not unrated:
        return shown
    if not _half_rated(move, data):
        return replace(shown, unrated=True)
    left_out = sorted(names.get(p, "Unknown player") for p in unrated)
    return replace(shown, winner=None, swing=0.0, left_out=tuple(left_out))


def _moved(move: Move) -> set[str]:
    return {p for side in move.sides for p in (*side.gets, *side.gives)}


def _unrated(move: Move, data: SeasonData) -> set[str]:
    """The players of a trade we don't rate, in a league that starts individual
    defenders."""
    if move.kind is not MoveKind.TRADE or IDP_SLOTS.isdisjoint(data.seats):
        return set()
    return _moved(move) - data.positions.keys()


def _half_rated(move: Move, data: SeasonData) -> bool:
    """A trade with players we rate and players we don't."""
    unrated = _unrated(move, data)
    return bool(unrated) and unrated != _moved(move)


def counted_trades(moves: Sequence[Move], data: SeasonData) -> list[Move]:
    """The season's moves without the half-rated trades: What if can't replay them."""
    return [m for m in moves if not _half_rated(m, data)]


def _uncounted(grade: MoveGrade) -> MoveGrade:
    return replace(grade, sides=tuple(replace(s, gain=0.0) for s in grade.sides))


def _totals_without(
    teams: tuple[TeamTotal, ...], half: Sequence[MoveGrade]
) -> tuple[TeamTotal, ...]:
    """The team totals less what the half-rated trades added to them."""
    if not half:
        return teams
    added: dict[int, float] = {}
    for grade in half:
        for side in grade.sides:
            added[side.team] = added.get(side.team, 0.0) + side.gain
    left = [replace(t, trades=t.trades - added.get(t.team, 0.0)) for t in teams]
    return tuple(sorted(left, key=lambda t: (-t.total, t.team)))


def _players(
    players: frozenset[str],
    names: Mapping[str, str],
    about: Callable[[str], tuple[str | None, str | None]],
) -> tuple[CardPlayer, ...]:
    found = sorted(
        (CardPlayer(p, names.get(p, "Unknown player"), *about(p)) for p in players),
        key=lambda c: (c.name, c.player_id),
    )
    return tuple(found[:MAX_NAMES_PER_SIDE])
