"""Did we call it? The count of a finished draft's picks (issue #3048).

The model here takes the best player left by average pick, so what it says before a pick is
known: the counts are checked against ones made by hand from the picks alone.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ontheclock.api.admin_usage import _called
from ontheclock.called import (
    Called,
    CalledService,
    CalledStore,
    Seen,
    Total,
    card,
    draft_key,
    mark,
    not_counted,
    went,
)
from ontheclock.config import Settings
from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Platform, Position
from ontheclock.domain.events import PickMade, StatusChanged
from ontheclock.domain.models import DraftContext, DraftPick
from ontheclock.engine import DraftEngine
from ontheclock.main import create_app
from ontheclock.prediction.live import LivePredictor, RebuildMemo
from ontheclock.prediction.synthetic import LINEUP
from ontheclock.sealing import DataKey
from ontheclock.sessions import DraftSession
from ontheclock.sessions.predictions import PredictionLimits, PredictionService, RoomBasis
from tests.factories import make_context, make_pick, make_player
from tests.prediction_helpers import follower, make_table, position_of

LINEUP_LIST = [slot for slot, count in LINEUP.items() for _ in range(count)]
ME = "account:7"
NOW = datetime(2027, 8, 30, 3, 0, tzinfo=UTC)


def _predictor(size: int = 300, strength: float = 8.0) -> LivePredictor:
    return LivePredictor(follower(strength), make_table(size), runs=50, team_range=None)


def _basis(predictor: LivePredictor, **asked: str) -> RoomBasis:
    del asked
    return RoomBasis(lambda _: predictor, {}, None, {ME: "m1"})


def _context(teams: int = 10, rounds: int = 16, **fields: Any) -> DraftContext:
    return make_context(teams=teams, rounds=rounds, lineup=LINEUP_LIST, **fields)


def _picked(context: DraftContext, players: Sequence[str]) -> list[DraftPick]:
    return [
        make_pick(context, n, make_player(player, position_of(player)))
        for n, player in enumerate(players, start=1)
    ]


def _finished(context: DraftContext, picks: Sequence[DraftPick]) -> DraftEngine:
    engine = DraftEngine(context)
    for pick in picks:
        engine.apply(PickMade(pick=pick))
    engine.apply(StatusChanged(previous=engine.status, current=DraftStatus.COMPLETE))
    return engine


def _some_players(count: int, seed: int = 4) -> list[str]:
    """A made-up room: mostly one of the next few by average pick, now and then a reach."""
    rng = np.random.default_rng(seed)
    left = [f"p{i:03d}" for i in range(300)]
    return [left.pop(min(int(rng.exponential(2.5)), 40)) for _ in range(count)]


def _count(
    engine: DraftEngine, since: int = 1, predictor: LivePredictor | None = None
) -> list[Seen]:
    predictor = predictor or _predictor()
    last = len(engine.picks)
    return went(engine, predictor, _basis(predictor), since, last, RebuildMemo())


# ------------------------------------------------------------------ the measure


def _by_hand(players: Sequence[str], context: DraftContext, me: str) -> dict[str, int]:
    """The two counts by average pick, from the picks alone: the next three left whose
    position still fits the team. This lineup's rules are written out here on purpose."""
    spots = {str(slot): count for slot, count in LINEUP.items()}
    rounds = context.settings.rounds
    left = [f"p{i:03d}" for i in range(300)]
    has: dict[str, dict[str, int]] = {}
    counts = {"picks": 0, "first": 0, "three": 0}
    for pick in _picked(context, players):
        team = has.setdefault(pick.manager.platform_id, {})
        made = sum(team.values())
        open_ = {
            position: max(spots.get(position, 0) - team.get(position, 0), 0)
            for position in ("QB", "RB", "WR", "TE", "K", "DEF")
        }
        last_ones = rounds - made <= sum(open_.values())
        fits = [
            player
            for player in left
            for position in [str(position_of(player))]
            if open_[position] > 0 or (not last_ones and position not in ("K", "DEF"))
        ]
        if pick.manager.platform_id != me:
            counts["picks"] += 1
            counts["first"] += pick.player.platform_id == fits[0]
            counts["three"] += pick.player.platform_id in fits[:3]
        left.remove(pick.player.platform_id)
        position = str(position_of(pick.player.platform_id))
        team[position] = team.get(position, 0) + 1
    return counts


