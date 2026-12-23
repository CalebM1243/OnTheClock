"""IR slots on the live waiver page: take out who may not stay, use an empty one (#500)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from ontheclock.domain.enums import Position
from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.ir_slots import ir_allowed
from ontheclock.waivers.live import (
    LiveAdvice,
    LiveKnowledge,
    LivePlayer,
    Trending,
    _activate,
    advise,
)
from ontheclock.waivers.replay import SeatView, lineup_seats
from ontheclock.waivers.service import _injured_reserve
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import LEAGUE, ROUTE, _api, league  # noqa: F401

SNAPSHOT = Path(__file__).parent.parent / "fixtures/espn/league/snapshots/waivers.json"
AT = datetime(2026, 12, 15, 12, tzinfo=UTC)
POSITIONS = ["QB", "RB", "WR", "FLEX", "BN", "IR"]


def _player(pid: str, pos: Position, pts: float, status: str | None = None) -> LivePlayer:
    return LivePlayer(pid, pid, pos, "KC", status, pts, pts)


PLAYERS = {
    p.player_id: p
    for p in [
        _player("q1", Position.QB, 20),
        _player("r1", Position.RB, 14),
        _player("w1", Position.WR, 12),
        _player("r2", Position.RB, 9),
        _player("w2", Position.WR, 2),
        _player("hurt", Position.RB, 0, "Out"),
        _player("back", Position.RB, 13),
        _player("hurt2", Position.WR, 0, "Out"),
        _player("maybe", Position.RB, 5, "Doubtful"),
        _player("scrub", Position.WR, 1),
        _player("fa", Position.RB, 25),
    ]
}
FULL = ["q1", "r1", "w1", "r2", "w2"]


def _advise(roster: list[str], **ir: Any) -> LiveAdvice:
    mine = [*roster, *ir.get("returning", ())]
    return advise(
        week=9, roster_positions=POSITIONS, roster=roster,
        rostered=frozenset(mine), players=PLAYERS, budget_left=None, projections_at=None,
        trending=Trending({"fa": 100}, AT), **ir,
    )  # fmt: skip


def _ids(move: Any) -> tuple[str | None, str | None]:
    return (
        None if move.drop is None else move.drop.player_id,
        None if move.to_ir is None else move.to_ir.player_id,
    )


def test_a_healthy_player_comes_out_of_ir_with_the_cheapest_drop() -> None:
    advice = _advise(FULL, returning=["back"])
    [back] = advice.ir_returns
    # Neither r2 nor w2 starts. A far better RB is free and no better WR is, so r2 (9 a
    # game) is worth less to hold than w2 (2).
    assert (back.player.player_id, _ids(back)) == ("back", ("r2", None))
    # He is on the team again: in this week's lineup and listed; r2 still is until cut.
    assert "back" in advice.starters
    assert {p.player_id for p in advice.roster} == {*FULL, "back"}
    # Moves come after: the cut player isn't offered as a drop a second time.
    assert all(m.drop is None or m.drop.player_id != "r2" for m in advice.moves)


def test_no_drop_when_there_is_room() -> None:
    [back] = _advise(FULL[:-1], returning=["back"]).ir_returns
    assert _ids(back) == (None, None)


def test_an_injured_bench_player_takes_his_ir_slot() -> None:
    advice = _advise([*FULL[:-1], "hurt"], returning=["back"], stash=["hurt"])
    [back] = advice.ir_returns
    assert _ids(back) == (None, "hurt")  # nobody is cut
    assert all(_ids(m)[0] != "hurt" for m in advice.moves)  # he takes no spot to free
    assert all(_ids(m)[1] is None for m in advice.moves)  # and the slot is taken


def test_an_open_ir_slot_makes_the_room_for_an_add() -> None:
    roster = [*FULL[:-1], "hurt"]
    without = _advise(roster)
    assert _ids(without.moves[0])[0] is not None
    advice = _advise(roster, stash=["hurt"], open_ir=1)
    assert _ids(advice.moves[0]) == (None, "hurt")
    assert advice.moves[0].gain >= without.moves[0].gain
    assert all(_ids(m)[1] is None for m in advice.moves[1:])  # one slot, used once
    assert all(_ids(m)[0] != "hurt" for m in advice.moves)
    [trend] = advice.trending
    assert _ids(trend) == (None, "hurt")


def _after(
    roster: list[str], returning: list[str], stash: list[str], open_ir: int = 0
) -> tuple[set[str], tuple[str, ...], list[tuple[str | None, str | None]]]:
    """``_activate`` on a five-man roster: who is on it, who may still go to IR, and
    each return's drop and IR move."""
    view = SeatView(
        week=9,
        remaining=(9, 10, 11, 12),
        roster=frozenset(roster),
        free=frozenset(),
        budget=None,
        roster_cap=5,
        seats=lineup_seats(POSITIONS),
        positions={p: x.position for p, x in PLAYERS.items() if x.position is not None},
        knowledge=LiveKnowledge(9, PLAYERS),
    )
    after, back = _activate(view, returning, stash, open_ir, PLAYERS, Helper())
    return set(after.roster), after.stash, [_ids(r) for r in back]


