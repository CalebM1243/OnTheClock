"""An auction entered by hand: the same advice as a practice auction after the same sales,
prices a team can't pay, corrections, undo, restart and who may."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from ontheclock.domain.events import PicksInvalidated
from ontheclock.domain.models import DraftPick
from ontheclock.practice.drafts import (
    HandAuction,
    PracticeAuction,
    PracticeDrafts,
    PracticeError,
)
from ontheclock.practice.league import HandSale, PracticeSettings
from ontheclock.prediction.live import LivePredictor
from ontheclock.sessions import DraftSession
from ontheclock.sessions.advice import AdviceLimits, AdviceService, ProjectionStore
from ontheclock.sessions.predictions import PredictionLimits, PredictionService
from tests.conftest import FakeSleeperAPI
from tests.prediction_helpers import follower, make_table
from tests.unit.test_api_practice import PRACTICE, practice_api
from tests.unit.test_practice_drafts import drafts
from tests.unit.test_practice_follows_advice import projections

QUICK = AdviceLimits(timeout_seconds=30.0)
ROOM = PracticeSettings(teams=10, bench=5, slot=3, draft_type="auction", budget=200)
HAND = ROOM.model_copy(update={"mode": "byHand"})


async def by_hand(held: PracticeDrafts, settings: PracticeSettings = HAND) -> HandAuction:
    draft = await held.create(settings, owner=None, client="h")
    assert isinstance(draft, HandAuction)
    return draft


def board(draft: HandAuction | PracticeAuction) -> list[tuple[int, str, str, int | None]]:
    return [
        (p.pick_no, p.manager.platform_id, p.player.platform_id, p.auction_amount)
        for p in draft.engine.picks
    ]


async def test_a_whole_auction_by_hand_advises_as_the_practice_auction() -> None:
    table = make_table(300, key="2027/ppr")
    odds = PredictionService(
        lambda _c: LivePredictor(follower(6.0), table, runs=50, max_rounds=None, team_range=None),
        PredictionLimits(runs=50, workers=1),
    )

    async def fetch(_season: str) -> list:  # type: ignore[type-arg]
        return [
            row.model_copy(update={"stats": {**row.stats, "adp_ppr": float(place)}})
            for place, row in enumerate(projections(), start=1)
        ]

    advice = AdviceService(
        ProjectionStore(fetch, QUICK), odds, QUICK, today=lambda: date(2027, 9, 5)
    )
    held = PracticeDrafts(
        odds, None, season=lambda: "2027", seed=3, extra_players=advice.projected_players
    )
    try:
        practice = await held.create(ROOM, owner=None, client="p")
        assert isinstance(practice, PracticeAuction)
        hand = await by_hand(held)
        total = practice.context.settings.total_picks
        checked = 0
        while not practice.engine.is_complete():
            view = await practice.view()
            assert view.auction is not None
            if view.auction.phase == "nominate":
                (best,) = await practice.available(limit=1)
                await practice.nominate(best.player_id, min(20, view.auction.max_bid))
            else:
                await practice.bid(min(8, view.auction.max_bid))
            for pick in practice.engine.picks[len(hand.engine.picks) :]:
                number = len(hand.engine.picks) + 1
                price = pick.auction_amount or 0
                await hand.sell(pick.player.platform_id, pick.draft_slot, price, number)
                if number % (total // 21) == 0 and number < total:
                    await _same_at(advice, practice, hand, number)
                    checked += 1
                    if checked == 10:  # going on from a followed board: the same again
                        carried = await held.from_board(
                            practice.context,
                            practice.engine.picks[:number],
                            practice.me.platform_id,
                            owner=None,
                            client="g",
                        )
                        assert isinstance(carried, HandAuction)
                        await _same_at(advice, practice, carried, number)
        assert hand.engine.is_complete()
        assert [b[1:] for b in board(hand)] == [b[1:] for b in board(practice)]
        assert checked >= 20
    finally:
        await advice.close()
        await odds.close()


async def _same_at(
    advice: AdviceService, practice: PracticeAuction, hand: HandAuction, number: int
) -> None:
    """The advice of both after ``number`` sales (the practice room may be further on, so
    it is read from a copy of its board)."""
    engine = practice.engine.copy()
    engine.apply(PicksInvalidated(from_pick_no=number + 1))

    class Held:
        pass

    held = Held()
    held.engine = engine  # type: ignore[attr-defined]
    held.context = practice.context  # type: ignore[attr-defined]
    held.draft_id = practice.draft_id  # type: ignore[attr-defined]
    me = practice.me.platform_id
    mine = await advice.advice(cast(DraftSession, held), me)
    theirs = await advice.advice(cast(DraftSession, hand), me)
    first, second = mine.advice.auction, theirs.advice.auction
    assert first is not None
    assert second is not None
    assert first.options == second.options


async def test_a_price_a_team_cant_pay_is_refused_and_says_what_it_can() -> None:
    hand = await by_hand(drafts())
    ids = [p.player_id for p in await hand.available(limit=20)]
    size = hand.context.roster.size
    with pytest.raises(PracticeError, match=f"can pay \\${200 - (size - 1)} at most"):
        await hand.sell(ids[0], 2, 200, 1)
    assert not hand.engine.picks
    await hand.sell(ids[0], 2, 200 - (size - 1), 1)
    with pytest.raises(PracticeError, match="can pay \\$1 at most"):
        await hand.sell(ids[1], 2, 2, 2)
    with pytest.raises(PracticeError, match="already sold"):
        await hand.sell(ids[0], 4, 1, 2)
    with pytest.raises(PracticeError, match="no team 11"):
        await hand.sell(ids[1], 11, 1, 2)
    with pytest.raises(PracticeError, match="moved on"):
        await hand.sell(ids[1], 4, 1, 5)


async def test_a_full_roster_wins_nobody_and_a_full_auction_takes_no_more() -> None:
    hand = await by_hand(drafts())
    size = hand.context.roster.size
    for n in range(1, size + 1):
        await hand.sell("unlisted", 1, 1, n)
    with pytest.raises(PracticeError, match="roster is full"):
        await hand.sell("unlisted", 1, 1, size + 1)
    total = hand.context.settings.total_picks
    for n in range(size + 1, total + 1):
        await hand.sell("unlisted", 2 + (n - size - 1) // size, 1, n)
    assert hand.engine.is_complete()
    with pytest.raises(PracticeError, match="full"):
        await hand.sell("unlisted", 2, 1, total + 1)
    with pytest.raises(PracticeError, match="over"):
        await hand.undo()
    with pytest.raises(PracticeError, match="over"):
        await hand.sell("unlisted", 2, 2, 1)


async def test_an_earlier_sale_is_corrected_where_it_stands_and_undo_takes_the_last() -> None:
    hand = await by_hand(drafts())
    ids = [p.player_id for p in await hand.available(limit=6)]
    for n, player in enumerate(ids[:4], start=1):
        await hand.sell(player, n, 10 + n, n)
    view = await hand.sell(ids[5], 4, 30, 2)
    assert [(s.number, s.player_id, s.slot, s.price) for s in view.sales] == [
        (1, ids[0], 1, 11),
        (2, ids[5], 4, 30),
        (3, ids[2], 3, 13),
        (4, ids[3], 4, 14),
    ]
    left = {p.player_id for p in await hand.available(limit=300)}
    assert ids[1] in left
    view = await hand.undo(expected=4)
    assert [s.number for s in view.sales] == [1, 2, 3]
    with pytest.raises(PracticeError, match="moved on"):
        await hand.undo(expected=4)


async def test_the_player_up_is_told_to_the_panel_and_cleared_by_the_sale() -> None:
    hand = await by_hand(drafts())
    (best,) = await hand.available(limit=1)
    view = await hand.put_up(best.player_id)
    assert view.auction is not None
    assert view.auction.block is not None
    assert view.auction.block.platform_id == best.player_id
    view = await hand.sell(best.player_id, 1, 5, 1)
    assert view.auction is not None
    assert view.auction.block is None
    with pytest.raises(PracticeError, match="already sold"):
        await hand.put_up(best.player_id)


async def test_a_correction_that_sells_the_player_up_empties_the_block() -> None:
    hand = await by_hand(drafts())
    first, second = [p.player_id for p in await hand.available(limit=2)]
    await hand.sell(first, 1, 5, 1)
    await hand.put_up(second)
    view = await hand.sell(first, 1, 6, 1)  # a fix of another player leaves him up
    assert view.auction is not None
    assert view.auction.block is not None
    view = await hand.sell(second, 1, 6, 1)
    assert view.auction is not None
    assert view.auction.block is None


async def test_a_restart_rebuilds_from_the_sales_or_not_at_all() -> None:
    held = drafts()
    first = await by_hand(held)
    ids = [p.player_id for p in await first.available(limit=2)]
    sales = [HandSale(player=ids[0], slot=1, price=5), HandSale(player="unlisted", slot=2, price=1)]
    again = await by_hand(held, HAND.model_copy(update={"sales": sales}))
    assert board(again)[0][2:] == (ids[0], 5)
    assert len(again.engine.picks) == 2
    bad = [*sales, HandSale(player=ids[0], slot=3, price=1)]
    count = len(held)
    with pytest.raises(PracticeError, match=r"sale 3: .*already sold"):
        await by_hand(held, HAND.model_copy(update={"sales": bad}))
    assert len(held) == count


def test_the_routes(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with practice_api(tmp_path) as api:
        _routes(api)


def _routes(api: TestClient) -> None:
    body = {"teams": 10, "slot": 3, "draftType": "auction", "budget": 200, "mode": "byHand"}
    made = api.post(PRACTICE, json=body)
    assert made.status_code == 201, made.text
    state: dict[str, Any] = made.json()
    assert state["byHand"]
    assert "sales" not in state
    base = f"{PRACTICE}/{state['draftId']}"
    player = api.get(f"{base}/players", params={"limit": 1}).json()["players"][0]["playerId"]
    up = api.post(f"{base}/block", json={"playerId": player})
    assert up.status_code == 200, up.text
    assert up.json()["auction"]["block"]["playerId"] == player
    sale = {"playerId": player, "slot": 3, "price": 40, "saleNo": 1}
    sold = api.post(f"{base}/sale", json=sale)
    assert sold.status_code == 200, sold.text
    assert sold.json()["sales"][0]["price"] == 40
    assert sold.json()["auction"]["budgetLeft"] == 160
    refused = api.post(f"{base}/sale", json=sale | {"saleNo": 2})
    assert refused.status_code == 409
    back = api.post(f"{base}/undo", json={"lastPickNo": 1})
    assert back.status_code == 200, back.text
    assert "sales" not in back.json()
    snake = api.post(PRACTICE, json={"teams": 8, "slot": 2, "mode": "byHand"}).json()
    other = f"{PRACTICE}/{snake['draftId']}"
    assert api.post(f"{other}/sale", json=sale).status_code == 422
    assert api.post(f"{other}/block", json={"playerId": player}).status_code == 422
    nowhere = f"{PRACTICE}/practice-{'0' * 32}"
    assert api.post(f"{nowhere}/sale", json=sale).status_code == 404


async def followed(held: PracticeDrafts, sales: int = 6) -> HandAuction:
    """An auction with some sales on it, standing in for a followed draft."""
    draft = await by_hand(held)
    for n, player in enumerate([p.player_id for p in await draft.available(limit=sales)], 1):
        await draft.sell(player, n, 10 + n, n)
    return draft


async def go_on(held: PracticeDrafts, live: HandAuction, picks: list[DraftPick]) -> HandAuction:
    copy = await held.from_board(
        live.context, picks, live.me.platform_id, owner=None, client="copy"
    )
    assert isinstance(copy, HandAuction)
    return copy


async def test_going_on_from_a_followed_auction_keeps_teams_prices_and_money() -> None:
    held = drafts()
    live = await followed(held)
    copy = await go_on(held, live, live.engine.picks)
    assert board(copy) == board(live)
    assert copy.engine.snapshot().teams == live.engine.snapshot().teams
    view = await copy.view()
    assert view.picks_made == 6
    assert view.can_undo
    assert any("Carried over" in note for note in view.notes)
    await copy.sell(view.sales[0].player_id, 2, 7, 1)  # a carried sale can be fixed
    await copy.undo(expected=6)
    assert len(live.engine.picks) == 6  # the followed draft is not touched


async def test_carried_kept_players_and_unlisted_ones_stay_as_they_were() -> None:
    held = drafts()
    live = await followed(held, sales=3)
    kept, other, last = live.engine.picks
    stranger = other.player.model_copy(
        update={"platform_id": "zzz", "player_key": "sleeper:zzz", "name": "Not Listed"}
    )
    picks = [
        kept.model_copy(update={"pick_no": 9, "is_keeper": True}),
        other.model_copy(update={"player": stranger}),
        last,
    ]
    copy = await go_on(held, live, picks)
    view = await copy.view()
    assert [(s.number, s.name) for s in view.sales][1] == (2, "Not Listed")
    assert view.sales[0].player_id == kept.player.platform_id  # kept players first
    await copy.sell("zzz", 4, 3, 2)  # fixing the sale of someone not on the list
    with pytest.raises(PracticeError, match="kept player"):
        await copy.sell(kept.player.platform_id, 2, 1, 1)
    await copy.undo()
    await copy.undo()
    with pytest.raises(PracticeError, match="no sale to take back"):
        await copy.undo()


async def test_an_auction_with_every_spot_sold_is_not_carried() -> None:
    held = drafts()
    live = await by_hand(held, HAND.model_copy(update={"teams": 8, "bench": 0}))
    total = live.context.settings.total_picks
    for number in range(1, total + 1):
        (player,) = await live.available(limit=1)
        await live.sell(player.player_id, (number - 1) % 8 + 1, 1, number)
    with pytest.raises(PracticeError, match="every spot is sold"):
        await go_on(held, live, live.engine.picks)
