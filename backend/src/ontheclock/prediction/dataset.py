"""Which corpus drafts are used, and for what.

* **Usable**: finished snake or linear drafts with every pick, in the size range and
  league kinds we model (auction is a later phase; mocks and dynasty are excluded by
  default).
* **ADP half vs model half**: each draft is assigned by a hash of its id to one of two
  disjoint sets. ADP comes only from the ADP half (and there only from drafts without
  kept players, up to the month of the draft it is used for); models are fitted and
  tested only on the model half, so a test draft never contributes to the ADP it is
  scored with.
* **Train vs test seasons**: models are fitted on earlier seasons and tested on a later
  one, like predicting a new year.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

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
    min_adp_drafts: int = 30
    """An ADP table is built only from at least this many drafts. A scoring format with
    fewer falls back to the season's table over all formats; with too few for that as
    well, the draft has no ADP and is left out."""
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


def hash_uniform(draft: CorpusDraft, purpose: str = "") -> float:
    """A number in [0, 1) fixed by the draft's id and ``purpose``. Splitting and sampling
    by it gives the same answer on every run and in any corpus order, and different
    purposes are independent of each other."""
    digest = hashlib.sha256(f"{purpose}:{draft.draft_hash}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def is_adp_draft(draft: CorpusDraft, share: float) -> bool:
    return hash_uniform(draft, "adp") < share


@dataclass
class AdpBook:
    """ADP tables per season and scoring bucket, as they stood in each month.

    A draft held in August must not be scored with an ADP that already knows what
    September drafts did (injuries, depth-chart news), so a draft with a known start
    month gets the table built from drafts up to and including that month:

    1. its season and scoring bucket as of its month (``2026/ppr@2026-08``);
    2. else its season as of its month, all scoring formats pooled (``2026@2026-08``);
    3. else nothing: the draft is left out rather than scored with later information.

    Drafts with kept players are not used for ADP at all (they are still fitted and
    tested on): with the best players off the board, everyone else goes earlier than
    they would in a full draft, which would pull the whole table forward.

    A draft with no start month (some sources don't have one) uses the whole-season
    tables (``2026/ppr``, then ``2026``), which also count the ADP drafts that have no
    month. Every table needs at least ``min_adp_drafts`` drafts. The same month still
    includes drafts held a few days later; the corpus keeps start times only to the
    month.
    """

    tables: dict[str, AdpTable] = field(default_factory=dict)
    keeper_drafts_skipped: int = 0
    """Drafts :meth:`build` left out because they had kept players (not saved)."""

    @staticmethod
    def key(season: str, bucket: str | None = None, month: str | None = None) -> str:
        base = season if bucket is None else f"{season}/{bucket}"
        return base if month is None else f"{base}@{month}"

    @classmethod
    def build(cls, drafts: Iterable[CorpusDraft], config: DatasetConfig) -> AdpBook:
        # One accumulator per (season, bucket or all, month or unknown).
        monthly: dict[tuple[str, str | None], dict[str | None, AdpAccumulator]] = {}
        skipped = 0
        for draft in drafts:
            if any(pick.is_keeper for pick in draft.picks):
                skipped += 1
                continue
            for bucket in (draft.scoring_bucket, None):
                by_month = monthly.setdefault((draft.season, bucket), {})
                by_month.setdefault(draft.start_month, AdpAccumulator()).add(draft)
        book = cls(keeper_drafts_skipped=skipped)
        for (season, bucket), by_month in monthly.items():
            whole = AdpAccumulator(cls.key(season, bucket))
            running = AdpAccumulator()
            for month in sorted(m for m in by_month if m is not None):
                running.absorb(by_month[month])
                whole.absorb(by_month[month])
                if running.drafts >= config.min_adp_drafts:
                    running.key = cls.key(season, bucket, month)
                    book.tables[running.key] = running.table(min_share=config.min_adp_share)
            if None in by_month:
                whole.absorb(by_month[None])
            if whole.drafts >= config.min_adp_drafts:
                book.tables[whole.key] = whole.table(min_share=config.min_adp_share)
        return book

    def to_dict(self) -> dict[str, Any]:
        return {key: table.model_dump(mode="json") for key, table in self.tables.items()}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AdpBook:
        return cls({key: AdpTable.model_validate(value) for key, value in data.items()})

    def table_for(self, draft: CorpusDraft) -> AdpTable | None:
        return self.lookup(draft.season, draft.scoring_bucket, draft.start_month)

    def lookup(self, season: str, bucket: str, month: str | None) -> AdpTable | None:
        """The table for a draft of ``season`` and ``bucket`` held in ``month``."""
        if month is None:
            keys = [self.key(season, bucket), self.key(season)]
        else:
            # The latest month on record at or before ``month`` (a month with no ADP
            # drafts of its own still has everything that came before it).
            keys = []
            for base in (self.key(season, bucket), self.key(season)):
                prefix = f"{base}@"
                months = [k[len(prefix) :] for k in self.tables if k.startswith(prefix)]
                earlier = [m for m in months if m <= month]
                if earlier:
                    keys.append(f"{prefix}{max(earlier)}")
        return next((self.tables[k] for k in keys if k in self.tables), None)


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