def test_ten_teams_and_sixteen_rounds_agree_with_a_count_by_hand() -> None:
    context = _context()
    players = _some_players(160)
    seen = _count(_finished(context, _picked(context, players)))
    made = card(seen, "m1", kind="league", model="x", since=1, made=NOW)
    by_hand = _by_hand(players, context, "m1")
    assert made.picks == by_hand["picks"] == 144
    assert (made.average_first, made.average_three) == (by_hand["first"], by_hand["three"])
    assert 0 < made.average_first < made.average_three < 144
    # Ours, by hand: the three likeliest of the odds as they stood before each pick.
    predictor, engine = _predictor(), DraftEngine(context)
    first = three = 0
    for pick in _picked(context, players):
        odds = predictor.clock_odds(engine)
        assert odds is not None
        if pick.manager.platform_id != "m1":
            named = sorted(odds.chances, key=lambda p: -odds.chances[p])
            first += named[0] == pick.player.platform_id
            three += pick.player.platform_id in named[:3]
        engine.apply(PickMade(pick=pick))
    assert (made.first, made.three) == (first, three)
    assert sum(one.picks for one in made.rounds) == 144
    assert [one.of for one in made.rounds] == list(range(1, 17))
    assert [one.of for one in made.teams] == list(range(2, 11))
    assert sum(one.ours for one in made.teams) == made.three
    assert sum(one.average for one in made.rounds) == made.average_three


def test_changing_the_last_pick_changes_nothing_before_it() -> None:
    """Nothing is said about a pick with that pick, or a later one, already known."""
    context = _context(teams=8, rounds=6)
    players = _some_players(48)
    before = _count(_finished(context, _picked(context, players)))
    after = _count(_finished(context, _picked(context, [*players[:-1], "p299"])))
    assert before[:-1] == after[:-1]
    assert before[-1] != after[-1]


def test_a_round_at_a_time_says_the_same_as_all_at_once() -> None:
    context = _context(teams=8, rounds=4)
    engine = _finished(context, _picked(context, _some_players(32)))
    predictor, memo = _predictor(), RebuildMemo()
    parts: list[Seen] = []
    for start in range(1, 33, 8):
        parts += went(engine, predictor, _basis(predictor), start, start + 7, memo)
    assert parts == _count(engine)


def test_joined_halfway_only_the_picks_since_are_counted() -> None:
    context = _context(teams=8, rounds=6)
    engine = _finished(context, _picked(context, _some_players(48)))
    assert _count(engine, since=25) == _count(engine)[24:]


def test_kept_players_and_the_sites_own_picks_are_left_out() -> None:
    context = _context(teams=8, rounds=4)
    players = _some_players(32)
    picks = _picked(context, players)
    picks[3] = picks[3].model_copy(update={"account_recorded": False})
    picks[20] = picks[20].model_copy(update={"is_keeper": True})
    seen = _count(_finished(context, picks))
    assert [one.pick_no for one in seen] == [n for n in range(1, 33) if n not in (4, 21)]


def test_a_kept_player_is_off_the_board_from_the_start() -> None:
    context = _context(teams=8, rounds=4)
    players = [f"p{i:03d}" for i in range(1, 33)]
    picks = _picked(context, players)
    keeper = make_pick(context, 32, make_player("p000", Position.RB))
    keeper = keeper.model_copy(update={"is_keeper": True})
    seen = _count(_finished(context, [*picks[:31], keeper]))
    assert (seen[0].name, seen[0].ours, seen[0].average) == ("Player p001", 1, 1)


