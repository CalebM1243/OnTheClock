"""Report formatting, the ESPN card store, and the Sleeper service's cache."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.config import MAX_ACCOUNTS_LIMIT
from ontheclock.transactions import store as store_module
from ontheclock.transactions.espn import espn_photo
from ontheclock.transactions.grade import (
    Move,
    MoveGrade,
    MoveKind,
    Report,
    Side,
    SideGrade,
    TeamTotal,
)
from ontheclock.transactions.report import MAX_NAMES_PER_SIDE, MAX_TRAIL, Card, card_of
from ontheclock.transactions.service import (
    MAX_KEPT,
    TransactionService,
    TransactionsNotReadyError,
    sleeper_photo,
)
from ontheclock.transactions.store import MAX_CALLERS, MAX_LEAGUES_PER_CALLER, CardStore


def _grade(kind: MoveKind, swing: float, week: int, gets: set[str], gain: float) -> MoveGrade:
    move = Move(kind, week, (Side(1, frozenset(gets), frozenset()),))
    return MoveGrade(move, (SideGrade(1, gain, 3, week),), None, swing)


def test_card_rounds_names_unknown_players_and_orders_by_biggest_swing() -> None:
    many = {f"p{i}" for i in range(MAX_NAMES_PER_SIDE + 5)}
    report = Report(
        (
            _grade(MoveKind.WAIVER, 2.0, 2, {"a"}, 2.04),
            _grade(MoveKind.FREE_AGENT, -9.0, 5, many, -9.06),
            _grade(MoveKind.WAIVER, 5.0, 1, {"zzz"}, 5.0),
        ),
        (TeamTotal(1),),
    )
    card = card_of(report, {"a": "Ann A"}, 4)
    assert [m.swing for m in card.moves] == [-9.0, 5.0, 2.0]  # by size, not sign
    assert card.moves[2].sides[0].gets == ("Ann A",)
    assert card.moves[1].sides[0].gets == ("Unknown player",)
    assert len(card.moves[0].sides[0].gets) == MAX_NAMES_PER_SIDE
    assert card.moves[0].sides[0].gain == -9.1
    assert card.weeks_graded == 4


def test_card_orders_equal_swings_by_week() -> None:
    report = Report(
        (_grade(MoveKind.WAIVER, 3.0, 9, set(), 3.0), _grade(MoveKind.WAIVER, 3.0, 2, set(), 3.0))
    )
    assert [m.week for m in card_of(report, {}, 1).moves] == [2, 9]


def _card() -> Card:
    return Card((), (), 1)


NOW = datetime(2026, 12, 16, tzinfo=UTC)


def test_store_keeps_per_caller_and_forgets() -> None:
    store = CardStore()
    store.put("a", "1", 2026, _card(), NOW)
    assert store.get("a", "1") is not None
    assert store.get("b", "1") is None
    assert store.count("a") == 1
    assert store.forget("a") == 1
    assert store.get("a", "1") is None
    assert store.forget("a") == 0


def test_store_caps_leagues_and_callers() -> None:
    store = CardStore()
    for i in range(MAX_LEAGUES_PER_CALLER + 3):
        store.put("a", str(i), 2026, _card(), NOW)
    assert store.count("a") == MAX_LEAGUES_PER_CALLER
    assert store.get("a", "0") is None
    assert store.get("a", str(MAX_LEAGUES_PER_CALLER + 2)) is not None
    for i in range(MAX_CALLERS + 2):
        store.put(f"c{i}", "1", 2026, _card(), NOW)
    assert store.count("c0") == 0
    assert store.count(f"c{MAX_CALLERS + 1}") == 1


def test_store_expires_old_cards() -> None:
    clock = [0.0]
    store = CardStore(monotonic=lambda: clock[0])
    store.put("a", "1", 2026, _card(), NOW)
    clock[0] = store_module.KEEP_SECONDS - 1
    assert store.get("a", "1") is not None
    clock[0] = store_module.KEEP_SECONDS
    assert store.get("a", "1") is None
    assert store.count("a") == 0


class _Client:
    """Just enough of a Sleeper client; ``league`` answers /league/<id>."""

    def __init__(self, league: object, week: int = 1) -> None:
        self.league = league
        self.calls = 0
        self.week = week

    async def get_raw(self, path: str) -> object:
        self.calls += 1
        if path.endswith("/rosters"):
            return {"not": "a list"}
        return self.league

    async def get_raw_nfl_state(self) -> object:
        return {"season": "2026", "season_type": "regular", "week": self.week}


def _service(client: _Client, clock: list[float] | None = None) -> TransactionService:
    now = clock if clock is not None else [0.0]
    return TransactionService(client, monotonic=lambda: now[0])  # type: ignore[arg-type]


def test_service_refuses_bad_season_and_bad_rosters() -> None:
    bad = _service(_Client({"season": "abc"}))
    with pytest.raises(UnexpectedPayloadError):
        asyncio.run(bad.report("1"))
    rosters = _service(_Client({"season": "2026"}, week=2))
    with pytest.raises(UnexpectedPayloadError):
        asyncio.run(rosters.report("1"))


def test_service_keeps_a_card_for_a_while_and_bounds_what_it_keeps() -> None:
    clock = [0.0]
    service = _service(_Client({"season": "2026"}), clock)

    async def fake_read(league_id: str) -> Card:
        fake_read.reads += 1  # type: ignore[attr-defined]
        return _card()

    fake_read.reads = 0  # type: ignore[attr-defined]
    service._read = fake_read  # type: ignore[method-assign]

    async def run() -> None:
        await service.report("1")
        await service.report("1")
        assert fake_read.reads == 1  # type: ignore[attr-defined]
        clock[0] = 10_000.0
        await service.report("1")
        assert fake_read.reads == 2  # type: ignore[attr-defined]
        for i in range(MAX_KEPT + 5):
            await service.report(f"x{i}")
        assert len(service._kept) <= MAX_KEPT

    asyncio.run(run())


def test_not_ready_error_is_a_value_error() -> None:
    assert issubclass(TransactionsNotReadyError, ValueError)


def test_player_names_are_read_again_for_a_new_season() -> None:
    class Row:
        player_id = "p1"
        player = None

    class Client(_Client):
        reads = 0

        async def get_season_projections(self, season: str) -> list[Row]:
            Client.reads += 1
            return [Row()]

    service = _service(Client({}))

    async def run() -> None:
        await service._players("2026")
        await service._players("2026")
        assert Client.reads == 1
        await service._players("2027")
        assert Client.reads == 2

    asyncio.run(run())


class _Answers(_Client):
    def __init__(self, answers: dict[str, object]) -> None:
        super().__init__(None, week=2)
        self.answers = answers

    async def get_raw(self, path: str) -> object:
        return self.answers.get(path)


@pytest.mark.parametrize(
    "answers",
    [
        {"/league/1": {"season": "2026"}, "/league/1/rosters": []},  # a week isn't a list
        {
            "/league/1": {"season": "2026"},
            "/league/1/rosters": [],
            "/league/1/matchups/1": [],
            "/league/1/transactions/1": {"x": 1},
        },
    ],
)
def test_a_week_that_is_not_a_list_is_refused(answers: dict[str, object]) -> None:
    service = _service(_Answers(answers))
    with pytest.raises(UnexpectedPayloadError):
        asyncio.run(service.report("1"))


def test_a_league_with_no_season_is_refused() -> None:
    service = _service(_Answers({"/league/1": {"settings": {}}}))
    with pytest.raises(UnexpectedPayloadError):
        asyncio.run(service.report("1"))


def test_two_requests_for_one_league_share_one_read() -> None:
    service = _service(_Client({"season": "2026"}))
    started = asyncio.Event()
    release = asyncio.Event()
    reads: list[str] = []

    async def slow_read(league_id: str) -> Card:
        reads.append(league_id)
        started.set()
        await release.wait()
        return _card()

    service._read = slow_read  # type: ignore[method-assign]

    async def run() -> None:
        first = asyncio.create_task(service.report("1"))
        await started.wait()
        second = asyncio.create_task(service.report("1"))
        await asyncio.sleep(0)
        release.set()
        assert await first is await second
        assert reads == ["1"]
        assert service._reading == {}

    asyncio.run(run())


def test_a_failed_shared_read_fails_everyone_and_is_tried_again() -> None:
    service = _service(_Client({"season": "2026"}))
    started = asyncio.Event()
    release = asyncio.Event()
    calls = [0]

    async def read(league_id: str) -> Card:
        calls[0] += 1
        started.set()
        await release.wait()
        raise UnexpectedPayloadError("broken")

    service._read = read  # type: ignore[method-assign]

    async def run() -> None:
        first = asyncio.create_task(service.report("1"))
        await started.wait()
        second = asyncio.create_task(service.report("1"))
        await asyncio.sleep(0)
        release.set()
        for task in (first, second):
            with pytest.raises(UnexpectedPayloadError):
                await task
        with pytest.raises(UnexpectedPayloadError):
            await service.report("1")
        assert calls[0] == 2  # not remembered as a success

    asyncio.run(run())


def test_card_carries_headshots_lined_up_with_the_sorted_names_and_the_trail() -> None:
    move = Move(MoveKind.TRADE, 4, (Side(1, frozenset({"20", "10"}), frozenset({"-16001"})),))
    grade = MoveGrade(move, (SideGrade(1, 6.04, 2, 4, (2.0, 6.04), (4, 6)),), 1, 6.04)
    names = {"20": "Zed Z", "10": "Abe A", "-16001": "Rams D/ST"}
    card = card_of(Report((grade,), (TeamTotal(1),)), names, 5, None, photo=espn_photo)
    side = card.moves[0].sides[0]
    assert side.gets == ("Abe A", "Zed Z")
    assert side.gets_photos == (espn_photo("10"), espn_photo("20"))
    assert side.gives_photos == ("",)  # a defense has no headshot
    assert side.first_week == 4
    assert side.trail == (2.0, 6.0)
    assert side.trail_weeks == (4, 6)


def test_photo_addresses_are_the_two_allowed_hosts_and_empty_for_defenses() -> None:
    assert sleeper_photo("4046") == "https://sleepercdn.com/content/nfl/players/thumb/4046.jpg"
    assert sleeper_photo("KC") == ""
    assert espn_photo("3918298") == "https://a.espncdn.com/i/headshots/nfl/players/full/3918298.png"
    assert espn_photo("-16001") == ""


def test_the_trail_is_capped_for_a_long_season() -> None:
    move = Move(MoveKind.WAIVER, 1, (Side(1, frozenset({"1"}), frozenset()),))
    long = tuple(float(i) for i in range(MAX_TRAIL + 8))
    weeks = tuple(range(1, len(long) + 1))
    grade = MoveGrade(move, (SideGrade(1, 1.0, len(long), 1, long, weeks),), None, 1.0)
    card = card_of(Report((grade,), (TeamTotal(1),)), {}, 30)
    assert len(card.moves[0].sides[0].trail) == MAX_TRAIL
    assert len(card.moves[0].sides[0].trail_weeks) == MAX_TRAIL


def test_the_card_caps_are_twelve_names_and_twenty_two_weeks() -> None:
    assert (MAX_NAMES_PER_SIDE, MAX_TRAIL) == (12, 22)
    many = frozenset(f"p{i:02}" for i in range(13))
    move = Move(MoveKind.TRADE, 1, (Side(1, many, many),))
    long = tuple(float(i) for i in range(23))
    grade = MoveGrade(move, (SideGrade(1, 1.0, 23, 1, long, tuple(range(1, 24))),), 1, 6.04)
    (card_move,) = card_of(Report((grade,), (TeamTotal(1),)), {}, 23).moves
    side = card_move.sides[0]
    assert len(side.gets) == len(side.gives) == len(side.gets_photos) == 12
    assert side.trail == long[:22]
    assert side.trail_weeks == tuple(range(1, 23))
    assert card_move.swing == 6.0  # rounded to a tenth


def test_store_keeps_a_card_for_a_week() -> None:
    clock = [0.0]
    store = CardStore(monotonic=lambda: clock[0])
    store.put("a", "1", 2026, _card(), NOW)
    clock[0] = 7 * 24 * 3600.0 - 0.5
    assert store.count("a") == 1
    clock[0] = 7 * 24 * 3600.0
    assert store.count("a") == 0


def test_store_keeps_ten_leagues_and_as_many_callers_as_accounts() -> None:
    assert (MAX_LEAGUES_PER_CALLER, MAX_CALLERS) == (10, MAX_ACCOUNTS_LIMIT)
    store = CardStore()
    for i in range(10):
        store.put("a", str(i), 2026, _card(), NOW)
    assert store.count("a") == 10
    store.put("a", "10", 2026, _card(), NOW)
    assert store.get("a", "0") is None
    assert store.get("a", "1") is not None
    for i in range(1, MAX_CALLERS):  # with "a": exactly as many callers as may exist
        store.put(f"c{i}", "1", 2026, _card(), NOW)
    assert store.count("a") == 10
    store.put(f"c{MAX_CALLERS}", "1", 2026, _card(), NOW)
    assert store.count("a") == 0  # the caller seen longest ago goes
    assert store.count("c1") == 1


def test_store_put_again_refreshes_a_league_and_its_caller() -> None:
    clock = [0.0]
    store = CardStore(monotonic=lambda: clock[0])
    store.put("a", "1", 2026, _card(), NOW)
    clock[0] = 7 * 24 * 3600.0 - 1
    store.put("a", "1", 2027, _card(), NOW)
    clock[0] = 7 * 24 * 3600.0 + 1
    kept = store.get("a", "1")
    assert kept is not None
    assert kept.season == 2027
