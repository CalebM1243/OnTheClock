"""The draft report: every team graded and the league power-ranked, once the draft is over.

A letter grade on its own says little, and a grade from the same numbers the pick
advice used mostly says the advice agrees with itself. So the report is built from
three things, each shown for what it is:

* **The season, played out** (:mod:`.simulate`): every roster's season is played
  week by week a couple of thousand times, injuries, bye weeks and bad weeks
  included, against this league's other rosters. That gives each team its projected
  points (with an 80% range), its weekly win rate against the league, its playoff and
  title odds and the range of places it finishes in. The **grade** comes from the
  weekly win rate, which is relative to this league by construction (the league
  averages 50%): a league of even teams gets Bs and Cs, not one A and one F.
* **The lineup, slot by slot**: each team's best lineup on paper against the other
  teams' same slot (its second running back against every other team's second
  running back), and its bench by what it adds over the waiver wire. The top quarter
  of the league at a slot is a strength, the bottom quarter a weak spot.
* **The market's view**: the same picks against the platform's draft-position list
  (ADP), which knows nothing of our projections. In a snake draft, picks gained or
  lost against ADP; in an auction, dollars paid against the price the list implies.
  Where the market and the projections disagree about a team, the report shows both.
  The same comparison lists the whole league's five biggest steals and reaches
  (see :func:`_swings`), by the gap as a share of the usual place or price.

Everything here works on numbers the caller brings (the engine, the projections, the
ADP places): nothing is fetched or stored.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import Field

from ontheclock.backtest.season import SeasonFormat
from ontheclock.domain.enums import (
    DraftType,
    DynastyDraftKind,
    LeagueKind,
    Position,
    RosterSlot,
)
from ontheclock.domain.models import DomainModel, DraftContext, RosterRequirements
from ontheclock.engine import DraftEngine
from ontheclock.engine.state import RosterEntry, TeamState
from ontheclock.recommend.auction import money_shares, price_decay
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.recommend.taken import found_by_name, gone_keys
from ontheclock.recommend.team import Asset
from ontheclock.report.left import OMITTED, Depth, LeftPlayer, depth_of, left_over
from ontheclock.report.simulate import (
    SEASON_WEEKS,
    SimPlayer,
    SimSettings,
    SimTeam,
    lineup_order,
    play_seasons,
)
from ontheclock.valuation.combine import CombineSettings
from ontheclock.valuation.findings import SEASON_GAMES, Finding
from ontheclock.valuation.value import Adjusted, Baseline, adjust

__all__ = [
    "GRADES",
    "DraftReport",
    "LeaguePick",
    "MarketPick",
    "MarketView",
    "ReportUnavailableError",
    "SlotStrength",
    "TeamReport",
    "grade_for",
    "report_draft",
]

GRADES: tuple[tuple[float, str], ...] = (
    (0.575, "A+"),
    (0.555, "A"),
    (0.54, "A-"),
    (0.525, "B+"),
    (0.51, "B"),
    (0.495, "B-"),
    (0.48, "C+"),
    (0.465, "C"),
    (0.45, "C-"),
    (0.425, "D"),
)
"""The lowest expected weekly win rate for each grade; below the last one, F. A league
averages 50% (B-), and a step is a point and a half of win rate. On the real Sleeper
drafts of 2025 and 2026 (about 240 each, 5,400 teams) one team in ten is an A- or
better (55% and up) and one in ten a C- or worse (45% and below): real leagues are
closer than a letter grade suggests, which is why the steps are small."""

WIRE_DEPTH = 1.0
"""Waiver pickups are scored at the median of the best ``WIRE_DEPTH x teams`` players
nobody drafted at their position: the player a typical team can get, not the single
best one, which only one team can."""

SHARE = 0.25
"""The top (bottom) quarter of the league at a slot is a strength (weak spot)."""

CLIP_ROUNDS = 2
"""In a snake draft, one pick counts for at most this many rounds gained or lost
against ADP, so that one kicker taken a hundred picks early doesn't decide a team's
market score."""

SWINGS = 5
"""Steals and reaches listed for the whole league, at most this many of each."""

SWING_DOLLARS = 5.0
"""Auction: a price this far from the expected one, or it isn't listed."""

RANGE = (10.0, 90.0)
"""The percentiles of the ranges shown: 80% of simulated seasons land inside."""


