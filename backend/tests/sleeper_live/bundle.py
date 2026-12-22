"""Write the rehearsal for the nightly Sleeper mock draft test: two real recorded Sleeper
drafts, as a stand-in Sleeper plays them (clients/tests/sleeper-live/standin.mjs).

    python -m tests.sleeper_live.bundle OUT.json

- ``snake``: the real 10-team mock in ``tests/fixtures/sleeper/mock_real_10x15``, every
  pick as Sleeper's API listed it.
- ``auction``: a real 10-team PPR $200 league auction from the anonymized crawl
  (``tests/fixtures/sleeper/auction_real_10x15``: board columns, players and prices
  only), in the draft object Sleeper's API and page socket sent in a recorded auction
  mock (``clients/tests/fixtures/sleeper-auction-frames.json``). Each sale becomes the
  pick Sleeper's API lists for it (``metadata.amount`` a string, as Sleeper sends it).

Each comes with the projections Sleeper's projections endpoint serves for it. The player
names on the stand-in's picks are the truth the test checks our board against.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sleeper"


def load(folder: str, name: str) -> Any:
    return json.loads((FIXTURES / folder / name).read_text(encoding="utf-8"))


def our_seat(draft: dict[str, Any]) -> tuple[str, int]:
    """The person's account and board column: the one account in ``draft_order``
    (a mock's other teams are Sleeper's computer)."""
    (user, slot), *others = draft["draft_order"].items()
    assert not others, "a recorded mock has one person in it"
    return str(user), int(slot)


def snake() -> dict[str, Any]:
    draft = load("mock_real_10x15", "draft.json")
    picks = load("mock_real_10x15", "picks.json")
    user, slot = our_seat(draft)
    return {
        "draft": draft | {"status": "pre_draft"},
        "picks": sorted(picks, key=lambda p: int(p["pick_no"])),
        "myUser": user,
        "mySlot": slot,
        "projections": {"2026": load("mock_real_10x15", "projections_2026.json")},
    }


def auction() -> dict[str, Any]:
    draft = load("auction_real_10x15", "draft.json")
    sales = load("auction_real_10x15", "sales.json")
    rows = load("auction_real_10x15", "projections_2026.json")
    by_id = {row["player_id"]: row for row in rows}
    user, slot = our_seat(draft)
    teams = int(draft["settings"]["teams"])
    picks = []
    for number, sale in enumerate(sales, start=1):
        player = by_id[sale["playerId"]]["player"]
        picks.append(
            {
                "draft_id": draft["draft_id"],
                "pick_no": number,
                "round": math.ceil(number / teams),
                "draft_slot": sale["slot"],
                "roster_id": sale["slot"],
                "picked_by": user if sale["slot"] == slot else "",
                "player_id": sale["playerId"],
                "is_keeper": None,
                "metadata": {
                    "amount": str(sale["amount"]),
                    "first_name": player["first_name"],
                    "last_name": player["last_name"],
                    "position": player["position"],
                    "team": player["team"] or "",
                    "player_id": sale["playerId"],
                },
            }
        )
    return {
        "draft": draft,
        "picks": picks,
        "myUser": user,
        "mySlot": slot,
        "projections": {"2026": rows},
    }


def bundle() -> dict[str, Any]:
    return {"snake": snake(), "auction": auction()}


def main() -> None:
    Path(sys.argv[1]).write_text(json.dumps(bundle()), encoding="utf-8")


if __name__ == "__main__":
    main()
