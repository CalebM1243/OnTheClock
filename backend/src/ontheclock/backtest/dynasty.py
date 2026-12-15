"""Replay real dynasty drafts (rookie drafts and startups) and score them on what the
players really did in the seasons after.

The same idea as the snake replay (:mod:`ontheclock.backtest.replay`): one seat drafts by
a strategy, every other team picks what it really picked, and the seat's real manager's
players leave the board at the pick he took them. What changes is what a draft is worth.
A dynasty team keeps its players for years, so a draft is scored over several seasons:

* **startup** (every player on the board): each season from the draft's on, the
  roster's best starting lineup on that season's total points. Only the drafted roster
  plays: no later rookie drafts, trades or waiver moves, for any team.
* **rookie draft** (that year's rookies only): a team's other players are not in the
  corpus, so its rookies are scored on their own: each season, every drafted rookie's
  points over his position's bar (the points of the best player in the whole league
  past the league's starters at that position that season), 0 when under it. Kickers
  and defenses are not scored. A rookie who never starts adds nothing; one who becomes a starter
  adds what he scores over a free one.

Seasons are real totals (``stats-<season>.json``), unscaled: a season still being played
counts the weeks played so far.

**Fairness** (see docs/BACKTEST.md, "Dynasty"):

1. Only seasons the draft could not see are scored, and nothing the strategy uses was
   fitted on them: the dynasty model of a draft in season Y (age curves, rookie map)
   must be fitted up to Y - 1 (:func:`ontheclock.dynasty.rank.rank_options` refuses
   anything else).
2. This season's points for a startup come from the market (the ADP order read against
   last season's points at each place, :func:`~ontheclock.dynasty.rank.market_points`):
   saved projections before 2025 know the season they project.
3. Every ADP a draft uses (the market strategy, the stand-ins, rookie ADP, the market
   points) is built from dynasty drafts of the same kind held in **earlier weeks**
   (:class:`~ontheclock.prediction.dataset.AdpBook`); a draft without one is left out.
4. Tune, test and sealed drafts as everywhere else (:mod:`ontheclock.sealed`).
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

import numpy as np

from ontheclock.backtest.replay import (
    MAX_ROUNDS,
    MAX_TEAMS,
    Drafter,
    Ranking,
    Replay,
    ReplayError,
    TakenPlayerError,
    context_for,
    manager_id,
    player_key,
    ranking_from,
    replay,
)
from ontheclock.backtest.scoring import team_points
from ontheclock.backtest.strategies import AdpDrafter, AdviceDrafter
from ontheclock.domain.enums import DraftType, Position, RosterSlot
from ontheclock.domain.models import DraftContext, PlayerRef, TradedPick
from ontheclock.dynasty.aging import PlayerSeason, age_on
from ontheclock.dynasty.drafts import VETERANS_ONLY, DraftKind, classify
from ontheclock.dynasty.live import dynasty_baselines
from ontheclock.dynasty.rank import Candidate, DynastyModel, market_points, rank_options
from ontheclock.engine import DraftEngine
from ontheclock.prediction.adp import AdpTable
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import IDP_SLOTS, AdpBook
from ontheclock.sealed import in_tune_part, is_sealed
from ontheclock.valuation.value import Baseline

VALUE = "value"
"""The dynasty value ranking (:func:`ontheclock.dynasty.rank.rank_options`)."""
MARKET = "market"
"""Take the best player by ADP (earlier weeks of the same kind of draft)."""
ACTUAL = "actual"
"""What the seat's manager really took."""
ADVICE = "advice"
"""Startups: the live room's advice (team-aware, :func:`advise_draft`) on each player's
season equivalent (:func:`~ontheclock.dynasty.live.dynasty_baselines`), as the live
room ranks a startup once its dynasty value is switched on."""
ADVICE_SURE = "advice-sure"
"""As :data:`ADVICE` with the age curves' spread left out (later seasons taken as sure)."""
SEASON = "season"
"""Startups: the same advice on this season's market points alone (no later seasons):
what the live room advises a startup today."""
ADVICE_STRATEGIES = (ADVICE, ADVICE_SURE, SEASON)
COMPARED = (
    (VALUE, ACTUAL),
    (MARKET, ACTUAL),
    (VALUE, MARKET),
    *((name, ACTUAL) for name in ADVICE_STRATEGIES),
    *((name, MARKET) for name in ADVICE_STRATEGIES),
    (ADVICE, SEASON),
    (ADVICE_SURE, SEASON),
    (ADVICE, ADVICE_SURE),
)
"""The pairs :func:`summary` compares (strategy, versus), when both were replayed."""
RANKED = (VALUE, MARKET, ACTUAL)
"""The strategies for every kind of draft (the advice ones replay startups only)."""
STRATEGIES = (*RANKED, *ADVICE_STRATEGIES)

