"""ESPN lineup changes asked for from the Lineup page (issue #2010): what may be asked,
that it can be used once, and everything that stops it. Nothing here talks to ESPN."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.domain.enums import RosterSlot
from ontheclock.lineup_orders import (
    LIVE_SECONDS,
    MAX_PER_ACCOUNT,
    KeptOrder,
    LineupOrderStore,
    OrderMove,
    OrderStateError,
)
from ontheclock.lineups.espn_orders import (
    BENCH,
    IR,
    MAX_TEAM,
    Change,
    Move,
    OrderError,
    Step,
    change_of,
    undo_of,
)
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.waivers.espn import EspnWaiverSnapshot
from tests.unit.test_waiver_espn import _snapshot

LEAGUE = "/api/v1/espn/leagues/555"
ORDERS = f"{LEAGUE}/lineup/orders"
NOTICE = "/api/v1/espn/lineup-notice"
ON = "espn_lineup_write=owner"
SEATS = {1: 0, 7: 2, 4: 4, 5: 23}
"""Player -> ESPN slot: the injured 7 starts at RB; 2 and 3 (backs) are on the bench."""


def _team(seats: dict[int, int] = SEATS, locked: tuple[int, ...] = (), **more: Any) -> Any:
    snapshot = _snapshot(**more)
    snapshot["teams"][0]["starters"] = list(seats)
    snapshot["lineup"] = [
        {"playerId": p, "slotId": s, "locked": p in locked} for p, s in seats.items()
    ]
    return snapshot


def _model(*args: Any, **more: Any) -> EspnWaiverSnapshot:
    return EspnWaiverSnapshot.model_validate(_team(*args, **more))


SWAP = {"player": 2, "slot": "RB", "out": 7}


@pytest.fixture
def api() -> Iterator[TestClient]:
    with TestClient(create_app(Settings(features=ON, espn_lineup_notice="Read this."))) as client:
        assert client.post(f"{LEAGUE}/waivers", content=json.dumps(_team())).status_code == 200
        yield client


def _agree(api: TestClient) -> None:
    version = api.get(NOTICE).json()["version"]
    assert api.put(NOTICE, json={"version": version}).json()["agreed"] is True


def _order(api: TestClient, *steps: dict[str, Any]) -> dict[str, Any]:
    answer = api.post(ORDERS, json={"week": 14, "steps": list(steps or (SWAP,))})
    assert answer.status_code == 200, answer.text
    found: dict[str, Any] = answer.json()
    return found


# ------------------------------------------------------------------ the change itself


def test_a_swap_is_two_moves() -> None:
    change = change_of(_model(), [Step(2, RosterSlot.RB, 7)])
    assert set(change.moves) == {Move(2, BENCH, 2), Move(7, 2, BENCH)}
    assert change.before == {1: 0, 2: 20, 3: 20, 4: 4, 5: 23, 6: IR, 7: 2}
    assert undo_of(change).after == change.before


def test_a_chain_moves_a_starter_to_another_spot() -> None:
    """3 into FLEX, then 5 (who left it) into WR in place of 4."""
    steps = [Step(3, RosterSlot.FLEX, 5), Step(5, RosterSlot.WR, 4)]
    assert set(change_of(_model(), steps).moves) == {
        Move(3, BENCH, 23), Move(5, 23, 4), Move(4, 4, BENCH),
    }  # fmt: skip


def test_an_empty_spot_is_filled_and_can_be_emptied_again() -> None:
    change = change_of(_model({1: 0, 4: 4, 5: 23}), [Step(2, RosterSlot.RB, None)])
    assert change.moves == (Move(2, BENCH, 2),)
    assert undo_of(change).moves == (Move(2, 2, BENCH),)


def test_two_flex_spots_of_different_kinds_are_told_apart() -> None:
    counts = {"0": 1, "2": 1, "4": 1, "23": 1, "3": 1, "20": 2, "21": 1}
    team = _model({1: 0, 7: 2, 4: 4, 5: 23, 3: 3}, lineupSlotCounts=counts)
    assert change_of(team, [Step(2, RosterSlot.WRRB_FLEX, 3)]).after[2] == 3


@pytest.mark.parametrize(
    ("team", "steps"),
    [
        (_model(), [Step(99, RosterSlot.RB, 7)]),  # not on the team
        (_model(), [Step(11, RosterSlot.RB, 7)]),  # on another team
        (_model(), [Step(6, RosterSlot.RB, 7)]),  # on injured reserve
        (_model(), [Step(2, RosterSlot.RB, 3)]),  # he isn't starting
        (_model(), [Step(2, RosterSlot.WR, 7)]),  # that isn't his spot
        (_model(), [Step(2, RosterSlot.RB, 6)]),  # a spot on injured reserve
        (_model(), [Step(2, RosterSlot.RB, None)]),  # no empty spot
        (_model(), [Step(2, RosterSlot.BENCH, None)]),
        (_model(), [Step(2, RosterSlot.RB, 2)]),
        (_model(), [Step(2, RosterSlot.RB, 7), Step(7, RosterSlot.RB, 2)]),  # nothing changes
        (_model(locked=(7,)), [Step(2, RosterSlot.RB, 7)]),  # his game started
        (EspnWaiverSnapshot.model_validate(_snapshot()), [Step(2, RosterSlot.RB, 7)]),
    ],
)
def test_what_does_not_fit_the_team_is_refused(team: EspnWaiverSnapshot, steps: Any) -> None:
    with pytest.raises(OrderError):
        change_of(team, steps)


def test_a_team_unlike_any_real_one_is_not_kept() -> None:
    """Every change keeps the whole team, so what an upload may hold must not decide its size."""
    team = _model()
    mine = next(t for t in team.teams if t.id == team.team_id)
    others = [t for t in team.teams if t.id != team.team_id]

    def bigger(*players: int) -> EspnWaiverSnapshot:
        more = mine.model_copy(update={"players": (*mine.players, *players)})
        return team.model_copy(update={"teams": (more, *others)})

    swap = [Step(2, RosterSlot.RB, 7)]
    assert change_of(bigger(-16012), swap).moves
    for bad in ((10**9,), (-(10**6),), tuple(range(1000, 1000 + MAX_TEAM))):
        with pytest.raises(OrderError, match="can't read this team"):
            change_of(bigger(*bad), swap)
    seats = tuple(s.model_copy(update={"slot_id": 10**6}) for s in team.lineup or ())
    with pytest.raises(OrderError, match="can't read this team"):
        change_of(team.model_copy(update={"lineup": seats}), swap)


_players = st.integers(1, 7)
_steps = st.lists(
    st.builds(Step, _players, st.sampled_from(list(RosterSlot)), st.none() | _players), max_size=6
)


@given(_steps)
def test_whatever_is_asked_the_team_stays_whole(steps: list[Step]) -> None:
    team = _model()
    try:
        change = change_of(team, steps)
    except OrderError:
        return
    assert set(change.after) == set(change.before)
    assert change.after[6] == IR
    used = Counter(change.after.values())
    starting = {s: n for s, n in used.items() if s not in (BENCH, IR)}
    assert all(n <= team.lineup_slot_counts.get(s, 0) for s, n in starting.items())
    assert undo_of(Change(change.before, change.moves)).after == change.before


# --------------------------------------------------------------------------- the routes


def test_off_by_default_nothing_answers() -> None:
    with TestClient(create_app(Settings(espn_lineup_notice="Read this."))) as api:
        assert "espn_lineup_write" not in api.get("/auth/me").json()["features"]
        assert api.get(NOTICE).status_code == 404
        assert api.post(ORDERS, json={"week": 14, "steps": [SWAP]}).status_code == 404


def test_without_words_nobody_can_agree() -> None:
    with TestClient(create_app(Settings(features=ON))) as api:
        assert api.get(NOTICE).json() == {
            "text": "",
            "version": "",
            "agreed": False,
            "extensions": ["cjmjobcinpmnllffdhhbledmoggcebai"],
        }
        assert api.put(NOTICE, json={"version": "x"}).status_code == 409
        assert api.post(ORDERS, json={"week": 14, "steps": [SWAP]}).status_code == 403


def test_no_agreement_no_change(api: TestClient) -> None:
    assert api.post(ORDERS, json={"week": 14, "steps": [SWAP]}).status_code == 403
    assert api.put(NOTICE, json={"version": "older"}).status_code == 409
    _agree(api)
    order = _order(api)
    api.app.state.settings.espn_lineup_notice = "Other words."  # type: ignore[attr-defined]
    assert api.get(NOTICE).json()["agreed"] is False
    assert api.post(f"{ORDERS}/{order['id']}/start").status_code == 403


def test_a_change_is_asked_sent_once_and_told(api: TestClient) -> None:
    _agree(api)
    order = _order(api)
    assert (order["state"], order["teamId"], order["week"]) == ("waiting", 3, 14)
    assert {(m["playerId"], m["fromSlot"], m["toSlot"], m["spot"]) for m in order["moves"]} == {
        (2, 20, 2, "RB"), (7, 2, 20, "BN"),
    }  # fmt: skip
    assert {"playerId": 6, "slot": 21} in order["before"]
    one = f"{ORDERS}/{order['id']}"
    assert api.get(one).json() == order
    assert api.post(f"{one}/result", json={"outcome": "done"}).status_code == 409  # not sent yet
    assert api.post(f"{one}/start").json()["state"] == "sending"
    assert api.post(f"{one}/start").status_code == 409  # a second tap, another tab
    assert api.post(f"{one}/result", json={"outcome": "done"}).json()["state"] == "done"
    assert api.post(f"{one}/result", json={"outcome": "done"}).status_code == 409
    back = api.post(ORDERS, json={"week": 14, "undo": order["id"]}).json()
    assert back["undoes"] == order["id"]
    assert {(m["playerId"], m["toSlot"]) for m in back["moves"]} == {(2, 20), (7, 2)}
    assert api.app.state.lineup_orders.totals() == {"done": 1}  # type: ignore[attr-defined]


def test_switched_off_between_the_tap_and_the_send(api: TestClient) -> None:
    _agree(api)
    order = _order(api)
    api.app.state.features._levels["espn_lineup_write"] = "off"  # type: ignore[attr-defined]
    assert api.post(f"{ORDERS}/{order['id']}/start").status_code == 404


def test_what_cannot_be_asked(api: TestClient) -> None:
    _agree(api)
    asked: list[tuple[dict[str, Any], int]] = [
        ({"week": 13, "steps": [SWAP]}, 409),
        ({"week": 14, "steps": [{**SWAP, "player": 11}]}, 409),
        ({"week": 14}, 422),
        ({"week": 14, "steps": [SWAP], "undo": "a" * 32}, 422),
        ({"week": 14, "undo": "a" * 32}, 404),
    ]
    for body, status in asked:
        assert api.post(ORDERS, json=body).status_code == status, body
    waiting = _order(api)["id"]
    assert api.post(ORDERS, json={"week": 14, "undo": waiting}).status_code == 409
    other = f"/api/v1/espn/leagues/556/lineup/orders/{waiting}"
    assert api.get(other).status_code == api.post(f"{other}/start").status_code == 404
    unread = "/api/v1/espn/leagues/556/lineup/orders"
    assert api.post(unread, json={"week": 14, "steps": [SWAP]}).status_code == 404
    for wrong in ({"outcome": "refused"}, {"outcome": "done", "reason": "late"}):
        assert api.post(f"{ORDERS}/{waiting}/result", json=wrong).status_code == 422


def test_another_account_never_sees_or_starts_it(tmp_path: Path) -> None:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as accounts:
        keys = {n: {"Authorization": f"Bearer {accounts.create(n)[1]}"} for n in ("jake", "sam")}
    settings = Settings(
        environment="production", accounts_db=path, data_key="k" * 32,  # type: ignore[arg-type]
        features="espn_lineup_write=all", espn_lineup_notice="Read this.",
    )  # fmt: skip
    with TestClient(create_app(settings)) as api:
        for who in keys.values():
            api.headers = who
            _agree(api)
        api.headers = keys["jake"]
        api.post(f"{LEAGUE}/waivers", content=json.dumps(_team()))
        one = f"{ORDERS}/{_order(api)['id']}"
        api.headers = keys["sam"]
        assert api.get(one).status_code == api.post(f"{one}/start").status_code == 404
        api.headers = keys["jake"]
        assert api.post(f"{one}/start").status_code == 200
    # Over a restart the used order stays used.
    with TestClient(create_app(settings)) as api:
        assert api.post(f"{one}/start", headers=keys["jake"]).status_code == 409
    assert b"Player" not in (tmp_path / "lineup_orders.sqlite3").read_bytes()


# ---------------------------------------------------------------------------- the store


def _kept(order_id: str, at: float = 0) -> KeptOrder:
    moves = [OrderMove(player_id=1, name="A", from_slot=20, to_slot=0)]
    return KeptOrder(
        id=order_id, league_id="5", season=2026, week=1, team_id=1, made_at=at, before={1: 20},
        moves=moves,
    )  # fmt: skip


def test_an_order_waits_only_so_long() -> None:
    now = [100.0]
    store = LineupOrderStore(clock=lambda: now[0])
    store.add("a", _kept("x", 100))
    store.add("a", _kept("y", 100))
    now[0] += LIVE_SECONDS
    assert store.start("a", "x").state == "sending"
    now[0] += 1
    with pytest.raises(OrderStateError):
        store.start("a", "y")
    assert store.end("a", "y", "refused", "late").state == "refused"
    store.close()


def test_the_oldest_go_and_an_account_is_forgotten(tmp_path: Path) -> None:
    path = tmp_path / "o.sqlite3"
    store = LineupOrderStore(path, DataKey("k" * 32))
    for n in range(MAX_PER_ACCOUNT + 2):
        store.add("a", _kept(str(n)))
    store.add("b", _kept("theirs"))
    store.agree("a", "v")
    assert next(o.id for o in store.everything("a")) == "2"
    assert store.delete_account("a") == MAX_PER_ACCOUNT + 1 == 201
    assert (store.count("a"), store.agreed("a"), store.count("b")) == (0, None, 1)
    store.close()
    # Under another key nothing opens, and nothing breaks.
    other = LineupOrderStore(path, DataKey("z" * 32))
    assert other.get("b", "theirs") is None
    with pytest.raises(OrderStateError):
        other.start("b", "theirs")
    other.close()
