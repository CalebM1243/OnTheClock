"""An earlier season's draft, colored by how its picks turned out (issue #2715).

The measure is the draft report's (:mod:`ontheclock.transactions.draft`): what a pick
returned, set against a smooth curve of what its slot returned across that draft. A past
season has no kept weekly lineups, so a pick's value is the player's season points over a
replacement at his position, both from the season table the player view reads and in that
season's scoring. The replacement is the best player left once every team's starting
spots are filled by the season's best. A player with no game that season returned nothing.
Seasons are only ever compared with themselves, so a shorter season needs no correction.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ontheclock.adapters.sleeper.projections import league_table, played_scorer
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import DraftType, Position, RosterSlot
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.transactions.draft import MAX_PICKS, slot_curve
from ontheclock.waivers.past_seasons import PastSeason
from ontheclock.waivers.rules import VALUED


@dataclass(frozen=True, slots=True)
class PastResult:
    pick: CorpusPick
    round: int
    """In an auction, by price: the dearest ``teams`` players are round 1."""
    club: str | None
    """His club that season, else the one the draft gave."""
    points: float | None
    """``None`` for a position that isn't rated."""
    games: int
    rank: int | None
    """His place among his position by points that season; ``None`` with no game."""
    over: float
    """Points over what his slot returned; 0 for a keeper or an unrated player."""

    @property
    def unrated(self) -> bool:
        return self.points is None


@dataclass(frozen=True, slots=True)
class _Table:
    """One season's points in one league's scoring."""

    points: Mapping[str, float]
    by_position: Mapping[Position, list[str]]
    """Best first."""


def _table(draft: CorpusDraft, season: PastSeason) -> _Table:
    scoring = league_scoring(draft.ppr, draft.te_premium, table=draft.scoring_table)
    score = played_scorer(league_table(scoring))
    points = {pid: round(score(season.stats(p)), 2) for pid, p in season.players.items()}
    by_position: dict[Position, list[str]] = {}
    for player_id in sorted(points, key=lambda p: (-points[p], p)):
        position = season.players[player_id].position
        if position is not None:
            by_position.setdefault(position, []).append(player_id)
    return _Table(points, by_position)


def _replacement(draft: CorpusDraft, table: _Table) -> dict[Position, float]:
    """Per position, the best score left after the league's starting spots are filled, the
    narrowest spots first (so a flex takes who is left)."""
    seats = [
        (slot, count)
        for slot, count in draft.lineup.items()
        if slot is not RosterSlot.BENCH and slot.eligible <= VALUED
    ]
    taken: dict[Position, int] = dict.fromkeys(VALUED, 0)
    for slot, count in sorted(seats, key=lambda s: (len(s[0].eligible), s[0].value)):
        for _ in range(count * draft.teams):
            left = [
                (table.points[ids[taken[position]]], position)
                for position in sorted(slot.eligible)
                if len(ids := table.by_position.get(position, [])) > taken[position]
            ]
            if not left:
                break
            taken[max(left, key=lambda x: x[0])[1]] += 1
    return {
        position: table.points[ids[taken[position]]]
        for position in VALUED
        if len(ids := table.by_position.get(position, [])) > taken[position]
    }


def _slots(draft: CorpusDraft, picks: list[CorpusPick], rated: set[int]) -> dict[int, int]:
    """Pick number -> the slot it is judged at: in an auction, the rank by price."""
    if draft.draft_type is not DraftType.AUCTION:
        return {p.pick_no: p.pick_no for p in picks}
    ranked = sorted(picks, key=lambda p: (p.pick_no not in rated, -(p.amount or 0), p.pick_no))
    return {p.pick_no: i + 1 for i, p in enumerate(ranked)}


def _position(pick: CorpusPick, season: PastSeason) -> Position | None:
    held = season.players.get(pick.player_id)
    return pick.position or (None if held is None else held.position)


def grade_past(draft: CorpusDraft, season: PastSeason) -> list[PastResult]:
    """Every pick of ``draft`` with what its player did in ``season``, in draft order."""
    picks = [p for p in draft.picks if p.pick_no <= MAX_PICKS]
    if not picks:
        return []
    table = _table(draft, season)
    replacement = _replacement(draft, table)
    positions = {p.pick_no: _position(p, season) for p in picks}
    rated = {no for no, position in positions.items() if position in VALUED}
    slots = _slots(draft, picks, rated)
    values = {
        p.pick_no: max(
            0.0,
            table.points.get(p.player_id, 0.0) - replacement.get(positions[p.pick_no], 0.0),  # type: ignore[arg-type]
        )
        for p in picks
        if p.pick_no in rated
    }
    curve = dict(
        slot_curve(
            [
                (slots[p.pick_no], values[p.pick_no])
                for p in picks
                if p.pick_no in rated and not p.is_keeper
            ],
            max(draft.teams, 4),
            max(slots.values()),
        )
    )
    ranks = {
        player_id: place
        for ids in table.by_position.values()
        for place, player_id in enumerate(ids, start=1)
    }
    return [_result(draft, season, p, slots, values, curve, ranks, table) for p in picks]


def _result(
    draft: CorpusDraft,
    season: PastSeason,
    pick: CorpusPick,
    slots: Mapping[int, int],
    values: Mapping[int, float],
    curve: Mapping[int, float],
    ranks: Mapping[str, int],
    table: _Table,
) -> PastResult:
    held = season.players.get(pick.player_id)
    value = values.get(pick.pick_no)
    auction = draft.draft_type is DraftType.AUCTION
    return PastResult(
        pick,
        (slots[pick.pick_no] - 1) // draft.teams + 1 if auction else pick.round,
        (held.team if held is not None else None) or pick.nfl_team,
        None if value is None else round(table.points.get(pick.player_id, 0.0), 1),
        0 if held is None else round(season.stats(held).get("gp", 0.0)),
        ranks.get(pick.player_id),
        0.0
        if value is None or pick.is_keeper
        else round(value - curve.get(slots[pick.pick_no], 0.0), 1),
    )
