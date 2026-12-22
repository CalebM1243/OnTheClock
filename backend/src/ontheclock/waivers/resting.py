"""Which NFL clubs have their playoff seed settled before week 18.

Such a club often rests its starters in the last week: stars of clubs whose own result
could not change the seed lost about 72% of their usual points beyond injuries
(2013-2025, issue #591). From the schedule and results alone this tries week 18's
results and sees whose seed their own game can still change.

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

import numpy as np
from numpy.typing import NDArray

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
MIN_GAMES = 270
"""A full season is 272 (271 in 2022, one game never played)."""
ENDINGS = 4000
"""Week-18 results tried."""


@dataclass(frozen=True)
class Game:
    week: int
    home: int
    away: int
    result: float | None
    """Home score less away score; ``None`` while unplayed."""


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
        result = _number(row.get("result"))
        games.append(Game(int(week), index[home], index[away], result))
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


# ------------------------------------------------------------- settled seeds


def _add(wins: Floats, game: Game, home_won: Floats) -> None:
    wins[:, game.home, game.away] += home_won
    wins[:, game.away, game.home] += 1.0 - home_won


def settled(wins: Floats, games: Floats, last: list[Game], home_won: Bools) -> Bools:
    """``(32,)``: the clubs that are in the playoffs however week 18 goes and whose own
    game can't change their seed.

    "However week 18 goes" means over the results in ``home_won``, each game a coin flip
    (the line is not used: what matters is what can happen).

    ``wins``: ``(1, 32, 32)`` before week 18; ``games``: the whole schedule's;
    ``home_won``: ``(endings, games of week 18)``."""
    full = np.repeat(wins, len(home_won), axis=0)
    for k, game in enumerate(last):
        _add(full, game, home_won[:, k].astype(float))
    seeded = seeds(full, games)
    found = np.zeros(len(CLUBS), dtype=bool)
    for k, game in enumerate(last):
        swing = np.where(home_won[:, k], 1.0, -1.0)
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
            made = ((x <= PLAYOFF_CLUBS) * 0.5 + (y <= PLAYOFF_CLUBS) * 0.5).mean()
            moved = (x != y).mean()  # out is 99 either way, so this is a seed moving
            found[club] = made > 0.995 and moved < 0.02
    return found


def settled_clubs(
    rows: Iterable[Mapping[str, str]], season: int, *, seed: int = 1
) -> frozenset[str] | None:
    """The clubs whose seed is settled before week 18 (week 18's own results are not
    looked at: clubs decide before those are over).

    ``None`` while an earlier game has no result, or when the schedule is missing or
    incomplete. Takes about a second of one core: not for a request."""
    games = season_games(rows, season)
    if games is None:
        return None
    before = [g for g in games if g.week < LAST_WEEK]
    n = len(CLUBS)
    schedule = np.zeros((n, n))
    wins = np.zeros((1, n, n))
    for g in games:
        schedule[g.home, g.away] += 1
        schedule[g.away, g.home] += 1
    for g in before:
        if g.result is None:
            return None
        _add(wins, g, np.full(1, (np.sign(g.result) + 1) / 2))
    last = [g for g in games if g.week == LAST_WEEK]
    home_won = np.random.default_rng(seed).random((ENDINGS, len(last))) < 0.5
    found = settled(wins, schedule, last, home_won)
    return frozenset(club for club, sure in zip(CLUBS, found, strict=True) if sure)


# ------------------------------------------------------------------ the note

_NICKNAMES = (
    *("Bills", "Dolphins", "Patriots", "Jets", "Ravens", "Bengals", "Browns", "Steelers"),
    *("Texans", "Colts", "Jaguars", "Titans", "Broncos", "Chiefs", "Raiders", "Chargers"),
    *("Cowboys", "Giants", "Eagles", "Commanders", "Bears", "Lions", "Packers", "Vikings"),
    *("Falcons", "Panthers", "Saints", "Buccaneers", "Cardinals", "Rams", "49ers", "Seahawks"),
)
NAMES: Mapping[str, str] = dict(zip(CLUBS, _NICKNAMES, strict=True))


def settled_notes(clubs: Collection[str], teams: Collection[str | None]) -> list[str]:
    """A line for each of ``teams`` among the settled ``clubs``."""
    found = []
    for club in CLUBS:
        if club in teams and club in clubs:
            name = NAMES[club]
            owner = f"{name}'" if name.endswith("s") else f"{name}'s"
            found.append(f"The {owner} seed is settled: their starters may sit.")
    return found


# ---------------------------------------------------------- the day's answer


def _in_background(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="settled-seeds", daemon=True).start()


class RestWatch:
    """The settled clubs, worked out off the request and kept for the day (or until another
    game before week 18 ends)."""

    def __init__(
        self,
        *,
        compute: Callable[
            [Sequence[Mapping[str, str]], int], frozenset[str] | None
        ] = settled_clubs,
        start: Callable[[Callable[[], None]], None] = _in_background,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
    ) -> None:
        self._compute = compute
        self._start = start
        self._today = today
        self._lock = threading.Lock()
        self._key: tuple[int, date, int] | None = None
        self._found: tuple[int, frozenset[str] | None] | None = None
        self._busy = False

    def latest(self, season: int, rows: Sequence[Mapping[str, str]]) -> frozenset[str] | None:
        """What is known now, without waiting; ``None`` (say nothing) until the first
        answer is ready, and when there is none to be had. An answer from before today
        or before the last result is shown while the new one is made."""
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
            found = None
            try:
                found = self._compute(rows, season)
            except Exception:
                log.exception("settled seeds not worked out")
            finally:
                with self._lock:
                    self._key, self._found, self._busy = key, (season, found), False

        if due:
            self._start(work)
        with self._lock:
            kept = self._found
        return kept[1] if kept is not None and kept[0] == season else None
