"""Pull the auction drafts out of a corpus, to check auction prices against what real
Sleeper rooms paid (``ontheclock predict auctions``).

Read-only on the corpus. The output keeps, per auction: season, start week, teams,
rounds, budget, scoring format, roster slots, and each sale as ``[pick number, team
slot, player id, position, price, keeper]``. Draft ids stay hashed as the corpus has
them; the corpus holds no manager names. Formerly ``data/tools/corpus_auctions.py``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Any

from ontheclock.domain.enums import DraftType
from ontheclock.prediction.corpus import CorpusDraft


def export_auctions(drafts: Iterable[CorpusDraft]) -> tuple[list[dict[str, Any]], int]:
    """The auction drafts (each once) and how many drafts were read."""
    seen: set[str] = set()
    kept: list[dict[str, Any]] = []
    total = 0
    for draft in drafts:
        total += 1
        if draft.draft_type is not DraftType.AUCTION or draft.draft_hash in seen:
            continue
        seen.add(draft.draft_hash)
        kept.append(
            {
                "draft_hash": draft.draft_hash,
                "mock": draft.league_hash is None,
                "season": draft.season,
                "start_week": draft.start_week,
                "league_kind": draft.league_kind.value,
                "best_ball": draft.best_ball,
                "teams": draft.teams,
                "rounds": draft.rounds,
                "budget": draft.auction_budget,
                "scoring_type": draft.scoring_type,
                "ppr": draft.ppr,
                "superflex": draft.superflex,
                "te_premium": draft.te_premium,
                "roster_slots": {slot.value: n for slot, n in draft.roster_slots.items()},
                "picks": [
                    [
                        p.pick_no,
                        p.team,
                        p.player_id,
                        None if p.position is None else p.position.value,
                        p.amount,
                        p.is_keeper,
                    ]
                    for p in draft.picks
                ],
            }
        )
    return kept, total


def summary(kept: list[dict[str, Any]], total: int) -> list[str]:
    lines = [f"{total} drafts, {len(kept)} auctions"]
    if not kept:
        return lines
    priced = [d for d in kept if any(p[4] is not None for p in d["picks"])]
    lines.append(f"auctions with prices on their picks: {len(priced)} of {len(kept)}")
    by = Counter((d["season"], "mock" if d["mock"] else "league") for d in kept)
    lines += [f"  {season} {kind}: {n}" for (season, kind), n in sorted(by.items())]
    budgets = Counter(d["budget"] for d in kept)
    lines.append("budgets: " + ", ".join(f"${b}: {n}" for b, n in budgets.most_common(6)))
    formats = Counter(
        f"{d['teams']}t {'sf' if d['superflex'] else '1qb'} ppr={d['ppr']}" for d in kept
    )
    lines.append("formats: " + ", ".join(f"{f}: {n}" for f, n in formats.most_common(6)))
    shares = sorted(
        sum(p[4] or 0 for p in d["picks"] if not p[5]) / (d["budget"] * d["teams"])
        for d in priced
        if d["budget"]
    )
    if shares:
        mid = shares[len(shares) // 2]
        lines.append(
            f"money spent / all budgets: median {mid:.0%}, "
            f"range {shares[0]:.0%} to {shares[-1]:.0%}"
        )
    return lines
