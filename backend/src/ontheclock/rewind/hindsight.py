"""The best team a person could have drafted from their spot, had they known how the
season would go (#2149). Plain number work: no network, no clock but the search's own
time limit.

The draft is replayed with the person's picks changed, as the rewind does it
(:mod:`ontheclock.backtest.replay`): everyone else takes what they really took, with the
best player by average pick as a stand-in when the person already has theirs, and the
players the person really took leave the board at their real pick. So a player can only
be had at a turn that comes before someone else takes him. Kept players keep their pick,
and traded picks are whoever really made them.

The team is scored on the real season with the best lineup each week. The search goes
pick by pick, then swaps one and two players while that helps: close to the best, not
proved to be it. Every team it returns has been replayed in pick order.
"""

from __future__ import annotations

import math
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations

from ontheclock.backtest.rewind import CLEAN_SEASONS, RewindRefusedError
from ontheclock.backtest.run import ReportModel, SeasonData
from ontheclock.backtest.scoring import ranks, team_points
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.prediction.dataset import IDP_SLOTS
from ontheclock.rewind.data import WEEKS

SEARCH_S = 10.0
"""The most the search may spend on swaps; what it has by then is a real team."""
GREEDY_POOL = 12
"""Pick by pick: the best players still there, this many of each position."""
ONE_POOL = 30
TWO_POOL = 4
"""One swap and two swaps: the season's best, this many of each position."""
MAX_TEAMS = 20
MAX_ROUNDS = 30
NEVER = 1 << 30


class HindsightPlayer(ReportModel):
    player_id: str
    name: str
    position: Position | None
    nfl_team: str | None
    season_points: float


class HindsightPick(ReportModel):
    pick_no: int
    round: int
    real: HindsightPlayer
    best: HindsightPlayer
    kept: bool


class Hindsight(ReportModel):
    season: str
    teams: int
    rounds: int
    seat: int
    picks: tuple[HindsightPick, ...]
    points: float
    """The best team's season, best lineup each week."""
    real_points: float
    place: int
    """Against the others' real teams, 1 the most points."""
    real_place: int
    margin: float
    """``points`` less the best of the other teams' (below 0: still behind them)."""


def refusal(draft: CorpusDraft, seat: int) -> str | None:
    """Why there is no answer for column ``seat``, in words for the person."""
    window = CLEAN_SEASONS.get(draft.season)
    if window is None:
        seasons = " and ".join(sorted(CLEAN_SEASONS))
        return f"This works for {seasons} drafts only."
    if draft.draft_type not in (DraftType.SNAKE, DraftType.LINEAR):
        return "This works for snake and linear drafts, not auctions."
    if draft.league_kind not in (LeagueKind.REDRAFT, LeagueKind.MOCK, LeagueKind.KEEPER):
        return "This works for redraft and keeper drafts."
    if any(draft.roster_slots.get(slot) for slot in IDP_SLOTS):
        return "This doesn't work with individual defensive players yet."
    if not 2 <= draft.teams <= MAX_TEAMS or draft.rounds > MAX_ROUNDS:
        return "That draft is too big for this."
    if draft.start_week is None or draft.start_week > window[1]:
        return "This works for drafts held before the season's first games."
    numbers = [pick.pick_no for pick in draft.picks]
    if numbers != list(range(1, draft.teams * draft.rounds + 1)):
        return "That draft has picks missing."
    if len({pick.player_id for pick in draft.picks}) != len(draft.picks):
        return "That draft has a player in it twice."
    if all(pick.is_keeper for pick in draft.picks if pick.team == seat):
        return "That team made no picks in this draft."
    return None


