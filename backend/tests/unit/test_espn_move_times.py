"""ESPN moves with times, and the running week's, in "Lately" (#2049)."""

from __future__ import annotations

from typing import Any

from ontheclock.transactions.activity import espn_moves
from ontheclock.transactions.espn import EspnHistorySnapshot, without_later_weeks
from ontheclock.transactions.report import CardPlayer


def _move(week: int, player: int, at: int | None = None) -> dict[str, Any]:
    move: dict[str, Any] = {
        "kind": "free_agent",
        "week": week,
        "sides": [{"team": 1, "gets": [player], "gives": []}],
    }
    return move if at is None else move | {"at": at}


def _snapshot(**extra: Any) -> EspnHistorySnapshot:
    return EspnHistorySnapshot.model_validate(
        {
            "season": 2027,
            "lineupSlotCounts": {"2": 1},
            "weeks": [
                {"week": 1, "teams": [{"id": 1, "players": [1], "starters": [1], "points": {}}]}
            ],
            "moves": [],
            "players": [],
        }
        | extra
    )


def _order(snapshot: EspnHistorySnapshot) -> list[tuple[str, int | None]]:
    found = espn_moves([*snapshot.moves, *snapshot.running], lambda p: CardPlayer(p, p, None, None))
    return [(m.sides[0].gets[0].player_id, m.at_ms) for m in found]


def test_times_order_the_moves_and_the_running_week_comes_first() -> None:
    snapshot = _snapshot(
        moves=[_move(1, 10, at=5_000), _move(1, 11, at=2_000)], running=[_move(2, 12, at=9_000)]
    )
    assert _order(snapshot) == [("12", 9_000), ("10", 5_000), ("11", 2_000)]


def test_an_older_history_is_ordered_as_before() -> None:
    snapshot = _snapshot(moves=[_move(1, 10), _move(1, 11), _move(2, 12)])
    assert snapshot.running == []
    assert _order(snapshot) == [("12", None), ("11", None), ("10", None)]


def test_a_running_week_past_the_season_is_left_out() -> None:
    snapshot = _snapshot(finalScoringPeriod=1, running=[_move(2, 12, at=1)])
    assert without_later_weeks(snapshot).running == []
