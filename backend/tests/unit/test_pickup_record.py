"""The pickups the Waivers advice told a person to make, kept for later (issue #2184)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ontheclock.lineups.record import Man
from ontheclock.sealing import DataKey
from ontheclock.waivers.record import (
    MAX_MADE,
    KeptPickups,
    Pickup,
    Seen,
    seen_week,
)
from ontheclock.waivers.record_store import PICKUP_FILE, PickupStore
from tests.conftest import FakeSleeperAPI

from .test_api_waivers import ROUTE, _api, league
from .test_waiver_espn import LEAGUE as ESPN_LEAGUE
from .test_waiver_espn import _snapshot as snapshot

__all__ = ["league"]

ET = ZoneInfo("America/New_York")
TUESDAY = datetime(2027, 10, 5, 12, 0, tzinfo=ET)
RUN = datetime(2027, 10, 6, 3, 0, tzinfo=ET)
THURSDAY = TUESDAY + timedelta(days=2)
SUNDAY = datetime(2027, 10, 10, 9, 0, tzinfo=ET)


def _pickup(add: str, drop: str | None = "old") -> Pickup:
    man = None if drop is None else Man(drop, f"Player {drop}", "RB", "BUF")
    return Pickup(Man(add, f"Player {add}", "RB", "MIA"), man, 6.5, 12)


def _seen(*adds: str, roster: tuple[str, ...] = ("old",), runs: datetime | None = RUN) -> Seen:
    return Seen("1", roster, tuple(_pickup(add) for add in adds), runs)


def _kept(kept: KeptPickups | None, seen: Seen, now: datetime) -> KeptPickups:
    found = seen_week(kept, seen, now)
    assert found is not None
    return found


def _adds(look: Any) -> list[str]:
    return [p.add.player_id for p in look.pickups]


def test_the_last_look_before_the_claims_counts() -> None:
    kept = _kept(None, _seen("A"), TUESDAY)
    kept = _kept(kept, _seen("B"), TUESDAY + timedelta(hours=5))
    assert _adds(kept.main) == ["B"]  # A was withdrawn before the run
    kept = _kept(kept, _seen("C", runs=RUN + timedelta(days=1)), THURSDAY)
    assert _adds(kept.main) == ["B"]  # the claims have run
    assert kept.runs == RUN


def test_sunday_morning_has_its_own_look_until_the_games() -> None:
    kept = _kept(None, _seen("A"), TUESDAY)
    kept = _kept(kept, _seen("S"), SUNDAY)
    kept = _kept(kept, _seen("late"), SUNDAY.replace(hour=14))
    assert (_adds(kept.main), _adds(kept.sunday)) == (["A"], ["S"])


def test_with_no_claim_to_run_the_last_look_before_sunday_counts() -> None:
    kept = _kept(None, _seen("A", runs=None), TUESDAY)
    kept = _kept(kept, _seen("B", runs=None), THURSDAY)
    assert _adds(kept.main) == ["B"]


def test_a_pickup_made_stays_though_it_is_no_longer_listed() -> None:
    kept = _kept(None, _seen("A"), TUESDAY)
    kept = _kept(kept, _seen("B", roster=("A",)), TUESDAY + timedelta(hours=1))
    assert _adds(kept.main) == ["A", "B"]
    assert kept.made == ("A",)


def test_a_claim_won_is_noted_though_the_claims_have_run() -> None:
    kept = _kept(None, _seen("A"), TUESDAY)
    kept = _kept(kept, _seen(roster=("A",)), THURSDAY)
    assert (_adds(kept.main), kept.made, kept.roster) == (["A"], ("A",), ("A",))


def test_nothing_advised_is_nothing_kept_and_another_team_starts_over() -> None:
    assert seen_week(None, _seen(), TUESDAY) is None
    kept = _kept(None, _seen("A"), TUESDAY)
    other = Seen("2", (), (_pickup("Z", None),), None)
    assert _adds(_kept(kept, other, TUESDAY).main) == ["Z"]


def test_the_made_list_has_a_bound() -> None:
    kept = KeptPickups("1", None, None, (), tuple(str(n) for n in range(MAX_MADE)))
    kept = _kept(_kept(kept, _seen("A"), TUESDAY), _seen(roster=("A",)), THURSDAY)
    assert len(kept.made) == MAX_MADE


def test_the_rows_are_sealed_read_back_and_deleted(tmp_path: Path) -> None:
    path = tmp_path / PICKUP_FILE
    store = PickupStore(path, key=DataKey("k" * 32))
    today = date(2027, 10, 5)
    store.keep("7", "sleeper", "123456", 2027, 5, _seen("A"), TUESDAY, today)
    store.keep("7", "sleeper", "123456", 2027, 5, _seen("S"), SUNDAY, today)
    (kept,) = store.weeks("7", "sleeper", "123456", 2027).values()
    assert (_adds(kept.main), _adds(kept.sunday), kept.runs) == (["A"], ["S"], RUN)
    assert kept.main is not None
    assert kept.main.pickups[0] == _pickup("A")
    assert b"Player A" not in path.read_bytes()
    assert b"123456" not in path.read_bytes()
    assert store.delete_account("7") == 1
    assert store.count("7") == 0
    store.close()


def _rows(api: Any) -> list[tuple[str, str]]:
    store: PickupStore = api.app.state.pickup_record
    return list(store._db.execute("SELECT account, data FROM weeks"))


def test_the_sleeper_answer_is_kept_and_is_no_different(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _api() as api:
        first = api.get(ROUTE, params={"user": "me_user"}).json()
        ((account, data),) = _rows(api)
        assert account == "local"
        kept = json.loads(data)
        assert kept["team_id"] == "1"  # the number the matchups name the team by, to grade it
        looked = kept["main"] or kept["sunday"]
        assert looked is None or looked["pickups"][0]["add"]["player_id"] == "fa"

        def broken(*_: object) -> None:
            raise OSError("full disk")

        monkeypatch.setattr(PickupStore, "keep", broken)
        again = api.get(ROUTE, params={"user": "me_user"})
        assert again.status_code == 200
        assert again.json()["moves"] == first["moves"]


def test_the_espn_upload_is_kept() -> None:
    with _api() as api:
        route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}/waivers"
        said = api.post(route, content=json.dumps(snapshot()))
        assert said.status_code == 200, said.text
        assert len(_rows(api)) == (1 if said.json()["moves"] else 0)