@dataclass(frozen=True)
class _Board:
    """One draft as the search sees it."""

    picks: Sequence[CorpusPick]
    seat: int
    positions: Mapping[str, Position | None]
    order: Sequence[str]
    """Players by average pick, for stand-ins."""
    limits: Mapping[Position, int]

    @property
    def turns(self) -> list[CorpusPick]:
        """The picks the person chose (kept players are not choices)."""
        return [p for p in self.picks if p.team == self.seat and not p.is_keeper]

    @property
    def kept(self) -> list[str]:
        return [p.player_id for p in self.picks if p.team == self.seat and p.is_keeper]

    def deadlines(self) -> dict[str, int]:
        """The pick at which each drafted player leaves the board in the real draft."""
        return {p.player_id: 0 if p.is_keeper else p.pick_no for p in self.picks}

    def fits(self, mine: Sequence[str], player: str) -> bool:
        """Whether the league lets the team hold ``player`` beside ``mine``."""
        position = self.positions.get(player)
        limit = None if position is None else self.limits.get(position)
        return limit is None or sum(self.positions.get(p) is position for p in mine) < limit

    def replay(self, choose: Callable[[int, set[str]], str | None]) -> list[str] | None:
        """The person's picks when ``choose`` (turn number, players gone) makes them, or
        ``None`` if it asks for one who is gone."""
        taken = {p.player_id for p in self.picks if p.is_keeper}
        mine = self.kept
        chosen: list[str] = []
        for pick in self.picks:
            if pick.is_keeper:
                continue
            if pick.team == self.seat:
                player = choose(len(chosen), taken)
                if player is None or player in taken or not self.fits(mine, player):
                    return None
                chosen.append(player)
                mine = [*mine, player]
                taken.add(player)
                taken.add(pick.player_id)  # who they really took leaves here
            elif pick.player_id not in taken:
                taken.add(pick.player_id)
            else:
                stand_in = self._stand_in(taken, pick.position)
                if stand_in is not None:
                    taken.add(stand_in)
        return chosen

    def _stand_in(self, taken: set[str], position: Position | None) -> str | None:
        first = None
        for player in self.order:
            if player not in taken:
                if self.positions.get(player) is position:
                    return player
                first = first or player
        return first

    def in_order(self, players: Sequence[str]) -> list[str] | None:
        """``players`` given to the person's turns, the soonest gone first; ``None`` when
        they can't all be had."""
        deadlines = self.deadlines()
        ordered = sorted(players, key=lambda p: (deadlines.get(p, NEVER), p))
        for turn, player in zip(self.turns, ordered, strict=True):
            if deadlines.get(player, NEVER) < turn.pick_no:
                return None  # the cheap test, before replaying the whole draft
        return self.replay(lambda k, _taken: ordered[k])


class _Scorer:
    """A team's season with the best lineup each week."""

    def __init__(
        self,
        slots: Mapping[RosterSlot, int],
        positions: Mapping[str, Position | None],
        weeks: Sequence[Mapping[str, float]],
    ) -> None:
        self._slots = slots
        self._positions = positions
        self._weeks = weeks
        seats = [slot.eligible for slot, n in slots.items() if slot.is_starter for _ in range(n)]
        groups = Counter(seats)
        self._groups = sorted(groups.items(), key=lambda g: (len(g[0]), sorted(g[0])))
        # Best first into the narrowest open slot is exact only when any two slots'
        # positions nest or do not overlap.
        self._nested = all(a <= b or b <= a or not a & b for a in groups for b in groups)
        self._starters = len(seats)

    def __call__(self, roster: Sequence[str]) -> float:
        if not self._nested:
            return team_points(self._slots, roster, self._positions, self._weeks)
        players = [(p, self._positions.get(p)) for p in roster]
        total = 0.0
        for week in self._weeks:
            room = [n for _, n in self._groups]
            left = self._starters
            for points, position in sorted(
                ((week.get(p, 0.0), position) for p, position in players),
                key=lambda pair: pair[0],
                reverse=True,
            ):
                if points <= 0 or not left:
                    break
                for g, (eligible, _) in enumerate(self._groups):
                    if room[g] and position in eligible:
                        room[g] -= 1
                        left -= 1
                        total += points
                        break
        return total


@dataclass(frozen=True)
class _Search:
    board: _Board
    score: _Scorer
    season: Mapping[str, float]
    """Each player's points over the season, for choosing whom to try."""

    def best_of(self, players: Sequence[str], each: int) -> list[str]:
        """The first ``each`` of every position in ``players``, most points first."""
        counts: Counter[Position | None] = Counter()
        out = []
        for player in sorted(players, key=lambda p: (-self.season.get(p, 0.0), p)):
            position = self.board.positions.get(player)
            if position is not None and counts[position] < each:
                counts[position] += 1
                out.append(player)
        return out

    def value(self, chosen: Sequence[str]) -> float:
        return self.score([*self.board.kept, *chosen])

    def greedy(self) -> list[str] | None:
        everyone = sorted(self.season, key=lambda p: (-self.season[p], p))
        mine = self.board.kept
        turns = self.board.turns

        def choose(k: int, taken: set[str]) -> str | None:
            nonlocal mine
            there = [p for p in everyone if p not in taken and self.board.fits(mine, p)]
            pool = self.best_of(there, GREEDY_POOL)
            if not pool:
                return None
            # Ties (a bench pick that would never start) go to who is gone soonest, then
            # to the most points.
            gone = self.board.deadlines()
            best = max(
                pool,
                key=lambda p: (
                    round(self.score([*mine, p]), 6),
                    gone.get(p, NEVER) < (turns[k + 1].pick_no if k + 1 < len(turns) else NEVER),
                    self.season[p],
                ),
            )
            mine = [*mine, best]
            return best

        return self.board.replay(choose)

    def improve(self, chosen: list[str], until: float, clock: Callable[[], float]) -> list[str]:
        """Swap one, then two, while the team gets better and there is time."""
        first = self.board.turns[0].pick_no
        gone = self.board.deadlines()
        there = [p for p in self.season if gone.get(p, NEVER) >= first]
        pools = {1: self.best_of(there, ONE_POOL), 2: self.best_of(there, TWO_POOL)}
        value = self.value(chosen)
        size = 1
        while size <= 2 and clock() < until:
            found = self._swap(chosen, value, pools[size], size, until, clock)
            if found is None:
                size += 1
            else:
                chosen, value = found
                size = 1
        return chosen

    def _swap(
        self,
        chosen: Sequence[str],
        value: float,
        pool: Sequence[str],
        size: int,
        until: float,
        clock: Callable[[], float],
    ) -> tuple[list[str], float] | None:
        """The first change of ``size`` players that makes the team better."""
        outside = [p for p in pool if p not in chosen and p not in self.board.kept]
        for out in combinations(range(len(chosen)), size):
            if clock() >= until:
                return None
            stay = [p for i, p in enumerate(chosen) if i not in out]
            for incoming in combinations(outside, size):
                team = [*stay, *incoming]
                worth = self.value(team)
                if worth > value + 1e-6:
                    ordered = self.board.in_order(team)
                    if ordered is not None:
                        return ordered, worth
        return None


