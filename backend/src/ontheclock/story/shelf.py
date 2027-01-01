"""The season's awards shelf (issue #2277): each week recap's awards, counted by team.

It hands out no award of its own: what a week's recap gave is what is counted, ties,
playoff weeks and teams that are out included.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from ontheclock.story.facts import StoryBook

KINDS = (
    "high_score",
    "top_starter",
    "luckiest_win",
    "low_score",
    "left_on_bench",
    "toughest_loss",
)
"""In the order a shelf shows them: the ones to be glad of first."""


@dataclass(frozen=True)
class Badge:
    kind: str
    weeks: tuple[int, ...]


@dataclass(frozen=True)
class Shelf:
    team: int
    name: str
    badges: tuple[Badge, ...]

    @property
    def total(self) -> int:
        return sum(len(b.weeks) for b in self.badges)


@dataclass(frozen=True)
class Leader:
    kind: str
    teams: tuple[int, ...]
    """Every team tied for the most."""
    count: int


@dataclass(frozen=True)
class Shelves:
    finished_weeks: tuple[int, ...]
    missing_weeks: tuple[int, ...]
    """Weeks before the newest finished one that have no recap."""
    teams: tuple[Shelf, ...]
    """Most awards first."""
    leaders: tuple[Leader, ...]


def shelves_of(book: StoryBook) -> Shelves:
    names: dict[int, str] = {}
    weeks: dict[int, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    for week in book.finished:
        facts = book.weeks[week]
        for line in facts.table:
            names[line.team] = line.name
        for game in facts.games:
            for side in (game.first, game.second):
                names[side.team] = side.name
        for award in facts.awards:
            for entry in award.entries:
                names.setdefault(entry.team, entry.name)
                weeks[entry.team][award.kind].add(week)
    teams = sorted(
        (
            Shelf(
                team,
                name,
                tuple(Badge(k, tuple(sorted(weeks[team][k]))) for k in KINDS if weeks[team][k]),
            )
            for team, name in names.items()
        ),
        key=lambda s: (-s.total, s.team),
    )
    leaders = []
    for kind in KINDS:
        counts = {s.team: len(b.weeks) for s in teams for b in s.badges if b.kind == kind}
        if counts:
            most = max(counts.values())
            holders = tuple(sorted(t for t, n in counts.items() if n == most))
            leaders.append(Leader(kind, holders, most))
    finished = tuple(book.finished)
    last = max(finished, default=0)
    missing = tuple(w for w in range(book.first_week, last) if w not in book.weeks)
    return Shelves(finished, missing, tuple(teams), tuple(leaders))