class ReportUnavailableError(AdviceUnavailableError):
    """There is no report for this draft (yet): the message says why."""


class SlotStrength(DomainModel):
    slot: RosterSlot
    label: str
    """``RB2``, ``FLEX``, ``BENCH``...: the slot and, where the lineup has more than one
    of it, which one (best first)."""
    player_name: str | None
    """Who fills it on paper (``None``: nobody on the roster beats a waiver pickup; for
    ``BENCH``, not set)."""
    points: float
    """Projected points per week (``BENCH``: season points the bench adds over waiver
    pickups when starters miss games)."""
    league_rank: int = Field(ge=1)
    """1 = the best in the league at this slot."""


class MarketPick(DomainModel):
    player_name: str
    position: Position | None
    pick_no: int | None = None
    adp: float
    """The player's place on the draft-position list the report was made with."""
    paid: int | None = None
    """Auction only: the price paid."""
    expected_price: float | None = None
    """Auction only: the price his place on the list implies in this league."""
    gain: float
    """Picks later than his ADP (snake) or dollars under his expected price (auction):
    positive is value, negative a reach."""


class LeaguePick(MarketPick):
    """One of the league's steals or reaches. ``gain`` here is the whole gap, not clipped."""

    manager_id: str
    """The team that took him."""


class MarketView(DomainModel):
    unit: Literal["picks", "dollars"]
    """``picks`` (snake) or ``dollars`` (auction)."""
    gain: float
    """The team's picks (or dollars) gained against ADP, all picks together."""
    league_rank: int = Field(ge=1)
    best_value: MarketPick | None = None
    biggest_reach: MarketPick | None = None


class TeamReport(DomainModel):
    manager_id: str
    slot: int | None
    """The team's column on the draft board."""
    name: str
    power_rank: int = Field(ge=1)
    grade: str
    points: float
    """Mean regular-season lineup points over the simulated seasons."""
    points_low: float
    points_high: float
    """The 80% range of regular-season points."""
    win_rate: float
    """Expected share of the league's other teams outscored in a regular-season week."""
    playoffs: float | None
    title: float | None
    """``None`` for a league too small for the common playoffs, when its own settings
    aren't known, and in a guillotine league, which has none."""
    finish_best: int = Field(ge=1)
    finish_worst: int = Field(ge=1)
    """The 80% range of the team's regular-season place (1 = first seed); in a guillotine
    league, which has no games to win, of its place by points."""
    lineup: tuple[SlotStrength, ...]
    strengths: tuple[str, ...]
    weak_spots: tuple[str, ...]
    market: MarketView | None
    """``None`` without an ADP list for the league's format."""
    without_projection: tuple[str, ...] = ()
    """Players on the roster with no projection (counted as waiver pickups)."""
    depth: tuple[Depth, ...] = Field(
        default=(), exclude_if=lambda v: not v, json_schema_extra=dict(OMITTED)
    )
    """The roster's season points by position, sent beside :attr:`DraftReport.left`."""


class DraftReport(DomainModel):
    draft_id: str
    engine_version: int
    draft_type: DraftType
    seasons: int
    """Simulated seasons behind the odds."""
    regular_weeks: int
    playoff_teams: int | None
    league_settings: bool = False
    """The season is the league's own (the platform said how it runs). Else the common
    format for its size is assumed: six playoff teams in leagues of ten or more, four
    below, one week a round, and the playoffs end in week 17."""
    round_weeks: tuple[int, ...] = ()
    """Weeks each playoff round lasts, first round first (empty: one week each)."""
    reseed: bool = False
    median_game: bool = False
    """Each team also plays the league median every regular week."""
    divisions: int = Field(default=0, ge=0)
    """Divisions whose winners take the top playoff seeds (0: no divisions)."""
    guillotine: bool = False
    """The lowest score is out each week: no games between two teams, no playoffs."""
    teams: tuple[TeamReport, ...]
    """Best first (the power ranking)."""
    left: tuple[LeftPlayer, ...] = Field(
        default=(), exclude_if=lambda v: not v, json_schema_extra=dict(OMITTED)
    )
    """The best players nobody took, best first (:mod:`.left`)."""
    steals: tuple[LeaguePick, ...] = Field(
        default=(), exclude_if=lambda v: not v, json_schema_extra=dict(OMITTED)
    )
    """The league's biggest steals against the usual place or price (see :func:`_swings`)."""
    reaches: tuple[LeaguePick, ...] = Field(
        default=(), exclude_if=lambda v: not v, json_schema_extra=dict(OMITTED)
    )
    """The league's earliest (or dearest) reaches, likewise."""


