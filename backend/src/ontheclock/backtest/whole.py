"""One redraft season with the whole app: our draft, then our waiver and lineup advice.

One team of a real finished league drafts with the advice (:mod:`ontheclock.backtest
.replay`), then every week makes the waiver helper's claims and starts its lineup
(:mod:`ontheclock.waivers.replay`); every other team does what it really did. The team
is compared with its real manager, and each part is switched off in turn:

* ``real``: what the manager did.
* ``full``: our draft, our waivers, our lineups.
* ``no-draft``: the manager's draft, our waivers, our lineups.
* ``no-waivers``: our draft, no moves at all, our lineups.
* ``lineups-only``: the manager's real weekly rosters, our lineups (so ``no-draft`` less
  this is our waivers against the manager's own moves).
* "no lineups" is derived in the report: ``full`` less what our lineup rule gained on the
  manager's real roster that week. Putting a manager's choices on another roster has no
  honest replay, so it is this difference.

With :class:`Variant` settings, ``full`` and ``no-draft`` are played a second time with
them (``full+variant``, ``no-draft+variant``).

Rules kept from the first measurement (each one changed the answer when broken):

* In playoff weeks every team, the manager's included, starts its best expected lineup:
  knocked-out teams stop setting theirs.
* Rivals score their real points in every arm, so all arms face the same league.
* Nothing from after a decision reaches it (:class:`~ontheclock.waivers.knowledge
  .Knowledge`).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ontheclock.backtest.replay import ReplayError as DraftReplayError
from ontheclock.backtest.replay import context_for, left_out, ranking_from
from ontheclock.backtest.replay import replay as replay_draft
from ontheclock.backtest.run import ADVICE, BacktestConfig, SeasonData, _drafter
from ontheclock.backtest.season import SeasonFormat, champion, round_robin
from ontheclock.backtest.whole_attention import behaviour
from ontheclock.inseason.seasons import LeagueSeason, TransactionStatus, TransactionType
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.live import (
    PredictionUnavailableError,
    check_predictable,
    live_max_rounds,
)
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.knowledge import Knowledge
from ontheclock.waivers.replay import (
    Claim,
    ReplayError,
    ReplayLeague,
    SeatView,
    _left_over,
    _Seat,
    _settle,
    expected_lineup,
    is_active_manager,
)
from ontheclock.waivers.reports import SeasonReports, Status
from ontheclock.waivers.stats import SeasonStats
from ontheclock.waivers.stream_replay import StreamingHelper

FULL, REAL, NO_DRAFT, NO_WAIVERS, LINEUPS_ONLY = (
    "full",
    "real",
    "no-draft",
    "no-waivers",
    "lineups-only",
)
NO_LINEUPS = "no-lineups"
VARIANT = "+variant"

SCHEDULES = 400
SHIFTS: tuple[float, ...] = tuple(float(x) for x in range(-15, 16, 3))
"""Points a week added to the seat before the odds are read, so that the report can turn
a resampled points gain into wins and playoff odds."""

STARTERS_OK = frozenset(
    {"QB", "RB", "WR", "TE", "FLEX", "K", "DEF", "BN", "IR"}
    | {"SUPER_FLEX", "WRRB_FLEX", "REC_FLEX"}
)
DRAFT_WEEKS = 13
"""ISO weeks, ending with the kickoff week, a draft's date is looked for in."""
EARLY_MOVE_DAYS = 17
"""A league that made a move this many days or more before kickoff drafted before the
saved projections."""

Week = Mapping[str, float]
"""One week of one arm: the points of each starter who scored."""


def draw(*parts: object) -> int:
    text = ":".join(map(str, parts))
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big")


def seat_of(season: LeagueSeason) -> int | None:
    """The one team of a league this backtest plays, fixed by the league's hash."""
    own = sorted(r.roster_id for r in season.rosters if r.owner_hash)
    return own[draw("seat", season.league_hash) % len(own)] if own else None


# ------------------------------------------------------------------- which leagues


def season_format(season: LeagueSeason) -> SeasonFormat | None:
    """The league's playoffs, or ``None`` when they can't be replayed: one-week rounds
    starting in week 14 to 16, ending by week 17."""
    settings = season.settings
    start = int(settings.get("playoff_week_start", 15))
    teams = int(settings.get("playoff_teams", 6))
    if start not in (14, 15, 16) or settings.get("playoff_round_type", 0):
        return None
    if not 2 <= teams <= season.teams:
        return None
    fmt = SeasonFormat(
        regular_weeks=start - 1,
        playoff_teams=teams,
        reseed=bool(settings.get("playoff_seed_type", 0)),
        median_game=bool(settings.get("league_average_match", 0)),
    )
    return fmt if fmt.weeks <= 17 else None


