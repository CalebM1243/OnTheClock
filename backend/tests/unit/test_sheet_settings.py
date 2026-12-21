"""The cheat sheet's made-up drafts and its board: settings, sessions, tiers and prices."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from pydantic import ValidationError

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.events import ContextLoaded, DraftEvent
from ontheclock.recommend.auction import AuctionAdvice, AuctionOption
from ontheclock.sessions.sheet import (
    MAX_BOARD,
    SHEET_DRAFT_PREFIX,
    SettingsSource,
    SheetPlayer,
    SheetSessions,
    SheetSettings,
    sheet_board,
    sheet_context,
    with_prices,
)
from ontheclock.valuation.value import Baseline


def settings(**values: Any) -> SheetSettings:
    return SheetSettings.model_validate({"teams": 10, "slot": 1, **values})


# ------------------------------------------------------------------ the settings


def test_twenty_starters_and_ten_of_one_slot_are_the_most() -> None:
    most = {"QB": 10, "RB": 10, "BN": 20}
    assert settings(slots=most).roster() is not None
    assert settings(slots={"QB": 1}).roster() is not None  # one starter is enough
    with pytest.raises(ValidationError, match="1 to 20 starting slots"):
        settings(slots={"QB": 10, "RB": 10, "WR": 1})
    with pytest.raises(ValidationError, match="at most 10 of one starting slot"):
        settings(slots={"QB": 11})
    with pytest.raises(ValidationError, match="1 to 20 starting slots"):
        settings(slots={"QB": 0, "BN": 10})


def test_the_bench_is_not_a_starting_slot() -> None:
    # Twenty on the bench is neither twenty starters nor too many of one starting slot.
    roster = settings(slots={"QB": 1, "RB": 10, "WR": 9, "BN": 20}).roster()
    assert roster is not None
    assert roster.slots[RosterSlot.BENCH] == 20


def test_the_leagues_own_roster_leaves_out_empty_slots() -> None:
    assert settings().roster() is None
    roster = settings(slots={"QB": 1, "RB": 2, "K": 0, "BN": 0}).roster()
    assert roster is not None
    assert roster.slots == {RosterSlot.QB: 1, RosterSlot.RB: 2}


@pytest.mark.parametrize(
    ("slots", "lineup"),
    [
        ({"QB": 1, "RB": 2}, "1qb"),
        ({"QB": 2, "RB": 2}, "2qb"),
        ({"QB": 3, "RB": 2}, "2qb"),
        ({"QB": 1, "SUPER_FLEX": 1}, "sf"),
        ({"QB": 2, "SUPER_FLEX": 1}, "sf"),
        ({"QB": 1, "SUPER_FLEX": 0}, "1qb"),
        ({"RB": 2}, "1qb"),
    ],
)
def test_the_quarterback_format_comes_from_the_slots(slots: dict[str, int], lineup: str) -> None:
    # The lineup field is ignored once the slots are given.
    assert settings(slots=slots, lineup="2qb" if lineup == "1qb" else "1qb").league(
        "2027"
    ).lineup == (lineup)


def test_without_slots_the_lineup_field_is_the_format() -> None:
    assert settings(lineup="sf").league("2027").lineup == "sf"
    assert settings(lineup="2qb").league("2027").lineup == "2qb"


def test_the_league_carries_every_setting() -> None:
    league = settings(
        teams=12,
        slot=12,
        scoring="half",
        bench=4,
        te_premium=0.5,
        kicker=False,
        flex=2,
        platform="sleeper",
        auction=True,
    ).league("2028")
    assert league.teams == 12
    assert league.scoring == "half"
    assert league.bench == 4
    assert league.te_premium == 0.5
    assert league.kicker is False
    assert league.flex == 2
    assert league.season == "2028"
    assert league.as_espn is False
    assert league.auction is True
    assert settings().league("2027").as_espn is True
    assert settings().league("2027").auction is False


def test_the_last_slot_is_one_of_the_teams() -> None:
    assert sheet_context(settings(teams=8, slot=8), "2027").settings.teams == 8
    with pytest.raises(ValueError, match="slot"):
        settings(teams=8, slot=9).league("2027")


def test_the_draft_id_is_the_settings_less_the_slot() -> None:
    one = settings(slot=1).draft_id("2027")
    assert one.startswith(SHEET_DRAFT_PREFIX)
    assert len(one) == len(SHEET_DRAFT_PREFIX) + 24
    assert one == settings(slot=7).draft_id("2027")
    for other in ({"teams": 12}, {"scoring": "std"}, {"bench": 3}, {"auction": True}):
        assert settings(**other).draft_id("2027") != one


def test_a_leagues_own_roster_sets_the_rounds() -> None:
    context = sheet_context(settings(slots={"QB": 1, "RB": 2, "BN": 3}), "2027")
    assert context.settings.rounds == 6
    assert context.roster.slots == {RosterSlot.QB: 1, RosterSlot.RB: 2, RosterSlot.BENCH: 3}
    usual = sheet_context(settings(bench=7), "2027")
    assert usual.settings.rounds == usual.roster.size


# --------------------------------------------------------------- the made-up draft


def test_the_source_sends_the_context_once_and_is_then_synced() -> None:
    async def run() -> None:
        context = sheet_context(settings(), "2027")
        source = SettingsSource(context)
        assert not source.synced
        events = source.events()
        first = await anext(events)
        assert isinstance(first, ContextLoaded)
        assert first.context is context

        async def more() -> DraftEvent:
            return await anext(events)

        waiting = asyncio.create_task(more())
        await asyncio.sleep(0.01)
        assert source.synced
        await asyncio.wait_for(source.wait_synced(), 1)
        assert not waiting.done()  # nothing more ever comes
        waiting.cancel()

    asyncio.run(asyncio.wait_for(run(), 10))


def test_at_least_one_session_is_kept() -> None:
    with pytest.raises(ValueError, match="max_sessions"):
        SheetSessions(max_sessions=0)
    assert SheetSessions(max_sessions=1).max_sessions == 1


def test_one_session_kept_is_the_last_one_asked() -> None:
    async def run() -> None:
        sessions = SheetSessions(max_sessions=1, ready_seconds=2)
        a, b = (sheet_context(settings(teams=n), "2027") for n in (8, 10))
        async with sessions.use(a) as first:
            pass
        assert len(sessions) == 1
        assert not first.ended  # within the limit: kept
        async with sessions.use(a) as again:
            assert again is first
        async with sessions.use(b) as second:
            pass
        assert len(sessions) == 1
        assert first.ended
        assert not second.ended
        await sessions.close()
        assert second.ended
        assert len(sessions) == 0

    asyncio.run(asyncio.wait_for(run(), 20))


def test_a_session_asked_again_is_the_most_recent() -> None:
    async def run() -> None:
        sessions = SheetSessions(max_sessions=2, ready_seconds=2)
        a, b, c = (sheet_context(settings(teams=n), "2027") for n in (8, 10, 12))
        async with sessions.use(a) as first:
            pass
        async with sessions.use(b) as second:
            pass
        async with sessions.use(a):
            pass
        async with sessions.use(c):
            pass
        assert not first.ended  # asked again after b: b is the least recent
        assert second.ended
        await sessions.close()

    asyncio.run(asyncio.wait_for(run(), 20))


def test_a_session_two_requests_use_stays_until_both_are_done() -> None:
    async def run() -> None:
        sessions = SheetSessions(max_sessions=1, ready_seconds=2)
        a, b = (sheet_context(settings(teams=n), "2027") for n in (8, 10))
        async with sessions.use(a) as busy:
            async with sessions.use(a):
                pass
            # One of its two requests is done: it is still in use.
            async with sessions.use(b) as other:
                pass
            assert other.ended
            assert not busy.ended
            assert len(sessions) == 1
        await sessions.close()

    asyncio.run(asyncio.wait_for(run(), 20))


# --------------------------------------------------------------------- the board


def baseline(pid: str, position: Position | None, points: float) -> Baseline:
    return Baseline(player_id=pid, name=pid.upper(), position=position, points=points)


def test_the_board_is_every_player_left_by_value_over_replacement() -> None:
    baselines = [
        baseline("qb1", Position.QB, 300.04),
        baseline("rb1", Position.RB, 250.0),
        baseline("wr1", Position.WR, 240.0),
        baseline("k1", Position.K, 140.0),
        baseline("gone", Position.RB, 400.0),
        baseline("dl1", Position.DL, 500.0),  # not a position the sheet shows
        baseline("nobody", None, 500.0),
    ]
    replacement = {Position.QB: 250.0, Position.RB: 150.0, Position.WR: 200.0}
    board = sheet_board(baselines, {"rb1": 3.0, "qb1": 30.0}, replacement, {"gone"})
    assert [(p.player_id, p.value, p.points) for p in board] == [
        ("k1", 140.0, 140.0),  # no replacement level for kickers: all his points
        ("rb1", 100.0, 250.0),
        ("qb1", 50.0, 300.0),
        ("wr1", 40.0, 240.0),
    ]
    assert board[1].adp == 3.0
    assert board[3].adp is None
    assert board[0].name == "K1"


def test_equal_value_goes_by_adp_with_no_adp_last_and_the_board_is_cut() -> None:
    baselines = [baseline(pid, Position.WR, 100.0) for pid in ("a", "b", "c", "d")]
    board = sheet_board(baselines, {"c": 5.0, "b": 9.0}, {}, ())
    assert [p.player_id for p in board] == ["c", "b", "a", "d"]
    assert [p.player_id for p in sheet_board(baselines, {}, {}, (), limit=2)] == ["a", "b"]
    many = [baseline(f"p{i}", Position.RB, float(i)) for i in range(MAX_BOARD + 5)]
    assert len(sheet_board(many, {}, {}, ())) == MAX_BOARD == 400


def option(pid: str, price: int, bid_up_to: int) -> AuctionOption:
    return AuctionOption(
        player_id=pid,
        name=pid,
        position=Position.RB,
        points=100.0,
        gain=10.0,
        worth=bid_up_to,
        price=price,
        bid_up_to=bid_up_to,
    )


def auction(*options: AuctionOption) -> AuctionAdvice:
    return AuctionAdvice(
        budget_left=200,
        spots_left=15,
        max_bid=186,
        others_max_bid=186,
        room_money=1800,
        dollars_per_point=1.0,
        my_dollars_per_point=1.0,
        options=options,
    )


def test_prices_come_from_the_first_advice_that_lists_the_player() -> None:
    players = [
        SheetPlayer(player_id=pid, name=pid, position=Position.RB, points=1.0, value=1.0)
        for pid in ("a", "b", "c")
    ]
    served = auction(option("a", 40, 45))
    every = auction(option("a", 30, 35), option("b", 10, 12))
    priced = with_prices(players, served, None, every)
    assert [(p.player_id, p.price, p.bid_up_to) for p in priced] == [
        ("a", 40, 45),
        ("b", 10, 12),
        ("c", None, None),
    ]
    assert with_prices(players, None) == players


def test_the_settings_by_default() -> None:
    plain = settings()
    assert plain.platform == "espn"
    assert plain.lineup == "1qb"
    assert plain.scoring == "ppr"
    assert plain.bench == 7
    assert plain.flex == 1
    assert plain.kicker is True
    assert plain.te_premium == 0
    assert plain.auction is False
    league = plain.league("2027")
    assert (league.bench, league.flex, league.kicker) == (7, 1, True)
    sessions = SheetSessions()
    assert (sessions.max_sessions, sessions.ready_seconds) == (6, 5.0)


@pytest.mark.parametrize(
    ("field", "least", "most"),
    [("teams", 2, 20), ("bench", 0, 30), ("flex", 0, 3), ("te_premium", 0, 2)],
)
def test_the_settings_bounds(field: str, least: float, most: float) -> None:
    extra = {"slot": 1}
    assert getattr(settings(**{field: least, **extra}), field) == least
    assert getattr(settings(**{field: most, **extra}), field) == most
    with pytest.raises(ValidationError):
        settings(**{field: least - 1, **extra})
    with pytest.raises(ValidationError):
        settings(**{field: most + 1, **extra})
    with pytest.raises(ValidationError):
        settings(**{field: most + 0.5, **extra})
