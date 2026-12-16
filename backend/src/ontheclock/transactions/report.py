"""The report card as shown: graded moves with player names, labelled by team."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from ontheclock.transactions.grade import MoveGrade, MoveKind, Report, SeasonData, TeamTotal
from ontheclock.transactions.profiles import Profile, profiles_of

MAX_NAMES_PER_SIDE = 12


@dataclass(frozen=True)
class CardSide:
    team: int
    gets: tuple[str, ...]
    gives: tuple[str, ...]
    gain: float
    weeks: int


@dataclass(frozen=True)
class CardMove:
    kind: MoveKind
    week: int
    sides: tuple[CardSide, ...]
    winner: int | None
    swing: float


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


def card_of(
    report: Report,
    names: Mapping[str, str],
    weeks_graded: int,
    team_names: Mapping[int, str] | None = None,
    data: SeasonData | None = None,
) -> Card:
    moves = tuple(
        sorted(
            (_move(grade, names) for grade in report.grades),
            key=lambda m: (-abs(m.swing), m.week),
        )
    )
    profiles = () if data is None else profiles_of(data, report.grades, names)
    return Card(moves, report.teams, weeks_graded, dict(team_names or {}), profiles)


def _move(grade: MoveGrade, names: Mapping[str, str]) -> CardMove:
    sides = []
    for side, graded in zip(grade.move.sides, grade.sides, strict=True):
        sides.append(
            CardSide(
                side.team,
                _named(side.gets, names),
                _named(side.gives, names),
                round(graded.gain, 1),
                graded.weeks,
            )
        )
    return CardMove(
        grade.move.kind, grade.move.week, tuple(sides), grade.winner, round(grade.swing, 1)
    )


def _named(players: frozenset[str], names: Mapping[str, str]) -> tuple[str, ...]:
    return tuple(sorted(names.get(p, "Unknown player") for p in players))[:MAX_NAMES_PER_SIDE]