KINDS = (DraftKind.ROOKIE, DraftKind.STARTUP)
OFFENSE = frozenset({Position.QB, Position.RB, Position.WR, Position.TE})
POSITION_NAMES = frozenset(position.value for position in Position)
BOARD = OFFENSE | {Position.K, Position.DEF}
"""Positions a replayed (non-IDP) league drafts."""
SUPERFLEX_QB = 1
"""A superflex slot counts as one more QB per team when a rookie bar is set."""
MAX_SEATS = 4
MAX_BOOTSTRAP = 20_000

Points = Mapping[str, float]
"""Player id -> one season's points in the league's scoring."""


def dynasty_left_out(
    draft: CorpusDraft,
    rookies: Mapping[str, int],
    kind: DraftKind,
    seasons: tuple[int, int],
) -> str | None:
    """Why ``draft`` can't be replayed as a ``kind`` draft of ``seasons`` (first, last),
    or ``None`` if it can."""
    if draft.is_mock:
        return "mock draft"
    if draft.draft_type not in (DraftType.SNAKE, DraftType.LINEAR):
        return "not a snake or linear draft"
    found = classify(draft, rookies)
    if found is not kind:
        return f"{found} draft" if found is not DraftKind.NOT_DYNASTY else "not dynasty"
    if kind is DraftKind.STARTUP and draft.platform_player_type == VETERANS_ONLY:
        return "veterans-only startup"
    if not seasons[0] <= int(draft.season) <= seasons[1]:
        return "outside the seasons asked for"
    if draft.start_week is None:
        return "start week unknown"
    if not 2 <= draft.teams <= MAX_TEAMS or draft.rounds > MAX_ROUNDS:
        return "board too large"
    if has_idp(draft):
        return "defensive-player slots"
    return _board_left_out(draft)


def has_idp(draft: CorpusDraft) -> bool:
    """Whether the league starts defensive players (its drafts are left out of both the
    replay and the ADP: their boards mix in players other leagues never take)."""
    label = (draft.scoring_type or "").lower()
    return any(draft.roster_slots.get(slot) for slot in IDP_SLOTS) or "idp" in label


def _board_left_out(draft: CorpusDraft) -> str | None:
    if any(pick.is_keeper for pick in draft.picks):
        return "kept players"
    if [pick.pick_no for pick in draft.picks] != list(range(1, draft.total_picks + 1)):
        return "incomplete board"
    if len({pick.player_id for pick in draft.picks}) != len(draft.picks):
        return "a player taken twice"
    return None


def dynasty_context(draft: CorpusDraft) -> DraftContext:
    """The draft as the live code sees it, with its traded picks (dynasty rookie picks
    change hands all the time; :func:`context_for` assumes none were)."""
    context = context_for(draft)
    traded = []
    for pick in draft.picks:
        position = context.position_of(pick.pick_no)
        if pick.team != position.slot:
            traded.append(
                TradedPick(
                    round=position.round,
                    original_manager_id=manager_id(position.slot),
                    owner_manager_id=manager_id(pick.team),
                )
            )
    return context.model_copy(update={"traded_picks": tuple(traded)}) if traded else context


