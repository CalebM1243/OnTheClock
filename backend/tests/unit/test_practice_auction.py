"""Practice auctions: the room's bids, the person's turns, the money."""

from __future__ import annotations

from collections import Counter
from itertools import pairwise

import numpy as np
import pytest

from ontheclock.domain.enums import Position
from ontheclock.domain.events import AuctionBlockChanged, PickMade, StatusChanged
from ontheclock.domain.models import PlayerRef
from ontheclock.engine import DraftEngine
from ontheclock.practice.auction import AuctionRoom, AuctionTurnError, AuctionView
from ontheclock.practice.drafts import (
    PracticeAuction,
    PracticeDrafts,
    PracticeError,
    PracticeLimits,
    _player_of,
)
from ontheclock.practice.league import PracticeSettings, context_for
from ontheclock.prediction.live import LivePredictor
from ontheclock.prediction.universe import Universe
from ontheclock.sessions.predictions import PredictionLimits, PredictionService
from tests.prediction_helpers import follower, make_table

AUCTION = PracticeSettings(teams=4, bench=6, slot=2, draft_type="auction", budget=200)


def service() -> PredictionService:
    table = make_table(300, key="2027/ppr")

    def predictor_for(_context: object) -> LivePredictor:
        return LivePredictor(follower(6.0), table, runs=50, max_rounds=None, team_range=None)

    return PredictionService(predictor_for, PredictionLimits(runs=50, workers=1))


def drafts(**kwargs: object) -> PracticeDrafts:
    values: dict[str, object] = {"season": lambda: "2027", "seed": 11, **kwargs}
    return PracticeDrafts(service(), None, **values)  # type: ignore[arg-type]


async def auction() -> PracticeAuction:
    draft = await drafts().create(AUCTION, owner=None, client="c")
    assert isinstance(draft, PracticeAuction)
    return draft


async def play(draft: PracticeAuction, most: int = 3) -> None:
    """The person puts up the best player left and bids ``most`` on everyone (never
    more than they may)."""
    view = await draft.view()
    while not view.complete:
        assert view.auction is not None
        assert view.your_turn
        cap = min(most, view.auction.max_bid)
        if view.auction.phase == "nominate":
            (best,) = await draft.available(limit=1)
            view = await draft.nominate(best.player_id, max(cap, 1))
        else:
            view = await draft.bid(cap)


async def test_a_whole_auction_fills_every_roster_within_its_money() -> None:
    draft = await auction()
    await play(draft)
    view = await draft.view()
    assert view.complete
    assert view.auction is not None
    assert view.auction.phase is None
    assert view.auction.block is None
    picks = draft.engine.picks
    assert len(picks) == view.total_picks == 4 * view.rounds
    assert len({p.player.platform_id for p in picks}) == len(picks)
    assert Counter(p.manager.platform_id for p in picks) == Counter(
        {f"m{s}": view.rounds for s in (1, 2, 3, 4)}
    )
    for team in draft.engine.snapshot().teams:
        assert team.budget_left is not None
        assert team.budget_left >= 0
    assert all((p.auction_amount or 0) >= 1 for p in picks)
    assert {m.budget_left is not None for m in view.leaguemates} == {True}
    assert all(p.price is not None for p in view.recent)


async def test_the_source_tells_every_sale_the_block_and_the_end() -> None:
    draft = await auction()
    await play(draft)
    events = [e async for e in draft.source.events()]
    sales = [e for e in events if isinstance(e, PickMade)]
    blocks = [e for e in events if isinstance(e, AuctionBlockChanged)]
    assert len(sales) == len(draft.engine.picks)
    ends = [i for i, e in enumerate(events) if isinstance(e, StatusChanged)]
    assert len(ends) == 1
    assert ends[0] == events.index(sales[-1]) + 1
    shown = [b.block for b in blocks if b.block is not None]
    assert shown, "the person saw the room's players on the block"
    assert all(b.bid == 1 and b.nominator_slot != 2 for b in shown)
    assert blocks[-1].block is None


