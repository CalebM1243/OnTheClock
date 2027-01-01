"""The facts of one finished fantasy week (docs/STORY.md).

Platform-free and pure: a platform's reader hands over the season it already read
(:class:`SeasonData`, the :class:`Schedule`, names) and this works out, for each finished
week, every game (points, record, starters and bench, what the bench cost, the one swap
that would have gained most), the week's awards, the power ranking and the playoff race.
Nothing is written here: any wording, built-in or written by a model, uses these facts
and says nothing they do not hold.

Only **finished** weeks get facts. Team names only: no account name goes in or out.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.luck.compute import LuckInputError, TeamLuck, luck_table
from ontheclock.powerrank.rank import rank_through
from ontheclock.rivalry.compute import EPS
from ontheclock.rivalry.compute import Game as HistoryGame
from ontheclock.rivalry.records import fallen
from ontheclock.transactions.defenders import seated_as
from ontheclock.transactions.grade import SeasonData
from ontheclock.transactions.regret import NOT_REGRET, RegretCard, WeekRegret, lineup_regret
from ontheclock.transactions.whatif import Game, Schedule

TIE = 1e-9
"""Scores closer than this are equal (floating-point noise)."""
UNKNOWN_PLAYER = "Unknown player"
Race = Literal["in", "out"]


@dataclass(frozen=True, slots=True)
class PlayerLine:
    name: str
    position: str | None
    points: float
    player_id: str | None = None
    """For his picture beside the name; the written recap never uses it."""
    nfl_team: str | None = None


@dataclass(frozen=True, slots=True)
class Swap:
    """The one change of a lineup that would have gained most, slots respected."""

    out: PlayerLine
    into: PlayerLine
    gain: float
    flips: bool
    """The side lost (or tied) and this change alone makes it win."""


@dataclass(frozen=True, slots=True)
class Record:
    wins: int
    losses: int
    ties: int


@dataclass(frozen=True, slots=True)
class SideFacts:
    team: int
    name: str
    points: float
    record: Record | None
    """After the week, regular season only (a league's weekly median game included)."""
    starters: tuple[PlayerLine, ...]
    bench: tuple[PlayerLine, ...]
    best_points: float | None
    """The best legal lineup from the roster, in hindsight; ``None``: no lineup known."""
    left_on_bench: float | None
    best_lineup_wins: bool
    """The side lost, but its best lineup would have beaten the real score of the other."""
    swap: Swap | None
    above_median: bool | None = None
    """In a league that plays the weekly median: the score beat it."""


@dataclass(frozen=True, slots=True)
class Series:
    """Regular-season meetings of the two teams, counted after this game (from ``first``).

    Meetings are those this league's history holds (:mod:`ontheclock.rivalry`)."""

    first_wins: int
    second_wins: int
    ties: int
    run_before: int
    """Meetings in a row ``first`` had won (positive) or lost (negative) going in."""
    run_after: int
    ended_run: int
    """Meetings in a row the loser had won before this game ended it (0: none)."""


@dataclass(frozen=True, slots=True)
class GameFacts:
    week: int
    playoff: bool
    first: SideFacts
    """The winner; with a tie, the lower-numbered team."""
    second: SideFacts
    winner: int | None
    """The winning team; ``None`` for a tie."""
    margin: float
    series: Series | None = None
    half: Literal[1, 2] | None = None
    """One week of a playoff matchup that lasts two. 1: nobody has won yet (``winner`` is
    ``None``, ``first`` is the team ahead). 2: ``winner``, ``margin`` and which team is
    ``first`` go by both weeks' points."""
    total_first: float | None = None
    """``first``'s points of both weeks, in a second half; ``None`` when the first week has
    no game of these two."""
    total_second: float | None = None
    unsure: bool = False
    """A two-week matchup whose platform total is not what its two weeks add up to (a
    correction by hand): neither week alone says who did better."""


@dataclass(frozen=True, slots=True)
class AwardEntry:
    team: int
    name: str
    points: float
    player: str | None = None
    count: int | None = None
    """Luckiest win: how many other teams scored more (would have beaten it). Toughest
    loss: how many other teams scored less (it would have beaten)."""
    player_id: str | None = None
    nfl_team: str | None = None


@dataclass(frozen=True, slots=True)
class Award:
    kind: Literal[
        "high_score", "low_score", "left_on_bench", "luckiest_win", "toughest_loss", "top_starter"
    ]
    entries: tuple[AwardEntry, ...]
    """Every team tied for it."""


@dataclass(frozen=True, slots=True)
class TeamLine:
    team: int
    name: str
    points: float | None
    """The week's score; ``None``: none known."""
    record: Record | None
    points_for: float | None
    expected_wins: float | None
    luck: float | None
    rank: int | None
    """Power rank after the week."""
    previous_rank: int | None
    race: Race | None
    """"in" / "out": the playoffs are certain / out of reach on wins alone."""


@dataclass(frozen=True, slots=True)
class NextGame:
    first: int
    second: int
    first_name: str
    second_name: str
    first_record: Record | None
    second_record: Record | None
    series: Series | None = None


@dataclass(frozen=True, slots=True)
class ChopTeam:
    """A guillotine team the week's news is about."""

    team: int
    name: str
    points: float | None


@dataclass(frozen=True, slots=True)
class ChopFinish:
    """Where one team of a decided (or deciding) guillotine league came."""

    team: int
    place: int
    of: int
    out_week: int | None
    """``None``: the last one standing."""
    name: str = ""
    """The team's name, for a list made of this alone."""


@dataclass(frozen=True, slots=True)
class Knockout:
    """What the platform says about the league's format. A reader that can't tell passes
    none at all."""

    guillotine: bool
    out: Mapping[int, int] = field(default_factory=dict)
    """Team id -> the week the platform marks it knocked out."""
    teams: frozenset[int] = frozenset()
    """Every team of the league, those long out included."""
    final_week: int | None = None
    """The league's last week, when the platform names it."""


@dataclass(frozen=True, slots=True)
class WeekFacts:
    season: int
    week: int
    playoff: bool
    regular_weeks: int
    games: tuple[GameFacts, ...]
    """Closest game first."""
    idle: tuple[int, ...]
    """Teams with a score but no game (a bye, a team out of the playoffs)."""
    awards: tuple[Award, ...]
    table: tuple[TeamLine, ...]
    """Every team, best power rank first."""
    median: float | None
    next_games: tuple[NextGame, ...]
    playoff_teams: int | None
    playoff_scores_known: bool
    """The league's games hold playoff weeks (an ESPN history may not)."""
    guillotine: bool = False
    """The lowest score goes out each week: no head-to-head games, no playoffs."""
    knocked_out: tuple[ChopTeam, ...] = ()
    """The teams marked out this week (empty while the platform hasn't marked any)."""
    teams_left: int | None = None
    """Teams still in after this week, said only with ``knocked_out``."""
    champion: ChopTeam | None = None
    """The last team standing, in the league's last week."""
    finishes: tuple[ChopFinish, ...] = ()
    """In the league's last week: every team whose place is known."""
    records_fell: tuple[tuple[str, int, float], ...] = ()
    """The league records set this week, as ``(key, team, value)`` (rivalry.records)."""


# ---------------------------------------------------------------- lineups


def _fits(positions: Sequence[Position | None], seats: Sequence[RosterSlot]) -> bool:
    """Whether every one of these players can take a different seat."""
    if len(positions) > len(seats) or any(p is None for p in positions):
        return False
    taken: dict[int, int] = {}

    def place(i: int, seen: set[int]) -> bool:
        for s, seat in enumerate(seats):
            if s in seen or positions[i] not in seat.eligible:
                continue
            seen.add(s)
            if s not in taken or place(taken[s], seen):
                taken[s] = i
                return True
        return False

    return all(place(i, set()) for i in range(len(positions)))


def best_swap(
    starters: Sequence[tuple[str, float]],
    bench: Sequence[tuple[str, float]],
    data: SeasonData,
) -> tuple[str, str, float] | None:
    """``(out, into, gain)`` of the one bench-for-starter change with the biggest gain
    that leaves a legal lineup; ``None`` when no change gains anything or the starters'
    positions are not all known."""
    seats = data.seats
    base = [seated_as(data, p) for p, _ in starters]
    if not _fits(base, seats):
        return None
    moves = sorted(
        (
            (b_pts - s_pts, s_id, b_id)
            for s_id, s_pts in starters
            for b_id, b_pts in bench
            if b_pts - s_pts >= NOT_REGRET
        ),
        key=lambda m: (-m[0], m[1], m[2]),
    )
    ids = [p for p, _ in starters]
    for gain, out, into in moves:
        lineup = [seated_as(data, into if p == out else p) for p in ids]
        if _fits(lineup, seats):
            return out, into, gain
    return None


# ---------------------------------------------------------------- the chop


def _still_in(scores: dict[int, float], week: int, knockout: Knockout | None) -> dict[int, float]:
    """A team knocked out in an earlier week is out of this one, whatever it still scores."""
    if knockout is None or not knockout.guillotine:
        return scores
    return {t: s for t, s in scores.items() if knockout.out.get(t, week) >= week}


def _playing(
    scores: Mapping[int, float], in_game: set[int] | None, knockout: Knockout | None
) -> set[int] | None:
    """The teams that can win this week's awards (``None``: every team)."""
    if knockout is not None and knockout.guillotine:
        return set(scores)
    return in_game


def _chop(
    week: int,
    scores: Mapping[int, float],
    label: Mapping[int, str],
    knockout: Knockout | None,
) -> tuple[tuple[ChopTeam, ...], int | None, ChopTeam | None, tuple[ChopFinish, ...]]:
    """``(knocked out this week, teams left, champion, finishes)``, from the platform's marks only:
    scores are corrected after the games, so the lowest one is not yet the one out."""
    if knockout is None or not knockout.guillotine:
        return (), None, None, ()

    def team(t: int) -> ChopTeam:
        return ChopTeam(t, label.get(t) or f"Team {t}", scores.get(t))

    everyone = knockout.teams | set(scores)
    alive = {t for t in everyone if knockout.out.get(t, week + 1) > week}
    gone = tuple(team(t) for t in sorted(everyone) if knockout.out.get(t) == week)
    last = (
        len(alive) == 1
        or len(alive) + len(gone) <= 2
        or (knockout.final_week is not None and week >= knockout.final_week)
    )
    champion = None
    if last and len(alive) == 1:
        champion = team(min(alive))
    elif last and len(alive) == 2 and alive <= set(scores):
        a, b = sorted(alive, key=lambda t: -scores[t])
        if scores[a] > scores[b] + TIE:
            champion = team(a)
    finishes = _finishes(week, alive, champion, knockout.out, everyone) if last else ()
    finishes = tuple(replace(f, name=team(f.team).name) for f in finishes)
    return gone, len(alive) if gone else None, champion, finishes


def chop_of(
    week: int,
    scores: dict[int, float],
    label: Mapping[int, str],
    knockout: Knockout,
) -> tuple[tuple[ChopTeam, ...], bool, dict[int, float]]:
    """``(out this week, the league is decided, the scores of those who played it)``, by the
    rules of the week's facts, for a read of that week alone."""
    playing = _still_in(scores, week, knockout)
    gone, _, champion, finishes = _chop(week, playing, label, knockout)
    return gone, champion is not None or bool(finishes), playing


def _finishes(
    week: int,
    alive: set[int],
    champion: ChopTeam | None,
    out: Mapping[int, int],
    everyone: frozenset[int],
) -> tuple[ChopFinish, ...]:
    """A team comes behind everyone who lasted longer; teams out together share a place."""
    of = len(everyone)
    gone = {t: w for t, w in out.items() if t in everyone and w <= week}
    found = [
        ChopFinish(t, 1 + len(alive) + sum(1 for o in gone.values() if o > w), of, w)
        for t, w in gone.items()
    ]
    if champion is not None:
        found.append(ChopFinish(champion.team, 1, of, None))
        # Still unmarked after the final: it lost it.
        found += [ChopFinish(t, 2, of, week) for t in alive if t != champion.team]
    return tuple(sorted(found, key=lambda f: (f.place, f.team)))


# ---------------------------------------------------------------- the week


def _line(player: str, week: int, data: SeasonData, names: Mapping[str, str]) -> PlayerLine:
    position = data.positions.get(player)
    return PlayerLine(
        names.get(player, UNKNOWN_PLAYER),
        position.value if position is not None else None,
        round(data.points.get(week, {}).get(player, 0.0), 2),
        player,
    )


def _lines(
    ids: Iterable[str], week: int, data: SeasonData, names: Mapping[str, str]
) -> tuple[PlayerLine, ...]:
    order = sorted(ids, key=lambda p: (-data.points.get(week, {}).get(p, 0.0), p))
    return tuple(_line(p, week, data, names) for p in order)


def _scores(week: int, games: Sequence[Game], data: SeasonData) -> dict[int, float]:
    """Every team's score: its game's, else (no game) what its starters scored."""
    out: dict[int, float] = {}
    for g in games:
        out[g.home], out[g.away] = g.home_score, g.away_score
    points = data.points.get(week, {})
    for team, lineup in data.starters.get(week, {}).items():
        if team not in out and lineup:
            out[team] = round(sum(points.get(p, 0.0) for p in lineup), 2)
    return out


def _records(
    schedule: Schedule, upto: int
) -> tuple[dict[int, TeamLuck], dict[int, Mapping[int, float]]]:
    """Each team's luck row after regular-season week ``upto`` (none when the schedule
    can't be a season)."""
    games = [g for g in schedule.games if g.week <= min(upto, schedule.regular_weeks)]
    if not games:
        return {}, {}
    medians = (
        {w: s for w, s in schedule.median_scores.items() if w <= upto}
        if schedule.median_game
        else None
    )
    try:
        table = luck_table(games, medians)
    except LuckInputError:
        return {}, {}
    return {t.team: t for t in table.teams}, dict(medians or {})


def _race(luck: Mapping[int, TeamLuck], schedule: Schedule, upto: int) -> dict[int, Race]:
    """Teams certain to make / miss the playoffs on wins alone, whatever happens in the
    weeks left (a tie on wins is never counted for or against a team: tie-breaks are the
    platform's own)."""
    k = schedule.playoff_teams
    if k is None or not luck or upto > schedule.regular_weeks:
        return {}
    left = max(0, schedule.regular_weeks - upto) * (2 if schedule.median_game else 1)
    now = {t: r.wins + r.ties / 2 for t, r in luck.items()}
    top = {t: w + left for t, w in now.items()}
    out: dict[int, Race] = {}
    for t, mine in now.items():
        could_reach = sum(1 for o in now if o != t and top[o] >= mine)
        passed = sum(1 for o in now if o != t and now[o] > top[t])
        if could_reach < k:
            out[t] = "in"
        elif passed >= k:
            out[t] = "out"
    return out


def week_facts(
    week: int,
    data: SeasonData,
    schedule: Schedule,
    names: Mapping[str, str],
    team_names: Mapping[int, str],
    *,
    season: int,
    regret: RegretCard | None = None,
    upcoming: Sequence[tuple[int, int]] = (),
    knockout: Knockout | None = None,
    long_matchups: Mapping[int, tuple[int, int]] | None = None,
    by_record: bool = True,
    official: Mapping[tuple[int, int], float] | None = None,
) -> WeekFacts | None:
    """The facts of one finished ``week``; ``None`` when nobody has a score that week.

    ``schedule`` holds only finished weeks' games. ``regret``: the lineup regret of
    every team and week (worked out here when not given). ``upcoming``: next week's
    pairings, when the platform knows them. ``long_matchups``: the weeks of each playoff
    matchup that lasts two weeks (:func:`sleeper_long_matchups`). ``by_record``: the
    playoffs are seeded by record alone; without it (a division winner gets in whatever its
    record, or the platform doesn't say) no team's ``race`` is certain."""
    games = [g for g in schedule.games if g.week == week]
    scores = _still_in(_scores(week, games, data), week, knockout)
    if not scores:
        return None
    label = {
        t: team_names.get(t) or f"Team {t}" for t in set(scores) | set(data.rosters.get(week, {}))
    }
    emptied = _emptied(week, scores, data)
    guillotine = knockout is not None and knockout.guillotine
    playoff = week > schedule.regular_weeks and not guillotine
    if regret is None:
        opp = {week: {**{g.home: g.away for g in games}, **{g.away: g.home for g in games}}}
        regret = lineup_regret(data, names, opp, [week])
    mine: dict[int, WeekRegret] = {
        t.team: w for t in regret.teams for w in t.weeks if w.week == week
    }
    luck, medians = _records(schedule, week)
    median = None
    if schedule.median_game and week in medians and medians[week]:
        median = statistics.median(medians[week].values())
    rosters = data.rosters.get(week, {})
    started = data.starters.get(week, {})

    def record(team: int) -> Record | None:
        row = luck.get(team)
        return None if row is None else Record(row.wins, row.losses, row.ties)

    span, half = _half_of(week, long_matchups)

    def side(team: int, mine_before: float, their_total: float | None) -> SideFacts:
        """``their_total``: what the team had to beat, ``None`` while that isn't settled.
        ``mine_before``: this team's points of the matchup's first week, in a second half."""
        lineup = started.get(team, frozenset())
        bench_ids = sorted(rosters.get(team, frozenset()) - lineup)
        points = scores[team]
        total = points + mine_before
        r = mine.get(team)
        swap: Swap | None = None
        if lineup:
            pts = data.points.get(week, {})
            found = best_swap(
                [(p, pts.get(p, 0.0)) for p in sorted(lineup)],
                [(p, pts.get(p, 0.0)) for p in bench_ids],
                data,
            )
            if found is not None:
                out, into, gain = found
                swap = Swap(
                    _line(out, week, data, names),
                    _line(into, week, data, names),
                    round(gain, 2),
                    their_total is not None
                    and (
                        (total < their_total - TIE and total + gain > their_total + TIE)
                        or (abs(total - their_total) <= TIE and gain > TIE)
                    ),
                )
        return SideFacts(
            team,
            label[team],
            points,
            record(team),
            _lines(lineup, week, data, names),
            _lines(bench_ids, week, data, names),
            None if r is None else round(r.best, 2),
            None if r is None else round(r.regret, 2),
            bool(
                r is not None
                and their_total is not None
                and total < their_total - TIE
                and r.best + mine_before > their_total + TIE
            ),
            swap,
            None if median is None else points > median + TIE,
        )

    played = [
        _game(g, week, playoff, half, _first_week(schedule, span, half, g), side, official or {})
        for g in games
        if not {g.home, g.away} <= emptied  # a tie in the records, and no news
    ]
    played.sort(key=lambda g: (g.margin, g.first.team, g.second.team))
    in_game = {g.home for g in games} | {g.away for g in games}
    idle = tuple(sorted(t for t in scores if t not in in_game))

    weekly = _weekly(schedule, data, week)
    ranking = rank_through(weekly, week) if weekly else None
    rank = {t.team: t for t in ranking.teams} if ranking is not None else {}
    race = _race(luck, schedule, week) if by_record else {}
    lines = [
        TeamLine(
            t,
            label[t],
            None if t in emptied else scores.get(t),
            record(t),
            None if t not in luck else luck[t].points_for,
            None if t not in luck else luck[t].expected_wins,
            None if t not in luck else luck[t].luck,
            rank[t].rank if t in rank else None,
            rank[t].previous_rank if t in rank else None,
            race.get(t),
        )
        for t in sorted(label)
    ]
    lines.sort(key=lambda r: (r.rank is None, r.rank or 0, -(r.points or 0.0), r.team))
    nxt = tuple(
        NextGame(
            a, b, label.get(a) or f"Team {a}", label.get(b) or f"Team {b}", record(a), record(b)
        )
        for a, b in sorted(tuple(sorted(p)) for p in upcoming)
        if a != b
    )
    playing = _playing(scores, in_game if playoff and games else None, knockout)
    if emptied:
        playing = (set(scores) if playing is None else playing) - emptied
    knocked_out, teams_left, champion, finishes = _chop(
        week, scores, {**team_names, **label}, knockout
    )
    return WeekFacts(
        season,
        week,
        playoff,
        schedule.regular_weeks,
        tuple(played),
        idle,
        _awards(
            played,
            _contenders(scores, playing),
            label,
            week,
            data,
            names,
            _contenders(mine, playing),
            _contenders(started, playing),
        ),
        tuple(lines),
        None if median is None else round(median, 2),
        nxt,
        schedule.playoff_teams,
        any(g.week > schedule.regular_weeks for g in schedule.games),
        guillotine=guillotine,
        knocked_out=knocked_out,
        teams_left=teams_left,
        champion=champion,
        finishes=finishes,
    )


def _half_of(
    week: int, long_matchups: Mapping[int, tuple[int, int]] | None
) -> tuple[tuple[int, int] | None, Literal[1, 2] | None]:
    """The two weeks of ``week``'s matchup and which of them it is; both ``None`` for a
    matchup of one week."""
    span = (long_matchups or {}).get(week)
    if span is None or week not in span:
        return None, None
    return span, 1 if week == span[0] else 2


def _weekly(schedule: Schedule, data: SeasonData, week: int) -> dict[int, dict[int, float]]:
    """Every played week's scores up to ``week``, for the power ranking."""
    out: dict[int, dict[int, float]] = {}
    for w in _weeks(schedule, week):
        there = _by_week(schedule, data, w)
        gone = _emptied(w, there, data)
        out[w] = {t: s for t, s in there.items() if t not in gone}
    return out


def _first_week(
    schedule: Schedule, span: tuple[int, int] | None, half: int | None, game: Game
) -> Mapping[int, float] | None:
    """Both teams' points of the first week of ``game``'s two-week matchup, found by team
    (they may be listed the other way round); ``None`` outside a second half, or without
    that game."""
    if span is None or half != 2:
        return None
    for g in schedule.games:
        if g.week == span[0] and {g.home, g.away} == {game.home, game.away}:
            return {g.home: g.home_score, g.away: g.away_score}
    return None


def _game(
    game: Game,
    week: int,
    playoff: bool,
    half: Literal[1, 2] | None,
    before: Mapping[int, float] | None,
    side: Callable[[int, float, float | None], SideFacts],
    official: Mapping[tuple[int, int], float],
) -> GameFacts:
    a, b = game.home, game.away
    now = {a: game.home_score, b: game.away_score}
    unsure = (week, a) in official
    if unsure and before is not None:
        before = {t: round(official[week, t] - now[t], 2) for t in (a, b)}
    total = None if before is None else {t: round(now[t] + before[t], 2) for t in (a, b)}
    by = now if total is None else total
    if by[b] > by[a] + TIE or (abs(by[a] - by[b]) <= TIE and b < a):
        a, b = b, a
    decided = half is None or total is not None
    winner = a if decided and abs(by[a] - by[b]) > TIE else None

    def of(team: int, other: int) -> SideFacts:
        return side(
            team,
            0.0 if before is None else before[team],
            by[other] if decided else None,
        )

    return GameFacts(
        week,
        playoff,
        of(a, b),
        of(b, a),
        winner,
        round(abs(by[a] - by[b]), 2),
        half=half,
        total_first=None if total is None else total[a],
        total_second=None if total is None else total[b],
        unsure=unsure,
    )


def _emptied(week: int, scores: Mapping[int, float], data: SeasonData) -> frozenset[int]:
    """Teams with nobody on the roster that week (a league can empty a losing team by hand):
    their zero is no score. A week without any roster says nothing."""
    rosters = data.rosters.get(week, {})
    if not any(rosters.values()):
        return frozenset()
    found = frozenset(t for t, s in scores.items() if abs(s) <= TIE and not rosters.get(t))
    return found if len(found) < len(scores) else frozenset()


def _contenders[T](by_team: Mapping[int, T], playing: set[int] | None) -> Mapping[int, T]:
    """In a playoff week only the teams with a game can win an award: the others still
    score on Sleeper, but had nothing to play for (``None``: every team counts)."""
    if playing is None:
        return by_team
    return {t: v for t, v in by_team.items() if t in playing}


def _weeks(schedule: Schedule, week: int) -> list[int]:
    return sorted({g.week for g in schedule.games if g.week <= week})


def _by_week(schedule: Schedule, data: SeasonData, week: int) -> dict[int, float]:
    games = [g for g in schedule.games if g.week == week]
    return _scores(week, games, data)


def _awards(
    games: Sequence[GameFacts],
    scores: Mapping[int, float],
    label: Mapping[int, str],
    week: int,
    data: SeasonData,
    names: Mapping[str, str],
    regret: Mapping[int, WeekRegret],
    started: Mapping[int, frozenset[str]],
) -> tuple[Award, ...]:
    out: list[Award] = []
    if not scores:  # every team that scored is out of the week's awards
        return ()

    def entries(teams: Iterable[int], **kw: object) -> tuple[AwardEntry, ...]:
        return tuple(AwardEntry(t, label[t], scores[t], **kw) for t in sorted(teams))  # type: ignore[arg-type]

    def pick(kind: Literal["high_score", "low_score"], best: float) -> None:
        out.append(Award(kind, entries(t for t, s in scores.items() if abs(s - best) <= TIE)))

    pick("high_score", max(scores.values()))
    pick("low_score", min(scores.values()))
    left = {t: r.regret for t, r in regret.items() if r.regret > 0}
    if left:
        top = max(left.values())
        out.append(
            Award(
                "left_on_bench",
                tuple(
                    AwardEntry(t, label[t], round(v, 2))
                    for t, v in sorted(left.items())
                    if abs(v - top) <= TIE
                ),
            )
        )
    # A team that is out of the week's awards (emptied) takes its game out of these two.
    decided = [
        g
        for g in games
        if g.winner is not None and g.first.team in scores and g.second.team in scores
    ]
    if decided:
        winners = {g.winner: scores[g.winner] for g in decided if g.winner is not None}
        low = min(winners.values())
        out.append(
            Award(
                "luckiest_win",
                tuple(
                    AwardEntry(
                        t,
                        label[t],
                        scores[t],
                        count=sum(1 for o, s in scores.items() if o != t and s > scores[t] + TIE),
                    )
                    for t in sorted(winners)
                    if abs(winners[t] - low) <= TIE
                ),
            )
        )
        losers = {
            (g.second.team if g.winner == g.first.team else g.first.team): 0.0 for g in decided
        }
        high = max(scores[t] for t in losers)
        out.append(
            Award(
                "toughest_loss",
                tuple(
                    AwardEntry(
                        t,
                        label[t],
                        scores[t],
                        count=sum(1 for o, s in scores.items() if o != t and s < scores[t] - TIE),
                    )
                    for t in sorted(losers)
                    if abs(scores[t] - high) <= TIE
                ),
            )
        )
    points = data.points.get(week, {})
    best: list[tuple[float, int, str]] = []
    for team, lineup in started.items():
        for p in lineup:
            best.append((points.get(p, 0.0), team, p))
    if best:
        top_points = max(b[0] for b in best)
        out.append(
            Award(
                "top_starter",
                tuple(
                    AwardEntry(
                        t,
                        label.get(t, f"Team {t}"),
                        round(v, 2),
                        player=names.get(p, UNKNOWN_PLAYER),
                        player_id=p,
                    )
                    for v, t, p in sorted(best, key=lambda b: (b[1], b[2]))
                    if abs(v - top_points) <= TIE
                ),
            )
        )
    return tuple(out)


# ---------------------------------------------------------------- head-to-head history


def _series(
    first: int,
    second: int,
    history: Sequence[HistoryGame],
    season: int,
    week: int,
    *,
    inclusive: bool,
) -> tuple[int, int, int, int]:
    """``(first wins, second wins, ties, run)`` of the two teams' regular-season
    meetings through ``week`` of ``season`` (that week itself only when ``inclusive``).
    The run is the number in a row ``first`` won (positive) or lost (negative)."""
    wins = [0, 0, 0]
    run = 0
    for g in sorted(history, key=lambda g: (g.season, g.week)):
        if {g.team_a, g.team_b} != {first, second}:
            continue
        before = (g.season, g.week) < (season, week) or (
            inclusive and (g.season, g.week) == (season, week)
        )
        if not before:
            continue
        mine = g.points_a if g.team_a == first else g.points_b
        theirs = g.points_b if g.team_a == first else g.points_a
        if abs(mine - theirs) <= EPS:
            wins[2] += 1
            run = 0
        elif mine > theirs:
            wins[0] += 1
            run = run + 1 if run > 0 else 1
        else:
            wins[1] += 1
            run = run - 1 if run < 0 else -1
    return wins[0], wins[1], wins[2], run


def with_history(facts: WeekFacts, history: Sequence[HistoryGame]) -> WeekFacts:
    """``facts`` with each game's and each next game's head-to-head record filled in from
    the league's regular-season ``history`` (this season's games included). A playoff
    game gets none (the records are regular season only), nor does a game the history
    does not hold; with no history the facts come back unchanged."""
    if not history:
        return facts
    games = tuple(
        g if g.playoff else replace(g, series=_game_series(g, history, facts)) for g in facts.games
    )
    nxt = tuple(replace(n, series=_next_series(n, history, facts)) for n in facts.next_games)
    fell = tuple(fallen(history, facts.season, facts.week))
    return replace(facts, games=games, next_games=nxt, records_fell=fell)


def _game_series(g: GameFacts, history: Sequence[HistoryGame], facts: WeekFacts) -> Series | None:
    first, second = g.first.team, g.second.team
    before = _series(first, second, history, facts.season, facts.week, inclusive=False)
    after = _series(first, second, history, facts.season, facts.week, inclusive=True)
    if sum(after[:3]) == sum(before[:3]):
        return None  # the history doesn't hold this game: its record would be wrong
    ended = -before[3] if g.winner == first and before[3] < 0 else 0
    return Series(after[0], after[1], after[2], before[3], after[3], ended)


def _next_series(n: NextGame, history: Sequence[HistoryGame], facts: WeekFacts) -> Series | None:
    now = _series(n.first, n.second, history, facts.season, facts.week, inclusive=True)
    if sum(now[:3]) == 0:
        return None
    return Series(now[0], now[1], now[2], now[3], now[3], 0)


# ---------------------------------------------------------------- the whole season


@dataclass(frozen=True, slots=True)
class StoryBook:
    """The facts of every finished week of one league's season."""

    season: int
    weeks: Mapping[int, WeekFacts] = field(default_factory=dict)
    first_week: int = 1
    """The league's first scored week: none before it can be missing."""

    @property
    def finished(self) -> list[int]:
        return sorted(self.weeks)


def _with_teams(facts: WeekFacts, teams: Mapping[str, str]) -> WeekFacts:
    """The same facts with the NFL team of each player whose picture a page shows: the
    starters and the week's top starter."""

    def side(s: SideFacts) -> SideFacts:
        starters = tuple(replace(p, nfl_team=teams.get(p.player_id or "")) for p in s.starters)
        return replace(s, starters=starters)

    return replace(
        facts,
        games=tuple(replace(g, first=side(g.first), second=side(g.second)) for g in facts.games),
        awards=tuple(
            replace(
                a,
                entries=tuple(
                    replace(e, nfl_team=teams.get(e.player_id)) if e.player_id else e
                    for e in a.entries
                ),
            )
            for a in facts.awards
        ),
    )


def story_of(
    data: SeasonData,
    schedule: Schedule,
    names: Mapping[str, str],
    team_names: Mapping[int, str],
    *,
    season: int,
    finished_through: int,
    upcoming: Mapping[int, Sequence[tuple[int, int]]] | None = None,
    knockout: Knockout | None = None,
    long_matchups: Mapping[int, tuple[int, int]] | None = None,
    by_record: bool = True,
    nfl_teams: Mapping[str, str] | None = None,
    official: Mapping[tuple[int, int], float] | None = None,
    first_week: int = 1,
) -> StoryBook:
    """Facts for every played week up to ``finished_through``. Weeks after it (a game
    still being played) are left out of the schedule too, so they cannot leak into a
    record or a ranking. ``nfl_teams`` (a player's team now) only colors his picture."""
    kept = replace(schedule, games=tuple(g for g in schedule.games if g.week <= finished_through))
    weeks = [w for w in data.weeks if w <= finished_through]
    opponents: dict[int, dict[int, int]] = defaultdict(dict)
    for g in kept.games:
        opponents[g.week][g.home] = g.away
        opponents[g.week][g.away] = g.home
    regret = lineup_regret(data, names, opponents, weeks)
    out: dict[int, WeekFacts] = {}
    for w in weeks:
        facts = week_facts(
            w,
            data,
            kept,
            names,
            team_names,
            season=season,
            regret=regret,
            upcoming=(upcoming or {}).get(w + 1, ()),
            knockout=knockout,
            long_matchups=long_matchups,
            by_record=by_record,
            official=official,
        )
        if facts is not None:
            out[w] = _with_teams(facts, nfl_teams) if nfl_teams else facts
    return StoryBook(season, out, first_week=first_week)
