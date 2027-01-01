"""An ESPN league's own draft, as a rewind reads a draft (#2263).

The extension's history read carries the draft (:mod:`ontheclock.transactions.espn`) and the
waivers read carries the league's scoring. Nothing new is read at ESPN. What ESPN doesn't
say is worked out here, and said to the person:

* **No draft date.** The draft is taken as held the week before the season's first game
  (:data:`ASSUMED_WEEK`), so it is replayed with the draft positions known then.
* **No draft type.** Snake or straight is read from the order of the picks.
* **Players are Sleeper's.** Each pick is matched as other ESPN pages match players. One
  that can't be matched stays on the board as a name with no points; more than
  :data:`MOST_UNMATCHED` of them in the first :data:`EARLY_ROUNDS` rounds would shift the
  board too far, and the draft is refused.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ontheclock.adapters.espn.mapping import LINEUP_SLOTS, POSITIONS, defense_team
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.backtest.rewind import CLEAN_SEASONS, RewindRefusedError
from ontheclock.domain.draft_order import position_of_pick
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.domain.models import ScoringSettings
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.transactions.draft import DraftPick
from ontheclock.transactions.espn import (
    EspnHistorySnapshot,
    espn_draft_picks,
    league_name,
    sent_team,
)

ASSUMED_WEEK: Mapping[str, str] = {"2025": "2025-W35", "2026": "2026-W36"}
"""The week before each season's first game (the 2025 season opened on 4 September, the
2026 season on 10 September)."""
MOST_UNMATCHED = 2
EARLY_ROUNDS = 10
NEVER_NAMED = "Unnamed player"
ODDS_NOTE = "Odds are from Sleeper drafts."


@dataclass(frozen=True)
class EspnDraft:
    """What is kept of a history read for rewinding its draft."""

    season: str
    picks: tuple[DraftPick, ...]
    listed: Mapping[int, tuple[str, int]]
    """Drafted players the read names: ESPN id -> (name, ESPN's position number)."""
    lineup_slot_counts: Mapping[int, int]
    auction: bool
    team: int | None
    """The person's own team, when the read says."""
    name: str | None

    @property
    def teams(self) -> int:
        return len({p.team for p in self.picks})

    @property
    def rounds(self) -> int:
        return max((p.round for p in self.picks), default=0)


def draft_of(snapshot: EspnHistorySnapshot) -> EspnDraft | None:
    """``None``: the read has no finished draft."""
    picks = tuple(sorted(espn_draft_picks(snapshot), key=lambda p: p.pick_no))
    if not picks:
        return None
    drafted = {int(p.player) for p in picks}
    return EspnDraft(
        season=str(snapshot.season),
        picks=picks,
        listed={
            p.id: (p.full_name, p.default_position_id) for p in snapshot.players if p.id in drafted
        },
        lineup_slot_counts=dict(snapshot.lineup_slot_counts),
        auction=snapshot.draft_auction,
        team=sent_team(snapshot),
        name=league_name(snapshot),
    )


def _slot(pick_no: int, teams: int, kind: DraftType) -> int:
    return position_of_pick(pick_no, teams=teams, draft_type=kind).slot


def _columns(draft: EspnDraft, kind: DraftType) -> tuple[int, DraftType, dict[int, int]]:
    """Each team's column if the draft was of ``kind``, and how many picks that explains."""
    seen = Counter((p.team, _slot(p.pick_no, draft.teams, kind)) for p in draft.picks)
    columns: dict[int, int] = {}
    fits = 0
    for (team, slot), count in sorted(seen.items(), key=lambda kv: (-kv[1], kv[0])):
        if team not in columns and slot not in columns.values():
            columns[team] = slot
            fits += count
    return fits, kind, columns


def board(draft: EspnDraft) -> tuple[DraftType, dict[int, int]]:
    """The draft's type and each team's column. A team's column is the one most of its
    picks fall in, so a traded pick does not move anyone."""
    teams = draft.teams
    if draft.auction:
        ordered = sorted({p.team for p in draft.picks})
        return DraftType.AUCTION, {team: n for n, team in enumerate(ordered, start=1)}
    fitted = [_columns(draft, kind) for kind in (DraftType.SNAKE, DraftType.LINEAR)]
    _, kind, columns = max(fitted, key=lambda one: one[0])  # a tie: snake
    # A team that traded away every pick of its own column takes a column left over.
    free = sorted(set(range(1, teams + 1)) - set(columns.values()))
    for team in sorted({p.team for p in draft.picks} - set(columns)):
        columns[team] = free.pop(0)
    return kind, columns


def lineup(counts: Mapping[int, int]) -> dict[RosterSlot, int]:
    """The drafted roster: the lineup and the bench, not injured reserve."""
    slots: dict[RosterSlot, int] = {}
    for slot_id, count in counts.items():
        slot = LINEUP_SLOTS.get(slot_id)
        if slot is not None and count > 0:
            slots[slot] = slots.get(slot, 0) + count
    return slots


@dataclass(frozen=True)
class Matched:
    draft: CorpusDraft
    columns: Mapping[int, int]
    """ESPN team id -> column of the board."""
    unmatched: tuple[str, ...]
    """Names of the picks with no Sleeper player: on the board, scoring nothing."""


@dataclass(frozen=True)
class _Found:
    player_id: str
    name: str
    position: Position | None
    nfl_team: str | None
    matched: bool


def _find(espn_id: int, listed: tuple[str, int] | None, index: SleeperIndex) -> _Found:
    name, position = (listed[0], POSITIONS.get(listed[1])) if listed else ("", None)
    team = defense_team(espn_id)
    if team is not None:
        entry = index.players.get(team)
        return _Found(team, entry.name if entry else f"{team} D/ST", Position.DEF, team, True)
    found = index.by_espn_id(espn_id)
    if found is None and name and position is not None:
        found = index.by_name(name, position, None)
    if found is None:
        return _Found(f"espn{espn_id}", name or NEVER_NAMED, position, None, False)
    return _Found(found.player_id, found.name or name, found.position, found.team, True)


def _digest(*parts: str) -> str:
    return hashlib.sha256("\n".join(("ontheclock-rewind", *parts)).encode()).hexdigest()[:16]


def _picks(
    draft: EspnDraft, columns: Mapping[int, int], index: SleeperIndex
) -> tuple[list[CorpusPick], list[tuple[int, str]]]:
    out: list[CorpusPick] = []
    missing: list[tuple[int, str]] = []
    taken: set[str] = set()
    for pick in draft.picks:
        espn_id = int(pick.player)
        found = _find(espn_id, draft.listed.get(espn_id), index)
        player_id, matched = found.player_id, found.matched
        if player_id in taken:  # two ESPN players matched to one: believe the first
            player_id, matched = f"espn{espn_id}", False
        taken.add(player_id)
        if not matched:
            missing.append((pick.round, found.name))
        out.append(
            CorpusPick(
                pick_no=pick.pick_no,
                round=pick.round,
                team=columns[pick.team],
                player_id=player_id,
                name=found.name,
                position=found.position,
                nfl_team=found.nfl_team,
                is_keeper=pick.keeper,
                amount=pick.amount if draft.auction else None,
            )
        )
    return out, missing


def matched(
    draft: EspnDraft, league_id: str, scoring: ScoringSettings, index: SleeperIndex
) -> Matched:
    """Raises :class:`RewindRefusedError` when the draft can't be replayed faithfully."""
    week = ASSUMED_WEEK.get(draft.season)
    if week is None:
        seasons = " and ".join(sorted(CLEAN_SEASONS))
        raise RewindRefusedError(f"This works for {seasons} drafts only.")
    if draft.teams < 2:
        raise RewindRefusedError("That draft has too few teams to replay.")
    kind, columns = board(draft)
    picks, missing = _picks(draft, columns, index)
    early = sum(1 for round_, _ in missing if round_ <= EARLY_ROUNDS)
    if early > MOST_UNMATCHED:
        raise RewindRefusedError(
            f"We couldn't match {early} players picked in the first {EARLY_ROUNDS} rounds, so"
            " the draft can't be replayed faithfully."
        )
    slots = lineup(draft.lineup_slot_counts)
    try:
        corpus = CorpusDraft(
            platform="sleeper",  # the players and the pick model are Sleeper's
            draft_hash=_digest("espn", league_id, draft.season),
            league_hash=_digest("espn", league_id),
            season=draft.season,
            start_month=f"{draft.season}-09",
            start_week=week,
            draft_type=kind,
            league_kind=(
                LeagueKind.KEEPER if any(p.keeper for p in draft.picks) else LeagueKind.REDRAFT
            ),
            teams=draft.teams,
            rounds=draft.rounds,
            scoring_type=_label(scoring.points_per_reception),
            ppr=scoring.points_per_reception,
            superflex=bool(slots.get(RosterSlot.SUPER_FLEX)) or slots.get(RosterSlot.QB, 0) > 1,
            te_premium=scoring.te_reception_bonus,
            scoring_table=dict(scoring.raw) or None,
            roster_slots=slots,
            team_managers={slot: f"team{slot}" for slot in columns.values()},
            picks=tuple(picks),
        )
    except ValueError as exc:  # picks twice at one number, or a column off the board
        raise RewindRefusedError("ESPN's list of picks can't be read as a draft.") from exc
    return Matched(corpus, columns, tuple(name for _, name in missing))


def _label(ppr: float) -> str:
    if ppr >= 0.75:
        return "ppr"
    return "half_ppr" if ppr >= 0.25 else "std"


def notes(unmatched: Sequence[str]) -> list[str]:
    """What the page says beside an ESPN answer."""
    week = "No draft date from ESPN: taken as held the week before the season's first game."
    out = [week]
    if unmatched:
        who = ", ".join(unmatched)
        out.append(f"Not matched, so shown with no points: {who}.")
    return out
