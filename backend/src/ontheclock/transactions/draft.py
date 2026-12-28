"""Grade a league's draft against what its players really scored ("draft vs reality").

**A pick's real value.** Each team's draft class is treated as a roster of its own: the
players it drafted, plus a replacement-level player in any open slot (what a waiver
streamer scored, as in :mod:`ontheclock.transactions.grade`). Each week the class
fields its best legal lineup by the real points. A pick's value is the sum over the
weeks of what that lineup loses without him: ``lineup(class) - lineup(class - pick)``.
A star who started all year is worth his points over a streamer. A bench player who
never started is worth 0, and a handcuff is worth what he scored while the starter was
hurt. Trades, drops and waiver moves after the draft don't change who gets the credit:
the drafter does (the weeks counted are the played weeks in the data).

**What it was picked for.** The slot (overall pick, or for an auction the rank by
price) is compared with a smooth curve of what that slot returned across this league's
whole draft (a local straight-line fit, so the edges aren't biased). A pick's *over
expected* is its value minus the curve. A team's draft total is the sum over its picks.
Keeper picks sit outside the curve and the totals (their slot is not a real choice).

**Guillotine leagues.** A team that was knocked out is graded on the weeks it was in
(the week it went out included), and its picks are held to the same share of what
their slots returned (issue #1579). The curve is fitted to what picks returned for
each share of the season, so a short stay doesn't pull it down.

**Not rated.** A player known to play another position than the six we rate (an
individual defender) has no value to grade: he is listed, and left out of the curve, the
totals, the best and worst picks and the lists (issue #1596). A player whose position
nobody gives (on ESPN, one cut before week 1) is a pick that returned nothing.

Grades are relative to the league (the same shape as the report card): the spread of
the teams' totals, so an average draft is a B.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Container, Mapping, Sequence
from dataclasses import dataclass, field

from ontheclock.domain.enums import Position
from ontheclock.inseason.seasons import DraftRecord
from ontheclock.transactions.grade import SeasonData, hindsight_lineup_points
from ontheclock.waivers.rules import VALUED

MAX_PICKS = 600
BEST_AND_WORST = 8
"""How many steals and busts the card lists."""
_GRADES = (
    (1.5, "A+"),
    (1.0, "A"),
    (0.6, "A-"),
    (0.3, "B+"),
    (0.0, "B"),
    (-0.3, "B-"),
    (-0.6, "C+"),
    (-1.0, "C"),
    (-1.5, "D"),
)


@dataclass(frozen=True)
class DraftPick:
    pick_no: int
    round: int
    team: int
    player: str
    amount: int | None = None
    """Auction price (``None`` in a snake draft)."""
    keeper: bool = False


@dataclass(frozen=True)
class PickGrade:
    pick_no: int
    slot: int
    round: int
    team: int
    player: str
    name: str
    position: Position | None
    amount: int | None
    keeper: bool
    value: float
    expected: float
    unrated: bool = False
    """He plays another position than the six we rate: in none of the grades."""

    @property
    def over(self) -> float:
        return self.value - self.expected


@dataclass(frozen=True)
class TeamDraft:
    team: int
    picks: int
    value: float
    """Points the whole class added to the team's lineup over a replacement lineup."""
    over: float
    """Sum of its picks' (value - expected); keepers left out."""
    grade: str
    """Empty for a team that drafted nobody we rate."""
    rank: int
    best: PickGrade | None
    worst: PickGrade | None
    out_week: int | None = None
    """The week a knocked-out team went out; ``None`` while it is in."""


@dataclass(frozen=True)
class RoundBest:
    round: int
    best: PickGrade


@dataclass(frozen=True)
class DraftCard:
    kind: str
    """``snake`` or ``auction`` (an auction's slot is the rank by price)."""
    teams: int
    weeks_graded: int
    picks: tuple[PickGrade, ...]
    """In draft order."""
    curve: tuple[tuple[int, float], ...]
    """Slot -> expected value."""
    team_drafts: tuple[TeamDraft, ...]
    """Best draft first."""
    steals: tuple[PickGrade, ...]
    busts: tuple[PickGrade, ...]
    round_bests: tuple[RoundBest, ...]
    clubs: Mapping[str, str] = field(default_factory=dict)
    """Each drafted player's NFL team, where the platform gives it."""
    only_season: str | None = None
    """A dynasty league's season: the grades are for that one year of teams built for
    several. ``None`` in any other league, and where the platform can't say."""