def grade_for(win_rate: float) -> str:
    for floor, grade in GRADES:
        if win_rate >= floor:
            return grade
    return "F"


def _name(context: DraftContext, manager_id: str, slot: int | None) -> str:
    manager = next((m for m in context.managers if m.platform_id == manager_id), None)
    if manager is not None:
        for name in (manager.team_name, manager.display_name):
            if name and name.strip():
                return name.strip()[:60]
    return f"Team {slot}" if slot is not None else f"Team {manager_id}"


def _sim_player(entry: RosterEntry, known: Adjusted) -> SimPlayer:
    games = min(float(SEASON_GAMES), max(1.0, known.adjustment.games))
    return SimPlayer(
        player_id=entry.player.player_key,
        position=known.baseline.position or entry.player.position,
        points=known.points,
        nfl_team=known.baseline.nfl_team or entry.player.nfl_team,
        games=games,
    )


def wire_rates(
    undrafted: Iterable[tuple[Position | None, float]], teams: int
) -> dict[Position, float]:
    """Per position, the weekly points of a typical waiver pickup (see
    :data:`WIRE_DEPTH`) among the players nobody drafted."""
    by_position: dict[Position, list[float]] = {}
    for position, points in undrafted:
        if position is not None:
            by_position.setdefault(position, []).append(points)
    depth = max(1, round(WIRE_DEPTH * teams))
    out: dict[Position, float] = {}
    for position, values in by_position.items():
        best = sorted(values, reverse=True)[:depth]
        out[position] = max(0.0, float(np.median(best))) / SEASON_GAMES
    return out


def _labels(order: Sequence[RosterSlot]) -> list[str]:
    totals = Counter(order)
    seen: Counter[RosterSlot] = Counter()
    labels = []
    for slot in order:
        seen[slot] += 1
        labels.append(f"{slot.value}{seen[slot]}" if totals[slot] > 1 else slot.value)
    return labels


def _paper_lineup(
    players: Sequence[tuple[str, SimPlayer]],
    order: Sequence[RosterSlot],
    wire: Mapping[Position, float],
) -> tuple[list[tuple[str | None, float]], float]:
    """The team's best lineup on paper, slot by slot (name or ``None`` for a waiver
    pickup, and weekly points), and what its bench adds over the season."""
    free = sorted(players, key=lambda one: -one[1].rate)
    seats: list[tuple[str | None, float]] = []
    for slot in order:
        bar = max((wire[p] for p in slot.eligible if p in wire), default=0.0)
        pick = next(
            (i for i, (_n, p) in enumerate(free) if p.position in slot.eligible and p.rate > bar),
            None,
        )
        if pick is None:
            seats.append((None, bar))
            continue
        name, player = free.pop(pick)
        seats.append((name, player.rate))
    # A backup counts for the games a starter misses (about one in seven, a bye
    # included): what he scores over a waiver pickup at his position in those games.
    absent = (SEASON_GAMES - 14.0) / SEASON_GAMES
    bench = sum(
        max(0.0, p.rate - wire.get(p.position, 0.0)) * SEASON_GAMES * absent
        for _n, p in free
        if p.position is not None
    )
    return seats, bench


def _ranks(values: Sequence[float]) -> list[int]:
    """1 for the highest; ties share the better rank."""
    return [1 + sum(other > value + 1e-9 for other in values) for value in values]


