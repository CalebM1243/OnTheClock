"""ESPN guillotine bids follow the same roster rules as the usual moves."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from ontheclock.waivers.elimination import league_advice
from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice
from tests.unit.test_waiver_guillotine_bids import _snapshot

EASTERN = ZoneInfo("America/New_York")
WEDNESDAY = datetime(2026, 12, 16, 12, 0, tzinfo=EASTERN)
SATURDAY = datetime(2026, 12, 19, 12, 0, tzinfo=EASTERN)
SUNDAY = datetime(2026, 12, 20, 12, 0, tzinfo=EASTERN)


def _with(player: int, **fields: Any) -> dict[str, Any]:
    raw = _snapshot().model_dump(by_alias=True)
    for entry in raw["players"]:
        if entry["id"] == player:
            entry.update(fields)
    return raw


def test_a_bid_never_drops_a_player_espn_has_locked() -> None:
    raw = _snapshot().model_dump(by_alias=True)
    raw["lineupSlotCounts"] = {"0": 1, "2": 2, "4": 2, "6": 1, "20": 1, "21": 1}
    raw["players"].append(
        {"id": 199, "fullName": "Thursday Bench", "defaultPositionId": 3, "proTeamId": 2,
         "projected": 3.0, "seasonProjected": 9.0, "seasonPerGame": 3.0, "rosterLocked": True}
    )  # fmt: skip
    raw["teams"][0]["players"].append(199)
    snapshot = EspnWaiverSnapshot.model_validate(raw)
    usual = espn_advice(snapshot, SATURDAY)
    assert "199" not in [m.drop.player_id for m in usual.moves if m.drop]  # the usual moves know
    shown = league_advice(snapshot, SATURDAY)
    assert shown.moves
    assert "199" not in [m.drop.player_id for m in shown.moves if m.drop]


def test_a_bid_leaves_room_for_a_player_who_must_leave_ir() -> None:
    snapshot = EspnWaiverSnapshot.model_validate(_with(150, injuryStatus="ACTIVE"))
    shown = league_advice(snapshot, WEDNESDAY)
    assert [r.player.player_id for r in shown.ir_returns] == ["150"]  # takes the last open spot
    assert shown.moves[0].drop is not None


def test_no_bids_while_a_locked_player_has_to_leave_ir() -> None:
    raw = _with(150, injuryStatus="ACTIVE", rosterLocked=True)
    shown = league_advice(EspnWaiverSnapshot.model_validate(raw), SUNDAY)
    assert shown.lock_hold == "ir"  # the page says nobody can be added
    assert shown.moves == ()


def test_every_bench_player_locked_gives_no_bids_and_says_why() -> None:
    raw = _snapshot().model_dump(by_alias=True)
    raw["lineupSlotCounts"][20] = 0  # no spare spot
    for entry in raw["players"]:
        if entry["id"] < 900:
            entry["rosterLocked"] = True
    shown = league_advice(EspnWaiverSnapshot.model_validate(raw), SATURDAY)
    assert shown.moves == ()
    assert shown.lock_hold == "drops"
