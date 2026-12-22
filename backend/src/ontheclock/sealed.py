"""The sealed final-test drafts: a fixed slice of every season's drafts that routine
work never looks at, kept for the final test of a major go/no-go decision.

Drafts are cut three ways by a hash of the draft id, so a draft's place never depends
on the corpus, the run or the machine:

* the **tune** part (:data:`TUNE_SHARE`): backtests try settings on it;
* the **sealed** drafts (:data:`SEAL_SHARE` of the rest): left out of every backtest,
  of the pick model's held-out scores and of anything else a decision is made on,
  until a major decision opens them once (``backtest run --open-seal``);
* the **test** part (the rest): a setting chosen on the tune part is reported on it.

The tune part never holds sealed drafts, so the seal takes its share from the old test
part only. See docs/BACKTEST.md for the rule on opening it.

League seasons of :data:`ONE_LOOK_SEASONS` (whole crawled leagues, for the waiver and trade
tests) are cut two ways instead: the tune part may be read, everything else is shut until
the one run of docs/IN_SEASON_TEST_2026.md (:func:`is_shut`).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Protocol

TUNE_SHARE = 0.3
"""The share of the drafts in the tune part."""
SEAL_SHARE = 0.35
"""The share of the drafts outside the tune part that is sealed: about a quarter of all
drafts."""

ONE_LOOK_SEASONS = frozenset({"2026"})
"""Seasons whose crawled leagues answer one written list of questions, once. The seal was
set before any such league was crawled; a season is taken off this list in the pull
request that reports its run."""


class HasDraftHash(Protocol):
    @property
    def draft_hash(self) -> str: ...


def _draw(salt: str, draft_hash: str) -> float:
    """A fixed number in [0, 1) for ``draft_hash``, independent for each ``salt``."""
    digest = hashlib.sha256(f"0:{salt}:{draft_hash}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def in_tune_part(draft: HasDraftHash) -> bool:
    """Whether ``draft`` is in the backtests' tune part."""
    return _draw("part", draft.draft_hash) < TUNE_SHARE


def is_sealed(draft: HasDraftHash) -> bool:
    """Whether ``draft`` is in the sealed final-test set: outside the tune part, and in
    a fixed :data:`SEAL_SHARE` slice of the rest. A draft is sealed or not for good, in
    every season. Routine work never reads it, so a result on it is fresh when a major
    decision needs one."""
    if in_tune_part(draft):
        return False
    return _draw("seal", draft.draft_hash) < SEAL_SHARE


@dataclass(frozen=True)
class _League:
    draft_hash: str


def is_left_out(season: str, league_hash: str) -> bool:
    """Whether a backtest of crawled league seasons skips this league as sealed. A
    season of :data:`ONE_LOOK_SEASONS` has only the two parts of :func:`is_shut`, which
    :func:`~ontheclock.inseason.seasons.read_seasons` enforces: its one run reads
    everything outside the tune part, so nothing more is left out."""
    return season not in ONE_LOOK_SEASONS and is_sealed(_League(league_hash))


def is_shut(season: str, league_hash: str) -> bool:
    """Whether a crawled league season may not be read yet: its season is one of
    :data:`ONE_LOOK_SEASONS` and the league is outside the tune part (70% of leagues)."""
    return season in ONE_LOOK_SEASONS and not in_tune_part(_League(league_hash))
