"""How much of Yahoo's answers is kept, and for how long
(src/ontheclock/adapters/yahoo/season_client.py)."""

from __future__ import annotations

import asyncio
import gc
import json
from typing import Any

import pytest

from ontheclock.adapters.yahoo import season_client
from ontheclock.adapters.yahoo.season_api import YahooBusyError
from ontheclock.adapters.yahoo.season_client import PLAYER_FIELDS, Kept, Shelf


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Yahoo:
    """Answers with ``letters`` letters of text, whatever is asked."""

    def __init__(self) -> None:
        self.letters = 100
        self.asked: list[str] = []

    async def get(self, path: str, token: Any, attempts: int) -> dict[str, Any]:
        del token, attempts
        self.asked.append(path)
        return {"x": "a" * self.letters}


async def _token(_: bool) -> str:
    return "made up"


async def _index() -> None:
    return None


def kept_by(yahoo: Any, clock: Clock, shelf: Shelf | None = None) -> Kept:
    return Kept(yahoo, _token, _index, lambda guid: f"mark-{guid}", shelf=shelf, monotonic=clock)


EXTRA = len('{"x":""}')


async def test_an_answer_past_its_time_is_dropped_and_not_only_skipped() -> None:
    yahoo, clock, shelf = Yahoo(), Clock(), Shelf()
    kept = kept_by(yahoo, clock, shelf)
    await kept.read("/short", 20)
    await kept.read("/long", 900)
    clock.now += 20
    await kept.read("/other", 900)  # any read clears what is old
    assert list(kept._answers) == ["/long", "/other"]
    clock.now += 900
    shelf.tidy()  # and so does the server's own round, when nobody reads
    assert not kept._answers
    assert kept.size == 0


