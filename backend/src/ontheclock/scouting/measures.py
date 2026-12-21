"""What a scouting report measures in one manager's past draft.

Each measure turns one manager's side of a draft (:class:`~ontheclock.sessions.habits.
ManagerDraft`) into a number, or ``None`` when that draft can't say (a superflex league
says nothing about when one-QB managers take their QB; a draft without ADP says nothing
about reaches). The report compares a manager with the rest of the same draft, so every
measure is read against its league, not against an absolute scale.

Which measures the report shows is decided by :mod:`.repeatability`: only the ones that
repeat from one season to the next in the same league.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ontheclock.domain.enums import Position
from ontheclock.sessions.habits import (
    HABITS,
    OPENING_ROUNDS,
    REACH_IN_ROUNDS,
    REACH_ROUNDS,
    ManagerDraft,
)

Reader = Callable[[ManagerDraft], float | None]


def _first_round(draft: ManagerDraft, position: Position) -> float | None:
    """The round of the manager's first player at ``position``; one past the last round
    when they took none (they waited longer than the draft lasted)."""
    first = next((p.round for p in draft.picks if p.position is position), None)
    return float(first if first is not None else draft.rounds + 1)


def first_qb(draft: ManagerDraft) -> float | None:
    return None if draft.superflex else _first_round(draft, Position.QB)


def first_te(draft: ManagerDraft) -> float | None:
    return _first_round(draft, Position.TE)


def first_k(draft: ManagerDraft) -> float | None:
    return _first_round(draft, Position.K) if draft.has_kicker else None


def first_def(draft: ManagerDraft) -> float | None:
    return _first_round(draft, Position.DEF) if draft.has_defense else None


def _opening(draft: ManagerDraft, position: Position) -> float | None:
    opening = [p for p in draft.picks if p.round <= OPENING_ROUNDS]
    if len(opening) < OPENING_ROUNDS:
        return None
    return float(sum(p.position is position for p in opening))


def opening_rbs(draft: ManagerDraft) -> float | None:
    return _opening(draft, Position.RB)


def opening_wrs(draft: ManagerDraft) -> float | None:
    return _opening(draft, Position.WR)


def _early_with_adp(draft: ManagerDraft) -> list[tuple[int, float]]:
    return [
        (p.pick_no, draft.adp[p.player_id])
        for p in draft.picks
        if p.round <= REACH_ROUNDS and p.player_id in draft.adp
    ]


def reach_rate(draft: ManagerDraft) -> float | None:
    """Share of the manager's picks in rounds 1-8 taken a round and a half or more
    before the player's ADP."""
    early = _early_with_adp(draft)
    if len(early) < REACH_ROUNDS // 2:
        return None
    margin = REACH_IN_ROUNDS * draft.teams
    return sum(adp - pick_no >= margin for pick_no, adp in early) / len(early)


def adp_gap(draft: ManagerDraft) -> float | None:
    """How many rounds before ADP the manager's picks in rounds 1-8 went, on average
    (positive: they reach; negative: players fell to them)."""
    early = _early_with_adp(draft)
    if len(early) < REACH_ROUNDS // 2:
        return None
    return sum(adp - pick_no for pick_no, adp in early) / len(early) / draft.teams


def kept(draft: ManagerDraft) -> float | None:
    """Players kept; only in drafts where somebody kept a player (a keeper league)."""
    return float(len(draft.kept))


@dataclass(frozen=True)
class Measure:
    key: str
    label: str
    read: Reader
    keeper_only: bool = False
    """Only drafts where somebody kept a player count."""


MEASURES: tuple[Measure, ...] = (
    Measure("first_qb", "First QB (round)", first_qb),
    Measure("first_te", "First TE (round)", first_te),
    Measure("first_k", "First K (round)", first_k),
    Measure("first_def", "First D/ST (round)", first_def),
    Measure("opening_rbs", "RBs in rounds 1-5", opening_rbs),
    Measure("opening_wrs", "WRs in rounds 1-5", opening_wrs),
    Measure("reach_rate", "Reach rate (rounds 1-8)", reach_rate),
    Measure("adp_gap", "Rounds ahead of ADP (rounds 1-8)", adp_gap),
    Measure("kept", "Players kept", kept, keeper_only=True),
)
"""Every measure the repeatability check scores. The PR 147 in-draft habits are scored
too (as 0/1), under ``habit:<name>``."""


def habit_measures() -> tuple[Measure, ...]:
    def reader(check: Callable[[ManagerDraft], bool | None]) -> Reader:
        def read(draft: ManagerDraft) -> float | None:
            said = check(draft)
            return None if said is None else float(said)

        return read

    return tuple(Measure(f"habit:{name}", name, reader(check)) for name, check in HABITS)


def nfl_team_shares(draft: ManagerDraft) -> dict[str, float]:
    """Share of the manager's (non-kept) picks from each NFL team, D/ST included."""
    teams = [p.nfl_team for p in draft.picks if p.nfl_team]
    if not teams:
        return {}
    out: dict[str, float] = {}
    for team in teams:
        out[team] = out.get(team, 0.0) + 1 / len(teams)
    return out
