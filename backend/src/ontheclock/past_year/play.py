"""Playing a past year (issue #3108): the draft and the season, from a seed. Pure: the same
seed, settings and picks always give the same draft and the same season.

The computer teams don't know how the year went. The seed shuffles the usual picks once,
each man by as much as his own pick varied, and that is the room's list: every computer team
takes the first man on it who fills a starting spot, then its bench. The page draws the same
draft from the list (``clients/src/past-year/rules.ts``; a test holds the two together).

Line-ups are set the same way for all, from what was known by then: points a game so far, or
until he has played three games, what his usual pick promised. Nobody starts on his bye. A
man without a line in the weekly file counts as known to be out if he had none in his club's
game before either; the first game he misses he may be started, and gives 0."""

from __future__ import annotations

import hashlib
import math
import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from ontheclock.past_year.data import FIRST, LAST, NO_HALF_BEFORE, PER_CATCH, Man, Year

SIZES: Final = (8, 10, 12)
BASE: Final[Mapping[str, int]] = {"QB": 1, "RB": 2, "WR": 2, "TE": 1}
FLEX: Final = 2
FLEXED: Final = ("RB", "WR", "TE")
BENCH: Final = 5
STARTERS: Final = sum(BASE.values()) + FLEX
ROUNDS: Final = STARTERS + BENCH
MOST: Final[Mapping[str, int]] = {"QB": 2, "RB": 6, "WR": 6, "TE": 2}
"""How many of a position a computer team ends with at most."""
PLAYOFF_TEAMS: Final = 4
KNOWN_AFTER: Final = 3
"""Games before a man's own points decide, not his usual pick."""
AFTER: Final = 5
"""How many picks after yours count for the man you passed on."""

# Points a game by a man's place among those drafted at his position: a line in log(place)
# through all eleven years together, so it says nothing of any one of them. Points without
# catches, then catches.
_PROMISED: Final[Mapping[str, tuple[tuple[float, float], tuple[float, float]]]] = {
    "QB": ((22.45, -1.95), (0.0, 0.0)),
    "RB": ((18.98, -3.18), (4.35, -0.67)),
    "WR": ((14.52, -2.1), (7.75, -1.09)),
    "TE": ((9.55, -1.48), (5.56, -0.76)),
}


class BadDraftError(ValueError):
    """Picks that this draft doesn't allow."""


@dataclass(frozen=True, slots=True)
class Setup:
    seed: str
    year: int
    scoring: str
    teams: int
    seat: int
    """1 is the first pick."""


@dataclass(frozen=True, slots=True)
class Taken:
    no: int
    round: int
    seat: int
    man: Man


FIRST_THROUGH = 2025
"""The last year when a page didn't yet say which it began with."""


def surprise(seed: str, scoring: str, through: int | None = None) -> int:
    """The year of a draft that doesn't say which: always the same for a seed and the last
    year there was when the draft began (``through``), so that a draft under way keeps its
    year when a new one joins."""
    end = min(max(through or FIRST_THROUGH, NO_HALF_BEFORE), LAST)
    years = range(NO_HALF_BEFORE if scoring == "half" else FIRST, end + 1)
    return years[_number(seed, "year") % len(years)]


def random_seat(seed: str, teams: int) -> int:
    return _number(seed, "seat") % teams + 1


