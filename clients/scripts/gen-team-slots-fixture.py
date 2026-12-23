"""Writes tests/fixtures/team-slots-10x15.json: what the server says is still open on
the team that made each pick of a recorded draft, for several lineups (the other teams'
open slots do not change with that pick).

The recorded draft is the backend's `mock_real_10x15` (10 teams, 15 rounds, snake). The
"open slots" come from the server's own `fill_lineup` (backend/src/ontheclock/engine/
lineup.py), so `tests/my-team.test.ts` can check that the client's laying out of a team
in its slots (src/core/my-team.ts) leaves the same slots open as the server does.

Run from the repository root (needs only pydantic):

    PYTHONPATH=backend/src uv run --no-project --with pydantic \
        python clients/scripts/gen-team-slots-fixture.py
"""

from __future__ import annotations

import json
from pathlib import Path

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.engine.lineup import fill_lineup

ROOT = Path(__file__).resolve().parents[2]
PICKS = ROOT / "backend/tests/fixtures/sleeper/mock_real_10x15/picks.json"
OUT = ROOT / "clients/tests/fixtures/team-slots-10x15.json"
TEAMS = 10
ROUNDS = 15

S = RosterSlot
# Each lineup lists its slots in the order a league's roster lists them; the bench makes
# the roster as long as the draft.
LINEUPS: dict[str, dict[RosterSlot, int]] = {
    "standard": {S.QB: 1, S.RB: 2, S.WR: 2, S.TE: 1, S.FLEX: 2, S.K: 1, S.DEF: 1},
    "superflex": {S.QB: 1, S.RB: 2, S.WR: 2, S.TE: 1, S.FLEX: 1, S.SUPER_FLEX: 1, S.K: 1, S.DEF: 1},
    "no_k_def": {S.QB: 1, S.RB: 2, S.WR: 3, S.TE: 1, S.FLEX: 1},
    "mixed_flex": {S.QB: 1, S.RB: 2, S.WR: 2, S.TE: 1, S.WRRB_FLEX: 1, S.REC_FLEX: 1, S.K: 1},
}


def requirements(slots: dict[RosterSlot, int]) -> RosterRequirements:
    bench = ROUNDS - sum(slots.values())
    return RosterRequirements(slots={**slots, S.BENCH: bench})


def team_of(pick_no: int) -> int:
    """The draft slot (1..10) picking `pick_no` in a snake draft."""
    rnd, within = divmod(pick_no - 1, TEAMS)
    return within + 1 if rnd % 2 == 0 else TEAMS - within


def main() -> None:
    picks = json.loads(PICKS.read_text())
    picks.sort(key=lambda p: p["pick_no"])
    out: dict[str, object] = {"teams": TEAMS, "rounds": ROUNDS, "lineups": {}}
    out["picks"] = [
        {
            "pickNo": p["pick_no"],
            "team": team_of(p["pick_no"]),
            "name": f"{p['metadata'].get('first_name', '')} {p['metadata'].get('last_name', '')}".strip(),
            "position": p["metadata"].get("position")
            if p["metadata"].get("position") in Position._value2member_map_
            else None,
        }
        for p in picks
    ]
    for name, slots in LINEUPS.items():
        req = requirements(slots)
        held: dict[int, list[Position | None]] = {t: [] for t in range(1, TEAMS + 1)}
        # After each pick, what the server says is open for the team that made it (the
        # other teams' open slots did not change).
        after = []
        for pick in out["picks"]:  # type: ignore[attr-defined]
            position = Position(pick["position"]) if pick["position"] else None
            held[pick["team"]].append(position)
            fill = fill_lineup(req, held[pick["team"]])
            after.append({s.value: n for s, n in fill.open_slots.items()})
        out["lineups"][name] = {  # type: ignore[index]
            "slots": {s.value: n for s, n in req.slots.items()},
            "openAfterPick": after,
        }
    OUT.write_text(json.dumps(out, separators=(",", ":")) + "\n")
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