async def test_one_person_keeps_only_so_much(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(season_client, "MAX_PERSON_BYTES", 3 * (100 + EXTRA))
    yahoo = Yahoo()
    kept = kept_by(yahoo, Clock())
    for path in ("/1", "/2", "/3"):
        await kept.read(path, 900)
    assert list(kept._answers) == ["/1", "/2", "/3"]
    await kept.read("/4", 900)
    assert list(kept._answers) == ["/2", "/3", "/4"]
    assert kept.size == 3 * (100 + EXTRA)

    yahoo.letters = 1000  # more than fits at all: answered, and not kept
    assert len((await kept.read("/5", 900))["x"]) == 1000
    assert not kept._answers
    assert kept.size == 0


async def test_reading_the_same_thing_again_counts_once() -> None:
    clock = Clock()
    kept = kept_by(Yahoo(), clock)
    for _ in range(3):
        await kept.read("/1", 20)
        clock.now += 20
    assert kept.size == 100 + EXTRA


async def test_only_so_many_answers_are_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(season_client, "MAX_KEPT", 2)
    kept = kept_by(Yahoo(), Clock())
    for path in ("/1", "/2", "/3"):
        await kept.read(path, 900)
    assert list(kept._answers) == ["/2", "/3"]


async def test_when_all_is_full_whoever_holds_most_gives_way() -> None:
    yahoo, clock = Yahoo(), Clock()
    shelf = Shelf(room=4 * (100 + EXTRA))
    much, little = kept_by(yahoo, clock, shelf), kept_by(yahoo, clock, shelf)
    for path in ("/1", "/2", "/3"):
        await much.read(path, 900)
    await little.read("/1", 900)
    await little.read("/2", 900)
    assert list(much._answers) == ["/2", "/3"]
    assert list(little._answers) == ["/1", "/2"]


async def test_old_answers_go_before_anyone_gives_way() -> None:
    yahoo, clock = Yahoo(), Clock()
    shelf = Shelf(room=2 * (100 + EXTRA))
    first, second = kept_by(yahoo, clock, shelf), kept_by(yahoo, clock, shelf)
    await first.read("/old", 20)
    await second.read("/1", 900)
    clock.now += 20
    await second.read("/2", 900)
    assert not first._answers
    assert list(second._answers) == ["/1", "/2"]


async def test_someone_gone_takes_no_room() -> None:
    yahoo, clock, shelf = Yahoo(), Clock(), Shelf(room=2 * (100 + EXTRA))
    gone, here = kept_by(yahoo, clock, shelf), kept_by(yahoo, clock, shelf)
    await gone.read("/1", 900)
    await gone.read("/2", 900)
    del gone
    gc.collect()
    await here.read("/1", 900)
    await here.read("/2", 900)
    assert len(here._answers) == 2


async def test_of_a_player_only_what_the_pages_read_is_kept() -> None:
    player = {
        "player_key": "461.p.7", "player_id": "7", "display_position": "RB",
        "editorial_team_abbr": "Buf", "selected_position": {"position": "RB"},
        "player_points": {"total": "12.5"}, "transaction_data": {"type": "add"},
        "name": {"full": "Zed Nobody", "first": "Zed", "ascii_last": "Nobody"},
        "ownership": {"ownership_type": "team", "owner_team_name": "Zz Team"},
        "headshot": {"url": "https://example.test/" + "a" * 300},
        "player_stats": {"stats": [{"stat_id": str(n), "value": "0"} for n in range(80)]},
    }  # fmt: skip

    class League:
        async def get(self, path: str, token: Any, attempts: int) -> dict[str, Any]:
            del path, token, attempts
            return {"league": {"teams": [{"roster": {"players": [player]}}]}}

    kept = kept_by(League(), Clock())
    answer = await kept.read("/rosters", 900)
    (found,) = answer["league"]["teams"][0]["roster"]["players"]
    assert set(found) == PLAYER_FIELDS
    assert found["name"] == {"full": "Zed Nobody"}
    assert found["ownership"] == {"ownership_type": "team"}
    assert found["player_points"] == {"total": "12.5"}
    assert kept.size == len(json.dumps(answer, separators=(",", ":"))) < 500


class SlowYahoo(Yahoo):
    """Answers, or fails, once it is let."""

    def __init__(self, *errors: Exception) -> None:
        super().__init__()
        self.errors = list(errors)
        self.let = asyncio.Event()

    async def get(self, path: str, token: Any, attempts: int) -> dict[str, Any]:
        found = await super().get(path, token, attempts)
        await self.let.wait()
        if self.errors:
            raise self.errors.pop(0)
        return found


async def _until_waiting() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


async def test_a_refusal_is_shared_with_whoever_waited_for_the_same_answer() -> None:
    # Lineup asks for the settings in two places at once. On a full Sunday the second one
    # began to wait when the first was refused, and used the turns of people behind it.
    yahoo = SlowYahoo(YahooBusyError("the queue is long"))
    kept = kept_by(yahoo, Clock())
    reads = [asyncio.create_task(kept.read("/settings", 900)) for _ in range(3)]
    await _until_waiting()
    yahoo.let.set()
    found = await asyncio.gather(*reads, return_exceptions=True)
    assert [type(x) for x in found] == [YahooBusyError] * 3
    assert yahoo.asked == ["/settings"]
    assert await kept.read("/settings", 900) == {"x": "a" * 100}  # the next one asks again
    assert yahoo.asked == ["/settings"] * 2


async def test_a_reader_who_leaves_does_not_take_the_others_along() -> None:
    yahoo = SlowYahoo()
    kept = kept_by(yahoo, Clock())
    leaves, stays = (asyncio.create_task(kept.read("/settings", 900)) for _ in range(2))
    await _until_waiting()
    leaves.cancel()
    await _until_waiting()
    yahoo.let.set()
    assert await stays == {"x": "a" * 100}
    assert yahoo.asked == ["/settings"] * 2


async def test_work_done_again_from_a_tape_costs_yahoo_nothing() -> None:
    yahoo, clock = Yahoo(), Clock()
    kept = kept_by(yahoo, clock)
    tape = season_client.Tape()
    for _ in range(3):
        with season_client.replaying(tape):
            await kept.read("/roster", 20)
        clock.now += 3600  # long after the answer itself was dropped
    assert yahoo.asked == ["/roster"]
    await kept.read("/roster", 20)  # anyone else still gets a new answer
    assert yahoo.asked == ["/roster", "/roster"]


async def test_what_is_on_tapes_counts_in_the_one_limit() -> None:
    shelf = Shelf(room=3 * (100 + EXTRA))
    yahoo, clock = Yahoo(), Clock()
    kept, alerts = kept_by(yahoo, clock, shelf), kept_by(yahoo, clock, shelf)
    for path in ("/1", "/2"):
        await kept.read(path, 900)
    first = season_client.Tape()
    with season_client.replaying(first):
        await alerts.read("/a", 0)
        await alerts.read("/b", 0)
    assert first.size == 2 * (100 + EXTRA)
    held = sum(k.size for k in (kept, alerts)) + first.size
    assert held <= 3 * (100 + EXTRA)  # ordinary answers made way
    over = season_client.Tape()
    with season_client.replaying(over):
        for path in ("/c", "/d"):
            await alerts.read(path, 0)
    assert first.size + over.size <= 3 * (100 + EXTRA)
    del first
    gc.collect()
    with season_client.replaying(over):
        await alerts.read("/e", 0)
    assert over.answers  # room again
