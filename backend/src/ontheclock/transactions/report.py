"""The report card as shown: graded moves with player names, labelled by team."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from ontheclock.luck.compute import LuckTable
from ontheclock.transactions.extras import Extras, move_key
from ontheclock.transactions.grade import Move, MoveGrade, MoveKind, Report, SeasonData, TeamTotal
from ontheclock.transactions.profiles import Profile, profiles_of
from ontheclock.transactions.regret import RegretCard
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
    ungraded_trades: int = 0
    """Completed trades with no grade (picks or money only, or three teams or more)."""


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
    extras: Extras | None = None,
) -> Card:
    extras = extras or Extras()
    moves = tuple(
        sorted(
            (_move(grade, names, about, extras, data) for grade in report.grades),
            key=lambda m: (-abs(m.swing), m.week),
        )
    )
    profiles = () if data is None else profiles_of(data, report.grades, names, regret)
    return Card(
        moves,
        report.teams,
        weeks_graded,
        dict(team_names or {}),
        profiles,
        whatif,
        regret,
        luck=luck,
        ungraded_trades=extras.ungraded,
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
    return CardMove(
        grade.move.kind,
        grade.move.week,
        tuple(sides),
        grade.winner,
        round(grade.swing, 1),
        grade.move.picks,
        move_key(grade.move) in extras.money,
        data is not None and _only_defenders(grade.move, data),
    )


def _only_defenders(move: Move, data: SeasonData) -> bool:
    if move.kind is not MoveKind.TRADE or IDP_SLOTS.isdisjoint(data.seats):
        return False
    moved = {p for side in move.sides for p in (*side.gets, *side.gives)}
    return bool(moved) and moved.isdisjoint(data.positions)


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