def test_a_player_outside_our_list_is_a_miss_for_both() -> None:
    context = _context(teams=8, rounds=4)
    seen = _count(_finished(context, _picked(context, ["x1", *_some_players(31)])))
    assert (seen[0].ours, seen[0].average, seen[0].chance) == (None, None, None)
    made = card(seen, "m2", kind="mock", model="x", since=1, made=NOW)
    assert made.picks == 28
    assert "Player x1" not in {one.name for one in made.missed}


def test_best_calls_are_the_ones_average_pick_order_did_not_name() -> None:
    def one(no: int, ours: int | None, average: int | None, chance: float) -> Seen:
        return Seen(no, 1, f"m{no}", no, f"P{no}", "RB", ours, average, chance)

    seen = [one(1, 1, 1, 0.9), one(2, 2, None, 0.3), one(3, 1, None, 0.2), one(4, None, 1, 0.01)]
    made = card(seen, "m9", kind="league", model="x", since=1, made=NOW)
    assert [line.pick_no for line in made.best] == [3, 2, 1]
    assert [line.pick_no for line in made.missed] == [4]
    assert (made.first, made.three, made.average_first, made.average_three) == (2, 3, 2, 2)


def test_which_drafts_get_no_card() -> None:
    assert not_counted(_context()) is None
    assert not_counted(_context(league_kind=LeagueKind.MOCK)) is None
    assert not_counted(_context(league_kind=LeagueKind.KEEPER)) is None
    assert not_counted(_context(draft_type=DraftType.AUCTION)) == "a auction draft"
    assert not_counted(_context(league_kind=LeagueKind.DYNASTY)) is not None
    assert not_counted(_context(draft_id="practice-abc")) == "a practice draft"


def test_a_model_or_average_picks_of_another_kind_have_another_mark() -> None:
    assert mark(_predictor()) == mark(_predictor())
    assert len({mark(_predictor()), mark(_predictor(299)), mark(_predictor(strength=2.0))}) == 3


# ------------------------------------------------------------------- the service


@dataclass(eq=False)
class Room:
    """What the service needs of a followed draft."""

    engine: DraftEngine
    ended: bool = False
    _pulse: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def draft_id(self) -> str:
        return self.engine.context.draft_id

    def notify(self) -> None:
        pulse, self._pulse = self._pulse, asyncio.Event()
        pulse.set()

    def wait_changed(self) -> Any:
        return self._pulse.wait()

    @property
    def session(self) -> DraftSession:
        return cast(DraftSession, self)

    def make(self, picks: Sequence[DraftPick]) -> None:
        for pick in picks:
            self.engine.apply(PickMade(pick=pick))
        self.notify()

    def over(self) -> None:
        self.engine.apply(StatusChanged(previous=self.engine.status, current=DraftStatus.COMPLETE))
        self.notify()


class Night:
    """The real prediction service and the count behind it."""

    def __init__(self, store: CalledStore | None = None) -> None:
        self.predictor = _predictor()
        self.predictions = PredictionService(
            lambda _: self.predictor, PredictionLimits(runs=50, workers=1, timeout_seconds=5)
        )
        self.store = store or CalledStore(None)
        self.busy = False
        self.service = CalledService(
            self.predictions,
            lambda: self.store,
            busy=lambda: self.busy,
            pause=0,
            quiet=0.01,
            now=lambda: NOW,
        )

    async def __aenter__(self) -> Night:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.service.close()
        await self.predictions.close()
        self.store.close()

    async def ask(self, room: Room, account: str = ME, team: str = "m1") -> None:
        await self.predictions.availability(room.session, team, client=account)
        await asyncio.sleep(0.05)  # the watch reads what the odds are made from

    async def done(self) -> None:
        await asyncio.wait_for(asyncio.gather(*list(self.service._tasks.values())), 20)

    def card(
        self, account: str = ME, draft: str = "d1", platform: str = "sleeper"
    ) -> Called | None:
        return self.store.get(account, platform, draft, 2027)