@dataclass(frozen=True)
class ListDrafter:
    """Takes the first player of ``order`` still on the board; past its end, the best
    by ``fallback`` (ADP)."""

    order: tuple[str, ...]
    fallback: Ranking
    players: Mapping[str, PlayerRef]

    def choose(
        self, engine: DraftEngine, manager: str, gone: frozenset[str] = frozenset()
    ) -> PlayerRef:
        taken = {key.removeprefix("sleeper:") for key in engine.taken_player_keys()} | gone
        for player_id in self.order:
            if player_id not in taken and player_id in self.players:
                return self.players[player_id]
        best = self.fallback.best(taken, allow=self.players.__contains__)
        if best is None:
            raise ReplayError("nobody is left on the board")
        return self.players[best]


def starters_by_position(slots: Mapping[RosterSlot, int], teams: int) -> dict[str, int]:
    """Position -> league-wide starters at it (dedicated slots; a superflex slot as one
    more QB; other flex slots are left to the bar's slack)."""
    out: dict[str, int] = {}
    for position in OFFENSE:
        slot = RosterSlot(position.value)
        out[position.value] = teams * slots.get(slot, 0)
    out[Position.QB.value] += teams * SUPERFLEX_QB * slots.get(RosterSlot.SUPER_FLEX, 0)
    return out


def season_bars(
    points: Points, positions: Mapping[str, Position | None], starters: Mapping[str, int]
) -> dict[str, float]:
    """Each position's bar in one season: the points of the best player past the
    league's starters at it (0 if there are not that many)."""
    by_position: dict[str, list[float]] = {}
    for player_id, value in points.items():
        position = positions.get(player_id)
        if position is not None:
            by_position.setdefault(position.value, []).append(value)
    bars: dict[str, float] = {}
    for name, count in starters.items():
        ranked = sorted(by_position.get(name, ()), reverse=True)
        bars[name] = ranked[count] if 0 <= count < len(ranked) else 0.0
    return bars


def league_positions(
    season: Mapping[str, PlayerSeason], board: Mapping[str, Position | None]
) -> dict[str, Position | None]:
    """Every player of a season's stats by position (the board's players added), so a
    bar is set against the whole league, not one draft's board."""
    out: dict[str, Position | None] = {}
    for player_id, played in season.items():
        if played.position in POSITION_NAMES:
            out[player_id] = Position(played.position)
    for player_id, position in board.items():
        out.setdefault(player_id, position)
    return out


def ladder_bars(
    last_season: Mapping[str, PlayerSeason], starters: Mapping[str, int]
) -> dict[str, float]:
    """The value strategy's bars: last season's points of the best player past the
    league's starters at each position (what :func:`market_points` reads its points
    off, so a thin rookie class can't drag a bar down to 0)."""
    by_position: dict[str, list[float]] = {}
    for played in last_season.values():
        by_position.setdefault(played.position, []).append(played.points)
    bars: dict[str, float] = {}
    for name, count in starters.items():
        ranked = sorted(by_position.get(name, ()), reverse=True)
        bars[name] = ranked[count] if 0 <= count < len(ranked) else 0.0
    return bars


def rookie_points(
    roster: Iterable[str],
    positions: Mapping[str, Position | None],
    points: Points,
    bars: Mapping[str, float],
) -> float:
    """A rookie class's points over the bar in one season (0 for a rookie under it).
    Only offensive players count: a kicker or defense taken in a rookie draft has no
    bar here and scores nothing, for every strategy alike."""
    total = 0.0
    for player_id in roster:
        position = positions.get(player_id)
        if position not in OFFENSE:
            continue
        total += max(0.0, points.get(player_id, 0.0) - bars.get(position.value, 0.0))
    return total