def test_a_return_frees_a_slot_that_a_later_move_may_use() -> None:
    roster = ["q1", "r1", "w1", "hurt"]
    on, waiting, ids = _after(roster, ["back"], ["hurt"])
    assert (on, waiting, ids) == ({*roster, "back"}, ("hurt",), [(None, None)])


def test_a_slot_taken_at_once_is_not_offered_again() -> None:
    roster = ["q1", "r1", "w1", "hurt", "hurt2"]
    on, waiting, ids = _after(roster, ["back"], ["hurt", "hurt2"])
    assert on == {"q1", "r1", "w1", "hurt2", "back"}
    assert (waiting, ids) == ((), [(None, "hurt")])


def test_a_dropped_player_is_gone() -> None:
    on, waiting, ids = _after(FULL, ["back"], [])
    assert (on, waiting, ids) == ({"q1", "r1", "w1", "r2", "back"}, (), [("w2", None)])


def test_the_returning_player_may_be_the_one_to_cut() -> None:
    on, _, ids = _after(["q1", "r1", "w1", "r2", "back"], ["scrub"], [])
    assert ids == [("scrub", None)]
    assert "scrub" not in on


def test_a_second_return_never_cuts_the_first() -> None:
    roster = ["q1", "r1", "w1", "r2"]
    # "maybe" comes back into the open spot; then the roster is full, and although
    # he is worth less than anyone but "scrub", he is not the one to cut.
    on, _, ids = _after(roster, ["maybe", "scrub"], [])
    assert ids == [(None, None), ("scrub", None)]
    assert "maybe" in on


def test_a_player_who_may_still_play_is_not_sent_to_ir() -> None:
    roster = [*FULL[:-1], "maybe"]
    players = {**PLAYERS, "maybe": _player("maybe", Position.RB, 5, "Questionable")}
    advice = advise(
        week=9, roster_positions=POSITIONS, roster=roster, rostered=frozenset(roster),
        players=players, budget_left=None, projections_at=None,
        trending=Trending({"fa": 100}, AT), stash=["maybe"], open_ir=1,
    )  # fmt: skip
    assert all(m.to_ir is None for m in advice.moves)


def test_no_slot_and_nobody_to_move_change_nothing() -> None:
    roster = [*FULL[:-1], "hurt"]
    assert _advise(roster, stash=["hurt"], open_ir=0) == _advise(roster)
    assert _advise(FULL, open_ir=2) == _advise(FULL)
    # A spot is already free: nobody needs to move to IR.
    assert _ids(_advise(FULL[:-2], stash=[], open_ir=1).moves[0]) == (None, None)


@pytest.mark.parametrize("setting", ["out", "doubtful", "sus", "na", "cov", "dnr"])
def test_each_sleeper_setting_lets_its_status_in_or_not(setting: str) -> None:
    on = {f"reserve_allow_{setting}": 1.0}
    assert ir_allowed(setting.title(), on) is True
    assert ir_allowed(setting.title(), {f"reserve_allow_{setting}": 0.0}) is False
    assert ir_allowed(setting.title(), {}) is None  # not said: nothing claimed


def test_sleeper_statuses_that_never_depend_on_a_setting() -> None:
    assert ir_allowed("IR", {}) is True
    assert ir_allowed("PUP", {}) is True
    assert ir_allowed(None, {}) is False
    assert ir_allowed("Questionable", {}) is False
    assert ir_allowed("Something new", {}) is None


def test_who_must_leave_and_who_may_go_on_sleeper() -> None:
    team = {"players": ["q1", "hurt", "back", "gone", "taxi"],
            "reserve": ["back", "gone"], "taxi": ["taxi"]}  # fmt: skip
    settings = {"reserve_slots": 3.0, "reserve_allow_out": 1.0}
    # "gone" has no projection row, so no status: nothing is said about him.
    assert _injured_reserve(team, settings, PLAYERS) == (["back"], ["hurt"], 1)
    assert _injured_reserve(team, {"reserve_slots": 2.0}, PLAYERS) == (["back"], [], 0)
    assert _injured_reserve(team, {}, PLAYERS) == (["back"], [], 0)