def best_team(
    draft: CorpusDraft,
    seat: int,
    data: SeasonData,
    *,
    search_s: float = SEARCH_S,
    clock: Callable[[], float] = time.monotonic,
) -> Hindsight:
    """Raises :class:`RewindRefusedError` for a draft there is no fair answer for."""
    reason = refusal(draft, seat)
    if reason is None and draft.season != data.season:
        reason = f"The server's {data.season} season data can't score a {draft.season} draft."
    if reason is None and len(data.weekly) < WEEKS:
        reason = f"This opens after the {draft.season} season's last week."
    table = data.book.table_for(draft) if reason is None else None
    if reason is None and table is None:
        reason = "There are no draft positions (ADP) from before this draft to replay it with."
    if reason is not None or table is None:
        raise RewindRefusedError(reason)

    players = data.players()
    names = {p: (one.name, one.position, one.nfl_team) for p, one in players.items()}
    for pick in draft.picks:
        names.setdefault(pick.player_id, (pick.name, pick.position, pick.nfl_team))
    positions = {p: known[1] for p, known in names.items()}
    weeks = data.actual(draft.ppr, draft.te_premium, draft.scoring_table)
    season = {p: math.fsum(week.get(p, 0.0) for week in weeks) for p in names}
    order = dict.fromkeys(
        [entry.player_id for entry in table.entries] + sorted(players, key=lambda p: p)
    )
    board = _Board(
        draft.picks,
        seat,
        positions,
        [p for p in order if p in names],
        dict(draft.position_limits or {}),
    )
    score = _Scorer(draft.roster_slots, positions, weeks)
    search = _Search(board, score, season)

    real = [pick.player_id for pick in board.turns]
    start = search.greedy()
    if start is None or search.value(start) < search.value(real):
        start = real
    chosen = search.improve(start, clock() + search_s, clock)
    return _answer(draft, seat, board, score, names, season, chosen)


def _answer(
    draft: CorpusDraft,
    seat: int,
    board: _Board,
    score: _Scorer,
    names: Mapping[str, tuple[str, Position | None, str | None]],
    season: Mapping[str, float],
    chosen: Sequence[str],
) -> Hindsight:
    def player(pid: str) -> HindsightPlayer:
        name, position, team = names[pid]
        return HindsightPlayer(
            player_id=pid,
            name=name or pid,
            position=position,
            nfl_team=team,
            season_points=round(season.get(pid, 0.0), 1),
        )

    left = iter(chosen)
    picks = tuple(
        HindsightPick(
            pick_no=pick.pick_no,
            round=pick.round,
            real=player(pick.player_id),
            best=player(pick.player_id if pick.is_keeper else next(left)),
            kept=pick.is_keeper,
        )
        for pick in draft.picks
        if pick.team == seat
    )
    rosters: dict[int, list[str]] = {}
    for pick in draft.picks:
        rosters.setdefault(pick.team, []).append(pick.player_id)
    totals = {team: score(roster) for team, roster in rosters.items()}
    points = score([*board.kept, *chosen])
    others = [value for team, value in totals.items() if team != seat]
    return Hindsight(
        season=draft.season,
        teams=draft.teams,
        rounds=draft.rounds,
        seat=seat,
        picks=picks,
        points=round(points, 1),
        real_points=round(totals[seat], 1),
        place=math.floor(ranks({**totals, seat: points})[seat]),
        real_place=math.floor(ranks(totals)[seat]),
        margin=round(points - max(others, default=0.0), 1),
    )