def why_not(season: LeagueSeason) -> str | None:
    """Why a league season can't be replayed as a whole, or ``None``: redraft snake
    leagues of 8 to 14 teams without keepers, started in week 1, with all 17 weeks."""
    if season.kind.value != "redraft" or season.best_ball:
        return "not redraft"
    if set(season.roster_positions) - STARTERS_OK:
        return "lineup slots"
    draft = season.draft
    if draft is None or draft.type != "snake":
        return "not a snake draft"
    if not 8 <= season.teams <= 14:
        return "league size"
    if any(p.is_keeper for p in draft.picks):
        return "keepers"
    total = season.teams * draft.rounds
    if len(draft.picks) != total or any(p.roster_id is None for p in draft.picks):
        return "incomplete draft"
    if sorted(p.pick_no for p in draft.picks) != list(range(1, total + 1)):
        return "pick numbers"
    if len({p.player_id for p in draft.picks}) != total:
        return "a player drafted twice"
    if season.settings.get("start_week", 1) != 1:
        return "started late"
    if not set(range(1, 18)) <= {w.week for w in season.weeks}:
        return "weeks missing"
    if not any(p != "0" for t in season.weeks[0].teams for p in t.starters):
        return "week 1 not played"
    if season_format(season) is None:
        return "playoff format"
    return None


