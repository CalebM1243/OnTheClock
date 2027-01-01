"""The NFL's own standings (issue #2210), from the schedule file's scores and the scores
feed. Shown only: no projection, chance or advice reads it.

Clubs of a division are ordered by win percent (a tie counts half); two level clubs by
their games against each other, then by division record. Where that doesn't settle it
they share a place. The league has further rules, which aren't applied, so no seed and
nothing clinched is ever said.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from itertools import groupby
from typing import Literal

from ontheclock.domain.nfl import team_code
from ontheclock.lineups.nfl_games import NflGame, State
from ontheclock.waivers.matchup import kickoff_of

DIVISIONS: Mapping[tuple[str, str], tuple[str, str, str, str]] = {
    ("AFC", "East"): ("BUF", "MIA", "NE", "NYJ"),
    ("AFC", "North"): ("BAL", "CIN", "CLE", "PIT"),
    ("AFC", "South"): ("HOU", "IND", "JAX", "TEN"),
    ("AFC", "West"): ("DEN", "KC", "LAC", "LV"),
    ("NFC", "East"): ("DAL", "NYG", "PHI", "WAS"),
    ("NFC", "North"): ("CHI", "DET", "GB", "MIN"),
    ("NFC", "South"): ("ATL", "CAR", "NO", "TB"),
    ("NFC", "West"): ("ARI", "LAR", "SEA", "SF"),
}
_HOME_OF = {team: key for key, teams in DIVISIONS.items() for team in teams}

FEED_DAYS = timedelta(days=7)
"""How far back a game without a score in the file is asked of the feed."""
_LAST = 5

Result = Literal["W", "L", "T"]


@dataclass(frozen=True)
class Game:
    """One regular-season game. The scores are set only for a game that counts."""

    week: int
    kickoff: datetime | None
    away: str
    home: str
    away_score: int | None = None
    home_score: int | None = None
    state: State = "before"


@dataclass(frozen=True)
class Record:
    wins: int = 0
    losses: int = 0
    ties: int = 0

    @property
    def percent(self) -> float:
        played = self.wins + self.losses + self.ties
        return (self.wins + self.ties / 2) / played if played else 0.0


@dataclass(frozen=True)
class Next:
    week: int
    opponent: str
    home: bool
    kickoff: datetime | None


@dataclass(frozen=True)
class Club:
    team: str
    conference: str
    division: str
    record: Record
    home: Record
    away: Record
    in_division: Record
    in_conference: Record
    points_for: int
    points_against: int
    last: list[Result]
    """The last five results, oldest first."""
    run: str | None
    """``"W3"``: the results in a row that the season stands on."""
    playing: bool
    next: Next | None
    place: int = 1
    level: bool = False
    """Another club of the division shares :attr:`place`."""
    conference_place: int = 1
    conference_level: bool = False


def _score(value: str | None) -> int | None:
    return int(value) if value is not None and value.isdecimal() and len(value) <= 3 else None


def games_of(rows: Iterable[Mapping[str, str]], season: int) -> list[Game]:
    """The season's regular games from the schedule file's rows, in order of kickoff."""
    games: list[Game] = []
    for row in rows:
        week = row.get("week") or ""
        if row.get("season") != str(season) or row.get("game_type", "REG") != "REG":
            continue
        away, home = team_code(row.get("away_team")), team_code(row.get("home_team"))
        if away not in _HOME_OF or home not in _HOME_OF or not week.isdecimal():
            continue
        scores = _score(row.get("away_score")), _score(row.get("home_score"))
        kickoff = kickoff_of(row.get("gameday") or "", row.get("gametime") or "")
        game = Game(int(week), kickoff, away, home)
        if scores[0] is not None and scores[1] is not None:
            game = replace(game, away_score=scores[0], home_score=scores[1], state="over")
        games.append(game)
    return sorted(games, key=lambda g: (g.week, g.kickoff.timestamp() if g.kickoff else 0.0))


def _started(game: Game, now: datetime) -> bool:
    return game.kickoff is not None and game.kickoff <= now


def weeks_to_ask(games: Iterable[Game], now: datetime) -> list[int]:
    """The weeks with a game that has kicked off lately and has no score in the file."""
    return sorted(
        {
            g.week
            for g in games
            if g.state != "over" and _started(g, now) and g.kickoff and now - g.kickoff < FEED_DAYS
        }
    )


def overlay(games: Sequence[Game], feed: Mapping[int, Sequence[NflGame]]) -> list[Game]:
    """``games`` with what the scores feed says of those the file has no score for."""
    known = {(week, g.away, g.home): g for week, found in feed.items() for g in found}
    out: list[Game] = []
    for game in games:
        live = known.get((game.week, game.away, game.home))
        if game.state != "over" and live is not None:
            if live.state != "over":
                game = replace(game, state=live.state)
            elif live.away_score is not None and live.home_score is not None:
                game = replace(
                    game, away_score=live.away_score, home_score=live.home_score, state="over"
                )
        out.append(game)
    return out


def behind(games: Iterable[Game], now: datetime) -> bool:
    """A game has kicked off and neither the file nor the feed says where it stands."""
    return any(
        g.state == "before" and _started(g, now) and g.kickoff and now - g.kickoff < FEED_DAYS
        for g in games
    )


def _result(scored: int, allowed: int) -> Result:
    if scored == allowed:
        return "T"
    return "W" if scored > allowed else "L"


def _record(results: Iterable[Result]) -> Record:
    found = list(results)
    return Record(found.count("W"), found.count("L"), found.count("T"))


@dataclass(frozen=True)
class _Played:
    """One club's side of a game that counts."""

    opponent: str
    home: bool
    result: Result
    scored: int
    allowed: int


