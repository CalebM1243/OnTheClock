"""The report card as shown: graded moves with player names, labelled by team."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from ontheclock.luck.compute import LuckTable
from ontheclock.story.facts import StoryBook
from ontheclock.transactions.grade import MoveGrade, MoveKind, Report, SeasonData, TeamTotal
from ontheclock.transactions.profiles import Profile, profiles_of
from ontheclock.transactions.regret import RegretCard
from ontheclock.transactions.whatif import WhatIf

MAX_NAMES_PER_SIDE = 12
MAX_TRAIL = 22


@dataclass(frozen=True)
class CardSide:
    team: int
    gets: tuple[str, ...]
    gives: tuple[str, ...]
    gain: float
    weeks: int
    gets_photos: tuple[str, ...] = ()
    gives_photos: tuple[str, ...] = ()
    """Headshot addresses lined up with gets and gives ("" where there is none)."""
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


def card_of(
    report: Report,
    names: Mapping[str, str],
    weeks_graded: int,
    team_names: Mapping[int, str] | None = None,
    data: SeasonData | None = None,
    photo: Callable[[str], str] = lambda _player: "",
    whatif: WhatIf | None = None,
    regret: RegretCard | None = None,
    *,
    luck: LuckTable | None = None,
    story: StoryBook | None = None,
) -> Card:
    moves = tuple(
        sorted(
            (_move(grade, names, photo) for grade in report.grades),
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
        story=story,
    )


def _move(grade: MoveGrade, names: Mapping[str, str], photo: Callable[[str], str]) -> CardMove:
    sides = []
    for side, graded in zip(grade.move.sides, grade.sides, strict=True):
        gets, gets_photos = _named(side.gets, names, photo)
        gives, gives_photos = _named(side.gives, names, photo)
        sides.append(
            CardSide(
                side.team,
                gets,
                gives,
                round(graded.gain, 1),
                graded.weeks,
                gets_photos,
                gives_photos,
                graded.first_week,
                tuple(round(v, 1) for v in graded.trail[:MAX_TRAIL]),
                graded.trail_weeks[:MAX_TRAIL],
            )
        )
    return CardMove(
        grade.move.kind, grade.move.week, tuple(sides), grade.winner, round(grade.swing, 1)
    )


def _named(
    players: frozenset[str], names: Mapping[str, str], photo: Callable[[str], str]
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    pairs = sorted((names.get(p, "Unknown player"), photo(p)) for p in players)
    pairs = pairs[:MAX_NAMES_PER_SIDE]
    return tuple(n for n, _ in pairs), tuple(u for _, u in pairs)