def iso_week(day: dt.date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def draft_week(season: LeagueSeason, book: AdpBook, kickoff: dt.date) -> str | None:
    """The ISO week a league drafted in, read from its pick order: the week whose ADP
    table the first 13 rounds agree with best. ``None`` without tables to compare."""
    if season.draft is None:
        return None
    ppr = season.scoring.get("rec", 0.0)
    bucket = "ppr" if ppr >= 0.75 else "half" if ppr >= 0.25 else "std"
    weeks = [iso_week(kickoff - dt.timedelta(weeks=n)) for n in range(DRAFT_WEEKS - 1, -1, -1)]
    order = [p.player_id for p in sorted(season.draft.picks, key=lambda p: p.pick_no)]
    order = order[: season.teams * 13]
    seen: list[str] = []
    fits: list[float] = []
    taken_at = np.log(np.arange(1, len(order) + 1) + 6.0)
    for week in weeks:
        table = book.tables.get(f"{season.season}/{bucket}@{week}")
        if table is None:
            continue
        adp = {e.player_id: e.adp for e in table.entries}
        values = np.array([adp.get(p, np.nan) for p in order])
        gaps = np.abs(np.log(values + 6.0) - taken_at)
        seen.append(week)
        fits.append(-float(np.where(np.isnan(gaps), 1.2, np.minimum(gaps, 1.2)).sum()))
    return seen[int(np.argmax(fits))] if seen else None


def drafted_late(season: LeagueSeason, book: AdpBook, kickoff: dt.date) -> bool:
    """Whether the league drafted when the saved preseason projections were current:
    its draft reads as the kickoff week, and no move came long before kickoff."""
    if draft_week(season, book, kickoff) != iso_week(kickoff):
        return False
    early = kickoff - dt.timedelta(days=EARLY_MOVE_DAYS)
    cut = int(dt.datetime.combine(early, dt.time(), dt.UTC).timestamp() // 60)
    moves = [m.created_min for w in season.weeks for m in w.transactions if m.created_min]
    return not moves or min(moves) >= cut


# ------------------------------------------------------------------- the draft


def corpus_draft(season: LeagueSeason, data: SeasonData, start_week: str) -> CorpusDraft | str:
    """The league's draft as the draft replay reads it, or why it can't be. Board columns
    are the first round's pick order; a third-round reversal is tried when a plain snake
    doesn't explain the picks."""
    if season.draft is None:  # why_not() refuses this
        return "no draft"
    picks = sorted(season.draft.picks, key=lambda p: p.pick_no)
    slot = {p.roster_id: p.pick_no for p in picks[: season.teams]}
    if len(slot) != season.teams:
        return "traded picks"
    players = data.players()
    rows = []
    for p in picks:
        ref = players.get(p.player_id)
        rows.append(
            {
                "pick_no": p.pick_no,
                "round": p.round,
                "team": slot[p.roster_id],
                "player_id": p.player_id,
                "name": ref.name if ref else p.player_id,
                "position": ref.position if ref else None,
                "nfl_team": ref.nfl_team if ref else None,
            }
        )
    owned = {r.roster_id for r in season.rosters if r.owner_hash}
    scoring = season.scoring
    base: dict[str, Any] = {
        "platform": "sleeper",
        "draft_hash": season.league_hash,
        "league_hash": season.league_hash,
        "season": season.season,
        "start_week": start_week,
        "draft_type": "snake",
        "league_kind": "redraft",
        "teams": season.teams,
        "rounds": season.draft.rounds,
        "ppr": scoring.get("rec", 0.0),
        "te_premium": scoring.get("bonus_rec_te", 0.0),
        "scoring_table": scoring,
        "roster_slots": {
            s: season.roster_positions.count(s) for s in season.roster_positions if s != "IR"
        },
        "team_managers": {slot[r]: ("x" if r in owned else None) for r in slot},
        "picks": rows,
    }
    why: str | None = None
    for reversal in (0, 3):
        draft = CorpusDraft.model_validate(base | {"reversal_round": reversal})
        why = left_out(draft)
        if why != "traded picks":
            break
    return why or draft


def draft_rosters(
    season: LeagueSeason, seat: int, data: SeasonData, config: BacktestConfig
) -> dict[int, list[str]] | str:
    """Every team's roster after the draft with the advice picking for ``seat`` (keyed
    by the league's roster ids), or why the draft can't be replayed."""
    if season.draft is None:
        return "no draft"
    start = config.weeks[1] if config.weeks else None
    if start is None:
        raise ValueError("the draft replay needs the week the drafts were held in")
    draft = corpus_draft(season, data, start)
    if isinstance(draft, str):
        return draft
    try:
        check_predictable(
            context_for(draft),
            max_rounds=live_max_rounds(data.max_rounds),
            team_range=data.team_range,
        )
    except PredictionUnavailableError:
        return "no odds for this board"
    table = data.book.table_for(draft)
    if table is None:
        return "no ADP table"
    picks = sorted(season.draft.picks, key=lambda p: p.pick_no)
    columns = {p.roster_id: p.pick_no for p in picks[: season.teams]}
    players = data.players()
    ranking = ranking_from(
        [e.player_id for e in table.entries],
        players,
        [
            b.player_id.removeprefix("sleeper:")
            for b in data.baselines(draft.ppr, draft.te_premium, draft.scoring_table)
        ],
    )
    drafter, _ = _drafter(ADVICE, draft, columns[seat], data, config, ranking, table)
    try:
        out = replay_draft(draft, columns[seat], drafter, players=players, ranking=ranking)
    except DraftReplayError:
        return "draft replay failed"
    ids = {column: roster for roster, column in columns.items() if roster is not None}
    return {ids[column]: list(players_) for column, players_ in out.rosters.items()}


# ------------------------------------------------------------------- the season


@dataclass(frozen=True)
class Variant:
    """Settings the ``+variant`` arms play with; unset ones stay as the app has them."""

    waiver_floor: float | None = None
    max_moves: int | None = None
    week_points: Mapping[int, Mapping[str, float]] | None = None
    """Week -> player -> this week's full-PPR points, standing in for the estimate's
    number for that one week (a player not listed keeps the estimate)."""

    def __bool__(self) -> bool:
        return (self.waiver_floor, self.max_moves, self.week_points) != (None, None, None)

    def helper(self) -> Helper:
        base = Helper()
        if self.waiver_floor is not None:
            base = replace(base, min_gain=self.waiver_floor)
        if self.max_moves is not None:
            base = replace(base, max_moves=self.max_moves)
        return base


@dataclass(frozen=True)
class CachedKnowledge(Knowledge):
    """:class:`Knowledge` that works out each expected number once (a season's replays
    ask for the same ones many thousands of times)."""

    _numbers: dict[tuple[object, ...], Any] = field(default_factory=dict, repr=False, compare=False)

    def __post_init__(self) -> None:
        super().__post_init__()
        object.__setattr__(self, "_numbers", {})  # replace() must not share them

    def before_sunday(self) -> Knowledge:
        if (late := self._numbers.get(("late",))) is None:
            late = self._numbers[("late",)] = super().before_sunday()
        return late

    def expected(self, player_id: str, week: int) -> float:
        key = (player_id, week)
        if (value := self._numbers.get(key)) is None:
            value = self._numbers[key] = self._expected(player_id, week)
        return value

    def _expected(self, player_id: str, week: int) -> float:
        return super().expected(player_id, week)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        key = (player_id, week, now)
        if (value := self._numbers.get(key)) is None:
            value = self._numbers[key] = super().outlook(player_id, week, now)
        return value


@dataclass(frozen=True)
class WeekPointsKnowledge(CachedKnowledge):
    """This week's expected points from a given full-PPR number per player, moved into
    the league's scoring by the ratio of the estimate's points per game in the two."""

    given: Mapping[int, Mapping[str, float]] = field(default_factory=dict)
    ppr: Knowledge | None = None
    """The same estimate in full PPR."""

    def _expected(self, player_id: str, week: int) -> float:
        value = super()._expected(player_id, week)
        number = self.given.get(week, {}).get(player_id)
        if value <= 0 or number is None or self.ppr is None:
            return value
        here, full = self.per_game(player_id, week), self.ppr.per_game(player_id, week)
        scale = min(2.0, max(0.5, here / full)) if full >= 1 else 1.0
        return self.plays(player_id, week) * scale * number


@dataclass
class Season:
    """Plays one league's season for one seat."""

    league: ReplayLeague
    seat: int
    reports: SeasonReports
    knowledge: Knowledge

    def cap(self, roster: set[str], week: int) -> int:
        """Active spots plus the IR spots its players on reserve can fill."""
        season = self.league.season
        # Sleeper counts IR spots in the settings, not among the roster positions.
        spots = max(
            season.roster_positions.count("IR"), int(season.settings.get("reserve_slots", 0))
        )
        reserved = 0
        if week >= 1:
            reserved = sum(self.reports.roster(p, week) is Status.RESERVE for p in roster)
        return self.league.roster_cap + min(spots, reserved)

    def play(
        self,
        initial: Sequence[str],
        helper: StreamingHelper | None,
        stand_ins: Mapping[str, str] | None = None,
        knowledge: Knowledge | None = None,
    ) -> list[Week]:
        """The seat's points per starter each week, from ``initial``, with ``helper``
        making its moves (``None``: no moves). ``stand_ins``: a player a rival got in
        place of one the seat drafted -> the player he replaces; taken while that one
        is."""
        lg = self.league
        knowledge = knowledge or self.knowledge
        late = knowledge.before_sunday()
        state = _Seat(set(initial), lg.season.faab_budget)
        pool = frozenset(lg.stats.positions)
        weeks: list[Week] = []
        for week in lg.weeks:
            taken = frozenset().union(*(lg.held_before(t, week) for t in lg.teams))
            if stand_ins:
                taken = taken | {new for new, old in stand_ins.items() if old in taken}
            free = pool - taken - state.roster
            self._trim(week, state, free, knowledge, week - 1)
            if helper is not None:
                self._moves(helper, week, state, taken, free, knowledge, late)
            points = lg.stats.week_points(week)
            lineup = expected_lineup(lg.seats, sorted(state.roster), late, week)
            weeks.append({p: points[p] for p in lineup if points.get(p)})
        return weeks

    def lineup(self, roster: Sequence[str], week: int) -> Week:
        """What our lineup rule scores with ``roster`` in ``week``."""
        points = self.league.stats.week_points(week)
        lineup = expected_lineup(
            self.league.seats, sorted(roster), self.knowledge.before_sunday(), week
        )
        return {p: points[p] for p in lineup if points.get(p)}

    def _view(
        self,
        week: int,
        state: _Seat,
        free: frozenset[str],
        knowledge: Knowledge,
        cap: int,
    ) -> SeatView:
        lg = self.league
        return SeatView(
            week, tuple(w for w in lg.weeks if w >= week), frozenset(state.roster), free,
            None if state.budget is None else state.budget - state.spent, cap,
            lg.seats, lg.stats.positions, knowledge, lg.season.faab_budget,
        )  # fmt: skip

    def _trim(
        self,
        week: int,
        state: _Seat,
        free: frozenset[str],
        knowledge: Knowledge,
        read: int,
    ) -> None:
        """Drop down to the roster limit (a player came off reserve)."""
        while len(state.roster) > self.cap(state.roster, read):
            view = self._view(week, state, free, knowledge, self.cap(state.roster, read))
            drop = Helper().cheapest_drop(view, state.roster)
            if drop is None:
                return
            state.roster.discard(drop)

    def _moves(
        self,
        helper: StreamingHelper,
        week: int,
        state: _Seat,
        taken: frozenset[str],
        free: frozenset[str],
        knowledge: Knowledge,
        late: Knowledge,
    ) -> None:
        lg = self.league
        cap = self.cap(state.roster, week - 1)
        league = replace(lg, roster_cap=cap)
        for claim in helper.claims(self._view(week, state, free, knowledge, cap)):
            _settle(league, self.seat, week, claim, state, free)
        left = _left_over(lg, self.reports, week, taken | state.roster)
        self._trim(week, state, left, late, week)
        league = replace(lg, roster_cap=self.cap(state.roster, week))
        view = self._view(week, state, left, late, league.roster_cap)
        for claim in helper.claims(view):
            _settle(league, self.seat, week, _free(claim), state, left)


def _free(claim: Claim) -> Claim:
    return replace(claim, bid=0)


def stand_ins(
    drafted: Mapping[int, Sequence[str]],
    league: ReplayLeague,
    seat: int,
) -> dict[str, str]:
    """For each rival the replayed draft gave another player than he really got: the new
    player -> the one he replaces (same position first)."""
    positions = league.stats.positions
    out: dict[str, str] = {}
    for team, players in sorted(drafted.items()):
        if team == seat:
            continue
        real = league.initial.get(team, frozenset())
        lost = sorted(p for p in real if p not in players)
        for new in (p for p in players if p not in real):
            old = next(
                (q for q in lost if positions.get(q) == positions.get(new)),
                lost[0] if lost else None,
            )
            if old is not None:
                out[new] = old
                lost.remove(old)
    return out


def play_arms(
    season: Season,
    drafted: Mapping[int, Sequence[str]],
    lines: Mapping[int, Any],
    variant: Variant,
    variant_knowledge: Knowledge | None = None,
) -> dict[str, list[Week]]:
    """Every arm's points per starter and week."""
    lg, seat = season.league, season.seat
    ours = drafted[seat]
    theirs = sorted(lg.initial[seat])
    swaps = stand_ins(drafted, lg, seat)
    helper = StreamingHelper(lines)
    real: list[Week] = []
    rostered: list[Week] = []
    for week in lg.weeks:
        team = lg.team_week(seat, week)
        points = lg.stats.week_points(week)
        starters = team.starters if team else ()
        real.append({p: points[p] for p in starters if p != "0" and points.get(p)})
        rostered.append(season.lineup(team.players if team else (), week))
    arms = {
        REAL: real,
        LINEUPS_ONLY: rostered,
        FULL: season.play(ours, helper, swaps),
        NO_DRAFT: season.play(theirs, helper),
        NO_WAIVERS: season.play(ours, None, swaps),
    }
    if variant:
        other = StreamingHelper(lines, base=variant.helper())
        arms[FULL + VARIANT] = season.play(ours, other, swaps, variant_knowledge)
        arms[NO_DRAFT + VARIANT] = season.play(theirs, other, knowledge=variant_knowledge)
    return arms


# ------------------------------------------------------------------- the league's odds


def odds(
    points: NDArray[np.float64],
    seat: int,
    fmt: SeasonFormat,
    schedules: NDArray[np.int64],
) -> tuple[float, float, float]:
    """The seat's wins, playoff share and title share over ``schedules`` (schedules x
    weeks x teams, from :func:`~ontheclock.backtest.season.round_robin`); ``points`` is
    teams x weeks. Ties on wins go to points scored."""
    regular = fmt.regular_weeks
    teams = len(points)
    weekly = points[:, :regular].T
    opponent = schedules[:, :regular]
    theirs = weekly[np.arange(regular)[None, :, None], np.maximum(opponent, 0)]
    wins = np.where(opponent >= 0, (weekly > theirs) + 0.5 * (weekly == theirs), 0.0).sum(1)
    if fmt.median_game:
        median = np.median(weekly, 1)[:, None]
        wins = wins + ((weekly > median) + 0.5 * (weekly == median)).sum(0)
    key = wins * 1e7 + points[:, :regular].sum(1) * 10 - np.arange(teams) * 1e-3
    order = np.argsort(-key, 1)
    titles: dict[tuple[int, ...], bool] = {}
    made = won = 0
    for row in order:
        top = tuple(int(t) for t in row[: fmt.playoff_teams])
        if seat in top:
            made += 1
            if top not in titles:
                titles[top] = champion(points, [int(t) for t in row], fmt) == seat
            won += titles[top]
    return float(wins[:, seat].mean()), made / len(schedules), won / len(schedules)


def rival_points(
    league: ReplayLeague, reports_knowledge: Knowledge, fmt: SeasonFormat
) -> NDArray[np.float64]:
    """Teams x weeks: each team's real starters' points; in playoff weeks its best
    expected lineup."""
    late = reports_knowledge.before_sunday()
    out = np.zeros((len(league.teams), len(league.weeks)))
    for i, team in enumerate(league.teams):
        for j, week in enumerate(league.weeks):
            row = league.team_week(team, week)
            if row is None:
                continue
            points = league.stats.week_points(week)
            players: Sequence[str] = row.starters
            if week > fmt.regular_weeks:
                players = expected_lineup(league.seats, sorted(row.players), late, week)
            out[i, j] = math.fsum(points.get(p, 0.0) for p in players)
    return out


def league_result(
    season: LeagueSeason,
    stats: SeasonStats,
    knowledge: Knowledge,
    reports: SeasonReports,
    lines: Mapping[int, Any],
    seat: int,
    drafted: Mapping[int, Sequence[str]],
    variant: Variant = Variant(),
    variant_knowledge: Knowledge | None = None,
    *,
    fmt: SeasonFormat | None = None,
    leg_offset: int = 1,
    schedules: int = SCHEDULES,
) -> dict[str, Any] | str:
    """Everything the report needs about one league (plain JSON values), or why it was
    left out."""
    fmt = fmt or season_format(season)
    if fmt is None:
        return "playoff format"
    try:
        lg = ReplayLeague.build(season, stats, leg_offset=leg_offset)
    except ReplayError:
        return "season can't be replayed"
    weeks = tuple(range(1, fmt.weeks + 1))
    if lg.weeks[0] != 1 or stats.weeks < fmt.weeks:
        return "weeks missing"
    lg = replace(lg, weeks=weeks)
    if seat not in lg.initial or lg.team_week(seat, 1) is None:
        return "no team"
    if not is_complete(drafted, lg):
        return "draft doesn't match the rosters"
    arms = play_arms(
        Season(lg, seat, reports, knowledge), drafted, lines, variant, variant_knowledge
    )
    points = rival_points(lg, knowledge, fmt)
    index = lg.teams.index(seat)
    rng = np.random.default_rng(int(season.league_hash[:12], 16))
    plan = np.array([round_robin(len(lg.teams), fmt.weeks, rng) for _ in range(schedules)])
    table: dict[str, list[tuple[float, float, float]]] = {}
    for name in (*arms, NO_LINEUPS):
        mine = seat_points(arms, name, fmt.regular_weeks)
        row = points.copy()
        shifted = []
        for shift in SHIFTS:
            row[index] = mine + shift
            shifted.append(odds(row, index, fmt, plan))
        table[name] = shifted
    positions = stats.positions
    players = {p for arm in arms.values() for week in arm for p in week}
    trade = any(
        t.type is TransactionType.TRADE
        and t.status is TransactionStatus.COMPLETE
        and seat in t.roster_ids
        for w in season.weeks
        for t in w.transactions
    )
    return {
        "league": season.league_hash,
        "active": is_active_manager(lg, seat),
        "signals": behaviour(season, seat, reports, positions, fmt.regular_weeks),
        "traded": trade,
        "regular": fmt.regular_weeks,
        "arms": {name: [dict(week) for week in arm] for name, arm in arms.items()},
        "positions": {p: positions[p].value for p in players if p in positions},
        "odds": table,
    }


def is_complete(drafted: Mapping[int, Sequence[str]], league: ReplayLeague) -> bool:
    return set(league.teams) <= set(drafted)


def seat_points(arms: Mapping[str, Sequence[Week]], name: str, regular: int) -> NDArray[np.float64]:
    """The seat's points per week in arm ``name``. ``no-lineups``: ``full`` with the
    manager's lineup losses; in the playoffs every arm, ``real`` too, uses our rule."""

    def totals(arm: str) -> NDArray[np.float64]:
        return np.array([math.fsum(week.values()) for week in arms[arm]])

    if name == NO_LINEUPS:
        out = totals(FULL)
        out[:regular] += (totals(REAL) - totals(LINEUPS_ONLY))[:regular]
        return out
    out = totals(name)
    if name == REAL:
        out[regular:] = totals(LINEUPS_ONLY)[regular:]
    return out
