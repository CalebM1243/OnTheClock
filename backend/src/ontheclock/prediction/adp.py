"""Average draft position (ADP) and its spread, computed from the corpus.

ADP is stored in **12-team pick units** so drafts of different sizes can be pooled: a
player taken at pick 30 of a 10-team draft counts as pick 36. A draft of ``T`` teams
expects the player at ``adp12 * T / 12``. Players a draft didn't take count as taken
just after its last pick (censored), so a player drafted in only half the drafts gets a
late ADP instead of an optimistic one.

ADP is computed separately per season and scoring bucket (``ppr``, ``half``, ``std``,
``-sf`` for superflex), from a different set of drafts than the ones the models are
fitted or tested on (see :mod:`ontheclock.prediction.dataset`).
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ontheclock.domain.enums import Position
from ontheclock.prediction.corpus import CorpusDraft

REFERENCE_TEAMS = 12
MIN_SD = 1.0
"""Floor on the spread, in 12-team picks: even a consensus first pick isn't certain."""


class AdpEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    player_id: str
    name: str = ""
    position: Position | None = None
    nfl_team: str | None = None
    adp: float = Field(gt=0)
    """Mean draft position, 12-team pick units (censored at the end of each draft)."""
    sd: float = Field(ge=0)
    drafted_share: float = Field(ge=0, le=1)
    """Share of drafts in which the player was taken."""


class AdpTable(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str
    """What the table covers, e.g. ``2026/ppr``."""
    drafts: int
    entries: tuple[AdpEntry, ...]
    """Sorted by ADP, best first."""

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=1))

    @classmethod
    def load(cls, path: Path) -> AdpTable:
        return cls.model_validate(json.loads(path.read_text()))


@dataclass(slots=True)
class _Acc:
    name: str = ""
    position: Position | None = None
    nfl_team: str | None = None
    total: float = 0.0
    total_sq: float = 0.0
    drafted: int = 0


class AdpAccumulator:
    """Streams drafts in, produces an :class:`AdpTable` (one pass, bounded memory)."""

    def __init__(self, key: str = "") -> None:
        self.key = key
        self._acc: dict[str, _Acc] = defaultdict(_Acc)
        self._n = 0
        self._sum_end = 0.0
        self._sum_end_sq = 0.0

    @property
    def drafts(self) -> int:
        return self._n

    def add(self, draft: CorpusDraft) -> None:
        scale = REFERENCE_TEAMS / draft.teams
        end = (draft.total_picks + 1) * scale
        self._n += 1
        self._sum_end += end
        self._sum_end_sq += end * end
        seen: set[str] = set()
        for pick in draft.picks:
            if pick.is_keeper or pick.player_id in seen:
                continue
            seen.add(pick.player_id)
            a = self._acc[pick.player_id]
            value = pick.pick_no * scale
            a.total += value
            a.total_sq += value * value
            a.drafted += 1
            a.name = a.name or pick.name
            a.position = a.position or pick.position
            a.nfl_team = pick.nfl_team or a.nfl_team

    def table(self, *, min_share: float = 0.05) -> AdpTable:
        """Players taken in fewer than ``min_share`` of the drafts are left out (they
        are noise, and the censoring would dominate their mean)."""
        n = self._n
        if n == 0:
            return AdpTable(key=self.key, drafts=0, entries=())
        # Each player's undrafted drafts count at that draft's end.
        mean_end = self._sum_end / n
        mean_end_sq = self._sum_end_sq / n
        entries: list[AdpEntry] = []
        for player_id, a in self._acc.items():
            share = a.drafted / n
            if share < min_share:
                continue
            missing = n - a.drafted
            mean = (a.total + missing * mean_end) / n
            var = max((a.total_sq + missing * mean_end_sq) / n - mean * mean, 0.0)
            entries.append(
                AdpEntry(
                    player_id=player_id,
                    name=a.name,
                    position=a.position,
                    nfl_team=a.nfl_team,
                    adp=round(mean, 3),
                    sd=round(max(math.sqrt(var), MIN_SD), 3),
                    drafted_share=round(share, 4),
                )
            )
        entries.sort(key=lambda e: (e.adp, e.player_id))
        return AdpTable(key=self.key, drafts=n, entries=tuple(entries))


def compute_adp(
    drafts: Iterable[CorpusDraft], *, key: str = "", min_share: float = 0.05
) -> AdpTable:
    """ADP over ``drafts``."""
    acc = AdpAccumulator(key)
    for draft in drafts:
        acc.add(draft)
    return acc.table(min_share=min_share)