def _market(
    context: DraftContext,
    teams: Sequence[TeamState],
    names: Mapping[str, str],
    adp: Mapping[str, float],
) -> tuple[list[MarketView | None], list[list[MarketPick]]]:
    """Each team's market view, and the picks it was made from."""
    if not adp:
        return [None] * len(teams), [[] for _ in teams]
    size = context.settings.teams
    picks: list[list[MarketPick]] = []
    unit: Literal["picks", "dollars"]
    if context.settings.draft_type is DraftType.AUCTION:
        drafted = [
            entry
            for team in teams
            for entry in team.entries
            if not entry.is_keeper and entry.auction_amount is not None
        ]
        assets = [
            Asset(
                player_id=e.player.player_key,
                name=e.player.name,
                position=e.player.position,
                points=0.0,
            )
            for e in drafted
        ]
        budget = context.settings.auction_budget or 0
        spots = sum(len([e for e in t.entries if not e.is_keeper]) for t in teams)
        # Keepers' prices come out of the same budgets: only what is left was bid.
        kept = sum(e.auction_amount or 0 for t in teams for e in t.entries if e.is_keeper)
        spare = max(0, budget * len(teams) - kept - spots)
        shares = money_shares(assets, adp, max(1, spots), price_decay(context.roster))
        for team in teams:
            mine = []
            for entry in team.entries:
                key = entry.player.player_key
                if entry.is_keeper or entry.auction_amount is None or key not in shares:
                    continue
                expected = 1.0 + shares[key] * spare
                mine.append(
                    MarketPick(
                        player_name=names.get(key, entry.player.name),
                        position=entry.player.position,
                        adp=adp[key],
                        paid=entry.auction_amount,
                        expected_price=round(expected, 1),
                        gain=round(expected - entry.auction_amount, 1),
                    )
                )
            picks.append(mine)
        unit = "dollars"
    else:
        clip = CLIP_ROUNDS * size
        for team in teams:
            mine = []
            for entry in team.entries:
                key = entry.player.player_key
                if entry.is_keeper or entry.pick_no is None or key not in adp:
                    continue
                gain = max(-clip, min(clip, entry.pick_no - adp[key]))
                mine.append(
                    MarketPick(
                        player_name=names.get(key, entry.player.name),
                        position=entry.player.position,
                        pick_no=entry.pick_no,
                        adp=adp[key],
                        gain=round(gain, 1),
                    )
                )
            picks.append(mine)
        unit = "picks"
    totals = [round(sum(p.gain for p in mine), 1) for mine in picks]
    ranks = _ranks(totals)
    out: list[MarketView | None] = []
    for mine, total, rank in zip(picks, totals, ranks, strict=True):
        best = max(mine, key=lambda p: p.gain, default=None)
        worst = min(mine, key=lambda p: p.gain, default=None)
        out.append(
            MarketView(
                unit=unit,
                gain=total,
                league_rank=rank,
                best_value=best if best is not None and best.gain > 0 else None,
                biggest_reach=worst if worst is not None and worst.gain < 0 else None,
            )
        )
    return out, picks


def with_market(
    report: DraftReport,
    engine: DraftEngine,
    names: Mapping[str, str],
    adp: Mapping[str, float],
) -> DraftReport:
    """``report`` with its picks held against another list (#2918). No grade, chance or
    order reads a list, so all of that stays. ``names``: as the projections spell them."""
    context = engine.context
    states = [state for state, _slot in _board_teams(engine) if state.entries]
    markets, picked = _market(context, states, names, adp)
    steals, reaches = _swings(context, states, picked)
    market_of = {state.manager_id: at for state, at in zip(states, markets, strict=True)}
    teams = tuple(
        team.model_copy(update={"market": market_of[team.manager_id]}) for team in report.teams
    )
    return report.model_copy(update={"teams": teams, "steals": steals, "reaches": reaches})


def _swings(
    context: DraftContext,
    teams: Sequence[TeamState],
    picks: Sequence[Sequence[MarketPick]],
) -> tuple[tuple[LeaguePick, ...], tuple[LeaguePick, ...]]:
    """The league's steals and reaches, at most :data:`SWINGS` of each.

    Ranked by the gap as a share of the usual place (or price), since twenty places late in
    a draft are nothing; a gap under half a round (:data:`SWING_DOLLARS` in an auction) isn't
    listed. Kickers and defenses are left out, and a rookie draft has no usual places of its
    own. It orders a list: no grade uses it.
    """
    if context.dynasty_kind is DynastyDraftKind.ROOKIE:
        return (), ()
    auction = context.settings.draft_type is DraftType.AUCTION
    floor = SWING_DOLLARS if auction else context.settings.teams / 2
    found: list[tuple[float, LeaguePick]] = []
    for team, mine in zip(teams, picks, strict=True):
        for pick in mine:
            if pick.position in (Position.K, Position.DEF):
                continue
            usual = (pick.expected_price or 0.0) if auction else pick.adp
            gain = pick.gain if auction else round((pick.pick_no or 0) - pick.adp, 1)
            if abs(gain) < floor:
                continue
            listed = {**pick.model_dump(), "gain": gain, "manager_id": team.manager_id}
            found.append((gain / max(usual, 1.0), LeaguePick.model_validate(listed)))
    found.sort(key=lambda one: (-abs(one[0]), one[1].pick_no or 0, one[1].player_name))
    steals = tuple(p for share, p in found if share > 0)[:SWINGS]
    reaches = tuple(p for share, p in found if share < 0)[:SWINGS]
    return steals, reaches