def grade_draft(
    data: SeasonData,
    picks: Sequence[DraftPick],
    names: Mapping[str, str],
    *,
    auction: bool = False,
    out: Mapping[int, int] | None = None,
    others: Container[str] = (),
) -> DraftCard | None:
    """``None`` when nothing can be graded (no picks, or no week played). ``out``: in a
    guillotine league, team -> the week it was knocked out. ``others``: players known to
    play a position we don't rate that ``data`` doesn't name."""
    # The expected-value curve is drawn at every slot up to the last pick: a pick number
    # past any real draft (bad platform data) would draw millions of slots.
    kept = {p.pick_no: p for p in picks if 1 <= p.pick_no <= MAX_PICKS}
    picks = sorted(kept.values(), key=lambda p: p.pick_no)
    weeks = data.weeks
    if not picks or not weeks:
        return None
    rated = {
        p.pick_no
        for p in picks
        if (
            data.positions[p.player] in VALUED
            if p.player in data.positions
            else p.player not in others
        )
    }
    classes: dict[int, frozenset[str]] = {}
    for team in sorted({p.team for p in picks}):
        classes[team] = frozenset(p.player for p in picks if p.team == team and p.pick_no in rated)
    out = out or {}
    held = {t: tuple(w for w in weeks if t not in out or w <= out[t]) for t in classes}
    share = {t: len(held[t]) / len(weeks) for t in classes}
    values = _values(data, picks, classes, held)
    slots = _slots(picks, auction, rated)
    teams = len(classes)
    fitted = [p for p in picks if p.pick_no in rated and not p.keeper and share[p.team] > 0]
    curve = slot_curve(
        [(slots[p.pick_no], values[p.pick_no] / share[p.team]) for p in fitted],
        max(teams, 4),
        max(slots[no] for no in rated or slots),
        [share[p.team] for p in fitted],
    )
    expected = {slot: value for slot, value in curve}
    graded = tuple(
        PickGrade(
            p.pick_no,
            slots[p.pick_no],
            _round_of(p, slots, teams, auction),
            p.team,
            p.player,
            names.get(p.player, "Unknown player"),
            data.positions.get(p.player),
            p.amount,
            p.keeper,
            round(values[p.pick_no], 1),
            round(expected.get(slots[p.pick_no], 0.0) * share[p.team], 1)
            if p.pick_no in rated
            else 0.0,
            p.pick_no not in rated,
        )
        for p in picks
    )
    team_drafts = _team_drafts(data, graded, classes, held, out)
    counted = [g for g in graded if not g.keeper and not g.unrated]
    steals = tuple(sorted(counted, key=lambda g: (-g.over, g.pick_no))[:BEST_AND_WORST])
    busts = tuple(sorted(counted, key=lambda g: (g.over, g.pick_no))[:BEST_AND_WORST])
    by_round: dict[int, PickGrade] = {}
    for g in counted:
        top = by_round.get(g.round)
        if top is None or g.over > top.over:
            by_round[g.round] = g
    return DraftCard(
        "auction" if auction else "snake",
        teams,
        len(weeks),
        graded,
        curve,
        team_drafts,
        tuple(g for g in steals if g.over > 0),
        tuple(g for g in busts if g.over < 0),
        tuple(RoundBest(r, by_round[r]) for r in sorted(by_round)),
    )


def _values(
    data: SeasonData,
    picks: Sequence[DraftPick],
    classes: Mapping[int, frozenset[str]],
    held: Mapping[int, tuple[int, ...]],
) -> dict[int, float]:
    whole: dict[tuple[int, int], float] = {}
    out: dict[int, float] = {}
    for pick in picks:
        roster = classes[pick.team]
        without = roster - {pick.player}
        total = 0.0
        for week in held[pick.team]:
            key = (week, pick.team)
            if key not in whole:
                whole[key] = hindsight_lineup_points(data, week, roster)
            total += whole[key] - hindsight_lineup_points(data, week, without)
        out[pick.pick_no] = max(0.0, total)
    return out


