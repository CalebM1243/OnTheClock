"""Going back a version must not drop what a newer one saved in an alert record."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ontheclock.alerts_push.store import Found, League, PushStore, Setting, Told
from ontheclock.sealing import DataKey

KEY = DataKey("d" * 44)
LEAGUE = League("sleeper", "111", "someone", waivers=True, zone="America/Chicago")


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PushStore]:
    made = PushStore(tmp_path / "a.sqlite3", key=KEY)
    yield made
    made.close()


def _context(store: PushStore, table: str, row: tuple[Any, ...]) -> str:
    """The sealing context of ``row`` (account first, then the table's other keys)."""
    if table == "leagues":
        return store._league_context(row[0], row[1])
    if table == "sent":
        return store._told_context(row[0], row[1], row[2])
    return store._setting_context(row[0])


def _rows(store: PushStore, table: str) -> list[dict[str, Any]]:
    rows = store._db.execute(f"SELECT * FROM {table}").fetchall()  # noqa: S608
    return [json.loads(KEY.open_bytes(r[-1], _context(store, table, r))) for r in rows]


def _as_a_newer_version_left_it(store: PushStore, table: str, **more: object) -> None:
    for row in store._db.execute(f"SELECT rowid, * FROM {table}").fetchall():  # noqa: S608
        context = _context(store, table, row[1:])
        data = json.loads(KEY.open_bytes(row[-1], context))
        sealed = KEY.seal_bytes(json.dumps(data | more).encode(), context)
        store._db.execute(f"UPDATE {table} SET data = ? WHERE rowid = ?", (sealed, row[0]))  # noqa: S608


def test_saving_a_league_again_keeps_fields_it_does_not_know(store: PushStore) -> None:
    store.watch(1, LEAGUE)
    _as_a_newer_version_left_it(store, "leagues", later=True)
    store.watch(1, LEAGUE)
    store.remember(1, replace(LEAGUE, week=5))
    [row] = _rows(store, "leagues")
    assert (row["later"], row["week"]) == (True, 5)


def test_saving_what_was_told_keeps_them(store: PushStore) -> None:
    store.watch(1, LEAGUE)
    store._clock = lambda: 1000.0
    store.tell(1, LEAGUE, 2000.0, Told(1))
    _as_a_newer_version_left_it(store, "sent", later=["4046"])
    store.tell(1, LEAGUE, 2000.0, Told(2))
    [row] = _rows(store, "sent")
    assert (row["later"], row["count"]) == (["4046"], 2)


def test_saving_the_setting_keeps_them_but_not_never_chosen(store: PushStore) -> None:
    store.save_setting(1, Setting(on=False))
    _as_a_newer_version_left_it(store, "account_alerts", later=True, chosen=False)
    store.update_setting(1, lambda now: replace(now, on=True, chosen=True))
    [row] = _rows(store, "account_alerts")
    assert (row["later"], row["on"]) == (True, True)
    assert row.get("chosen", True) is True


def test_a_found_league_looked_up_again_keeps_them(store: PushStore) -> None:
    store.save_setting(1, Setting(on=True, username="someone"))
    store.sync_found(1, sleeper=[Found("sleeper", "222", "L")], espn=None)
    _as_a_newer_version_left_it(store, "leagues", later=False)
    store.sync_found(1, sleeper=[Found("sleeper", "222", "L")], espn=None)
    [row] = _rows(store, "leagues")
    assert row["later"] is False
