"""The prep board: tiers, ADP labels, ADP history, notes and the routes."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.board import adp_history, snapshots, tiers
from ontheclock.board.adp_history import KEEP_DAYS, AdpHistory
from ontheclock.board.notes import MAX_NOTE, MAX_NOTES_PER_ACCOUNT, NoteLimitError, NoteStore
from ontheclock.board.snapshots import AdpSnapshotLoop
from ontheclock.config import Settings
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import ScoringSettings
from ontheclock.main import create_app
from ontheclock.sealing import DataKey
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions.room_list import SleeperRoomList
from ontheclock.valuation.replacement import Demand
from ontheclock.valuation.value import Baseline, value_board
from tests.conftest import FakeSleeperAPI
from tests.factories import make_context
from tests.unit.test_api import PROJECTIONS_URL, serve_projections

# ------------------------------------------------------------------------- tiers


def test_a_tier_breaks_where_the_value_drops_by_more_than_the_gap() -> None:
    values = [100.0, 98.0, 96.0, 70.0, 68.0, 40.0]
    assert tiers.tier_breaks(values) == [1, 1, 1, 2, 2, 3]


def test_tiny_differences_never_split_a_tier_and_long_runs_are_cut() -> None:
    assert tiers.tier_breaks([10.0, 9.0, 8.0, 7.0]) == [1, 1, 1, 1]
    flat = [100.0 - n * 0.1 for n in range(25)]
    result = tiers.tier_breaks(flat)
    assert max(result) == 3
    assert result.count(1) == tiers.MAX_TIER


def test_no_values_no_tiers() -> None:
    assert tiers.tier_breaks([]) == []


@pytest.mark.parametrize(
    ("adp", "rank", "gap", "label"),
    [
        (None, 5, None, None),
        (40.0, 10, 30.0, "sleeper"),
        (10.0, 40, -30.0, "overvalued"),
        (24.0, 20, 4.0, None),  # close
        (120.0, 108, 12.0, None),  # 12 picks at pick 120 is nothing
        (30.0, 20, 10.0, "sleeper"),
    ],
)
def test_a_gap_counts_only_when_big_in_picks_and_in_share(
    adp: float | None, rank: int, gap: float | None, label: str | None
) -> None:
    assert tiers.adp_label(adp, rank) == (gap, label)


# --------------------------------------------------------------------- ADP history


def _rows(places: dict[str, float]) -> Any:
    return STAT_ROWS.validate_python(
        [{"player_id": pid, "stats": {"adp_ppr": place}} for pid, place in places.items()]
    )


def test_movers_compare_the_newest_copy_with_one_a_week_older() -> None:
    history = AdpHistory(None)
    today = date(2027, 7, 20)
    assert history.moves("2027", "adp_ppr", today) == {}
    history.record("2027", _rows({"a": 10.0, "b": 20.0}), today - timedelta(days=8))
    assert history.moves("2027", "adp_ppr", today) == {}  # one copy is no movement
    history.record("2027", _rows({"a": 6.0, "b": 25.0, "c": 30.0}), today)
    moves = history.moves("2027", "adp_ppr", today)
    assert moves["sleeper:a"].change == 4.0  # rose four places
    assert moves["sleeper:b"].change == -5.0
    assert moves["sleeper:a"].days == 8
    assert "sleeper:c" not in moves  # no earlier copy of him


def test_a_players_days_are_the_newest_seasons_and_skip_the_days_without_him() -> None:
    history = AdpHistory(None)
    assert history.series("adp_ppr", "sleeper:a") == (None, [])
    history.record("2026", _rows({"a": 90.0}), date(2026, 8, 1))
    history.record("2027", _rows({"b": 1.0}), date(2027, 7, 1))
    history.record("2027", _rows({"a": 12.0}), date(2027, 7, 3))
    history.record("2027", _rows({"b": 1.0}), date(2027, 7, 4))
    history.record("2027", _rows({"a": 9.0}), date(2027, 7, 8))
    since, days = history.series("adp_ppr", "sleeper:a")
    assert since == "2027-07-01"
    assert days == [("2027-07-03", 12.0), ("2027-07-08", 9.0)]
    assert history.series("adp_2qb", "sleeper:a") == (None, [])


def test_a_payload_with_no_adp_keeps_nothing_and_old_days_are_dropped(tmp_path: Path) -> None:
    path = tmp_path / "h.json"
    history = AdpHistory(path)
    assert not history.record(
        "2027", STAT_ROWS.validate_python([{"player_id": "a"}]), date(2027, 7, 1)
    )
    day = date(2027, 7, 1)
    history.record("2027", _rows({"a": 1.0}), day)
    history.record("2027", _rows({"a": 2.0}), day + timedelta(days=KEEP_DAYS + 1))
    assert history.days_kept("2027") == 1
    assert AdpHistory(path).days_kept("2027") == 1  # it was saved


def test_a_broken_history_file_starts_a_new_history(tmp_path: Path) -> None:
    path = tmp_path / "h.json"
    path.write_text("{not json")
    assert AdpHistory(path).days_kept("2027") == 0
    path.write_text(json.dumps([1, 2]))
    assert AdpHistory(path).days_kept("2027") == 0


# ------------------------------------------------------------------------- notes


@contextmanager
def _store(path: Path | None = None, key: DataKey | None = None) -> Iterator[NoteStore]:
    store = NoteStore(path, key)
    try:
        yield store
    finally:
        store.close()


def test_notes_are_kept_per_account_and_deleted_with_it(tmp_path: Path) -> None:
    with _store(tmp_path / "n.sqlite3", DataKey("k" * 40)) as store:
        store.put("account:1", "sleeper:p1", "target", "love him")
        store.put("account:2", "sleeper:p1", "avoid", "")
        assert [n.note for n in store.all("account:1")] == ["love him"]
        assert b"love him" not in (tmp_path / "n.sqlite3").read_bytes()  # sealed on disk
        store.put("account:1", "sleeper:p1", "watch", "changed his mind")
        assert store.all("account:1")[0].tag == "watch"
        assert store.count("account:1") == 1
        assert store.delete_account("account:1") == 1
        assert store.all("account:1") == []
        assert store.count("account:2") == 1


def test_an_empty_note_removes_it_and_bad_input_is_refused() -> None:
    with _store() as store:
        store.put("a", "sleeper:p1", None, "hi")
        store.put("a", "sleeper:p1", None, "  ")
        assert store.all("a") == []
        with pytest.raises(ValueError, match="tag"):
            store.put("a", "sleeper:p1", "bogus", "x")
        with pytest.raises(ValueError, match="characters"):
            store.put("a", "sleeper:p1", None, "x" * (MAX_NOTE + 1))


def test_a_save_without_a_note_keeps_the_one_stored() -> None:
    with _store() as store:
        store.put("a", "sleeper:p1", "watch", "camp buzz")
        assert store.put("a", "sleeper:p1", "target", None).note == "camp buzz"
        assert store.put("a", "sleeper:p1", None, None).note == "camp buzz"  # star off
        assert [(n.tag, n.note) for n in store.all("a")] == [(None, "camp buzz")]
        store.put("a", "sleeper:p2", "target", None)
        store.put("a", "sleeper:p2", None, None)  # nothing left to keep
        assert [n.player_id for n in store.all("a")] == ["sleeper:p1"]


def test_an_account_can_note_only_so_many_players() -> None:
    with _store() as store:
        for n in range(MAX_NOTES_PER_ACCOUNT):
            store.put("a", f"sleeper:p{n}", "watch", "")
        with pytest.raises(NoteLimitError):
            store.put("a", "sleeper:extra", "watch", "")
        store.put("a", "sleeper:p0", "target", "")  # changing one is still fine


def test_a_note_sealed_with_another_key_is_left_out(tmp_path: Path) -> None:
    path = tmp_path / "n.sqlite3"
    with _store(path, DataKey("a" * 40)) as store:
        store.put("a", "sleeper:p1", None, "secret")
    with _store(path, DataKey("b" * 40)) as other:
        assert other.all("a") == []
    with _store(path) as keyless:
        assert keyless.all("a") == []


def test_the_list_order_is_kept_per_account(tmp_path: Path) -> None:
    path = tmp_path / "n.sqlite3"
    with _store(path) as store:
        assert store.order("a") == []
        store.set_order("a", ["sleeper:2", "sleeper:1"])
        store.set_order("b", ["sleeper:9"])
        assert store.order("a") == ["sleeper:2", "sleeper:1"]
        store.set_order("a", ["sleeper:1", "sleeper:2"])
        assert store.order("a") == ["sleeper:1", "sleeper:2"]
        assert store.order("b") == ["sleeper:9"]
        store.delete_account("a")
        assert store.order("a") == []
        assert store.order("b") == ["sleeper:9"]
    with _store(path) as again:
        assert again.order("b") == ["sleeper:9"]
        again.set_order("b", [])
        assert again.order("b") == []


def test_an_order_with_too_many_or_a_double_is_refused() -> None:
    with _store() as store:
        with pytest.raises(ValueError, match="twice"):
            store.set_order("a", ["sleeper:1", "sleeper:1"])
        with pytest.raises(ValueError, match="at most"):
            store.set_order("a", [f"sleeper:{n}" for n in range(MAX_NOTES_PER_ACCOUNT + 1)])


@pytest.mark.parametrize(("tag", "note"), [(None, ""), (None, "hi"), ("avoid", "")])
def test_leaving_the_list_loses_the_place(tag: str | None, note: str) -> None:
    with _store() as store:
        store.set_order("a", ["sleeper:1", "sleeper:2"])
        store.put("a", "sleeper:1", "watch", "")  # still on the list
        assert store.order("a") == ["sleeper:1", "sleeper:2"]
        store.put("a", "sleeper:1", tag, note)
        store.put("a", "sleeper:1", "target", "")
        assert store.order("a") == ["sleeper:2"]


def test_a_notes_file_from_before_the_order_opens_and_gains_the_table(tmp_path: Path) -> None:
    path = tmp_path / "n.sqlite3"
    with _store(path) as store:
        store.put("a", "sleeper:1", "target", "kept")
    with closing(sqlite3.connect(path, isolation_level=None)) as old:
        old.execute("DROP TABLE list_order")
    with _store(path) as store:
        assert [n.note for n in store.all("a")] == ["kept"]
        store.set_order("a", ["sleeper:1"])
        assert store.order("a") == ["sleeper:1"]


# ------------------------------------------------------------------------ routes


def test_the_list_order_through_the_api() -> None:
    with _api(advice_projections="off") as api:
        url = "/api/v1/board/notes/order"
        assert api.get(url).json() == {"players": []}
        saved = api.put(url, json={"players": ["sleeper:p2", "sleeper:p1"]})
        assert saved.status_code == 200, saved.text
        assert api.get(url).json() == {"players": ["sleeper:p2", "sleeper:p1"]}
        for bad in (["bad id"], ["espn:1"], ["sleeper:p1", "sleeper:p1"]):
            assert api.put(url, json={"players": bad}).status_code == 422
        many = [f"sleeper:p{n}" for n in range(MAX_NOTES_PER_ACCOUNT + 1)]
        assert api.put(url, json={"players": many}).status_code == 422
        assert api.get(url).json() == {"players": ["sleeper:p2", "sleeper:p1"]}
        assert api.get("/api/v1/board/notes").json() == []


@pytest.fixture(autouse=True)
def in_the_fixtures_season(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 9, 5))


def _board_rows() -> list[dict[str, Any]]:
    cycle = ["RB", "WR", "QB", "TE", "K", "DEF"]
    rows = []
    for n in range(120):
        rows.append(
            {
                "player_id": f"p{n:03d}",
                "player": {"position": cycle[n % 6], "first_name": "Player",
                           "last_name": str(n), "team": "KC"},
                "stats": {"pts_std": 240.0 - n, "rec": 30.0, "adp_ppr": float(n + 1)},
                "season": "2027",
                "company": "madeup",
            }
        )  # fmt: skip
    return rows


def _api(**settings: object) -> TestClient:
    values = {"environment": "test", "api_requests_per_minute": 100_000,
              "advice_projections": "sleeper", **settings}  # fmt: skip
    return TestClient(create_app(Settings(**values)))  # type: ignore[arg-type]


def test_the_board_tiers_every_projected_player(fake_sleeper: FakeSleeperAPI) -> None:
    serve_projections(fake_sleeper, _board_rows())
    with _api() as api:
        response = api.get("/api/v1/board", params={"scoring": "ppr", "teams": 10})
        assert response.status_code == 200, response.text
        body = response.json()
        players = body["players"]
        assert body["season"] == "2027"
        assert body["standsInFor"] is None
        assert (body["teams"], body["ppr"]) == (10, 1.0)
        assert body["listField"] == "adp_ppr"
        assert [p["valueRank"] for p in players] == list(range(1, len(players) + 1))
        assert [p["value"] for p in players] == sorted((p["value"] for p in players), reverse=True)
        assert players[0]["overallTier"] == 1
        assert all(p["positionTier"] >= 1 for p in players)
        assert {p["position"] for p in players} >= {"QB", "RB", "WR", "TE"}
        assert body["historyDays"] == 1
        assert body["adpDays"] is None  # one day: no movers yet
        assert not [p for p in players if p["position"] in ("K", "DEF") and p["label"]]
        listed = [p for p in players if p["adp"] is not None]
        assert listed
        assert all(p["adpGap"] is not None for p in listed)
        # Nothing about any league is asked for or sent.
        assert "league" not in json.dumps(body).lower()


def test_a_second_day_of_adp_shows_the_movers(fake_sleeper: FakeSleeperAPI) -> None:
    rows = _board_rows()
    serve_projections(fake_sleeper, rows)
    with _api() as api:
        # Eight days ago the sixth player went 30th; today he goes 6th.
        older = {f"p{n:03d}": float(n + 1) for n in range(120)}
        older["p005"] = 30.0
        api.app.state.adp_history.record(  # type: ignore[attr-defined]
            "2027", _rows(older), datetime.now(UTC).date() - timedelta(days=8)
        )
        body = api.get("/api/v1/board", params={"scoring": "ppr", "season": "2027"}).json()
        assert (body["adpDays"], body["historyDays"]) == (8, 2)
        by_id = {p["playerId"]: p for p in body["players"]}
        assert by_id["sleeper:p005"]["adpChange"] == 24.0
        assert by_id["sleeper:p010"]["adpChange"] == 0.0


def test_one_players_average_picks_day_by_day(fake_sleeper: FakeSleeperAPI) -> None:
    with _api() as api:
        url = "/api/v1/board/players/sleeper:p005/average-picks"
        assert api.get(url, params={"list": "adp_ppr"}).json() == {"since": None, "days": []}
        history = api.app.state.adp_history  # type: ignore[attr-defined]
        history.record("2027", _rows({"p005": 30.0}), date(2027, 7, 1))
        history.record("2027", _rows({"p005": 6.0}), date(2027, 7, 9))
        assert api.get(url, params={"list": "adp_ppr"}).json() == {
            "since": "2027-07-01",
            "days": [{"day": "2027-07-01", "place": 30.0}, {"day": "2027-07-09", "place": 6.0}],
        }
        assert api.get(url, params={"list": "points"}).status_code == 422
        other = "/api/v1/board/players/nobody/average-picks"
        assert api.get(other, params={"list": "adp_ppr"}).status_code == 422


def test_a_bad_format_is_refused_and_a_far_season_has_no_board(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    serve_projections(fake_sleeper, _board_rows())
    with _api() as api:
        assert api.get("/api/v1/board", params={"scoring": "weird"}).status_code == 422
        assert api.get("/api/v1/board", params={"teams": 2}).status_code == 422
        assert api.get("/api/v1/board", params={"pass_td": 5}).status_code == 422
        six = api.get("/api/v1/board", params={"pass_td": 6, "superflex": "true", "season": "2027"})
        assert six.status_code == 200, six.text
        assert six.json()["listField"] == "adp_2qb"
        assert six.json()["passTd"] == 6
        assert api.get("/api/v1/board", params={"season": "2031"}).status_code == 409


def test_the_server_runs_the_daily_copy_only_with_projections(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    serve_projections(fake_sleeper, _board_rows())
    with _api() as api:
        task = api.app.state.adp_snapshots  # type: ignore[attr-defined]
        assert isinstance(task, asyncio.Task)
        assert not task.done()
    assert task.cancelled()  # stopped with the server
    with _api(advice_projections="off") as api:
        assert api.app.state.adp_snapshots is None  # type: ignore[attr-defined]


def test_without_projections_the_board_says_so() -> None:
    with _api(advice_projections="off") as api:
        assert api.get("/api/v1/board").status_code == 503


def test_notes_through_the_api() -> None:
    with _api(advice_projections="off") as api:
        assert api.get("/api/v1/board/notes").json() == []
        saved = api.put(
            "/api/v1/board/notes/sleeper:p001", json={"tag": "target", "note": "my guy"}
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["tag"] == "target"
        assert [n["note"] for n in api.get("/api/v1/board/notes").json()] == ["my guy"]
        assert api.put("/api/v1/board/notes/sleeper:p001", json={"tag": "nope"}).status_code == 422
        assert api.put("/api/v1/board/notes/bad id", json={}).status_code == 422
        assert (
            api.put(
                "/api/v1/board/notes/sleeper:p001", json={"note": "x" * (MAX_NOTE + 1)}
            ).status_code
            == 422
        )
        assert api.delete("/api/v1/board/notes/sleeper:p001").status_code == 204
        assert api.get("/api/v1/board/notes").json() == []


# ---------------------------------------------------------------- daily ADP copy


class _Payload:
    def __init__(self, season: str, rows: Any) -> None:
        self.season = season
        self.rows = rows
        self.saved_copy = False


class _Inputs:
    def __init__(self, payload: _Payload) -> None:
        self.payload = payload


class _Advice:
    """The two things the loop asks of the advice service."""

    def __init__(self, places: dict[str, float], fail: int = 0) -> None:
        self.places = places
        self.fail = fail
        self.asked = 0

    def upcoming_season(self) -> str:
        return "2027"

    async def season_inputs(self, season: str) -> _Inputs:
        self.asked += 1
        if self.fail:
            self.fail -= 1
            raise RuntimeError("projections can't be read")
        return _Inputs(_Payload(season, _rows(self.places)))


async def test_the_daily_copy_is_kept_once_a_day_without_any_visit() -> None:
    history = AdpHistory(None)
    day = [date(2027, 7, 1)]
    loop = AdpSnapshotLoop(_Advice({"a": 3.0}), lambda: history, today=lambda: day[0])  # type: ignore[arg-type]
    assert await loop.tick()
    assert not await loop.tick()  # today's copy is there: nothing written again
    day[0] += timedelta(days=7)
    assert await loop.tick()
    assert history.days_kept("2027") == 2
    assert history.moves("2027", "adp_ppr", day[0])["sleeper:a"].days == 7
    assert loop.kept == 2


async def test_without_a_history_the_loop_does_nothing() -> None:
    advice = _Advice({"a": 3.0})
    loop = AdpSnapshotLoop(advice, lambda: None)  # type: ignore[arg-type]
    assert not await loop.tick()
    assert advice.asked == 0


async def test_a_failed_read_does_not_end_the_loop() -> None:
    history = AdpHistory(None)
    advice = _Advice({"a": 3.0}, fail=2)
    loop = AdpSnapshotLoop(
        advice,  # type: ignore[arg-type]
        lambda: history,
        interval_seconds=0.001,
        first_delay_seconds=0,
    )
    async with snapshots.running(loop):
        for _ in range(500):  # bounded: fails the test instead of hanging
            if history.days_kept("2027"):
                break
            await asyncio.sleep(0.005)
    assert history.days_kept("2027") == 1
    assert advice.asked >= 3
    async with snapshots.running(None):
        pass  # no loop: nothing runs


# ------------------------------------------------------------- review boundaries


def test_a_drop_of_exactly_the_gap_starts_a_new_tier() -> None:
    assert tiers.tier_breaks([10.0, 7.0]) == [1, 2]  # span 3, gap 3: a drop of 3 breaks
    assert tiers.tier_breaks([10.0, 7.01]) == [1, 1]


def test_a_gap_of_exactly_a_fifth_of_adp_is_labelled() -> None:
    assert tiers.adp_label(50.0, 40) == (10.0, "sleeper")
    assert tiers.adp_label(51.0, 41) == (10.0, None)  # 10 < 20% of 51


def test_the_history_keeps_at_most_three_seasons() -> None:
    history = AdpHistory(None)
    for season in ("2025", "2026", "2027", "2028"):
        history.record(season, _rows({"a": 1.0}), date(2027, 7, 1))
    assert history.days_kept("2025") == 0
    assert [history.days_kept(s) for s in ("2026", "2027", "2028")] == [1, 1, 1]


def test_an_oversized_history_file_is_not_loaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "h.json"
    AdpHistory(path).record("2027", _rows({"a": 1.0}), date(2027, 7, 1))
    assert AdpHistory(path).days_kept("2027") == 1
    monkeypatch.setattr(adp_history, "MAX_FILE_BYTES", path.stat().st_size - 1)
    assert AdpHistory(path).days_kept("2027") == 0


def test_a_player_drafted_early_but_valued_past_the_board_is_still_overvalued() -> None:
    baselines = [
        Baseline(player_id=f"sleeper:p{n}", name=f"P{n}", position=Position.WR, points=300.0 - n)
        for n in range(40)
    ]
    valued = value_board(baselines, (), Demand({RosterSlot.WR: 10})).players
    adp = {"sleeper:p35": 3.0}  # the room takes the 36th-best at pick 3
    rows = tiers.build_rows(valued, adp, {}, limit=20)
    by_id = {r.player_id: r for r in rows}
    assert len(rows) == 21
    assert by_id["sleeper:p35"].value_rank == 36
    assert by_id["sleeper:p35"].label == "overvalued"


def test_a_player_on_injured_reserve_is_not_tiered_with_the_healthy() -> None:
    baselines = [
        Baseline(
            player_id=f"sleeper:p{n}", name=f"P{n}", position=Position.QB, points=300.0 - 10 * n
        )
        for n in range(8)
    ]
    valued = value_board(baselines, (), Demand({RosterSlot.QB: 4})).players
    status = {
        "sleeper:p0": "IR",
        "sleeper:p1": "Out",
        "sleeper:p2": "PUP",
        "sleeper:p3": "Questionable",
    }
    rows = tiers.build_rows(valued, {"sleeper:p0": 50.0}, {}, injuries=status)
    by_id = {r.player_id: r for r in rows}
    ids = [r.player_id for r in rows]
    assert ids[-3:] == ["sleeper:p0", "sleeper:p1", "sleeper:p2"]  # last, in value order
    for pid in ("sleeper:p0", "sleeper:p1", "sleeper:p2"):
        assert (by_id[pid].overall_tier, by_id[pid].position_tier) == (0, 0)
        assert by_id[pid].label is None
    # Ranks run on without a gap: the healthy first, the unavailable after them.
    assert [r.value_rank for r in rows] == list(range(1, 9))
    assert by_id["sleeper:p0"].value_rank == 6
    assert by_id["sleeper:p0"].injury == "IR"
    # A questionable player stays in the tiers, with his status for a badge.
    assert by_id["sleeper:p3"].overall_tier == 1
    assert by_id["sleeper:p3"].injury == "Questionable"
    assert [r.overall_tier for r in rows[:5]] == sorted(r.overall_tier for r in rows[:5])
    assert min(r.overall_tier for r in rows[:5]) == 1


def test_status_text_is_matched_in_any_case_and_a_suspension_stays_tiered() -> None:
    baselines = [
        Baseline(
            player_id=f"sleeper:p{n}", name=f"P{n}", position=Position.QB, points=300.0 - 10 * n
        )
        for n in range(4)
    ]
    valued = value_board(baselines, (), Demand({RosterSlot.QB: 2})).players
    status = {"sleeper:p0": "OUT", "sleeper:p1": " ir ", "sleeper:p2": "Sus"}
    rows = tiers.build_rows(valued, {}, {}, injuries=status)
    by_id = {r.player_id: r for r in rows}
    assert by_id["sleeper:p0"].overall_tier == 0
    assert by_id["sleeper:p1"].overall_tier == 0
    assert by_id["sleeper:p2"].overall_tier >= 1  # suspended: back on a known date
    assert Baseline(player_id="x", position=Position.QB, points=1.0, injury="out").unavailable


def test_statuses_of_a_season_that_stands_in_are_only_badged() -> None:
    baselines = [
        Baseline(
            player_id=f"sleeper:p{n}", name=f"P{n}", position=Position.QB, points=300.0 - 10 * n
        )
        for n in range(4)
    ]
    valued = value_board(baselines, (), Demand({RosterSlot.QB: 2})).players
    rows = tiers.build_rows(valued, {}, {}, injuries={"sleeper:p0": "IR"}, demote=False)
    assert [r.player_id for r in rows] == [f"sleeper:p{n}" for n in range(4)]  # nobody moved
    assert rows[0].overall_tier == 1
    assert rows[0].injury == "IR"  # for the badge


def test_the_board_route_only_badges_injuries_when_projections_stand_in(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    rows = _board_rows()
    rows[0]["player"]["injury_status"] = "IR"

    def answer(request: httpx.Request) -> httpx.Response:
        asked = "2028" in str(request.url)
        return httpx.Response(200, json=[] if asked else rows)

    fake_sleeper.router.get(url__startswith="https://api.sleeper.com/projections/").mock(
        side_effect=answer
    )
    with _api() as api:
        own = api.get("/api/v1/board", params={"scoring": "ppr", "season": "2027"}).json()
        stand = api.get("/api/v1/board", params={"scoring": "ppr", "season": "2028"}).json()
    assert own["standsInFor"] is None
    assert own["players"][-1]["playerId"] == "sleeper:p000"  # demoted
    assert stand["standsInFor"] == "2028"
    first = {p["playerId"]: p for p in stand["players"]}["sleeper:p000"]
    assert first["injury"] == "IR"
    assert first["overallTier"] >= 1  # statuses of last season: badge only


def test_nobody_healthy_means_no_tiers_and_no_crash() -> None:
    baselines = [Baseline(player_id="sleeper:a", name="A", position=Position.QB, points=200.0)]
    valued = value_board(baselines, (), Demand({RosterSlot.QB: 1})).players
    rows = tiers.build_rows(valued, {}, {}, injuries={"sleeper:a": "IR"})
    assert [(r.overall_tier, r.position_tier) for r in rows] == [(0, 0)]


def test_the_board_route_lists_an_injured_star_after_the_tiers(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    rows = _board_rows()
    rows[0]["player"]["injury_status"] = "IR"
    rows[1]["player"]["injury_status"] = "Questionable"
    serve_projections(fake_sleeper, rows)
    with _api() as api:
        players = api.get("/api/v1/board", params={"scoring": "ppr", "teams": 10}).json()["players"]
    by_id = {p["playerId"]: p for p in players}
    assert by_id["sleeper:p000"]["injury"] == "IR"
    assert by_id["sleeper:p000"]["overallTier"] == 0
    assert players[-1]["playerId"] == "sleeper:p000"
    assert by_id["sleeper:p001"]["injury"] == "Questionable"
    assert by_id["sleeper:p001"]["overallTier"] >= 1
    assert by_id["sleeper:p002"]["injury"] is None


async def test_a_raising_tick_is_logged_with_its_cause(caplog: pytest.LogCaptureFixture) -> None:
    history = AdpHistory(None)
    loop = AdpSnapshotLoop(
        _Advice({"a": 3.0}, fail=1),  # type: ignore[arg-type]
        lambda: history,
        interval_seconds=0.001,
        first_delay_seconds=0,
    )
    with caplog.at_level(logging.WARNING, logger="ontheclock.board.snapshots"):
        async with snapshots.running(loop):
            for _ in range(500):
                if history.days_kept("2027"):
                    break
                await asyncio.sleep(0.005)
    failed = [r for r in caplog.records if "could not keep" in r.getMessage()]
    assert failed
    assert failed[0].exc_info is not None
    assert history.days_kept("2027") == 1  # it went on after the failure


def test_the_board_can_list_only_the_season_s_rookies(fake_sleeper: FakeSleeperAPI) -> None:
    rows = _board_rows()
    for n, row in enumerate(rows):
        row["player"]["years_exp"] = 0 if n % 10 == 3 else 4
    serve_projections(fake_sleeper, rows)
    with _api() as api:
        everyone = api.get("/api/v1/board", params={"teams": 10}).json()["players"]
        answer = api.get("/api/v1/board", params={"teams": 10, "pool": "rookies"})
        assert answer.status_code == 200, answer.text
        rookies = answer.json()["players"]
    wanted = {f"sleeper:p{n:03d}" for n in range(120) if n % 10 == 3}
    assert {p["playerId"] for p in rookies} == wanted
    # Same values and tiers as on the full board, placed among themselves.
    full = {p["playerId"]: p for p in everyone}
    for place, p in enumerate(rookies, start=1):
        assert p["valueRank"] == place
        same = full[p["playerId"]]
        assert (p["value"], p["overallTier"]) == (same["value"], same["overallTier"])
        assert (p["adp"], p["adpGap"], p["label"]) == (None, None, None)
    # The full board marks the same players, and leaves the mark out for everyone else.
    assert {p["playerId"] for p in everyone if p.get("rookie") is True} == wanted
    assert all("rookie" not in p for p in everyone if p["playerId"] not in wanted)
    assert all(p["rookie"] is True for p in rookies)


def test_no_rookies_listed_yet_is_an_empty_board(fake_sleeper: FakeSleeperAPI) -> None:
    serve_projections(fake_sleeper, _board_rows())
    with _api() as api:
        body = api.get("/api/v1/board", params={"pool": "rookies"}).json()
    assert body["players"] == []


# --------------------------------------------- one average pick on every page (#2459)


def _two_seasons(fake: FakeSleeperAPI, upcoming: int = 200) -> None:
    """2026 projects everyone; 2027 has no points yet, only a list the other way round."""
    old = [dict(row, season="2026") for row in _board_rows()]
    new = [
        dict(row, season="2027", stats={"adp_ppr": float(len(old) - n)})
        for n, row in enumerate(old)
    ]

    def answer(request: httpx.Request) -> httpx.Response:
        if "/2027" in request.url.path:
            return httpx.Response(upcoming, json=new)
        return httpx.Response(200, json=old)

    fake.router.get(url__startswith=PROJECTIONS_URL).mock(side_effect=answer)


@pytest.fixture
def in_the_winter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2026, 12, 28))


def _practice_places(api: TestClient) -> Mapping[str, float]:
    listed = SleeperRoomList(api.app.state.advice._projections, today=lambda: date(2026, 12, 28))  # type: ignore[attr-defined]
    context = make_context(season="2027", scoring=ScoringSettings(points_per_reception=1.0))
    found = api.portal.call(listed, context)  # type: ignore[union-attr]
    assert found is not None
    return found


@pytest.mark.usefixtures("in_the_winter")
def test_the_board_and_a_practice_draft_read_one_average_pick(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    _two_seasons(fake_sleeper)
    with _api() as api:
        body = api.get("/api/v1/board", params={"scoring": "ppr", "teams": 10}).json()
        practice = _practice_places(api)
    assert (body["season"], body["standsInFor"], body["adpSeason"]) == ("2026", "2027", "2027")
    listed = {p["playerId"].removeprefix("sleeper:"): p for p in body["players"] if p["adp"]}
    assert listed["p000"]["adp"] == practice["p000"] == 120.0  # 2026's list said 1
    assert all(p["adp"] == practice[pid] for pid, p in listed.items())
    # The points are a year older than the list: nothing to call a bargain.
    assert not [p for p in body["players"] if p["label"] or p["adpGap"] is not None]
    assert body["historyDays"] == 1


@pytest.mark.usefixtures("in_the_winter")
def test_the_board_is_as_before_when_the_new_season_cannot_be_read(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    _two_seasons(fake_sleeper, upcoming=500)
    with _api() as api:
        body = api.get("/api/v1/board", params={"scoring": "ppr", "teams": 10}).json()
        practice = _practice_places(api)
    assert (body["season"], body["adpSeason"]) == ("2026", "2026")
    listed = {p["playerId"].removeprefix("sleeper:"): p for p in body["players"] if p["adp"]}
    assert listed["p000"]["adp"] == practice["p000"] == 1.0
    assert all(p["adpGap"] is not None for p in listed.values())


async def test_the_daily_copy_also_keeps_the_new_seasons_list_while_last_years_stands_in() -> None:
    class Waiting(_Advice):
        async def season_inputs(self, season: str) -> _Inputs:
            return _Inputs(_Payload("2026", _rows(self.places)))

        async def own_rows(self, season: str) -> _Payload:
            return _Payload(season, _rows(self.places))

    history = AdpHistory(None)
    loop = AdpSnapshotLoop(Waiting({"a": 3.0}), lambda: history, today=lambda: date(2026, 12, 28))  # type: ignore[arg-type]
    assert await loop.tick()
    assert (history.days_kept("2026"), history.days_kept("2027")) == (1, 1)
    assert not await loop.tick()