def test_the_sleeper_route_says_to_take_him_out(league: FakeSleeperAPI) -> None:  # noqa: F811
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[0] |= {"reserve": ["r1"]}
    with _api() as api:
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    [back] = body["irReturns"]
    assert back["player"]["playerId"] == "r1"
    assert "r1" in body["starters"]


def _real(team: int, **changes: Any) -> LiveAdvice:
    raw = json.loads(SNAPSHOT.read_text(encoding="utf-8")) | {"teamId": team} | changes
    return espn_advice(EspnWaiverSnapshot.model_validate(raw), AT)


def test_the_real_league_has_one_team_that_must_act() -> None:
    notices = {team: _real(team).ir_returns for team in range(1, 13)}
    [team] = [t for t, n in notices.items() if n]
    [back] = notices[team]
    assert team == 11
    assert (back.player.name, back.player.injury) == ("Quinshon Judkins", "Questionable")
    assert back.drop is not None
    # Questionable: he counts for less than the number ESPN shows.
    assert back.player.share == 0.63


def test_the_real_league_uses_the_open_slot_instead_of_a_drop() -> None:
    raw = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    taken = {p for t in raw["teams"] for p in t["players"]}
    players = [
        p if p["id"] in taken or p["defaultPositionId"] != 2 else p | {"projected": 40.0}
        for p in raw["players"]
    ]
    move = _real(7, players=players).moves[0]  # Out player on the bench, IR slot empty
    assert move.drop is None
    assert move.to_ir is not None
    assert move.to_ir.name == "Colston Loveland"


@pytest.mark.parametrize("status", ["INJURY_RESERVE", "OUT", "SOMETHING_NEW", None])
def test_a_player_who_is_still_out_stays_where_he_is(status: str | None) -> None:
    raw = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    [held] = next(t for t in raw["teams"] if t["id"] == 11)["reserve"]
    players = [p | {"injuryStatus": status} if p["id"] == held else p for p in raw["players"]]
    assert _real(11, players=players).ir_returns == ()


def test_a_star_out_for_the_whole_horizon_is_not_the_cut() -> None:
    """He costs the next four weeks' lineups nothing, like the bench, and scores less
    over them than anyone: what he is worth to hold is what keeps him."""

    class StarBackLater(LiveKnowledge):
        def outlook(self, player_id: str, week: int, now: int) -> float:
            if player_id == "star":
                return 0.0 if week < 13 else 20.0
            return super().outlook(player_id, week, now)

    players = {**PLAYERS, "star": _player("star", Position.RB, 20, "IR")}
    roster = ["q1", "r1", "w1", "r2", "star"]
    view = SeatView(
        week=9,
        remaining=tuple(range(9, 18)),
        roster=frozenset(roster),
        free=frozenset({"scrub"}),
        budget=None,
        roster_cap=5,
        seats=lineup_seats(POSITIONS),
        positions={p: x.position for p, x in players.items() if x.position is not None},
        knowledge=StarBackLater(9, players),
    )
    _, [back] = _activate(view, ["w2"], [], 0, players, Helper())
    assert back.drop is not None
    assert back.drop.player_id != "star"


def test_a_player_just_moved_to_an_open_ir_slot_is_never_a_later_drop() -> None:
    """He is worth nothing to hold, so he would be the first drop if he still took a
    spot."""
    players = {
        **PLAYERS,
        "hurt": LivePlayer("hurt", "hurt", Position.RB, "KC", "Out", 0.0, 0.0),
        "fa2": _player("fa2", Position.WR, 24),
    }
    roster = [*FULL[:-1], "hurt"]
    advice = advise(
        week=9, roster_positions=POSITIONS, roster=roster, rostered=frozenset(roster),
        players=players, budget_left=None, projections_at=None, stash=["hurt"], open_ir=1,
    )  # fmt: skip
    first, second, *_ = advice.moves
    assert _ids(first) == (None, "hurt")
    assert second.drop is not None
    assert all(_ids(m)[0] != "hurt" for m in advice.moves)


def test_a_player_back_from_ir_who_is_not_listed_is_known_to_the_outlook() -> None:
    players = {p: x for p, x in PLAYERS.items() if p != "back"}
    advice = advise(
        week=9, roster_positions=POSITIONS, roster=FULL, returning=["back"],
        rostered=frozenset([*FULL, "back"]), players=players, budget_left=None,
        projections_at=None, unlisted={"back": PLAYERS["back"]},
    )  # fmt: skip
    [back] = advice.ir_returns
    assert back.drop is not None
    assert back.drop.player_id != "back"  # worth something later, unlike a stranger
    assert next(p for p in advice.roster if p.player_id == "back").per_game == 13