@dataclass(frozen=True)
class DynastyConfig:
    kind: DraftKind = DraftKind.ROOKIE
    seasons: tuple[int, int] = (2021, 2024)
    """First and last season of the drafts replayed."""
    last_scored: int = 2026
    """The last season of points (scored seasons run from the draft's to this one)."""
    strategies: tuple[str, ...] = RANKED
    seats_per_draft: int = 2
    max_drafts: int | None = None
    part: str | None = None
    open_seal: bool = False
    seed: int = 2025
    bootstrap: int = 2_000

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError("kind must be rookie or startup")
        if self.seasons[0] > self.seasons[1] or self.seasons[1] > self.last_scored:
            raise ValueError("seasons must be in order and scored at least once")
        if not self.strategies or set(self.strategies) - set(STRATEGIES):
            raise ValueError(f"strategies must come from {', '.join(STRATEGIES)}")
        if len(set(self.strategies)) != len(self.strategies):
            raise ValueError("a strategy is listed twice")
        if self.kind is not DraftKind.STARTUP and set(self.strategies) & set(ADVICE_STRATEGIES):
            raise ValueError("the advice strategies replay startups only")
        if self.part not in (None, "tune", "test"):
            raise ValueError("part must be tune or test")
        if self.open_seal and self.part is not None:
            raise ValueError("the sealed drafts are in neither part: open the seal without one")
        if not 1 <= self.seats_per_draft <= MAX_SEATS:
            raise ValueError(f"seats_per_draft must be in 1..{MAX_SEATS}")
        if self.max_drafts is not None and self.max_drafts < 1:
            raise ValueError("max_drafts must be >= 1")
        if not 0 <= self.bootstrap <= MAX_BOOTSTRAP:
            raise ValueError(f"bootstrap must be in 0..{MAX_BOOTSTRAP}")


@dataclass
class DynastyData:
    """What every replay needs, all of it known before the drafts it serves."""

    books: Mapping[DraftKind, AdpBook]
    """Dynasty ADP by kind of draft, week by week (:class:`AdpBook`)."""
    seasons: Mapping[int, Mapping[str, PlayerSeason]]
    """Season -> player id -> real season (PPR points, for the market points)."""
    points: Callable[[int, float, float], Points]
    """(season, ppr, te premium) -> real points per player in that scoring."""
    births: Mapping[str, date]
    rookies: Mapping[str, int]
    """Player id -> rookie season."""
    models: Mapping[int, DynastyModel]
    """Draft season -> the dynasty model fitted up to the season before."""
    positions: Mapping[str, Position] = field(default_factory=dict)
    """Player id -> position from Sleeper's player list (for stand-ins off the ADP)."""


@dataclass(frozen=True)
class SeatOutcome:
    draft_hash: str
    season: int
    teams: int
    seat: int
    strategy: str
    seasons: tuple[float, ...]
    """Points each scored season, the draft's first."""
    players: tuple[str, ...]


@dataclass
class DynastyReport:
    config: DynastyConfig
    drafts_seen: int = 0
    drafts_used: int = 0
    left_out: Counter[str] = field(default_factory=Counter)
    seats: list[SeatOutcome] = field(default_factory=list)

    def gains(
        self, strategy: str, versus: str, years: int, *, season: int | None = None
    ) -> tuple[list[float], list[str]]:
        """Per seat, ``strategy``'s points minus ``versus``'s over the first ``years``
        scored seasons (seats with fewer seasons are left out), and each seat's draft.
        ``season``: only drafts of that season."""
        mine = {(s.draft_hash, s.seat): s for s in self.seats if s.strategy == strategy}
        gains: list[float] = []
        drafts: list[str] = []
        for seat in self.seats:
            if seat.strategy != versus or len(seat.seasons) < years:
                continue
            if season is not None and seat.season != season:
                continue
            other = mine.get((seat.draft_hash, seat.seat))
            if other is None:
                continue
            gains.append(sum(other.seasons[:years]) - sum(seat.seasons[:years]))
            drafts.append(seat.draft_hash)
        return gains, drafts


