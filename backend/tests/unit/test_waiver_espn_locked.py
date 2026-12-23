"""ESPN locks a player's roster spot once their game starts: they are never offered as
a drop (issue #725)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice
from ontheclock.waivers.live import LiveAdvice
from ontheclock.waivers.matchup import Game, WeekLines

EASTERN = ZoneInfo("America/New_York")


def at(day: str, clock: str) -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=EASTERN)


SUNDAY = at("2027-10-03", "08:00")
WEDNESDAY = at("2027-09-29", "08:00")
# Team 2 (BUF) played on Thursday; team 12 (KC) plays Sunday afternoon.
GAMES = WeekLines(
    {
        "BUF": Game(3, 44, True, at("2027-09-30", "20:15")),
        "KC": Game(3, 44, True, at("2027-10-03", "13:00")),
    },
    SUNDAY,
)


def player(pid: int, points: float, team: int = 12, **more: Any) -> dict[str, Any]:
    return {"id": pid, "fullName": f"P{pid}", "defaultPositionId": 2, "proTeamId": team,
            "projected": points, "seasonProjected": points * 10, **more}  # fmt: skip


def advice(bench: list[dict[str, Any]], now: datetime, period: int = 4) -> LiveAdvice:
    """A starter (1), a bench of ``bench`` and one good free agent (9)."""
    snapshot = EspnWaiverSnapshot.model_validate(
        {
            "season": 2027,
            "period": period,
            "teamId": 1,
            "lineupSlotCounts": {"2": 1, "20": len(bench)},
            "teams": [{"id": 1, "players": [1, *(p["id"] for p in bench)]}],
            "players": [player(1, 20), *bench, player(9, 40, status="FREEAGENT")],
            "lineup": [{"playerId": 1, "slotId": 2}],
        }
    )
    return espn_advice(snapshot, now, GAMES, now)


def drops(found: LiveAdvice) -> list[str]:
    return [m.drop.player_id for m in found.moves if m.drop is not None]


@pytest.mark.parametrize("flag", [True, False])
def test_a_bench_player_who_played_thursday_is_not_dropped(flag: bool) -> None:
    bench = [player(2, 1, team=2, rosterLocked=flag)]
    assert "2" not in drops(advice(bench, SUNDAY))
    assert drops(advice([player(2, 1, team=2)], WEDNESDAY)) == ["2"]


def test_the_flag_alone_is_enough() -> None:
    assert "2" not in drops(advice([player(2, 1, rosterLocked=True)], SUNDAY))
    assert drops(advice([player(2, 1)], SUNDAY)) == ["2"]


def test_the_next_best_drop_is_offered_instead() -> None:
    bench = [player(2, 1, team=2), player(3, 4)]
    assert drops(advice(bench, WEDNESDAY))[0] == "2"
    assert drops(advice(bench, SUNDAY))[0] == "3"


def test_a_started_starter_still_keeps_their_slot() -> None:
    thursday = at("2027-10-03", "14:00")
    found = advice([player(2, 4)], thursday)
    assert "1" in found.starters
    assert "1" not in drops(found)