async def test_a_followed_draft_is_counted_once_it_is_over() -> None:
    context = _context(teams=8, rounds=4)
    picks = _picked(context, _some_players(32))
    async with Night() as night:
        room = Room(DraftEngine(context))
        await night.ask(room)
        room.make(picks[:-1])
        assert night.card() is None
        assert not night.service.working(ME, "sleeper", "d1")
        night.busy = True  # another draft is under way: the count waits for it
        room.make(picks[-1:])
        room.over()
        await asyncio.sleep(0.05)
        assert night.service.working(ME, "sleeper", "d1")
        assert not night.service.working("account:8", "sleeper", "d1")
        assert night.card() is None
        night.busy = False
        await night.done()
        made = night.card()
        assert made is not None
        seen = _count(_finished(context, picks))
        assert made == card(
            seen, "m1", kind="league", model=mark(night.predictor), since=1, made=NOW
        )
        assert not night.service.working(ME, "sleeper", "d1")
        assert [(t.kind, t.drafts, t.picks) for t in night.store.totals()] == [("league", 1, 28)]


async def test_followed_from_the_middle_as_after_a_restart() -> None:
    context = _context(teams=8, rounds=4)
    picks = _picked(context, _some_players(32))
    async with Night() as night:
        room = Room(DraftEngine(context))
        room.make(picks[:20])
        await night.ask(room)
        room.make(picks[20:])
        room.over()
        await night.done()
        made = night.card()
        assert made is not None
        assert made.since == 21
        assert made.picks == sum(p.manager.platform_id != "m1" for p in picks[20:])


async def test_two_people_in_one_draft_get_a_card_each_and_one_place_in_the_totals() -> None:
    context = _context(teams=8, rounds=3, league_kind=LeagueKind.MOCK)
    async with Night() as night:
        room = Room(DraftEngine(context))
        await night.ask(room)
        await night.ask(room, "account:8", "m2")
        room.make(_picked(context, _some_players(24)))
        room.over()
        await night.done()
        mine, theirs = night.card(), night.card("account:8")
        assert mine is not None
        assert theirs is not None
        assert (mine.kind, mine.picks, theirs.picks) == ("mock", 21, 21)
        assert {one.of for one in mine.teams} == {2, 3, 4, 5, 6, 7, 8}
        assert {one.of for one in theirs.teams} == {1, 3, 4, 5, 6, 7, 8}
        assert [(t.kind, t.drafts) for t in night.store.totals()] == [("mock", 1)]


async def test_no_card_when_the_model_changed_on_the_way() -> None:
    context = _context(teams=8, rounds=3)
    async with Night() as night:
        room = Room(DraftEngine(context))
        await night.ask(room)
        night.predictor = _predictor(strength=2.0)
        room.make(_picked(context, _some_players(24)))
        room.over()
        await night.done()
        assert night.card() is None
        assert night.store.totals() == []


@pytest.mark.parametrize("why", ["gone", "stopped short", "no account"])
async def test_no_card(why: str) -> None:
    context = _context(teams=8, rounds=3)
    async with Night() as night:
        room = Room(DraftEngine(context))
        await night.ask(room, "10.0.0.1" if why == "no account" else ME)
        room.make(_picked(context, _some_players(24))[: 9 if why == "stopped short" else None])
        if why == "gone":
            night.service.forget(ME)
        if why == "stopped short":
            room.ended = True
            room.notify()
        else:
            room.over()
        await night.done()
        assert night.store.count(ME) == 0


async def test_an_auction_is_never_watched() -> None:
    async with Night() as night:
        night.service.watch(Room(DraftEngine(_context(draft_type=DraftType.AUCTION))).session)
        assert not night.service._tasks