def _played(team: str, games: Iterable[Game]) -> list[_Played]:
    out: list[_Played] = []
    for game in games:
        if game.state != "over" or team not in (game.away, game.home):
            continue
        if game.away_score is None or game.home_score is None:
            continue
        home = team == game.home
        scored = game.home_score if home else game.away_score
        allowed = game.away_score if home else game.home_score
        opponent = game.away if home else game.home
        out.append(_Played(opponent, home, _result(scored, allowed), scored, allowed))
    return out


def _run(results: Sequence[Result]) -> str | None:
    if not results:
        return None
    same = next(groupby(reversed(results)))[1]
    return f"{results[-1]}{len(list(same))}"


def _next(team: str, games: Iterable[Game], now: datetime) -> Next | None:
    for game in games:
        if game.state != "before" or _started(game, now) or team not in (game.away, game.home):
            continue
        home = team == game.home
        return Next(game.week, game.away if home else game.home, home, game.kickoff)
    return None


def _club(team: str, games: Sequence[Game], now: datetime) -> Club:
    conference, division = _HOME_OF[team]
    played = _played(team, games)
    results = [p.result for p in played]
    return Club(
        team=team,
        conference=conference,
        division=division,
        record=_record(results),
        home=_record(p.result for p in played if p.home),
        away=_record(p.result for p in played if not p.home),
        in_division=_record(
            p.result for p in played if _HOME_OF[p.opponent] == (conference, division)
        ),
        in_conference=_record(p.result for p in played if _HOME_OF[p.opponent][0] == conference),
        points_for=sum(p.scored for p in played),
        points_against=sum(p.allowed for p in played),
        last=results[-_LAST:],
        run=_run(results),
        playing=any(g.state == "on" and team in (g.away, g.home) for g in games),
        next=_next(team, games, now),
    )


def _split(clubs: Sequence[Club], by: Callable[[Club], float]) -> list[list[Club]]:
    """``clubs`` in groups of equal ``by``, the highest first."""
    ordered = sorted(clubs, key=lambda c: (-by(c), c.team))
    return [list(group) for _, group in groupby(ordered, key=by)]


def _settle(group: list[Club], games: Sequence[Game]) -> list[list[Club]]:
    """Clubs of one division with the same win percent, in order; a group of more than
    one stays level."""
    if len(group) == 2:
        pair = {group[0].team, group[1].team}
        between = [g for g in games if {g.away, g.home} == pair]
        apart = _split(group, lambda c: _record(p.result for p in _played(c.team, between)).percent)
        if len(apart) == 2:
            return apart
    parts = _split(group, lambda c: c.in_division.percent)
    if len(parts) == 1:
        return parts
    return [found for part in parts for found in _settle(part, games)]


def _placed(groups: Iterable[list[Club]]) -> list[tuple[Club, int, bool]]:
    out: list[tuple[Club, int, bool]] = []
    for group in groups:
        place = len(out) + 1
        out += [(club, place, len(group) > 1) for club in group]
    return out


def standings(games: Sequence[Game], now: datetime) -> list[Club]:
    """All 32 clubs: by conference and division, each division in order."""
    clubs = {team: _club(team, games, now) for team in _HOME_OF}
    for conference in ("AFC", "NFC"):
        ours = [c for c in clubs.values() if c.conference == conference]
        for club, place, level in _placed(_split(ours, lambda c: c.record.percent)):
            clubs[club.team] = replace(club, conference_place=place, conference_level=level)
    out: list[Club] = []
    for teams in DIVISIONS.values():
        rows = _split([clubs[t] for t in teams], lambda c: c.record.percent)
        groups = [found for row in rows for found in _settle(row, games)]
        out += [replace(c, place=place, level=level) for c, place, level in _placed(groups)]
    return out
