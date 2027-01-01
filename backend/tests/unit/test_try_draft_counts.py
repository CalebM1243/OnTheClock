"""The try-draft's daily totals (#1188)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from typing import Any

from ontheclock.api import usage
from ontheclock.usage.store import USAGE_FILE

from .test_try_draft_routes import FIRST, cast, make, pack

__all__ = ["make", "pack"]


def totals(client: Any) -> dict[str, int]:
    store = client.app.state.usage
    store.flush(lambda _: True)
    return {step: times for _day, step, times in store.read().tries}


def whole_try(client: Any, headers: dict[str, str] | None = None) -> None:
    for url in (FIRST, *(f"{FIRST}/{'a' * 16}/{p}" for p in ("0", "01", "012", "0123"))):
        assert client.get(url, headers=headers or {}).status_code == 200


def test_a_whole_try_counts_once_at_each_step(make: Any) -> None:
    client = make()
    whole_try(client)
    assert totals(client) == {"opened": 1, "started": 1, "finished": 1}


def test_an_ending_read_to_compare_with_is_not_counted(make: Any) -> None:
    client = make()
    whole_try(client)
    assert client.get(f"{FIRST}/{'a' * 16}/0000?compare=1").status_code == 200
    assert totals(client) == {"opened": 1, "started": 1, "finished": 1}


def test_the_owner_adds_nothing_and_others_do(make: Any) -> None:
    client = make()
    people = cast(client)
    whole_try(client, people["owner"])
    assert totals(client) == {}
    whole_try(client, people["other"])
    assert totals(client) == {"opened": 1, "started": 1, "finished": 1}


def test_an_answer_that_is_not_sent_is_not_counted(make: Any) -> None:
    client = make()
    assert client.get(f"{FIRST}/{'f' * 16}/0").status_code == 404
    assert client.get(f"{FIRST}/{'a' * 16}/9").status_code == 404
    assert totals(client) == {}


def test_reads_write_nothing_until_the_next_flush(make: Any) -> None:
    client = make()
    totals(client)
    store = client.app.state.usage
    writes = store.writes
    for _ in range(200):
        client.get(FIRST)
    assert store.writes == writes
    assert totals(client) == {"opened": 200}


def test_the_file_holds_a_day_a_name_and_a_number(make: Any) -> None:
    client = make()
    client.get(FIRST)
    totals(client)
    path = client.app.state.settings.accounts_db.with_name(USAGE_FILE)
    with closing(sqlite3.connect(path)) as db:
        columns = [row[1] for row in db.execute("PRAGMA table_info(tried)")]
    assert columns == ["day", "step", "times"]


def test_the_try_works_when_counting_fails(make: Any) -> None:
    client = make()

    def broken(*_: object) -> None:
        raise sqlite3.OperationalError("locked")

    client.app.state.usage.try_step = broken
    assert client.get(FIRST).status_code == 200


def test_a_sign_up_is_counted_only_from_the_try_page(make: Any) -> None:
    client = make()
    usage.signed_up(client.app, "new@example.com", "direct", tried=True)
    usage.signed_up(client.app, "plain@example.com", "direct")
    assert totals(client) == {"signed_up": 1}


def test_the_usage_page_shows_the_shares(make: Any) -> None:
    client = make()
    client.get(FIRST)
    client.get(FIRST)
    client.get(f"{FIRST}/{'a' * 16}/0")
    totals(client)
    from ontheclock.api.admin_usage import _tried
    from ontheclock.usage.report import build

    store = client.app.state.usage
    shown = _tried(build(store.read(), {}, store.today(), 30).tries)
    assert '<td>Started</td><td class="n">1</td><td class="n">50%</td>' in shown
    assert "Tries, not people" in shown
