"""ESPN lineup changes ordered from a phone (issue #2011): an order is carried out once, by
one computer, in time or not at all, and a failure reaches the person's phone. Nothing here
talks to ESPN."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from ontheclock.alerts_push.webpush import Delivery
from ontheclock.api import phone_orders
from ontheclock.config import Settings
from ontheclock.lineup_orders import (
    BEFORE_KICKOFF_SECONDS,
    LEASE_SECONDS,
    PHONE_SECONDS,
    RUN_SECONDS,
    KeptOrder,
    LineupOrderStore,
    OrderMove,
    OrderStateError,
)
from ontheclock.main import create_app
from ontheclock.waivers.matchup import Game, Slate, WeekLines
from tests.unit.test_lineup_orders import LEAGUE, NOTICE, ORDERS, SWAP, _agree, _order, _team

NEXT = "/api/v1/espn/lineup-orders/next"
COMPUTER = "/api/v1/espn/lineup-computer"
BOTH_ON = "espn_lineup_write=owner,espn_lineup_phone=owner"


class Clock:
    def __init__(self) -> None:
        self.at = 1_000_000.0

    def __call__(self) -> float:
        return self.at


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(clock: Clock) -> Iterator[LineupOrderStore]:
    store = LineupOrderStore(clock=clock)
    yield store
    store.close()


def _add(store: LineupOrderStore, order_id: str, league: str = "5", account: str = "a") -> None:
    store.add(
        account,
        KeptOrder(
            id=order_id, league_id=league, season=2026, week=1, team_id=1, made_at=store.now,
            before={1: 20}, moves=[OrderMove(player_id=1, name="A", from_slot=20, to_slot=0)],
        ),
    )  # fmt: skip


def _sent(store: LineupOrderStore, order_id: str, league: str = "5") -> None:
    _add(store, order_id, league)
    store.send("a", order_id, None)


# --------------------------------------------------------------------- an order's life


def test_the_computer_that_took_it_makes_it_once(store: LineupOrderStore) -> None:
    _sent(store, "x")
    with pytest.raises(OrderStateError):  # not the phone's own browser
        store.start("a", "x")
    taken = store.take("a", {"5"})
    assert taken is not None
    assert taken.taker is not None
    assert store.take("a", {"5"}) is None  # a second computer gets nothing
    for wrong in (None, "z" * 32):
        with pytest.raises(OrderStateError):
            store.start("a", "x", wrong)
    assert store.start("a", "x", taken.taker).state == "sending"
    with pytest.raises(OrderStateError):
        store.start("a", "x", taken.taker)
    with pytest.raises(OrderStateError):  # the other computer's word doesn't count
        store.end("a", "x", "refused", "late")
    assert store.end("a", "x", "done", None, taken.taker).state == "done"
    assert store.failed() == []


def test_nothing_is_taken_before_the_yes(store: LineupOrderStore) -> None:
    _add(store, "x")
    assert store.take("a", {"5"}) is None
    assert not store.waits("a")


def test_one_that_ran_out_is_dead_when_the_computer_wakes(
    store: LineupOrderStore, clock: Clock
) -> None:
    _sent(store, "x")
    clock.at += PHONE_SECONDS + 1
    assert store.take("a", {"5"}) is None
    gone = store.get("a", "x")
    assert gone is not None
    assert (gone.state, gone.reason) == ("refused", "no_computer")
    assert [(a, o.id, o.reason) for a, o in store.failed()] == [("a", "x", "no_computer")]
    assert store.failed() == []  # told once


def test_a_computer_that_slept_after_taking_it_cannot_start_it(
    store: LineupOrderStore, clock: Clock
) -> None:
    _sent(store, "x")
    first = store.take("a", {"5"})
    assert first is not None
    clock.at += LEASE_SECONDS
    second = store.take("a", {"5"})
    assert second is not None
    assert second.taker != first.taker
    with pytest.raises(OrderStateError):
        store.start("a", "x", first.taker)
    clock.at += PHONE_SECONDS
    with pytest.raises(OrderStateError):
        store.start("a", "x", second.taker)
    assert [o.reason for _, o in store.failed()] == ["late"]


def test_it_ends_before_the_first_kickoff(store: LineupOrderStore, clock: Clock) -> None:
    _add(store, "x")
    sent = store.send("a", "x", clock.at + 400)
    assert sent.until == clock.at + 400 - BEFORE_KICKOFF_SECONDS
    _add(store, "y", "6")
    with pytest.raises(OrderStateError, match="about to start"):
        store.send("a", "y", clock.at + BEFORE_KICKOFF_SECONDS)
    _add(store, "z", "7")
    far = store.send("a", "z", clock.at + 90_000)
    assert far.until == clock.at + PHONE_SECONDS


def test_a_newer_one_takes_the_place_of_a_waiting_one_only(store: LineupOrderStore) -> None:
    _sent(store, "x")
    _sent(store, "other", "6")
    first = store.take("a", {"5"})
    _sent(store, "y")
    old = store.get("a", "x")
    assert old is not None
    assert old.reason == "replaced"
    assert first is not None
    with pytest.raises(OrderStateError):
        store.start("a", "x", first.taker)
    taken = store.take("a", {"5"})
    assert taken is not None
    assert taken.id == "y"
    store.start("a", "y", taken.taker)
    _add(store, "z")
    with pytest.raises(OrderStateError, match="right now"):
        store.send("a", "z", None)
    other = store.get("a", "other")
    assert other is not None
    assert other.state == "waiting"
    assert store.failed() == []  # a replaced one is no failure


def test_a_started_change_without_a_word_is_unknown(store: LineupOrderStore, clock: Clock) -> None:
    _sent(store, "x")
    taken = store.take("a", {"5"})
    assert taken is not None
    clock.at += PHONE_SECONDS - 10
    with pytest.raises(OrderStateError):  # its 90 seconds don't matter, its secret does
        store.start("a", "x", "z" * 32)
    store.start("a", "x", taken.taker)
    clock.at += RUN_SECONDS  # past its end: being made, so not dead
    assert store.failed() == []
    clock.at += 1
    assert [(o.state, o.reason) for _, o in store.failed()] == [("unknown", "no_answer")]


def test_taking_it_back(store: LineupOrderStore) -> None:
    _sent(store, "x")
    assert store.cancel("a", "x").reason == "cancelled"
    assert store.take("a", {"5"}) is None
    _sent(store, "y")
    taken = store.take("a", {"5"})
    assert taken is not None
    store.start("a", "y", taken.taker)
    _add(store, "z")
    for late in ("x", "y", "z", "nothing"):
        with pytest.raises(OrderStateError):
            store.cancel("a", late)
    assert store.failed() == []


def test_it_survives_a_restart_and_goes_with_the_account(tmp_path: Path, clock: Clock) -> None:
    path = tmp_path / "o.sqlite3"
    store = LineupOrderStore(path, clock=clock)
    _sent(store, "x")
    _sent(store, "y", "6")
    store.computer_seen("a")
    store.close()
    store = LineupOrderStore(path, clock=clock)
    assert store.last_seen("a") == clock.at
    taken = store.take("a", {"6"})
    assert taken is not None
    assert taken.id == "y"
    store.delete_account("a")
    clock.at += 10_000
    assert (store.failed(), store.last_seen("a"), store.take("a", {"5"})) == ([], None, None)
    store.close()


ACTS = st.lists(
    st.one_of(
        st.tuples(st.just("send"), st.integers(0, 2)),
        st.tuples(st.just("take"), st.integers(0, 1)),
        st.tuples(st.just("start"), st.integers(0, 1)),
        st.tuples(st.just("wait"), st.integers(1, 1000)),
    ),
    max_size=40,
)


@given(ACTS)
def test_whatever_happens_no_order_is_started_twice_or_late(acts: list[tuple[str, int]]) -> None:
    clock = Clock()
    store = LineupOrderStore(clock=clock)
    ends: dict[str, float] = {}
    started: list[str] = []
    holds: dict[int, KeptOrder] = {}
    for n, (act, arg) in enumerate(acts):
        if act == "wait":
            clock.at += arg
        elif act == "send":
            _add(store, str(n), str(arg))
            try:
                ends[str(n)] = store.send("a", str(n), None).until or 0
            except OrderStateError:
                continue
        elif act == "take":
            taken = store.take("a", {"0", "1", "2"})
            if taken is not None:
                holds[arg] = taken
        elif arg in holds:
            order = holds[arg]
            try:
                store.start("a", order.id, order.taker)
            except OrderStateError:
                continue
            assert clock.at <= ends[order.id]
            started.append(order.id)
    assert len(started) == len(set(started))
    store.close()


# ------------------------------------------------------------------------- the routes


class Lines:
    """A schedule: Buffalo (1's and 7's club or not, all play then) at ``at``."""

    def __init__(self, at: datetime) -> None:
        self.at = at

    async def week(self, season: int, week: int) -> WeekLines:
        clubs = ("BUF", "MIA", "NYJ", "NE", "ATL", "CHI", "DAL", "KC", "SF", "GB", "DET", "CLE")
        games = {c: Game(None, None, True, self.at) for c in clubs}
        return WeekLines(games, datetime.now(UTC))

    async def upcoming(self) -> Slate:
        return Slate(2026, 14, {"BUF": self.at})


@pytest.fixture
def api() -> Iterator[TestClient]:
    with TestClient(
        create_app(Settings(features=BOTH_ON, espn_lineup_notice="Read this."))
    ) as client:
        assert client.post(f"{LEAGUE}/waivers", content=json.dumps(_team())).status_code == 200
        _agree(client)
        _plays(client, timedelta(days=2))
        yield client


def _plays(api: TestClient, after: timedelta) -> None:
    api.app.state.game_lines = Lines(datetime.now(UTC) + after)  # type: ignore[attr-defined]
    api.app.state.phone_orders_near = None  # type: ignore[attr-defined]


def _next(api: TestClient, *leagues: str) -> dict[str, Any]:
    answer = api.post(NEXT, json={"leagues": list(leagues or ("555",))})
    assert answer.status_code == 200, answer.text
    found: dict[str, Any] = answer.json()
    return found


def _send(api: TestClient) -> str:
    one = f"{ORDERS}/{_order(api)['id']}"
    answer = api.post(f"{one}/send")
    assert answer.status_code == 200, answer.text
    return one


def test_from_the_phones_yes_to_done(api: TestClient) -> None:
    assert api.get(COMPUTER).json() == {"here": False, "seenSeconds": None, "every": 300}
    assert _next(api)["order"] is None
    assert api.get(COMPUTER).json()["here"] is True
    one = _send(api)
    waiting = api.get(one).json()
    assert (waiting["state"], waiting["taken"]) == ("waiting", False)
    assert 890 <= waiting["secondsLeft"] <= 900
    assert _next(api, "556")["order"] is None  # a computer without this league
    got = _next(api)["order"]
    assert one.endswith(got["id"])
    assert got["leagueId"] == "555"
    assert api.get(one).json()["taken"] is True
    mine = {"taker": got["taker"]}
    assert api.post(f"{one}/start").status_code == 409
    assert api.post(f"{one}/start", json=mine).status_code == 200
    assert api.post(f"{one}/cancel").status_code == 409
    assert api.post(f"{one}/result", json={"outcome": "done"}).status_code == 409
    assert api.post(f"{one}/result", json={"outcome": "done", **mine}).json()["state"] == "done"
    # The phone never reads the computer's secret.
    assert got["taker"] not in api.get(one).text


def test_how_often_a_computer_asks(api: TestClient) -> None:
    assert _next(api)["again"] == 300
    api.get(COMPUTER)  # somebody looks at the page on a phone
    assert _next(api)["again"] == 60
    api.app.state.phone_orders_wanted.clear()  # type: ignore[attr-defined]
    assert _next(api)["again"] == 300
    _plays(api, timedelta(hours=2))
    assert _next(api)["again"] == 60


def test_an_order_ends_two_minutes_before_his_game(api: TestClient) -> None:
    _plays(api, timedelta(minutes=7))
    one = _send(api)
    assert 290 <= api.get(one).json()["secondsLeft"] <= 300
    _plays(api, timedelta(minutes=1))
    late = api.post(f"{ORDERS}/{_order(api)['id']}/send")
    assert late.status_code == 409
    assert "about to start" in late.json()["detail"]


@pytest.mark.parametrize("switch", ["espn_lineup_write", "espn_lineup_phone"])
def test_switched_off_after_a_computer_took_it(api: TestClient, switch: str) -> None:
    one = _send(api)
    mine = {"taker": _next(api)["order"]["taker"]}
    api.app.state.features._levels[switch] = "off"  # type: ignore[attr-defined]
    assert api.post(f"{one}/start", json=mine).status_code == 404
    assert api.post(NEXT, json={"leagues": ["555"]}).status_code == 404
    assert api.get(COMPUTER).status_code == 404


def test_the_phone_switch_alone_opens_nothing() -> None:
    with TestClient(create_app(Settings(features="espn_lineup_phone=owner"))) as api:
        assert api.get(COMPUTER).status_code == 404
        assert api.post(NEXT, json={"leagues": []}).status_code == 404


def test_no_agreement_no_order() -> None:
    with TestClient(create_app(Settings(features=BOTH_ON, espn_lineup_notice="Read."))) as api:
        assert api.get(NOTICE).json()["agreed"] is False
        api.post(f"{LEAGUE}/waivers", content=json.dumps(_team()))
        _agree(api)
        one = _send(api)
        api.app.state.settings.espn_lineup_notice = "New words."  # type: ignore[attr-defined]
        assert _next(api)["order"] is None
        assert api.get(COMPUTER).json()["here"] is True
        assert api.post(f"{one}/start", json={"taker": "a" * 32}).status_code == 403


def test_what_cannot_be_sent(api: TestClient) -> None:
    other = f"/api/v1/espn/leagues/556/lineup/orders/{_order(api)['id']}"
    assert api.post(f"{other}/send").status_code == api.post(f"{other}/cancel").status_code == 404
    one = _send(api)
    assert api.post(f"{one}/send").status_code == 409  # a second tap
    assert api.post(f"{one}/cancel").json()["reason"] == "cancelled"
    assert api.post(NEXT, json={"leagues": ["5"] * 21}).status_code == 422
    assert api.post(NEXT, json={"leagues": ["abc"]}).status_code == 422
    assert SWAP["player"] == 2


# ------------------------------------------------------------------- telling a failure


class Phones:
    def __init__(self) -> None:
        self.said: list[dict[str, Any]] = []
        self.answer = Delivery.SENT
        self.gone: list[str] = []

    def devices(self, account: int) -> list[Any]:
        return [SimpleNamespace(endpoint=f"phone-{account}")]

    def drop_gone(self, account: int, endpoint: str) -> None:
        self.gone.append(endpoint)

    def keep_message(self, account: int, message: object) -> None: ...

    async def send(self, device: Any, payload: bytes, *, ttl: int) -> Delivery:
        self.said.append({"to": device.endpoint, **json.loads(payload)})
        return self.answer


def _app(store: LineupOrderStore, phones: Phones) -> Any:
    alerts = SimpleNamespace(store=phones, sender=phones)
    return SimpleNamespace(state=SimpleNamespace(lineup_orders=store, alerts=alerts))


def test_failures_reach_the_phone_in_one_message(store: LineupOrderStore, clock: Clock) -> None:
    for account in ("account:3", "account:4", "local"):
        for league in ("5", "6") if account == "account:3" else ("5",):
            order_id = f"{account}-{league}"
            _add(store, order_id, league, account)
            store.send(account, order_id, None)
    phones = Phones()
    app = _app(store, phones)
    asyncio.run(phone_orders.tell_failed(app))
    assert phones.said == []
    clock.at += PHONE_SECONDS + 1
    asyncio.run(phone_orders.tell_failed(app))
    asyncio.run(phone_orders.tell_failed(app))
    assert [(m["to"], m["title"], m["url"]) for m in phones.said] == [
        ("phone-3", "Your 2 ESPN lineups weren't set", "/app/league/"),
        ("phone-4", "Your ESPN lineup wasn't set", "/app/league/#lineup/espn/5"),
    ]
    assert phones.said[1]["body"] == (
        "Your computer didn't pick it up in time. Set it on ESPN before kickoff."
    )


def test_a_change_nobody_can_vouch_for_says_to_look(store: LineupOrderStore) -> None:
    _sent(store, "x")
    order = store.get("a", "x")
    assert order is not None
    unsure = order.model_copy(update={"state": "unknown", "reason": "no_answer"})
    refused = order.model_copy(update={"state": "refused", "reason": "changed"})
    assert "can't tell" in str(phone_orders.failure_message([unsure, refused], 0)["body"])
    assert "had changed" in str(phone_orders.failure_message([refused], 0)["body"])


def test_a_phone_that_is_gone_is_dropped(store: LineupOrderStore, clock: Clock) -> None:
    _add(store, "x", account="account:3")
    store.send("account:3", "x", None)
    clock.at += PHONE_SECONDS + 1
    phones = Phones()
    phones.answer = Delivery.GONE
    asyncio.run(phone_orders.tell_failed(_app(store, phones)))
    assert phones.gone == ["phone-3"]
