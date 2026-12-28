"""The NFL playoff bracket: who is in, in which order, and how it may play out (#2221,
#2222). Pure: rows of nflverse's schedule file in, clubs and chances out.

The seeds come from the first round's pairings in the file, since it has no seed column:
a conference's clubs with a week off are its best records outside that round, and the
home clubs are numbered by record after them. Equal records are split on points scored
less points allowed, which is not the league's own tie-break; it only matters for who is
reseeded against whom in a later round.

The chances rate each club by this season's betting lines: the ratings whose differences
best give every game's line. A game then goes to a club with the chance the normal curve
gives its margin. ``docs/PLAYOFF_POOL.md`` has how that did on 2015 to 2025.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from ontheclock.domain.nfl import team_code

CONFERENCES: Mapping[str, tuple[str, ...]] = {
    "AFC": (
        "BAL", "BUF", "CIN", "CLE", "DEN", "HOU", "IND", "JAX",
        "KC", "LAC", "LV", "MIA", "NE", "NYJ", "PIT", "TEN",
    ),
    "NFC": (
        "ARI", "ATL", "CAR", "CHI", "DAL", "DET", "GB", "LAR",
        "MIN", "NO", "NYG", "PHI", "SEA", "SF", "TB", "WAS",
    ),
}  # fmt: skip
ROUNDS = ("WC", "DIV", "CON", "SB")
"""The file's ``game_type`` of each round, in order."""
SPREAD = 13.5
"""The standard deviation of a game's margin around its line."""
RIDGE = 0.01
RUNS = 10_000


@dataclass(frozen=True)
class Game:
    round: str
    home: str
    away: str
    line: float | None
    """Points the home club is favoured by; ``None``: no line."""
    home_score: int | None
    away_score: int | None
    neutral: bool

    @property
    def winner(self) -> str | None:
        if self.home_score is None or self.away_score is None:
            return None
        if self.home_score == self.away_score:
            return None
        return self.home if self.home_score > self.away_score else self.away


@dataclass(frozen=True)
class Ratings:
    clubs: Mapping[str, float]
    home: float

    def margin(self, home: str, away: str, *, neutral: bool = False) -> float:
        edge = 0.0 if neutral else self.home
        return self.clubs.get(home, 0.0) - self.clubs.get(away, 0.0) + edge


@dataclass(frozen=True)
class Club:
    team: str
    conference: str
    seed: int
    out: bool
    """Has lost a playoff game."""
    played: int
    games_left: float
    """How many more games it is expected to play."""
    divisional: float
    conference_final: float
    super_bowl: float
    champion: float


def _number(text: str | None) -> float | None:
    try:
        value = float(text or "")
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def parse(rows: Iterable[Mapping[str, str]], season: int) -> list[Game]:
    """The season's games, regular (``REG``) and playoff."""
    out = []
    for row in rows:
        if row.get("season") != str(season):
            continue
        home, away = team_code(row.get("home_team")), team_code(row.get("away_team"))
        if home is None or away is None:
            continue
        scores = _number(row.get("home_score")), _number(row.get("away_score"))
        out.append(
            Game(
                round=row.get("game_type") or "",
                home=home,
                away=away,
                line=_number(row.get("spread_line")),
                home_score=None if scores[0] is None else int(scores[0]),
                away_score=None if scores[1] is None else int(scores[1]),
                neutral=row.get("location") == "Neutral",
            )
        )
    return out


def ratings(games: Sequence[Game]) -> Ratings:
    """Each club's strength in points, and the home club's edge, from every line."""
    lined = [g for g in games if g.line is not None]
    clubs = sorted({t for g in lined for t in (g.home, g.away)})
    at = {team: n for n, team in enumerate(clubs)}
    a = np.zeros((len(lined) + len(clubs), len(clubs) + 1))
    b = np.zeros(len(a))
    for row, game in enumerate(lined):
        a[row, at[game.home]], a[row, at[game.away]] = 1.0, -1.0
        a[row, -1] = 0.0 if game.neutral else 1.0
        b[row] = game.line
    for n in range(len(clubs)):  # pulls every club a little to average
        a[len(lined) + n, n] = math.sqrt(RIDGE)
    found = np.linalg.lstsq(a, b, rcond=None)[0]
    return Ratings({team: float(found[at[team]]) for team in clubs}, float(found[-1]))


def win_chance(margin: float) -> float:
    return 0.5 * (1.0 + math.erf(margin / (SPREAD * math.sqrt(2.0))))


