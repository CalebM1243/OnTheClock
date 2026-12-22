"""Which NFL clubs are likely to rest their starters in week 18.

A club rests stars when its own result can no longer matter. From the schedule and
results alone this plays out the games still open, works out what each club's last game
can still change (playoff place, bye, home game, seed), and turns that into a chance per
club that a star sits. Method and test: docs/WAIVERS.md, "Resting in week 18".

Seeding follows the NFL's tie-break order (head to head, division, common games,
conference, strength of victory, strength of schedule, then a fixed order), for many
possible seasons at once: every array has one row per season ("world").

The schedule rows are nflverse's ``games.csv`` (CC BY 4.0).
"""

from __future__ import annotations

import logging
import math
import threading
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import IntEnum

import numpy as np
from numpy.typing import NDArray
from scipy.special import ndtr

from ontheclock.domain.nfl import team_code

log = logging.getLogger(__name__)

Floats = NDArray[np.float64]
Ints = NDArray[np.intp]
Bools = NDArray[np.bool_]

CLUBS: tuple[str, ...] = (
    *("BUF", "MIA", "NE", "NYJ", "BAL", "CIN", "CLE", "PIT"),
    *("HOU", "IND", "JAX", "TEN", "DEN", "KC", "LV", "LAC"),
    *("DAL", "NYG", "PHI", "WAS", "CHI", "DET", "GB", "MIN"),
    *("ATL", "CAR", "NO", "TB", "ARI", "LAR", "SF", "SEA"),
)
"""By division, four at a time; the first 16 are the AFC. The order is the last
tie-breaker (in place of the NFL's coin toss)."""
FIRST_SEASON = 2021
"""17 games, 18 weeks, seven playoff clubs a conference: the only format handled."""
LAST_WEEK = 18
PLAYOFF_CLUBS = 7
BYES = 1
MIN_GAMES = 270
"""A full season is 272 (271 in 2022, one game never played)."""
EARLIEST_WEEK = LAST_WEEK - 2
"""The first week the odds are offered: they were tested up to two weeks ahead."""
LINE_SPREAD = 13.0
"""Standard deviation of a game's margin around its betting line, in points."""
HOME_WEIGHT = 0.3
"""Pull of each club's rating towards average when ratings are fitted to lines."""
LINE_MEMORY = 0.85
"""Weight of a line, per week of age, in those ratings."""

FINISHES = 500
"""Ways the open games before week 18 are played out."""
ENDINGS = 20
"""Week-18 results tried after each."""
LAST_WEEK_ENDINGS = 4000
"""... and when only week 18 is left."""


class State(IntEnum):
    """What a club's own last game can still change."""

    OUT = 0
    """Eliminated."""
    SETTLED = 1
    """In, and its seed can't change."""
    SEED = 2
    """Only the seed number."""
    HOME = 3
    """A bye or a home game."""
    SPOT = 4
    """A playoff place."""


REST_CHANCE: Mapping[State, float] = {
    State.OUT: 0.03,
    State.SETTLED: 0.72,
    State.SEED: 0.25,
    State.HOME: 0.12,
    State.SPOT: 0.0,
}
"""The share of stars' points (10+ PPR a game) lost in week 18 beyond what earlier weeks
lose, 2013-2025, with 2021 on counted double."""


@dataclass(frozen=True)
class RestOdds:
    season: int
    chance: Mapping[str, float]
    """Club -> chance a star sits in week 18 because his club rests him."""
    states: Mapping[str, Mapping[State, float]]
    """Club -> chance of each state."""


@dataclass(frozen=True)
class Game:
    week: int
    home: int
    away: int
    result: float | None
    """Home score less away score; ``None`` while unplayed."""
    line: float | None
    """Points the home club is favoured by."""


