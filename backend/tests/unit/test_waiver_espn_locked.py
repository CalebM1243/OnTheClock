"""ESPN locks a player's roster spot once their game starts: they are never offered as
a drop (issue #725)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ontheclock.domain.enums import Position
from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice
from ontheclock.waivers.live import LiveAdvice, LivePlayer, advise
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


def bench(
    mine: list[dict[str, Any]],
    now: datetime,
    *,
    reserve: tuple[int, ...] = (),
    spots: int = 2,
    free: str = "FREEAGENT",
) -> LiveAdvice:
    """A starter (1), ``mine`` beside them on a bench of ``spots - 1``, an IR slot."""
    snapshot = EspnWaiverSnapshot.model_validate(
        {
            "season": 2027,
            "period": 4,
            "teamId": 1,
            "lineupSlotCounts": {"2": 1, "20": spots - 1, "21": 1},
            "teams": [{"id": 1, "players": [p["id"] for p in mine], "reserve": list(reserve)}],
            "players": [*mine, player(9, 40, status=free)],
            "lineup": [{"playerId": 1, "slotId": 2}],
        }
    )
    return espn_advice(snapshot, now, GAMES, now)


@pytest.mark.parametrize(("team", "moved"), [(12, True), (2, False)])
def test_a_locked_player_is_not_moved_to_injured_reserve(team: int, moved: bool) -> None:
    out = player(2, 8, team=team, injuryStatus="OUT")
    found = bench([player(1, 20), out], SUNDAY)
    assert any(m.to_ir is not None for m in found.moves) is moved


def test_a_locked_player_in_injured_reserve_stops_every_add() -> None:
    hurt = player(2, 8, team=2, injuryStatus="ACTIVE")
    found = bench([player(1, 20), hurt], SUNDAY, reserve=(2,), spots=3)
    assert (found.moves, found.ir_returns, found.lock_hold) == ((), (), "ir")
    assert found.stream_pool is None
    later = bench([player(1, 20), hurt], WEDNESDAY, reserve=(2,), spots=3)
    assert [r.player.player_id for r in later.ir_returns] == ["2"]
    assert later.moves != ()


def test_nobody_left_to_drop_is_said_to_be_the_locks() -> None:
    mine = [player(1, 20, team=2), player(2, 1, team=2)]
    night = at("2027-10-03", "21:00")
    found = bench(mine, night, free="WAIVERS")
    assert (found.moves, found.lock_hold) == ((), "drops")
    assert bench(mine, WEDNESDAY).lock_hold == ""


def test_someone_idle_who_is_not_locked_can_still_make_way() -> None:
    """A player with no game isn't locked, so the note must not read as if everyone were."""
    idle = player(3, 0, team=30, seasonProjected=450)
    mine = [player(1, 20, team=2), player(2, 1, team=2), idle]
    snapshot = EspnWaiverSnapshot.model_validate(
        {
            "season": 2027,
            "period": 4,
            "teamId": 1,
            "lineupSlotCounts": {"2": 2, "20": 1, "21": 1},
            "teams": [{"id": 1, "players": [1, 2, 3]}],
            "players": [*mine, player(9, 40, status="WAIVERS")],
            "lineup": [{"playerId": 1, "slotId": 2}],
        }
    )
    night = at("2027-10-03", "21:00")
    found = espn_advice(snapshot, night, GAMES, night)
    assert (found.moves, found.lock_hold) == ((), "open")


def test_a_quiet_week_with_locks_blames_nothing() -> None:
    assert advice([player(2, 90, team=2)], SUNDAY).lock_hold == ""


@pytest.mark.parametrize(("frozen", "dropped"), [(set[str](), ["rb2"]), ({"rb2"}, ["wr"])])
def test_a_drop_forced_to_one_position_is_not_a_locked_player(
    frozen: set[str], dropped: list[str]
) -> None:
    def man(pid: str, pos: Position, points: float) -> LivePlayer:
        return LivePlayer(pid, pid, pos, "KC", None, points, points)

    players = [
        man("rb1", Position.RB, 20),
        man("rb2", Position.RB, 4),
        man("wr", Position.WR, 1),
        man("new", Position.RB, 15),
    ]
    found = advise(
        week=4,
        roster_positions=["RB", "RB", "BN"],
        roster=["rb1", "rb2", "wr"],
        rostered=frozenset({"rb1", "rb2", "wr"}),
        players={p.player_id: p for p in players},
        budget_left=None,
        projections_at=None,
        position_limits={Position.RB: 2},
        frozen=frozenset(frozen),
    )
    assert drops(found) == dropped


def test_a_locked_team_with_nothing_useful_to_add_is_told_no_add_is_worth_it() -> None:
    mine = [player(1, 90, team=2), player(2, 80, team=2)]
    found = bench(mine, at("2027-10-03", "21:00"))
    assert (found.moves, found.lock_hold) == ((), "")