async def test_the_source_names_the_persons_seat_when_it_is_their_turn_to_nominate() -> None:
    draft = await auction()
    await play(draft)
    events = [e async for e in draft.source.events()]
    blocks = [e for e in events if isinstance(e, AuctionBlockChanged)]
    named = [b for b in blocks if b.nominating_slot is not None]
    assert named, "the person's turns to put a player up were said"
    assert all(b.block is None and b.nominating_slot == AUCTION.slot for b in named)
    assert blocks[-1].block is None
    assert blocks[-1].nominating_slot is None  # not at the end of the draft


async def at_a_bid(draft: PracticeAuction) -> AuctionView:
    """The auction as it waits for the person's bid on a player the room put up."""
    view = await draft.view()
    assert view.your_turn
    assert view.auction is not None
    if view.auction.phase == "nominate":  # the person's own turn first: put someone up
        (best,) = await draft.available(limit=1)
        view = await draft.nominate(best.player_id, 1)
    assert view.auction is not None
    assert view.auction.phase == "bid"
    return view.auction


async def test_the_person_is_asked_to_bid_on_what_the_room_puts_up() -> None:
    draft = await auction()
    asked = await at_a_bid(draft)
    block = asked.block
    assert block is not None
    assert asked.nominator is not None
    assert asked.nominator != "You"
    sale = draft.room.sale
    assert sale is not None
    assert sale.player == block
    top = max(sale.bids.values(), default=0)
    assert asked.max_bid > top, "the person can outbid the room at the first sale"
    after = (await draft.bid(asked.max_bid)).auction
    bought = draft.engine.picks[-1]
    assert bought.player.platform_id == block.platform_id
    assert bought.manager.platform_id == "m2"
    assert bought.auction_amount == top + 1  # $1 over the next highest, not the most bid
    assert after is not None
    last = after.last_sale
    assert last is not None
    assert last.team == "You"
    assert last.price == top + 1
    assert last.your_bid == asked.max_bid


async def test_a_pass_leaves_the_player_to_the_room() -> None:
    draft = await auction()
    block = (await at_a_bid(draft)).block
    assert block is not None
    await draft.bid(0)
    sold = next(p for p in draft.engine.picks if p.player.platform_id == block.platform_id)
    assert sold.manager.platform_id != "m2"


async def test_bids_out_of_turn_or_out_of_range_are_refused() -> None:
    draft = await auction()
    view = await draft.view()
    assert view.auction is not None
    if view.auction.phase == "nominate":
        with pytest.raises(AuctionTurnError):
            await draft.bid(1)
        with pytest.raises(AuctionTurnError):
            await draft.nominate("nobody", 1)
        (best,) = await draft.available(limit=1)
        with pytest.raises(AuctionTurnError):
            await draft.nominate(best.player_id, 0)  # must open at $1
    asked = await at_a_bid(draft)
    with pytest.raises(AuctionTurnError):
        await draft.nominate("p000", 1)
    with pytest.raises(AuctionTurnError):
        await draft.bid(asked.max_bid + 1)
    with pytest.raises(PracticeError):
        await draft.pick("p000")


async def test_a_snake_draft_takes_no_bids() -> None:
    snake = await drafts().create(
        PracticeSettings(teams=4, bench=6, slot=2), owner=None, client="c"
    )
    with pytest.raises(PracticeError):
        await snake.bid(1)
    with pytest.raises(PracticeError):
        await snake.nominate("p000", 1)


async def test_a_person_with_a_full_roster_watches_the_rest() -> None:
    """Spending all in early fills the roster at $1 a spot; the room then finishes
    without asking."""
    draft = await auction()
    await play(draft, most=500)
    assert (await draft.view()).complete


async def test_the_room_shows_the_public_adp_but_bids_from_its_own_board() -> None:
    draft = await drafts(limits=PracticeLimits(room_shift=2.0)).create(
        AUCTION, owner=None, client="c"
    )
    assert isinstance(draft, PracticeAuction)
    shown = await draft.available(limit=300)
    assert [p.adp for p in shown] == sorted(p.adp for p in shown)
    players = draft.room._players
    order = [int(p.platform_id.removeprefix("p")) for p in players]
    assert order != sorted(order)