def _number(text: str | None) -> float | None:
    try:
        value = float(text or "")
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def season_games(rows: Iterable[Mapping[str, str]], season: int) -> list[Game] | None:
    """The season's regular games from the schedule file's rows, or ``None`` when they
    are not all there (or the season is not an 18-week one)."""
    if season < FIRST_SEASON:
        return None
    index = {club: i for i, club in enumerate(CLUBS)}
    games: list[Game] = []
    for row in rows:
        if row.get("season") != str(season) or row.get("game_type", "REG") != "REG":
            continue
        week = _number(row.get("week"))
        home, away = team_code(row.get("home_team")), team_code(row.get("away_team"))
        if week is None or home is None or away is None:
            return None
        if not 1 <= week <= LAST_WEEK:
            continue  # playoff rows in a file without a game type
        result, line = _number(row.get("result")), _number(row.get("spread_line"))
        games.append(Game(int(week), index[home], index[away], result, line))
    last = [c for g in games if g.week == LAST_WEEK for c in (g.home, g.away)]
    played = np.bincount([c for g in games for c in (g.home, g.away)], minlength=len(CLUBS))
    if len(games) < MIN_GAMES or sorted(last) != list(range(len(CLUBS))):
        return None
    if played.min() < 16 or played.max() > 17:
        return None
    return games


# ------------------------------------------------------------------ seeding


class _Records:
    """Many possible seasons' results over one schedule."""

    def __init__(self, wins: Floats, games: Floats) -> None:
        self.wins = wins
        """``(worlds, clubs, clubs)``: wins of one over another (a tie is half each)."""
        self.games = games
        """``(clubs, clubs)``: games between them, the same in every world."""
        self.played = games.sum(axis=1)

    def rates(self) -> tuple[Floats, Floats, Floats, Floats]:
        """Per world and club: total wins, and win rates overall, in conference and in
        division."""
        worlds = len(self.wins)
        total = self.wins.sum(axis=2)
        out = [total, total / self.played]
        for size in (16, 4):
            won = np.zeros((worlds, len(CLUBS)))
            played = np.zeros(len(CLUBS))
            for first in range(0, len(CLUBS), size):
                part = slice(first, first + size)
                won[:, part] = self.wins[:, part, part].sum(axis=2)
                played[part] = self.games[part, part].sum(axis=1)
            out.append(won / np.maximum(played, 1.0))
        return out[0], out[1], out[2], out[3]


def _break_ties(
    records: _Records,
    rates: tuple[Floats, Floats, Floats, Floats],
    world: Ints,
    clubs: Ints,
    tied: Bools,
    division: bool,
) -> Ints:
    """The club that takes each tie. ``world``: ``(ties,)``; ``clubs``: ``(ties, 4)``, of
    which ``tied`` marks the ones level."""
    total, _, conference, within = rates
    wins, games = records.wins, records.games
    tied = tied.copy()
    pending = np.flatnonzero(tied.sum(axis=1) > 1)
    while pending.size:
        # One pass down the list; a tie that loses a club starts again from the top.
        open_ = pending
        for step in range(7):
            if not open_.size:
                break
            w, t, m = world[open_], clubs[open_], tied[open_]
            if step == 0:  # head to head
                pair = (t[:, :, None], t[:, None, :])
                other = m[:, None, :] & ~np.eye(4, dtype=bool)
                won, met = wins[(w[:, None, None], *pair)], games[pair]
                record = (won * other).sum(axis=2)
                count = (met * other).sum(axis=2)
                value = np.where(count > 0, record / np.maximum(count, 0.5), 0.5)
                if not division:  # three or more: only a sweep counts
                    beat_all = (~other | ((met > 0) & (won >= met))).all(axis=2)
                    lost_all = (~other | ((met > 0) & (won <= 0))).all(axis=2)
                    sweep = np.where(beat_all, 1.0, np.where(lost_all, 0.0, 0.5))
                    value = np.where(m.sum(axis=1)[:, None] == 2, value, sweep)
            elif step == 1 and division:
                value = within[w[:, None], t]
            elif step == 2:  # common games
                common = ((games[t] > 0) | ~m[:, :, None]).all(axis=1)[:, None, :]
                won = (wins[w[:, None], t] * common).sum(axis=2)
                count = (games[t] * common).sum(axis=2)
                enough = count >= (1 if division else 4)
                value = np.where(enough, won / np.maximum(count, 0.5), 0.5)
            elif step in (1, 3):
                value = conference[w[:, None], t]
            elif step == 4:  # strength of victory
                beaten = wins[w[:, None], t]
                top = (beaten * total[w][:, None, :]).sum(axis=2)
                bottom = beaten @ records.played
                value = np.where(bottom > 0, top / np.maximum(bottom, 0.5), 0.0)
            elif step == 5:  # strength of schedule
                top = (games[t] * total[w][:, None, :]).sum(axis=2)
                value = top / (games[t] @ records.played)
            else:
                value = -t.astype(float)
            value = np.where(m, value, -np.inf)
            keep = m & (value > value.max(axis=1, keepdims=True) - 1e-9)
            tied[open_] = keep
            open_ = open_[keep.sum(axis=1) == m.sum(axis=1)]
        pending = pending[tied[pending].sum(axis=1) > 1]
    return np.asarray(clubs[np.arange(len(clubs)), tied.argmax(axis=1)], dtype=np.intp)