def _number(seed: str, what: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{what}:{seed}".encode()).digest()[:8], "big")


def _dice(setup: Setup, what: str) -> random.Random:
    return random.Random(f"{what}:{setup.seed}:{setup.year}")  # noqa: S311 - a game


# ----------------------------------------------------------------------- the draft


def by_usual_pick(year: Year, scoring: str) -> list[Man]:
    return sorted(year.men, key=lambda m: (m.picks[scoring][0], m.id))


def room_list(year: Year, setup: Setup) -> list[Man]:
    """The order this room wants them in."""
    dice = _dice(setup, "room")
    drawn = [
        (man.picks[setup.scoring][0] + dice.gauss(0.0, man.picks[setup.scoring][1]), man.id, man)
        for man in by_usual_pick(year, setup.scoring)
    ]
    return [man for _, _, man in sorted(drawn, key=lambda d: d[:2])]


def seat_at(no: int, teams: int) -> int:
    """Whose pick it is, back and forth."""
    round_, at = divmod(no - 1, teams)
    return at + 1 if round_ % 2 == 0 else teams - at


def wants(held: Mapping[str, int], position: str) -> bool:
    """Whether a computer team that holds ``held`` takes a man of ``position``: its starting
    spots first (a second tight end is no flex to it), then the bench."""
    if held.get(position, 0) >= MOST[position]:
        return False
    flexed = sum(max(0, held.get(p, 0) - BASE[p]) for p in ("RB", "WR"))
    full = flexed >= FLEX and all(held.get(p, 0) >= most for p, most in BASE.items())
    if full or held.get(position, 0) < BASE[position]:
        return True
    return position in ("RB", "WR") and flexed < FLEX


def draft(year: Year, setup: Setup, picks: Sequence[str]) -> list[Taken]:
    """The whole draft with the person's ``picks`` in their order."""
    if len(picks) != ROUNDS:
        raise BadDraftError(f"a draft is {ROUNDS} picks")
    left = room_list(year, setup)
    held: dict[int, Counter[str]] = {seat: Counter() for seat in range(1, setup.teams + 1)}
    mine = iter(picks)
    out = []
    for no in range(1, setup.teams * ROUNDS + 1):
        seat = seat_at(no, setup.teams)
        if seat == setup.seat:
            asked = next(mine)
            man = next((m for m in left if m.id == asked), None)
            if man is None:
                raise BadDraftError("a player was gone by then, or isn't in this year")
        else:
            man = next((m for m in left if wants(held[seat], m.position)), left[0])
        left.remove(man)
        held[seat][man.position] += 1
        out.append(Taken(no, (no - 1) // setup.teams + 1, seat, man))
    return out


# ---------------------------------------------------------------------- the season


@dataclass(frozen=True, slots=True)
class Started:
    slot: str
    man: Man | None
    """``None``: nobody could play there."""
    points: float


@dataclass(frozen=True, slots=True)
class Game:
    home: int
    away: int
    home_points: float
    away_points: float
    winner: int | None
    """``None``: a tie. A level playoff game goes to the better place."""


@dataclass(slots=True)
class Standing:
    seat: int
    wins: int = 0
    losses: int = 0
    ties: int = 0
    points: float = 0.0


@dataclass(frozen=True, slots=True)
class Week:
    week: int
    playoffs: bool
    games: tuple[Game, ...]
    lineup: tuple[Started, ...]
    """The person's team."""
    table: tuple[Standing, ...]
    """After the week, best first. The playoffs don't change it."""


@dataclass(frozen=True, slots=True)
class PickResult:
    taken: Taken
    points: float
    """Over the weeks this league played."""
    games: int
    drafted_as: int
    """The how-manieth at his position to be drafted."""
    finished: int | None
    """At his position, over the whole NFL season. ``None``: he never played."""


@dataclass(frozen=True, slots=True)
class PassedOn:
    mine: PickResult
    man: PickResult


@dataclass(frozen=True, slots=True)
class Season:
    weeks: tuple[Week, ...]
    champion: int
    order: tuple[int, ...]
    """Every seat, best first: the playoffs, then the table."""
    team: tuple[PickResult, ...]
    best: PickResult
    worst: PickResult
    passed_on: PassedOn | None
    all_picks: tuple[PickResult, ...] = field(repr=False, default=())


def promised(year: Year, scoring: str) -> dict[str, float]:
    """By man: the points a game his usual pick promised."""
    seen: Counter[str] = Counter()
    out = {}
    for man in by_usual_pick(year, scoring):
        seen[man.position] += 1
        depth = math.log(seen[man.position])
        (points, fall), (catches, less) = _PROMISED[man.position]
        out[man.id] = max(0.0, points + fall * depth) + PER_CATCH[scoring] * max(
            0.0, catches + less * depth
        )
    return out


def can_start(man: Man, week: int) -> bool:
    if week in man.off:
        return False
    if week in man.weeks:
        return True
    before = next((w for w in range(week - 1, 0, -1) if w not in man.off), None)
    return before is None or before in man.weeks


def expected(man: Man, week: int, scoring: str, promise: float) -> float:
    """What is known of a man before ``week``."""
    so_far = [p for w in man.weeks if w < week and (p := man.points(w, scoring)) is not None]
    return promise if len(so_far) < KNOWN_AFTER else math.fsum(so_far) / len(so_far)


def line_up(
    team: Sequence[Man], week: int, scoring: str, promise: Mapping[str, float]
) -> tuple[Started, ...]:
    left = sorted(
        (m for m in team if can_start(m, week)),
        key=lambda m: (-expected(m, week, scoring, promise[m.id]), m.id),
    )
    spots = [(p, (p,)) for p, most in BASE.items() for _ in range(most)]
    out = []
    for slot, allowed in [*spots, *[("FLEX", FLEXED)] * FLEX]:
        man = next((m for m in left if m.position in allowed), None)
        if man is not None:
            left.remove(man)
        points = None if man is None else man.points(week, scoring)
        out.append(Started(slot, man, points or 0.0))
    return tuple(out)


def fixtures(setup: Setup, weeks: int) -> list[list[tuple[int, int]]]:
    """Everybody against everybody, over and over: a shuffled circle."""
    seats = list(range(1, setup.teams + 1))
    _dice(setup, "fixtures").shuffle(seats)
    fixed, ring = seats[0], seats[1:]
    out = []
    for week in range(weeks):
        turn = week % len(ring)
        row = [fixed, *ring[turn:], *ring[:turn]]
        out.append([(row[i], row[-1 - i]) for i in range(setup.teams // 2)])
    return out


def _sorted(table: Mapping[int, Standing]) -> list[Standing]:
    """Wins, a tie being half of one; then points; then the earlier pick."""
    return sorted(table.values(), key=lambda s: (-(2 * s.wins + s.ties), -s.points, s.seat))


def _book(table: Mapping[int, Standing], game: Game) -> None:
    for seat, points in ((game.home, game.home_points), (game.away, game.away_points)):
        his = table[seat]
        his.points = round(his.points + points, 2)
        if game.winner is None:
            his.ties += 1
        elif game.winner == seat:
            his.wins += 1
        else:
            his.losses += 1


def _snapshot(table: Mapping[int, Standing]) -> tuple[Standing, ...]:
    return tuple(Standing(s.seat, s.wins, s.losses, s.ties, s.points) for s in _sorted(table))


def play(year: Year, setup: Setup, picks: Sequence[str]) -> Season:
    """The season of a finished draft. Raises :class:`BadDraftError`."""
    taken = draft(year, setup, picks)
    promise = promised(year, setup.scoring)
    seats = range(1, setup.teams + 1)
    teams = {seat: [t.man for t in taken if t.seat == seat] for seat in seats}

    def line_ups(week: int) -> dict[int, tuple[Started, ...]]:
        return {s: line_up(teams[s], week, setup.scoring, promise) for s in seats}

    table = {seat: Standing(seat) for seat in seats}
    weeks = []
    for week, pairs in enumerate(fixtures(setup, year.regular_weeks), start=1):
        lines = line_ups(week)
        games = tuple(_game(lines, home, away) for home, away in pairs)
        for game in games:
            _book(table, game)
        weeks.append(Week(week, False, games, lines[setup.seat], _snapshot(table)))

    placed = [s.seat for s in _sorted(table)]
    rank = {seat: at for at, seat in enumerate(placed)}
    pairs = [(placed[0], placed[3]), (placed[1], placed[2])]
    out_first: list[int] = []
    for week in (year.regular_weeks + 1, year.last_week):
        lines = line_ups(week)
        games = tuple(_playoff(lines, home, away, rank) for home, away in pairs)
        weeks.append(Week(week, True, games, lines[setup.seat], _snapshot(table)))
        won = sorted((g.winner for g in games if g.winner is not None), key=rank.__getitem__)
        lost = {seat for pair in pairs for seat in pair} - set(won)
        out_first = [*sorted(lost, key=rank.__getitem__), *out_first]
        pairs = [(won[0], won[-1])]
    champion = won[0]
    results = _results(year, setup, taken)
    team = tuple(r for r in results if r.taken.seat == setup.seat)
    by_luck = sorted(team, key=_paid_off)
    return Season(
        weeks=tuple(weeks),
        champion=champion,
        order=(champion, *out_first, *placed[PLAYOFF_TEAMS:]),
        team=team,
        best=by_luck[-1],
        worst=by_luck[0],
        passed_on=_passed_on(results, team),
        all_picks=results,
    )


def _total(line: Sequence[Started]) -> float:
    return round(math.fsum(s.points for s in line), 2)


def _game(lines: Mapping[int, Sequence[Started]], home: int, away: int) -> Game:
    ours, theirs = _total(lines[home]), _total(lines[away])
    winner = None if ours == theirs else home if ours > theirs else away
    return Game(home, away, ours, theirs, winner)


def _playoff(
    lines: Mapping[int, Sequence[Started]], home: int, away: int, rank: Mapping[int, int]
) -> Game:
    game = _game(lines, home, away)
    winner = game.winner or min(home, away, key=rank.__getitem__)
    return Game(home, away, game.home_points, game.away_points, winner)


# -------------------------------------------------------------------- how it turned out


def _results(year: Year, setup: Setup, taken: Sequence[Taken]) -> tuple[PickResult, ...]:
    seen: Counter[str] = Counter()
    out = []
    for one in taken:
        man = one.man
        seen[man.position] += 1
        weeks = [w for w in man.weeks if w <= year.last_week]
        points = math.fsum(man.points(w, setup.scoring) or 0.0 for w in weeks)
        out.append(
            PickResult(
                taken=one,
                points=round(points, 1),
                games=len(weeks),
                drafted_as=seen[man.position],
                finished=man.places.get(setup.scoring),
            )
        )
    return tuple(out)


_NEVER: Final = 200
"""The place a man who never played is given when picks are compared."""


def _paid_off(pick: PickResult) -> tuple[float, int]:
    """How many times better than drafted he finished at his position: the 20th back who
    finished 5th did better by his team than the 60th who finished 30th."""
    return math.log(pick.drafted_as / (pick.finished or _NEVER)), -pick.taken.no


def _passed_on(results: Sequence[PickResult], team: Sequence[PickResult]) -> PassedOn | None:
    """The most points anyone gave another team that took him within :data:`AFTER` picks
    after yours. A quarterback is only held against a quarterback: they all score more."""
    found = [
        (other.points - mine.points, -mine.taken.no, -other.taken.no, mine, other)
        for mine in team
        for other in results[mine.taken.no : mine.taken.no + AFTER]
        if other.taken.seat != mine.taken.seat
        and (other.taken.man.position == "QB") == (mine.taken.man.position == "QB")
        and other.points > mine.points
    ]
    best = max(found, key=lambda f: f[:3], default=None)
    return None if best is None else PassedOn(best[3], best[4])