async def test_the_server_stopping_ends_a_count_in_the_middle() -> None:
    context = _context(teams=8, rounds=3)
    async with Night() as night:
        room = Room(DraftEngine(context))
        await night.ask(room)
        room.make(_picked(context, _some_players(24)))
        night.busy = True
        room.over()
        await asyncio.sleep(0.03)
        await night.service.close()
        assert night.card() is None
    for thread in threading.enumerate():
        if thread.name.startswith("called"):
            thread.join(5)
            assert not thread.is_alive()


def test_an_espn_draft_goes_by_its_league() -> None:
    context = _context(platform=Platform.ESPN, draft_id="espn-1", league_id="55")
    assert draft_key(context) == "55"
    assert draft_key(_context()) == "d1"


# --------------------------------------------------------------------- the store


def _kept(kind: str = "league") -> Called:
    seen = [Seen(2, 1, "m2", 2, "Jake Passer", "QB", 1, None, 0.4)]
    return card(seen, "m1", kind=kind, model="abc", since=1, made=NOW)


def test_the_store_seals_a_card_and_forgets_it_with_the_account(tmp_path: Path) -> None:
    path = tmp_path / "called.sqlite3"
    key = DataKey("k" * 44)
    store = CalledStore(path, key=key)
    store.keep(ME, "sleeper", "d1", 2027, _kept(), date(2027, 8, 30))
    store.add(_kept())
    store.add(_kept())
    store.close()
    assert b"Passer" not in path.read_bytes()
    store = CalledStore(path, key=key)
    assert store.get(ME, "sleeper", "d1", 2027) == _kept()
    assert store.get("account:8", "sleeper", "d1", 2027) is None
    assert store.delete_account(ME) == 1
    assert store.get(ME, "sleeper", "d1", 2027) is None
    assert [(t.drafts, t.picks, t.first, t.average_three) for t in store.totals()] == [(2, 2, 2, 0)]
    store.close()


# --------------------------------------------------------------------- the route


def test_the_route_gives_only_your_own_card() -> None:
    with TestClient(create_app(Settings(environment="test"))) as client:
        path = "/api/v1/called/sleeper/d1"
        assert client.get(path, params={"season": 2027}).json() == {"status": "none", "card": None}
        store: CalledStore = client.app.state.called  # type: ignore[attr-defined]
        store.keep("testclient", "sleeper", "d1", 2027, _kept("mock"), date(2027, 8, 30))
        body = client.get(path, params={"season": 2027}).json()
        assert body["status"] == "ready"
        made: Mapping[str, Any] = body["card"]
        assert (made["kind"], made["picks"], made["three"], made["averageThree"]) == (
            "mock",
            1,
            1,
            0,
        )
        assert made["rounds"] == [{"of": 1, "picks": 1, "ours": 1, "average": 0}]
        assert made["best"][0]["name"] == "Jake Passer"
        assert "model" not in made
        assert client.get(path, params={"season": 2026}).json()["status"] == "none"
        assert (
            client.get("/api/v1/called/sleeper/a%20b", params={"season": 2027}).status_code == 422
        )


def test_the_owners_line_has_totals_only() -> None:
    words = _called(
        [Total("league", 3, 400, 90, 180, 70, 150), Total("mock", 1, 100, 20, 40, 21, 41)]
    )
    assert "League drafts" in words
    assert "Mock drafts" in words
    assert "90 / 70" in words
    assert "180 / 150" in words
    assert "No draft counted yet" in _called([])


def test_the_odds_are_the_ones_the_live_report_gave() -> None:
    context = _context(teams=8, rounds=4)
    predictor, engine = _predictor(), DraftEngine(context)
    for pick in _picked(context, _some_players(11)):
        engine.apply(PickMade(pick=pick))
    odds = predictor.clock_odds(engine)
    assert odds is not None
    shown = predictor.predict(engine, "m1").current_pick_likely
    assert shown
    names = list(odds.chances)[: len(shown)]
    assert [one.player_id for one in shown] == names
    assert [one.probability for one in shown] == pytest.approx(
        [odds.chances[name] for name in names], abs=1e-3
    )
