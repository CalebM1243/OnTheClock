"""Convert a finished Sleeper draft into the platform-free training format.

Raw account and league ids never leave this function: they go through the corpus
hasher first (see :mod:`ontheclock.prediction.corpus`).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from ontheclock.adapters.sleeper.mapping import (
    map_draft_type,
    map_league_kind,
    map_roster,
    map_scoring,
)
from ontheclock.adapters.sleeper.schemas import SleeperDraft, SleeperLeague, SleeperPick
from ontheclock.domain.enums import DraftType, LeagueKind
from ontheclock.domain.nfl import normalize_position, normalize_team
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick

Hasher = Callable[[str | None], str | None]

NO_LEAGUE_IDS = frozenset({"0", ""})
"""Sleeper marks mock drafts with no league id (or ``"0"``)."""


def _month(epoch_ms: int | None) -> str | None:
    if not epoch_ms:
        return None
    return datetime.fromtimestamp(epoch_ms / 1000, tz=UTC).strftime("%Y-%m")


def _week(epoch_ms: int | None) -> str | None:
    """ISO week (``2026-W33``). Coarser than the day on purpose: enough to order drafts
    in time, not enough to single one out."""
    if not epoch_ms:
        return None
    iso = datetime.fromtimestamp(epoch_ms / 1000, tz=UTC).isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def is_mock(draft: SleeperDraft) -> bool:
    return draft.league_id is None or draft.league_id in NO_LEAGUE_IDS


def _league_kind(draft: SleeperDraft, league: SleeperLeague | None) -> LeagueKind:
    if is_mock(draft):
        return LeagueKind.MOCK
    if league is not None:
        return map_league_kind(league)
    scoring_type = (draft.metadata.scoring_type if draft.metadata else None) or ""
    return LeagueKind.DYNASTY if "dynasty" in scoring_type else LeagueKind.REDRAFT


def to_corpus_draft(
    draft: SleeperDraft,
    picks: Sequence[SleeperPick],
    *,
    league: SleeperLeague | None,
    hasher: Hasher,
) -> CorpusDraft:
    """Build a :class:`CorpusDraft`. ``league`` is optional (it adds the exact lineup,
    scoring and redraft/keeper/dynasty kind)."""
    draft_type = map_draft_type(draft.type)
    teams = draft.settings.teams
    roster = map_roster(league, draft.settings)
    scoring = map_scoring(league, draft)

    slot_of_roster = {
        roster_id: slot
        for slot, roster_id in (draft.slot_to_roster_id or {}).items()
        if roster_id is not None
    }
    user_of_slot = {slot: user for user, slot in (draft.draft_order or {}).items()}

    corpus_picks: list[CorpusPick] = []
    seen: set[int] = set()
    for pick in sorted(picks, key=lambda p: p.pick_no):
        if pick.pick_no in seen:
            continue
        seen.add(pick.pick_no)
        team = pick.draft_slot
        if pick.roster_id is not None and pick.roster_id in slot_of_roster:
            team = slot_of_roster[pick.roster_id]
        if not 1 <= team <= teams:
            continue
        meta = pick.metadata
        name = " ".join(x for x in (meta.first_name, meta.last_name) if x).strip()
        corpus_picks.append(
            CorpusPick(
                pick_no=pick.pick_no,
                round=pick.round,
                team=team,
                player_id=pick.player_id,
                name=name,
                position=normalize_position(meta.position),
                nfl_team=normalize_team(meta.team),
                is_keeper=bool(pick.is_keeper),
                amount=meta.amount if draft_type is DraftType.AUCTION else None,
                picked_by_known=pick.picked_by is not None,
            )
        )

    draft_hash = hasher(draft.draft_id)
    if draft_hash is None:
        raise ValueError("draft has no id")
    return CorpusDraft(
        platform="sleeper",
        draft_hash=draft_hash,
        league_hash=None if is_mock(draft) else hasher(draft.league_id),
        season=draft.season,
        start_month=_month(draft.start_time),
        start_week=_week(draft.start_time),
        draft_type=draft_type,
        league_kind=_league_kind(draft, league),
        teams=teams,
        rounds=draft.settings.rounds,
        reversal_round=(draft.settings.reversal_round or 0) if draft_type is DraftType.SNAKE else 0,
        scoring_type=draft.metadata.scoring_type if draft.metadata else None,
        ppr=scoring.points_per_reception,
        superflex=roster.is_superflex,
        te_premium=scoring.te_reception_bonus,
        roster_slots=dict(roster.slots),
        auction_budget=draft.settings.budget if draft_type is DraftType.AUCTION else None,
        team_managers={slot: hasher(user_of_slot.get(slot)) for slot in range(1, teams + 1)},
        picks=tuple(corpus_picks),
    )