def _divisions(context: DraftContext, teams: Sequence[TeamState]) -> tuple[int | None, ...]:
    """Each team's division, or nothing when fewer than two divisions have a team."""
    divisions = tuple(context.manager(team.manager_id).division for team in teams)
    return divisions if len({d for d in divisions if d is not None}) >= 2 else ()


def _board_teams(engine: DraftEngine) -> list[tuple[TeamState, int | None]]:
    context = engine.context
    slot_of = {manager: slot for slot, manager in context.slot_to_manager_id.items()}
    states = engine.snapshot().teams
    return sorted(
        ((state, slot_of.get(state.manager_id)) for state in states),
        key=lambda pair: (pair[1] is None, pair[1] or 0, pair[0].manager_id),
    )


def _lineups(
    sims: Sequence[list[tuple[str, SimPlayer]]],
    roster: RosterRequirements,
    wire: Mapping[Position, float],
) -> list[tuple[list[SlotStrength], list[str], list[str]]]:
    order = lineup_order(roster)
    labels = _labels(order)
    papers = [_paper_lineup(players, order, wire) for players in sims]
    count = len(sims)
    columns: list[list[float]] = [[paper[0][i][1] for paper in papers] for i in range(len(order))]
    # Nobody has numbers for defensive players: every team would be first at an empty spot.
    rated = [i for i in range(len(order)) if any(points > 0 for points in columns[i])]
    benches = [paper[1] for paper in papers]
    slot_ranks = [_ranks(column) for column in columns]
    bench_ranks = _ranks(benches)
    edge = max(1, math.floor(count * SHARE)) if count >= 4 else 0
    out = []
    for t, (seats, bench) in enumerate(papers):
        lineup = [
            SlotStrength(
                slot=order[i],
                label=labels[i],
                player_name=seats[i][0],
                points=round(seats[i][1], 1),
                league_rank=slot_ranks[i][t],
            )
            for i in rated
        ]
        if roster.slots.get(RosterSlot.BENCH, 0) > 0:
            lineup.append(
                SlotStrength(
                    slot=RosterSlot.BENCH,
                    label="BENCH",
                    player_name=None,
                    points=round(bench, 1),
                    league_rank=bench_ranks[t],
                )
            )
        strengths = [s.label for s in lineup if edge and s.league_rank <= edge]
        weak = [s.label for s in lineup if edge and s.league_rank > count - edge]
        out.append((lineup, strengths, weak))
    return out


def _places_by_points(points: NDArray[np.float64]) -> NDArray[np.int64]:
    """Each team's place (0 = the most) in every simulated season, by points alone."""
    return np.argsort(np.argsort(-points, axis=1, kind="stable"), axis=1, kind="stable")


