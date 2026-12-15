"""Which dynasty drafts are startups and which are rookie drafts, and their ADP.

A dynasty league drafts twice in its life: once at the start, every player on the
board (the **startup**), and then every year a short draft of that year's rookies only
(the **rookie draft**). They are different markets: a rookie drafted 3rd in a rookie
draft can go 40th in a startup, so their ADP is kept apart.

**How a draft is told apart.** By what was taken, not by settings alone: the share of
picks that are players in their rookie season (a rookie's rookie season is the season
of the draft). Sleeper's own ``player_type`` setting is recorded next to it (counted in
:class:`Split`) so that what it means can be checked on real drafts, but nothing
depends on it. A draft counts as dynasty if its league is a dynasty league or its room
ran on dynasty rankings (the scoring label names dynasty, e.g. ``dynasty_ppr``).

* rookie draft: at least :data:`ROOKIE_SHARE` of its picks are rookies;
* startup: at most :data:`STARTUP_ROOKIE_SHARE` are, and the board has at least as
  many rounds as the lineup has starting slots;
* anything in between (a rookie draft with a few veterans dropped back in, a
  supplemental draft) is counted and left out.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from ontheclock.domain.enums import LeagueKind
from ontheclock.prediction.adp import AdpAccumulator, AdpTable
from ontheclock.prediction.corpus import CorpusDraft

VETERANS_ONLY = 2
"""Sleeper's ``player_type`` for a board without rookies. Read off the dynasty crawl of
12-14: of the kept drafts with ``player_type`` 1, 5,165 were short boards and 38 full
(1 = rookies only); with 2, 770 were full and 90 short (2 = veterans only); 0 = all."""
ROOKIE_SHARE = 0.8
STARTUP_ROOKIE_SHARE = 0.3
MAX_FILE_BYTES = 50_000_000


class DraftKind(StrEnum):
    STARTUP = "startup"
    ROOKIE = "rookie"
    MIXED = "mixed"
    """Dynasty, but neither: left out."""
    NOT_DYNASTY = "not dynasty"


def rookie_seasons(players: Mapping[str, Mapping[str, object]], snapshot: int) -> dict[str, int]:
    """Each player's rookie season from Sleeper's player list, by player id.

    The list's ``metadata.rookie_year`` where it is given; else the list's
    ``years_exp`` counted back from ``snapshot``, the season the list was saved in.
    Players with neither are left out (their picks count as not rookies).
    """
    seasons: dict[str, int] = {}
    for player_id, player in players.items():
        metadata = player.get("metadata")
        year = metadata.get("rookie_year") if isinstance(metadata, Mapping) else None
        if isinstance(year, str) and year.isdecimal() and len(year) <= 4:
            seasons[player_id] = int(year)
            continue
        experience = player.get("years_exp")
        if isinstance(experience, int) and not isinstance(experience, bool) and experience >= 0:
            seasons[player_id] = snapshot - experience
    return seasons


def load_rookie_seasons(path: Path, snapshot: int) -> dict[str, int]:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"{path} is larger than {MAX_FILE_BYTES} bytes")
    players = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(players, dict):
        raise ValueError(f"{path}: not Sleeper's player list (an object by player id)")
    return rookie_seasons(players, snapshot)


def is_dynasty(draft: CorpusDraft) -> bool:
    label = (draft.scoring_type or "").lower()
    return draft.league_kind is LeagueKind.DYNASTY or label.startswith("dynasty")


def rookie_share(draft: CorpusDraft, rookies: Mapping[str, int]) -> float:
    """Share of the draft's picks (kept players aside) that are in their rookie season."""
    season = int(draft.season)
    picks = [pick for pick in draft.picks if not pick.is_keeper]
    if not picks:
        return 0.0
    return sum(rookies.get(pick.player_id) == season for pick in picks) / len(picks)


def starting_slots(draft: CorpusDraft) -> int:
    return sum(count for slot, count in draft.roster_slots.items() if slot.is_starter)


def classify(draft: CorpusDraft, rookies: Mapping[str, int]) -> DraftKind:
    if not is_dynasty(draft):
        return DraftKind.NOT_DYNASTY
    share = rookie_share(draft, rookies)
    if share >= ROOKIE_SHARE:
        return DraftKind.ROOKIE
    if share <= STARTUP_ROOKIE_SHARE and draft.rounds >= starting_slots(draft):
        return DraftKind.STARTUP
    return DraftKind.MIXED


@dataclass
class Split:
    """Dynasty ADP tables by kind of draft, season and scoring bucket, and what was
    counted on the way."""

    accumulators: dict[tuple[str, str, str], AdpAccumulator] = field(default_factory=dict)
    kinds: Counter[DraftKind] = field(default_factory=Counter)
    player_types: Counter[tuple[DraftKind, int | None]] = field(default_factory=Counter)
    """(kind, Sleeper's ``player_type``) -> drafts: what the setting means."""
    keeper_drafts: int = 0
    """Drafts left out of ADP because players were kept (a later startup of a league
    that kept its players is not a full board)."""

    def add(self, draft: CorpusDraft, rookies: Mapping[str, int]) -> DraftKind:
        kind = classify(draft, rookies)
        self.kinds[kind] += 1
        if kind is DraftKind.NOT_DYNASTY:
            return kind
        self.player_types[(kind, draft.platform_player_type)] += 1
        if kind is DraftKind.MIXED:
            return kind
        if any(pick.is_keeper for pick in draft.picks):
            self.keeper_drafts += 1
            return kind
        label = str(kind)
        if kind is DraftKind.STARTUP and draft.platform_player_type == VETERANS_ONLY:
            # No rookies on the board: their ADP would read as "never taken".
            label = "startup-veterans"
        key = (label, draft.season, draft.scoring_bucket)
        if key not in self.accumulators:
            self.accumulators[key] = AdpAccumulator(
                f"{label}/{draft.season}/{draft.scoring_bucket}"
            )
        self.accumulators[key].add(draft)
        return kind

    def tables(self, *, min_drafts: int = 1, min_share: float = 0.05) -> list[AdpTable]:
        """One table per kind, season and bucket with at least ``min_drafts`` drafts."""
        out = [acc.table(min_share=min_share) for _, acc in sorted(self.accumulators.items())]
        return [table for table in out if table.drafts >= min_drafts]


def split_drafts(drafts: Iterable[CorpusDraft], rookies: Mapping[str, int]) -> Split:
    split = Split()
    for draft in drafts:
        split.add(draft, rookies)
    return split