def room(seed: int, **kwargs: object) -> AuctionRoom:
    context = context_for(
        PracticeSettings(teams=4, bench=2, draft_type="auction"),
        draft_id="practice-" + "0" * 32,
        season="2027",
        slot=1,
    )
    board = Universe.from_adp(make_table(120, key="2027/ppr"))
    values: dict[str, object] = {
        "context": context,
        "me": context.manager("m1"),
        "engine": DraftEngine(context),
        "players": [_player_of(board, j) for j in range(board.size)],
        "room_adp": {
            f"sleeper:{pid}": float(a) for pid, a in zip(board.player_ids, board.adp, strict=True)
        },
        "rng": np.random.default_rng(seed),
        **kwargs,
    }
    return AuctionRoom(**values)  # type: ignore[arg-type]


def test_a_hotter_room_pays_more() -> None:
    def spent(heat: float) -> int:
        total = 0
        for seed in range(6):
            sales = room(seed, heat=heat)
            sales.run()
            while not sales.engine.is_complete():
                if sales.phase == "nominate":
                    sales.nominate(sales._left()[0].platform_id, 1)
                else:
                    sales.bid(0)
            total += sum(
                p.auction_amount or 0
                for p in sales.engine.picks[:12]
                if p.manager.platform_id != "m1"
            )
        return total

    assert spent(1.6) > spent(0.6)


def test_the_room_draws_its_heat_when_none_is_given() -> None:
    heats = {round(room(seed).heat, 6) for seed in range(5)}
    assert len(heats) == 5
    assert all(0.2 < h < 5 for h in heats)


def test_the_turn_to_put_a_player_up_passes_after_every_sale() -> None:
    """Review M1 on PR 346: once the person's roster is full the room sells without
    asking them, and the turn must still pass to the next seat after each sale."""
    sales = room(3)
    seen: list[tuple[str, frozenset[str]]] = []
    real = sales._sell

    def record(yours: int | None) -> None:
        assert sales.sale is not None
        teams = sales._teams()
        open_seats = frozenset(m for m, t in teams.items() if t.roster_spots_left)
        seen.append((sales.sale.nominator, open_seats))
        real(yours)

    sales._sell = record  # type: ignore[method-assign]
    sales.run()
    while not sales.engine.is_complete():
        most = sales._teams()["m1"].max_bid or 1
        if sales.phase == "nominate":
            sales.nominate(sales._left()[0].platform_id, most)
        else:
            sales.bid(most)  # the person spends all early and fills up first
    full_at = next(i for i, (_, seats) in enumerate(seen) if "m1" not in seats)
    after = seen[full_at:]
    assert len(after) > 4
    order = sales._order
    for (before, _), (now, seats) in pairwise(after):
        # The next seat in order that still has a spot, never the same one again
        # while others wait.
        step = 1
        while order[(order.index(before) + step) % len(order)] not in seats:
            step += 1
        assert now == order[(order.index(before) + step) % len(order)]


async def test_the_person_may_put_up_a_player_only_the_advice_names() -> None:
    async def added(_season: str) -> list[PlayerRef]:
        return [
            PlayerRef(
                platform_id="x00",
                player_key="sleeper:x00",
                name="Extra Kicker",
                position=Position.K,
                nfl_team="DAL",
            )
        ]

    first = PracticeSettings(teams=4, bench=6, slot=1, draft_type="auction", budget=200)
    draft = await drafts(extra_players=added).create(first, owner=None, client="c")
    assert isinstance(draft, PracticeAuction)
    assert [p.player_id for p in await draft.available(query="Extra Kicker")] == ["x00"]
    view = await draft.view()
    assert view.your_turn
    view = await draft.nominate("x00", 1)
    assert view.auction is not None
    on_block = view.auction.block is not None and view.auction.block.platform_id == "x00"
    sold = any(pick.player.platform_id == "x00" for pick in draft.engine.picks)
    assert on_block or sold


def _kickers(count: int = 5) -> list[PlayerRef]:
    return [
        PlayerRef(
            platform_id=f"x{i:02d}",
            player_key=f"sleeper:x{i:02d}",
            name=f"Extra Kicker {i}",
            position=Position.K,
            nfl_team="DAL",
        )
        for i in range(count)
    ]