def interval(
    gains: Sequence[float], clusters: Sequence[str], *, samples: int, seed: int
) -> tuple[float, float, float] | None:
    """Mean gain and its 95% interval, resampling whole drafts (the seats of one draft
    share its other teams). ``None`` without gains."""
    if not gains:
        return None
    mean = float(np.mean(gains))
    groups: dict[str, list[float]] = {}
    for gain, cluster in zip(gains, clusters, strict=True):
        groups.setdefault(cluster, []).append(gain)
    if samples == 0 or len(groups) < 2:
        return mean, mean, mean
    sums = np.array([sum(v) for v in groups.values()])
    counts = np.array([len(v) for v in groups.values()])
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(sums), size=(samples, len(sums)))
    means = sums[picks].sum(axis=1) / counts[picks].sum(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return mean, float(low), float(high)


def _seed(seed: int, text: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{seed}:{text}".encode()).digest()[:8], "big")


def usable_drafts(
    drafts: Iterable[CorpusDraft], data: DynastyData, config: DynastyConfig, report: DynastyReport
) -> list[CorpusDraft]:
    """The drafts to replay, in a fixed random order; counts the rest in ``report``."""
    usable: list[CorpusDraft] = []
    book = data.books[config.kind]
    for draft in drafts:
        report.drafts_seen += 1
        reason = dynasty_left_out(draft, data.rookies, config.kind, config.seasons)
        if reason is None and book.table_for(draft) is None:
            reason = "no ADP from earlier weeks"
        if reason is None and int(draft.season) not in data.models and VALUE in config.strategies:
            reason = "no dynasty model for its season"
        if reason is None and is_sealed(draft) != config.open_seal:
            reason = "sealed for the final test" if not config.open_seal else "not sealed"
        if reason is None and config.part is not None:
            tune = in_tune_part(draft)
            if tune != (config.part == "tune"):
                reason = f"in the {'tune' if tune else 'test'} part"
        if reason is None:
            usable.append(draft)
        else:
            report.left_out[reason] += 1
    usable.sort(key=lambda draft: _seed(config.seed, draft.draft_hash))
    if config.max_drafts is not None and len(usable) > config.max_drafts:
        report.left_out["past max drafts"] += len(usable) - config.max_drafts
        usable = usable[: config.max_drafts]
    return usable


def value_order(
    draft: CorpusDraft, table: AdpTable, data: DynastyData, config: DynastyConfig
) -> tuple[str, ...]:
    """The value strategy's board, best first: every player in the draft's ADP table."""
    season = int(draft.season)
    order = [(e.player_id, e.position.value) for e in table.entries if e.position in OFFENSE]
    now = market_points(order, data.seasons.get(season - 1, {}))
    rookie_adp: dict[str, float] = {}
    if config.kind is DraftKind.ROOKIE:
        rookie_adp = {e.player_id: e.adp for e in table.entries}
    else:
        rookie_table = data.books[DraftKind.ROOKIE].table_for(draft)
        if rookie_table is not None:
            rookie_adp = {e.player_id: e.adp for e in rookie_table.entries}
    candidates = []
    for player_id, position in order:
        birth = data.births.get(player_id)
        is_rookie = data.rookies.get(player_id) == season
        candidates.append(
            Candidate(
                player_id=player_id,
                position=position,
                points=now[player_id],
                age=age_on(birth, season) if birth is not None else None,
                rookie_adp=rookie_adp.get(player_id) if is_rookie else None,
            )
        )
    starters = starters_by_position(draft.roster_slots, draft.teams)
    model = data.models[season]
    bars = ladder_bars(data.seasons.get(season - 1, {}), starters)
    return tuple(rank_options(candidates, model, bars, season=season))


def market_baselines(draft: CorpusDraft, table: AdpTable, data: DynastyData) -> list[Baseline]:
    """This season's points as the market sees them (:func:`market_points` on last
    season's ladder), as the advice's baselines: every player of the ADP table on the
    board."""
    season = int(draft.season)
    board = [
        (entry.player_id, entry.name, entry.position)
        for entry in table.entries
        if entry.position in BOARD
    ]
    now = market_points(
        [(player_id, position.value) for player_id, _, position in board],
        data.seasons.get(season - 1, {}),
    )
    return [
        Baseline(
            player_id=player_key(player_id), name=name, position=position, points=now[player_id]
        )
        for player_id, name, position in board
    ]


def advice_baselines(
    name: str, draft: CorpusDraft, market: Sequence[Baseline], data: DynastyData
) -> list[Baseline]:
    """The baselines the advice strategy ``name`` drafts on: the market's points this
    season (:data:`SEASON`), or each player's season equivalent over the horizon on the
    age curves fitted up to the season before, with or without their spread."""
    if name == SEASON:
        return list(market)
    season = int(draft.season)
    model = data.models[season]
    if model.curves.until >= season:
        raise ValueError(f"age curves fitted up to {model.curves.until}, drafting {season}")
    curves = model.curves if name == ADVICE else replace(model.curves, spread={})
    return dynasty_baselines(
        dynasty_context(draft), market, data.births, curves=curves, settings=model.settings
    )


def stand_ins(draft: CorpusDraft, data: DynastyData, kind: DraftKind) -> list[str]:
    """Who stands in, after the ADP table and the draft's own picks, when a team's real
    player was taken by the seat: this season's other rookies (rookie draft) or last
    season's players best first (startup). All of it known before the draft."""
    season = int(draft.season)
    if kind is DraftKind.ROOKIE:
        return sorted(
            pid
            for pid, year in data.rookies.items()
            if year == season and data.positions.get(pid) in OFFENSE
        )
    last = data.seasons.get(season - 1, {})
    ranked = sorted(last.items(), key=lambda item: (-item[1].points, item[0]))
    return [pid for pid, _ in ranked if data.positions.get(pid) in OFFENSE]


def _players(
    draft: CorpusDraft,
    table: AdpTable,
    extra: Iterable[str] = (),
    known: Mapping[str, Position] = {},
) -> dict[str, PlayerRef]:
    players: dict[str, PlayerRef] = {}
    for player_id in extra:
        players[player_id] = PlayerRef(
            platform_id=player_id,
            player_key=player_key(player_id),
            name=player_id,
            position=known.get(player_id),
            nfl_team=None,
        )
    for entry in table.entries:
        players[entry.player_id] = PlayerRef(
            platform_id=entry.player_id,
            player_key=player_key(entry.player_id),
            name=entry.name,
            position=entry.position,
            nfl_team=entry.nfl_team,
        )
    for pick in draft.picks:
        players[pick.player_id] = PlayerRef(
            platform_id=pick.player_id,
            player_key=player_key(pick.player_id),
            name=pick.name,
            position=pick.position,
            nfl_team=pick.nfl_team,
        )
    return players


def _scorer(
    draft: CorpusDraft,
    data: DynastyData,
    config: DynastyConfig,
    positions: Mapping[str, Position | None],
) -> Callable[[Sequence[str]], tuple[float, ...]]:
    """Roster -> points each scored season, the draft's first."""
    first = int(draft.season)
    by_season = [
        data.points(season, draft.ppr, draft.te_premium)
        for season in range(first, config.last_scored + 1)
    ]
    if config.kind is DraftKind.STARTUP:
        return lambda roster: tuple(
            team_points(draft.roster_slots, roster, positions, [points]) for points in by_season
        )
    starters = starters_by_position(draft.roster_slots, draft.teams)
    league = [
        league_positions(data.seasons.get(season, {}), positions)
        for season in range(first, config.last_scored + 1)
    ]
    bars = [
        season_bars(points, everyone, starters)
        for points, everyone in zip(by_season, league, strict=True)
    ]
    return lambda roster: tuple(
        rookie_points(roster, positions, points, bar)
        for points, bar in zip(by_season, bars, strict=True)
    )


def replay_dynasty(
    draft: CorpusDraft, data: DynastyData, config: DynastyConfig
) -> list[SeatOutcome]:
    """Every chosen seat of one draft under every strategy."""
    table = data.books[config.kind].table_for(draft)
    if table is None:
        raise ValueError(f"draft {draft.draft_hash} has no ADP from earlier weeks")
    extra = stand_ins(draft, data, config.kind)
    players = _players(draft, table, extra, data.positions)
    positions = {pid: player.position for pid, player in players.items()}
    ranking = ranking_from(
        (entry.player_id for entry in table.entries if entry.position in BOARD),
        players,
        extra=[*(pick.player_id for pick in draft.picks), *extra],
    )
    context = dynasty_context(draft)
    score = _scorer(draft, data, config, positions)
    real = replay(draft, 1, None, players=players, ranking=ranking, context=context).rosters
    drafters: dict[str, Drafter] = {
        MARKET: ListDrafter(ranking.order, ranking, players),
        **(
            {VALUE: ListDrafter(value_order(draft, table, data, config), ranking, players)}
            if VALUE in config.strategies
            else {}
        ),
    }
    advised = [name for name in config.strategies if name in ADVICE_STRATEGIES]
    market = market_baselines(draft, table, data) if advised else []
    for name in advised:
        drafters[name] = AdviceDrafter(
            advice_baselines(name, draft, market, data), players, AdpDrafter(ranking, players)
        )
    picker = np.random.default_rng(_seed(config.seed, draft.draft_hash))
    count = min(config.seats_per_draft, draft.teams)
    seats = sorted(int(x) + 1 for x in picker.choice(draft.teams, size=count, replace=False))
    out: list[SeatOutcome] = []
    for seat in seats:
        for name in config.strategies:
            roster: Sequence[str]
            if name == ACTUAL:
                roster = real[seat]
            else:
                result: Replay = replay(
                    draft, seat, drafters[name], players=players, ranking=ranking, context=context
                )
                roster = result.rosters[seat]
            out.append(
                SeatOutcome(
                    draft_hash=draft.draft_hash,
                    season=int(draft.season),
                    teams=draft.teams,
                    seat=seat,
                    strategy=name,
                    seasons=score(roster),
                    players=tuple(roster),
                )
            )
    return out


def run_dynasty(
    drafts: Iterable[CorpusDraft], data: DynastyData, config: DynastyConfig
) -> DynastyReport:
    report = DynastyReport(config=config)
    usable = usable_drafts(drafts, data, config, report)
    for draft in usable:
        try:
            report.seats.extend(replay_dynasty(draft, data, config))
        except TakenPlayerError:
            raise  # a fault in a strategy: dropping its drafts would bias the comparison
        except ReplayError:
            report.left_out["no stand-in left"] += 1
            continue
        report.drafts_used += 1
    return report


def summary(report: DynastyReport) -> dict[str, Any]:
    """The report as JSON: for each pair of strategies and each number of scored seasons,
    the mean gain per seat with its 95% interval (resampling drafts), overall and by
    draft season."""
    config = report.config
    pairs = [
        (one, other)
        for one, other in COMPARED
        if one in config.strategies and other in config.strategies
    ]
    most = max((len(seat.seasons) for seat in report.seats), default=0)
    comparisons = []
    for one, other in pairs:
        for years in range(1, most + 1):
            for season in (None, *sorted({seat.season for seat in report.seats})):
                gains, drafts = report.gains(one, other, years, season=season)
                found = interval(gains, drafts, samples=config.bootstrap, seed=config.seed)
                if found is None:
                    continue
                comparisons.append(
                    {
                        "strategy": one,
                        "versus": other,
                        "seasons_scored": years,
                        "draft_season": season,
                        "seats": len(gains),
                        "drafts": len(set(drafts)),
                        "gain": round(found[0], 1),
                        "low": round(found[1], 1),
                        "high": round(found[2], 1),
                        "better_seat": round(sum(g > 0 for g in gains) / len(gains), 3),
                    }
                )
    return {
        "kind": str(config.kind),
        "seasons": list(config.seasons),
        "last_scored": config.last_scored,
        "part": config.part,
        "open_seal": config.open_seal,
        "drafts_seen": report.drafts_seen,
        "drafts_used": report.drafts_used,
        "left_out": dict(report.left_out.most_common()),
        "comparisons": comparisons,
        "seats": [
            {
                "draft": seat.draft_hash,
                "season": seat.season,
                "teams": seat.teams,
                "seat": seat.seat,
                "strategy": seat.strategy,
                "seasons": [round(x, 1) for x in seat.seasons],
                "players": list(seat.players),
            }
            for seat in report.seats
        ],
    }