def _slots(picks: Sequence[DraftPick], auction: bool, rated: Container[int]) -> dict[int, int]:
    """Overall pick -> slot. An auction ranks by price (ties by nomination order), the
    players we don't rate after all the others."""
    if not auction:
        return {p.pick_no: p.pick_no for p in picks}
    ranked = sorted(picks, key=lambda p: (p.pick_no not in rated, -(p.amount or 0), p.pick_no))
    return {p.pick_no: i + 1 for i, p in enumerate(ranked)}


def _round_of(p: DraftPick, slots: Mapping[int, int], teams: int, auction: bool) -> int:
    if not auction:
        return p.round
    return (slots[p.pick_no] - 1) // max(teams, 1) + 1


def slot_curve(
    points: Sequence[tuple[int, float]],
    bandwidth: int,
    last: int,
    counts: Sequence[float] | None = None,
) -> tuple[tuple[int, float], ...]:
    """Expected value at every slot 1..last: a tricube-weighted local straight line
    through the (slot, value) points, never below 0. ``counts``: how much each point
    counts (1 each when not given)."""
    if not points:
        return tuple((s, 0.0) for s in range(1, last + 1))
    width = float(bandwidth) * 2
    out = []
    for slot in range(1, last + 1):
        weights = [
            (max(0.0, 1 - (abs(s - slot) / width) ** 3) ** 3 * n, s, v)
            for (s, v), n in zip(points, counts or [1.0] * len(points), strict=True)
        ]
        weights = [t for t in weights if t[0] > 0]
        out.append((slot, max(0.0, _local_line(weights, slot))))
    return tuple(out)


def _local_line(weights: Sequence[tuple[float, int, float]], at: int) -> float:
    total = sum(w for w, _, _ in weights)
    if total <= 0:
        return 0.0
    mean_s = sum(w * s for w, s, _ in weights) / total
    mean_v = sum(w * v for w, _, v in weights) / total
    var = sum(w * (s - mean_s) ** 2 for w, s, _ in weights)
    if var < 1e-9:
        return mean_v
    slope = sum(w * (s - mean_s) * (v - mean_v) for w, s, v in weights) / var
    return mean_v + slope * (at - mean_s)


def _team_drafts(
    data: SeasonData,
    graded: Sequence[PickGrade],
    classes: Mapping[int, frozenset[str]],
    held: Mapping[int, tuple[int, ...]],
    out: Mapping[int, int],
) -> tuple[TeamDraft, ...]:
    by_team: dict[int, list[PickGrade]] = defaultdict(list)
    for g in graded:
        by_team[g.team].append(g)
    rows = []
    for team, picks in by_team.items():
        counted = [g for g in picks if not g.keeper and not g.unrated]
        class_value = sum(
            hindsight_lineup_points(data, week, classes[team])
            - hindsight_lineup_points(data, week, frozenset())
            for week in held[team]
        )
        rows.append(
            (
                team,
                len(picks),
                class_value,
                sum(g.over for g in counted),
                max(counted, key=lambda g: (g.over, -g.pick_no), default=None),
                min(counted, key=lambda g: (g.over, g.pick_no), default=None),
            )
        )
    # A team that drafted nobody we rate has no grade: it stands last, outside the spread.
    judged = {team for team, picks in by_team.items() if not all(g.unrated for g in picks)}
    overs = [r[3] for r in rows if r[0] in judged]
    mean = sum(overs) / max(len(overs), 1)
    sd = math.sqrt(sum((o - mean) ** 2 for o in overs) / max(len(overs), 1))
    ordered = sorted(rows, key=lambda r: (r[0] not in judged, -r[3], r[0]))
    return tuple(
        TeamDraft(
            team,
            n,
            round(class_value, 1),
            round(over, 1),
            _letter((over - mean) / sd if sd > 1e-9 else 0.0) if team in judged else "",
            rank,
            best,
            worst,
            out.get(team),
        )
        for rank, (team, n, class_value, over, best, worst) in enumerate(ordered, start=1)
    )


def _letter(z: float) -> str:
    for floor, letter in _GRADES:
        if z >= floor:
            return letter
    return "F"


def picks_of(draft: DraftRecord) -> list[DraftPick]:
    """A platform-free draft record as picks (a pick without a team can't be graded)."""
    return [
        DraftPick(p.pick_no, p.round, p.roster_id, p.player_id, p.amount, p.is_keeper)
        for p in draft.picks
        if p.roster_id is not None
    ]