def _whole_auction(sales: AuctionRoom) -> list[tuple[str, int | None]]:
    sales.run()
    while not sales.engine.is_complete():
        if sales.phase == "nominate":
            sales.nominate(sales._left()[0].platform_id, 3)
        else:
            sales.bid(3)
    return [(p.player.platform_id, p.auction_amount) for p in sales.engine.picks]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_players_only_the_advice_names_change_nothing_in_the_room(seed: int) -> None:
    """The computer seats never put them up and the prices are the board's own: the same
    seed sells the same players for the same money with or without them."""
    assert _whole_auction(room(seed, extra=_kickers())) == _whole_auction(room(seed))


def test_the_computer_seats_never_put_up_an_added_player_while_the_board_has_players() -> None:
    sales = room(4, extra=_kickers())
    sold = _whole_auction(sales)
    assert not any(player.startswith("x") for player, _ in sold)


def test_added_players_are_listed_late_and_only_the_person_may_name_them() -> None:
    sales = room(5, extra=_kickers(3))
    sales.run()
    assert sales.phase == "nominate"
    assert {p.platform_id for p in sales._left()}.isdisjoint({"x00", "x01", "x02"})
    assert {"x00", "x01", "x02"} <= {p.platform_id for p in sales._left(extra=True)}
    late = max(a for key, a in sales._room_adp.items() if not key.startswith("sleeper:x"))
    assert all(sales._room_adp[f"sleeper:x{i:02d}"] > late for i in range(3))


def test_a_player_on_the_board_and_in_the_added_list_is_one_player() -> None:
    twice = PlayerRef(
        platform_id="p000",
        player_key="sleeper:p000",
        name="Player 0",
        position=Position.RB,
        nfl_team=None,
    )
    sales = room(6, extra=[twice])
    assert sales._extra == []
    assert [p.platform_id for p in sales._left(extra=True)].count("p000") == 1


def test_a_room_whose_board_runs_out_goes_on_with_the_added_players() -> None:
    sales = room(7, extra=_kickers(60))
    sales._players = sales._players[:2]  # the board has two players for four rosters
    sales.run()
    while not sales.engine.is_complete():
        if sales.phase == "nominate":
            sales.nominate(sales._left(extra=True)[0].platform_id, 1)
        else:
            sales.bid(0)
    assert any(p.player.platform_id.startswith("x") for p in sales.engine.picks)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_even_a_highly_ranked_added_player_is_neither_put_up_nor_priced_by_the_room(
    seed: int,
) -> None:
    """Were the added players counted in the room's prices or open to its seats, one
    ranked first would move the sales; the room plays as it would without him."""
    with_one = room(seed, extra=_kickers(1))
    with_one._room_adp["sleeper:x00"] = 0.1
    sold = _whole_auction(with_one)
    assert sold == _whole_auction(room(seed))
    assert not any(player == "x00" for player, _ in sold)


def _service_without_a_position_for(player_id: str) -> PredictionService:
    table = make_table(300, key="2027/ppr")
    entries = tuple(
        e.model_copy(update={"position": None}) if e.player_id == player_id else e
        for e in table.entries
    )
    held = table.model_copy(update={"entries": entries})

    def predictor_for(_context: object) -> LivePredictor:
        return LivePredictor(follower(6.0), held, runs=50, max_rounds=None, team_range=None)

    return PredictionService(predictor_for, PredictionLimits(runs=50, workers=1))


async def test_a_two_way_player_put_up_in_an_auction_carries_the_projections_position() -> None:
    twoway = PlayerRef(
        platform_id="p007",
        player_key="sleeper:p007",
        name="Player 7",
        position=Position.WR,
        nfl_team=None,
    )

    async def extra(_season: str) -> list[PlayerRef]:
        return [twoway]

    held = PracticeDrafts(
        _service_without_a_position_for("p007"),
        None,
        season=lambda: "2027",
        seed=11,
        extra_players=extra,
    )
    draft = await held.create(AUCTION, owner=None, client="c")
    assert isinstance(draft, PracticeAuction)
    view = await draft.view()
    while view.auction is not None and view.auction.phase != "nominate":
        view = await draft.bid(0)
    view = await draft.nominate("p007", 1)
    assert view.auction is not None
    sold = [p for p in draft.engine.picks if p.player.platform_id == "p007"]
    block = view.auction.block
    if sold:
        assert [p.player.position for p in sold] == [Position.WR]
    else:
        assert block is not None
        assert (block.platform_id, block.position) == ("p007", Position.WR)
