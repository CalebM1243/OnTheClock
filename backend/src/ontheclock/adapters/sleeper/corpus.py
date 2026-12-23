"""Convert a finished Sleeper draft into the platform-free training format.

Raw account and league ids never leave this function: they go through the corpus
hasher first (see :mod:`ontheclock.prediction.corpus`).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from datetime import datetime

from ontheclock.adapters.epoch import from_epoch_ms
from ontheclock.adapters.sleeper.mapping import (
    map_draft_type,
    map_league_kind,
    map_roster,
    map_scoring,
    team_count,
)
from ontheclock.adapters.sleeper.schemas import (
    SleeperDraft,
    SleeperDraftMetadata,
    SleeperLeague,
    SleeperPick,
)
from ontheclock.domain.enums import DraftType, LeagueKind
from ontheclock.domain.nfl import normalize_position, normalize_team
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick

Hasher = Callable[[str | None], str | None]

NO_LEAGUE_IDS = frozenset({"0", ""})
"""Sleeper marks mock drafts with no league id (or ``"0"``)."""


def _started(epoch_ms: int | None, season: str) -> datetime | None:
    """When the draft started (UTC), or ``None`` if unknown or not believable: a time
    outside the season's year or its neighbours (e.g. a timestamp sent in seconds, which
    reads as 1970) would silently put the draft in the wrong week."""
    started = from_epoch_ms(epoch_ms)
    if started is None:
        return None
    if season.isdecimal() and abs(started.year - int(season)) > 1:
        return None
    return started


def _month(started: datetime | None) -> str | None:
    return None if started is None else started.strftime("%Y-%m")


def _week(started: datetime | None) -> str | None:
    """ISO week (``2026-W33``). Coarser than the day on purpose: enough to order drafts
    in time, not enough to single one out. Weeks are cut in UTC, so a Sunday-evening
    draft in the US lands in the next week; that only makes its ADP a little fresher
    than the lookup assumes, never from its own future."""
    if started is None:
        return None
    iso = started.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def is_mock(draft: SleeperDraft) -> bool:
    return draft.league_id is None or draft.league_id in NO_LEAGUE_IDS


def _flag(value: int | None) -> bool | None:
    return None if value is None else bool(value)


def has_dynasty_label(metadata: SleeperDraftMetadata | None) -> bool:
    """True if the draft room ran on dynasty rankings (``dynasty_ppr``, ``dynasty_2qb``
    ...), whatever type its league has."""
    return "dynasty" in ((metadata.scoring_type if metadata else None) or "").lower()


def league_kind_of(draft: SleeperDraft, league: SleeperLeague | None) -> LeagueKind:
    if is_mock(draft):
        return LeagueKind.MOCK
    if league is not None:
        return map_league_kind(league)
    return LeagueKind.DYNASTY if has_dynasty_label(draft.metadata) else LeagueKind.REDRAFT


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
    teams = team_count(draft.settings)
    roster = map_roster(league, draft.settings)
    scoring = map_scoring(league, draft)

    slot_of_roster = {
        roster_id: slot
        for slot, roster_id in (draft.slot_to_roster_id or {}).items()
        if roster_id is not None
    }
    user_of_slot = {slot: user for user, slot in (draft.draft_order or {}).items()}
    # Picks carry no time of their own: the draft's last pick bounds all of them.
    picked_by_ms = draft.last_picked or draft.start_time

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
        # A stamp after the draft means the status was written later: not draft-day news.
        late = meta.news_updated is not None and (
            picked_by_ms is None or meta.news_updated > picked_by_ms
        )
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
                status=None if late else meta.status,
                injury_status=None if late else meta.injury_status,
                news_updated=None if late else meta.news_updated,
                status_late=late,
            )
        )

    draft_hash = hasher(draft.draft_id)
    if draft_hash is None:
        raise ValueError("draft has no id")
    mock = is_mock(draft)
    started = _started(draft.start_time, draft.season)
    return CorpusDraft(
        platform="sleeper",
        draft_hash=draft_hash,
        league_hash=None if mock else hasher(draft.league_id),
        season=draft.season,
        start_month=_month(started),
        start_week=_week(started),
        draft_type=draft_type,
        league_kind=league_kind_of(draft, league),
        platform_league_type=None if mock or league is None else league.settings.type,
        best_ball=None if mock or league is None else _flag(league.settings.best_ball),
        platform_player_type=draft.settings.player_type,
        teams=teams,
        rounds=draft.settings.rounds,
        reversal_round=(draft.settings.reversal_round or 0) if draft_type is DraftType.SNAKE else 0,
        scoring_type=draft.metadata.scoring_type if draft.metadata else None,
        ppr=scoring.points_per_reception,
        superflex=roster.is_superflex,
        te_premium=scoring.te_reception_bonus,
        scoring_table=(
            {key: value for key, value in scoring.raw.items() if math.isfinite(value)}
            if scoring.raw
            else None
        ),
        roster_slots=dict(roster.slots),
        position_limits=dict(roster.position_limits),
        auction_budget=draft.settings.budget if draft_type is DraftType.AUCTION else None,
        team_managers={slot: hasher(user_of_slot.get(slot)) for slot in range(1, teams + 1)},
        picks=tuple(corpus_picks),
    )