def _winners(
    records: _Records,
    rates: tuple[Floats, Floats, Floats, Floats],
    clubs: Ints,
    open_: Bools,
    division: bool,
) -> Ints:
    """Per world, the best of the ``open_`` ones among ``clubs`` ``(worlds, 4)``."""
    worlds = np.arange(len(clubs))
    pct = np.where(open_, rates[1][worlds[:, None], clubs], -np.inf)
    level = open_ & (pct > pct.max(axis=1, keepdims=True) - 1e-9)
    best = clubs[worlds, level.argmax(axis=1)]
    close = np.flatnonzero(level.sum(axis=1) > 1)
    if close.size:
        best[close] = _break_ties(records, rates, close, clubs[close], level[close], division)
    return np.asarray(best, dtype=np.intp)


def _conference_seeds(
    records: _Records, rates: tuple[Floats, Floats, Floats, Floats], conference: int
) -> Ints:
    """``(worlds, 16)``: the seed of each club of the conference, 1 to 7; 99 for the
    rest."""
    worlds = len(records.wins)
    rows = np.arange(worlds)
    first = conference * 16
    order = np.zeros((worlds, 4, 4), dtype=np.intp)
    """Division -> its clubs, best first."""
    for d in range(4):
        members = np.broadcast_to(np.arange(4) + first + 4 * d, (worlds, 4))
        left = np.ones((worlds, 4), dtype=bool)
        for place in range(4):
            best = _winners(records, rates, members, left, division=True)
            order[:, d, place] = best
            left[rows, best - first - 4 * d] = False
    seeds = np.full((worlds, 16), 99, dtype=np.intp)
    used = np.zeros((worlds, 4), dtype=np.intp)
    for seed in range(1, PLAYOFF_CLUBS + 1):
        # The four division winners first, then the best of each division's next.
        ahead = order[rows[:, None], np.arange(4), np.minimum(used, 3)]
        open_ = used == 0 if seed <= 4 else used < 4
        best = _winners(records, rates, ahead, open_, division=False)
        seeds[rows, best - first] = seed
        used[rows, (best - first) // 4] += 1
    return seeds


def seeds(wins: Floats, games: Floats) -> Ints:
    """``(worlds, 32)``: playoff seeds by club (:data:`CLUBS` order), 99 outside."""
    records = _Records(wins, games)
    rates = records.rates()
    return np.concatenate([_conference_seeds(records, rates, c) for c in (0, 1)], axis=1)


# --------------------------------------------------------------- the states


def _home_win(games: list[Game], open_: list[Game]) -> Floats | None:
    """Each open game's chance of a home win: its own line if it is in the first open
    week, else ratings fitted to the lines up to that week (later lines posted early are
    left out, as in the test); ``None`` when there is no line to go by."""
    if not open_:
        return np.zeros(0)
    now = min(min(g.week for g in open_), LAST_WEEK - 1)
    lined = [(g, g.line) for g in games if g.week <= now and g.line is not None]
    if not lined:
        return None
    n = len(CLUBS)
    weeks = np.array([g.week for g, _ in lined])
    weight = np.sqrt(LINE_MEMORY ** (weeks.max() - weeks))
    a = np.zeros((len(lined) + n, n + 1))
    b = np.zeros(len(lined) + n)
    rows = np.arange(len(lined))
    a[rows, [g.home for g, _ in lined]] = weight
    a[rows, [g.away for g, _ in lined]] = -weight
    a[rows, n] = weight  # home advantage
    b[rows] = np.array([line for _, line in lined]) * weight
    a[len(lined) :, :n] = np.eye(n) * HOME_WEIGHT
    fit = np.linalg.lstsq(a, b, rcond=None)[0]
    line = [
        g.line if g.week == now and g.line is not None else fit[g.home] - fit[g.away] + fit[n]
        for g in open_
    ]
    return np.asarray(ndtr(np.array(line) / LINE_SPREAD), dtype=float)


def _add(wins: Floats, game: Game, home_won: Floats) -> None:
    wins[:, game.home, game.away] += home_won
    wins[:, game.away, game.home] += 1.0 - home_won


def stakes(wins: Floats, games: Floats, last: list[Game], home_won: Bools) -> Ints:
    """What each club's own last game can change, over ``(finishes, endings)`` worlds.

    ``wins``: ``(finishes, 32, 32)`` before week 18; ``games``: the whole schedule's;
    ``home_won``: ``(finishes, endings, games of week 18)``. Returns ``(finishes, 32)``
    :class:`State` values."""
    finishes, endings = home_won.shape[0], home_won.shape[1]
    full = np.repeat(wins, endings, axis=0)
    won = home_won.reshape(finishes * endings, len(last))
    for k, game in enumerate(last):
        _add(full, game, won[:, k].astype(float))
    seeded = seeds(full, games)
    share = np.zeros((4, finishes, len(CLUBS)))  # in, bye flips, home flips, seed flips
    for k, game in enumerate(last):
        swing = np.where(won[:, k], 1.0, -1.0)
        full[:, game.home, game.away] -= swing
        full[:, game.away, game.home] += swing
        records = _Records(full, games)
        rates = records.rates()
        flipped = {
            c: _conference_seeds(records, rates, c) for c in {game.home // 16, game.away // 16}
        }
        full[:, game.home, game.away] += swing
        full[:, game.away, game.home] -= swing
        for club in (game.home, game.away):
            x = seeded[:, club]
            y = flipped[club // 16][:, club % 16]
            for row, value in enumerate(
                (
                    ((x <= PLAYOFF_CLUBS) * 0.5 + (y <= PLAYOFF_CLUBS) * 0.5),
                    (x <= BYES) != (y <= BYES),
                    (x <= 4) != (y <= 4),
                    (x != y) & (np.minimum(x, y) <= PLAYOFF_CLUBS),
                )
            ):
                share[row, :, club] = value.reshape(finishes, endings).mean(axis=1)
    made, bye, home, seed = share
    sure = made > 0.995
    return np.select(
        [made < 0.005, sure & (seed < 0.02), sure & (bye < 0.02) & (home < 0.02), sure],
        [State.OUT, State.SETTLED, State.SEED, State.HOME],
        State.SPOT,
    ).astype(np.intp)


def rest_odds(
    rows: Iterable[Mapping[str, str]],
    season: int,
    *,
    finishes: int = FINISHES,
    endings: int = ENDINGS,
    seed: int = 1,
) -> RestOdds | None:
    """The chance each club rests its starters in week 18, seen from now: every game
    with a result is known, except week 18's (the clubs decide before those are over).

    ``None`` (use a flat number) when the schedule is missing or incomplete, more than
    two weeks before week 18, or with no betting line to judge the open games by. Takes
    a few seconds of one core: not for a request."""
    games = season_games(rows, season)
    if games is None:
        return None
    before = [g for g in games if g.week < LAST_WEEK]
    open_ = [g for g in before if g.result is None]
    if open_ and min(g.week for g in open_) < EARLIEST_WEEK:
        return None
    chance = _home_win(games, open_)
    if chance is None:
        return None
    if not open_:
        finishes, endings = 1, LAST_WEEK_ENDINGS
    rng = np.random.default_rng(seed)
    n = len(CLUBS)
    schedule = np.zeros((n, n))
    for g in games:
        schedule[g.home, g.away] += 1
        schedule[g.away, g.home] += 1
    wins = np.zeros((finishes, n, n))
    for g in before:
        if g.result is not None:
            _add(wins, g, np.full(finishes, (np.sign(g.result) + 1) / 2))
    for g, p in zip(open_, chance, strict=True):
        _add(wins, g, (rng.random(finishes) < p).astype(float))
    last = [g for g in games if g.week == LAST_WEEK]
    states = stakes(wins, schedule, last, rng.random((finishes, endings, len(last))) < 0.5)
    shares = {
        club: {s: float((states[:, i] == s).mean()) for s in State} for i, club in enumerate(CLUBS)
    }
    return RestOdds(
        season,
        {c: sum(share * REST_CHANCE[s] for s, share in by.items()) for c, by in shares.items()},
        shares,
    )


# ------------------------------------------------------------------ the note

_NICKNAMES = (
    *("Bills", "Dolphins", "Patriots", "Jets", "Ravens", "Bengals", "Browns", "Steelers"),
    *("Texans", "Colts", "Jaguars", "Titans", "Broncos", "Chiefs", "Raiders", "Chargers"),
    *("Cowboys", "Giants", "Eagles", "Commanders", "Bears", "Lions", "Packers", "Vikings"),
    *("Falcons", "Panthers", "Saints", "Buccaneers", "Cardinals", "Rams", "49ers", "Seahawks"),
)
NAMES: Mapping[str, str] = dict(zip(CLUBS, _NICKNAMES, strict=True))
SURE = 0.95
"""Chance of a settled seed from which the page says so."""


def settled_notes(odds: RestOdds, teams: Collection[str | None]) -> list[str]:
    """A line for each of ``teams`` whose seed is settled."""
    found = []
    for club in CLUBS:
        if club in teams and odds.states[club][State.SETTLED] >= SURE:
            name = NAMES[club]
            owner = f"{name}'" if name.endswith("s") else f"{name}'s"
            found.append(f"The {owner} seed is settled: their starters may sit.")
    return found


# ---------------------------------------------------------- the day's answer


def _in_background(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="rest-odds", daemon=True).start()


class RestWatch:
    """The odds, worked out off the request and kept for the day (or until another
    game before week 18 ends)."""

    def __init__(
        self,
        *,
        compute: Callable[[Sequence[Mapping[str, str]], int], RestOdds | None] = rest_odds,
        start: Callable[[Callable[[], None]], None] = _in_background,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
    ) -> None:
        self._compute = compute
        self._start = start
        self._today = today
        self._lock = threading.Lock()
        self._key: tuple[int, date, int] | None = None
        self._odds: RestOdds | None = None
        self._busy = False

    def latest(self, season: int, rows: Sequence[Mapping[str, str]]) -> RestOdds | None:
        """What is known now, without waiting; ``None`` (use the flat number) until
        the first answer is ready, and when there is none to be had. An answer from
        before today or before the last result is shown while the new one is made."""
        finished = sum(
            1
            for row in rows
            if row.get("season") == str(season)
            and row.get("week") != str(LAST_WEEK)
            and _number(row.get("result")) is not None
        )
        key = (season, self._today(), finished)
        with self._lock:
            due = key != self._key and not self._busy
            if due:
                self._busy = True

        def work() -> None:
            odds = None
            try:
                odds = self._compute(rows, season)
            except Exception:
                log.exception("rest odds not worked out")
            finally:
                with self._lock:
                    self._key, self._odds, self._busy = key, odds, False

        if due:
            self._start(work)
        with self._lock:
            odds = self._odds
        return odds if odds is not None and odds.season == season else None