def report_draft(
    engine: DraftEngine,
    baselines: Sequence[Baseline],
    findings: Iterable[Finding] = (),
    *,
    adp: Mapping[str, float] | None = None,
    combining: CombineSettings | None = None,
    sim: SimSettings | None = None,
    check: Callable[[], None] | None = None,
) -> DraftReport:
    """The report for the draft the engine holds (see the module description).

    ``adp``: each player's place on the platform's list for the league's format, by
    player key (no market view without it). The season is the league's own when the
    context has its :attr:`~DraftContext.season_settings`. Raises :class:`ReportUnavailableError`
    for a draft that isn't over or has fewer than two teams with players. ``check``:
    see :func:`~ontheclock.report.simulate.play_seasons`.
    """
    if not engine.is_complete():
        raise ReportUnavailableError("the draft is not over yet")
    context = engine.context
    board = [(state, slot) for state, slot in _board_teams(engine) if state.entries]
    if len(board) < 2:
        raise ReportUnavailableError("a report needs at least two teams with players")
    everyone, _stray = adjust(baselines, findings, combining)
    taken = gone_keys(engine, everyone)
    by_name = found_by_name(engine, [state for state, _slot in board], everyone)
    wire = wire_rates(
        ((one.baseline.position, one.points) for key, one in everyone.items() if key not in taken),
        len(board),
    )
    sims: list[list[tuple[str, SimPlayer]]] = []
    unknown: list[list[str]] = []
    for state, _slot in board:
        players, missing = [], []
        for entry in state.entries:
            key = entry.player.player_key
            known = everyone.get(key) or by_name.get(key)
            if known is None:
                missing.append(entry.player.name or entry.player.player_key)
                continue
            players.append((known.baseline.name or entry.player.name, _sim_player(entry, known)))
        sims.append(players)
        unknown.append(missing)
    settings = sim or SimSettings()
    own = (
        SeasonFormat.for_settings(context.season_settings, len(board))
        if context.season_settings is not None
        else None
    )
    divisions = _divisions(context, [state for state, _slot in board])
    common = own or SeasonFormat.for_league(len(board), SEASON_WEEKS)
    season = replace(common, divisions=divisions) if divisions and common else own
    played = play_seasons(
        [SimTeam(tuple(p for _n, p in players)) for players in sims],
        context.roster,
        wire,
        settings,
        fmt=season,
        check=check,
    )
    names = {key: one.baseline.name for key, one in everyone.items() if one.baseline.name}
    left = left_over(context, everyone, taken)
    states = [state for state, _slot in board]
    markets, picked = _market(context, states, names, adp or {})
    steals, reaches = _swings(context, states, picked)
    lineups = _lineups(sims, context.roster, wire)
    win = played.win_rate.mean(axis=0)
    low, high = np.percentile(played.points, RANGE, axis=0)
    guillotine = context.league_kind is LeagueKind.GUILLOTINE
    places = _places_by_points(played.points) if guillotine else played.seed
    best, worst = np.percentile(places, RANGE, axis=0)
    rows = []
    for t, (state, slot) in enumerate(board):
        lineup, strengths, weak = lineups[t]
        rows.append(
            TeamReport(
                manager_id=state.manager_id,
                slot=slot,
                name=_name(context, state.manager_id, slot),
                power_rank=1,
                grade=grade_for(float(win[t])),
                points=round(float(played.points[:, t].mean()), 1),
                points_low=round(float(low[t]), 1),
                points_high=round(float(high[t]), 1),
                win_rate=round(float(win[t]), 4),
                playoffs=None if played.playoffs is None else round(float(played.playoffs[t]), 4),
                title=None if played.titles is None else round(float(played.titles[t]), 4),
                finish_best=math.floor(best[t]) + 1,
                finish_worst=math.ceil(worst[t]) + 1,
                lineup=tuple(lineup),
                strengths=tuple(strengths),
                weak_spots=tuple(weak),
                market=markets[t],
                without_projection=tuple(unknown[t]),
                depth=depth_of([(p.position, p.points) for _n, p in sims[t]]) if left else (),
            )
        )
    ranked = sorted(
        range(len(rows)),
        key=lambda t: (-rows[t].win_rate, -(rows[t].title or 0.0), rows[t].slot or 0),
    )
    # Ranked with the title chance as the tiebreak, as every league is; then not shown.
    hidden = {"playoffs": None, "title": None} if guillotine else {}
    teams = tuple(
        rows[t].model_copy(update={"power_rank": place, **hidden})
        for place, t in enumerate(ranked, start=1)
    )
    fmt = played.fmt
    return DraftReport(
        draft_id=context.draft_id,
        engine_version=engine.version,
        draft_type=context.settings.draft_type,
        seasons=settings.seasons,
        regular_weeks=fmt.regular_weeks if fmt is not None else SEASON_WEEKS,
        playoff_teams=fmt.playoff_teams if fmt is not None and not guillotine else None,
        league_settings=own is not None,
        round_weeks=fmt.round_weeks if fmt is not None else (),
        reseed=fmt is not None and fmt.reseed,
        median_game=fmt is not None and fmt.median_game,
        divisions=len({d for d in fmt.divisions if d is not None}) if fmt is not None else 0,
        guillotine=guillotine,
        teams=teams,
        left=left,
        steals=steals,
        reaches=reaches,
    )
