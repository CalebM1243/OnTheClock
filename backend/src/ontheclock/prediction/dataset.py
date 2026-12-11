"""Which corpus drafts are used, and for what.

* **Usable**: finished snake or linear drafts with every pick, in the size range and
  league kinds we model (auction is a later phase; mocks and dynasty are excluded by
  default).
* **ADP half vs model half**: each draft is assigned by a hash of its id to one of two
  disjoint sets. ADP comes only from the ADP half; models are fitted and tested only on
  the model half, so a test draft never contributes to the ADP it is scored with.
* **Train vs test seasons**: models are fitted on earlier seasons and tested on a later
  one, like predicting a new year.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, field

from ontheclock.domain.enums import DraftType, LeagueKind
from ontheclock.prediction.adp import AdpAccumulator, AdpTable
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.state import DraftSpec
from ontheclock.prediction.universe import Universe, universe_size_for


@dataclass(frozen=True)
class DatasetConfig:
    min_teams: int = 8
    max_teams: int = 16
    include_mocks: bool = False
    league_kinds: frozenset[LeagueKind] = frozenset({LeagueKind.REDRAFT, LeagueKind.KEEPER})
    adp_share: float = 0.5
    """Share of drafts (by id hash) used only for ADP."""
    min_bucket_drafts: int = 30
    """Below this many ADP drafts, a scoring bucket falls back to the season-wide ADP."""
    min_adp_share: float = 0.05

    def __post_init__(self) -> None:
        if not 0 < self.adp_share < 1:
            raise ValueError("adp_share must be in (0, 1)")


def is_usable(draft: CorpusDraft, config: DatasetConfig) -> bool:
    if draft.draft_type not in (DraftType.SNAKE, DraftType.LINEAR):
        return False
    if draft.is_mock and not config.include_mocks:
        return False
    if not draft.is_mock and draft.league_kind not in config.league_kinds:
        return False
    if not config.min_teams <= draft.teams <= config.max_teams:
        return False
    return draft.is_complete


def is_adp_draft(draft: CorpusDraft, share: float) -> bool:
    digest = hashlib.sha256(draft.draft_hash.encode()).digest()
    return int.from_bytes(digest[:4], "big") / 2**32 < share


@dataclass
class AdpBook:
    """ADP tables per season and scoring bucket, with a season-wide fallback."""

    tables: dict[str, AdpTable] = field(default_factory=dict)

    @staticmethod
    def bucket_key(season: str, bucket: str) -> str:
        return f"{season}/{bucket}"

    @classmethod
    def build(cls, drafts: Iterable[CorpusDraft], config: DatasetConfig) -> AdpBook:
        accs: dict[str, AdpAccumulator] = {}
        for draft in drafts:
            for key in (cls.bucket_key(draft.season, draft.scoring_bucket), draft.season):
                accs.setdefault(key, AdpAccumulator(key)).add(draft)
        book = cls()
        for key, acc in accs.items():
            is_bucket = "/" in key
            if is_bucket and acc.drafts < config.min_bucket_drafts:
                continue
            book.tables[key] = acc.table(min_share=config.min_adp_share)
        return book

    def table_for(self, draft: CorpusDraft) -> AdpTable | None:
        return self.tables.get(
            self.bucket_key(draft.season, draft.scoring_bucket)
        ) or self.tables.get(draft.season)


def spec_for(draft: CorpusDraft) -> DraftSpec:
    """Pick order from the draft's own picks (exact, traded picks included)."""
    order = [0] * draft.total_picks
    for pick in draft.picks:
        if pick.pick_no <= draft.total_picks:
            order[pick.pick_no - 1] = pick.team - 1
    return DraftSpec.build(
        teams=draft.teams,
        rounds=draft.rounds,
        roster_slots=draft.roster_slots,
        draft_type=draft.draft_type,
        reversal_round=draft.reversal_round,
        order=order,
    )


def universe_for(draft: CorpusDraft, table: AdpTable) -> Universe:
    size = universe_size_for(draft.total_picks, len(table.entries))
    return Universe.from_adp(table, size=size)
