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
"""

from __future__ import annotations

import hashlib
from typing import Protocol

TUNE_SHARE = 0.3
"""The share of the drafts in the tune part."""
SEAL_SHARE = 0.35
"""The share of the drafts outside the tune part that is sealed: about a quarter of all
drafts."""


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