def _records(games: Sequence[Game]) -> dict[str, tuple[float, int]]:
    """Each club's share of wins and its points scored less allowed, regular season."""
    wins: dict[str, float] = {}
    played: dict[str, int] = {}
    points: dict[str, int] = {}
    for game in games:
        if game.round != "REG" or game.home_score is None or game.away_score is None:
            continue
        for team, mine, theirs in (
            (game.home, game.home_score, game.away_score),
            (game.away, game.away_score, game.home_score),
        ):
            wins[team] = wins.get(team, 0.0) + (mine > theirs) + 0.5 * (mine == theirs)
            played[team] = played.get(team, 0) + 1
            points[team] = points.get(team, 0) + mine - theirs
    return {team: (wins[team] / played[team], points[team]) for team in wins}


def seeds(games: Sequence[Game]) -> dict[str, list[str]] | None:
    """Each conference's clubs from the best seed down; ``None`` until the first round is
    in the file for both."""
    records = _records(games)
    out: dict[str, list[str]] = {}
    for conference, members in CONFERENCES.items():
        first = [g for g in games if g.round == "WC" and g.home in members]
        if len(first) not in (2, 3):
            return None
        inside = {t for g in first for t in (g.home, g.away)}
        byes = 1 if len(first) == 3 else 2

        def best(team: str) -> tuple[float, int]:
            return records.get(team, (0.0, 0))

        rested = sorted((t for t in members if t not in inside), key=best, reverse=True)[:byes]
        hosts = sorted(first, key=lambda g: best(g.home), reverse=True)
        out[conference] = [*rested, *(g.home for g in hosts), *(g.away for g in reversed(hosts))]
    return out


class _Bracket:
    """One season's bracket, ready to be played out."""

    def __init__(self, games: Sequence[Game], order: Mapping[str, list[str]], rated: Ratings):
        self.order = order
        self.rated = rated
        self.games = {(g.round, frozenset((g.home, g.away))): g for g in games if g.round != "REG"}

    def chance(self, round_: str, home: str, away: str, *, neutral: bool) -> float:
        """The chance ``home`` wins: 0 or 1 once played, its own line where there is one."""
        game = self.games.get((round_, frozenset((home, away))))
        if game is not None and game.winner is not None:
            return 1.0 if game.winner == home else 0.0
        if game is not None and game.line is not None:
            return win_chance(game.line if game.home == home else -game.line)
        return win_chance(self.rated.margin(home, away, neutral=neutral))

    def conference(self, name: str, rng: random.Random, reached: dict[str, list[str]]) -> str:
        """Plays one conference: the best seed left meets the worst, at home."""
        order = self.order[name]
        seed = {team: n for n, team in enumerate(order)}
        byes = len(order) - 2 * (3 if len(order) == 7 else 2)
        left = list(order)
        for round_ in ROUNDS[:3]:
            resting = left[:byes] if round_ == "WC" else []
            playing = left[len(resting) :]
            winners = []
            for n in range(len(playing) // 2):
                home, away = playing[n], playing[-1 - n]
                reached[round_].extend((home, away))
                odds = self.chance(round_, home, away, neutral=False)
                winners.append(home if rng.random() < odds else away)
            left = sorted([*resting, *winners], key=seed.__getitem__)
        return left[0]


def play_out(games: Sequence[Game], *, runs: int = RUNS, start: int = 2221) -> list[Club] | None:
    """Every playoff club's chances, the bracket played ``runs`` times from the same
    start; ``None`` before the first round is set. Games already played stand."""
    order = seeds(games)
    if order is None:
        return None
    bracket = _Bracket(games, order, ratings(games))
    rng = random.Random(start)  # noqa: S311 - a simulation, not a secret
    teams = [t for conference in order.values() for t in conference]
    counts = {t: dict.fromkeys((*ROUNDS, "champion"), 0) for t in teams}
    for _ in range(runs):
        reached: dict[str, list[str]] = {r: [] for r in ROUNDS}
        finalists = [bracket.conference(name, rng, reached) for name in order]
        reached["SB"].extend(finalists)
        odds = bracket.chance("SB", finalists[0], finalists[1], neutral=True)
        champion = finalists[0] if rng.random() < odds else finalists[1]
        counts[champion]["champion"] += 1
        for round_, clubs in reached.items():
            for team in clubs:
                counts[team][round_] += 1
    done = [g for g in games if g.round != "REG" and g.winner is not None]
    out = []
    for name, conference in order.items():
        for n, team in enumerate(conference, 1):
            played = sum(team in (g.home, g.away) for g in done)
            lost = any(team in (g.home, g.away) and g.winner != team for g in done)
            share = {key: value / runs for key, value in counts[team].items()}
            all_games = sum(share[r] for r in ROUNDS)
            out.append(
                Club(
                    team=team,
                    conference=name,
                    seed=n,
                    out=lost,
                    played=played,
                    games_left=max(0.0, all_games - played),
                    divisional=share["DIV"],
                    conference_final=share["CON"],
                    super_bowl=share["SB"],
                    champion=share["champion"],
                )
            )
    return out
