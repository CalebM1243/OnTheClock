"""The lineup advice kept for a person's own teams (issue #2142)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.alerts_push.loop import Read
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.api import advice_record
from ontheclock.lineups.advice import advise
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.record import MAX_SWAPS, Advised, KeptWeek, Man, advised, seen_week
from ontheclock.lineups.record_store import RECORD_FILE, RecordStore
from ontheclock.sealing import DataKey
from ontheclock.waivers.matchup import Game, WeekLines

from .test_alerts_loop import SUNDAY, World, a_out, both_sunday, store, week
from .test_lineup_api import AT, Rested, _api, _espn
from .test_waiver_espn import LEAGUE as ESPN_LEAGUE

__all__ = ["store"]

NOW = datetime(2027, 10, 3, 9, 0, tzinfo=SUNDAY.tzinfo)
LATER = NOW + timedelta(hours=8)
KICKOFFS = {"BUF": NOW + timedelta(hours=1), "MIA": NOW + timedelta(hours=4)}


def _man(pid: str, team: str | None = "BUF") -> Man:
    return Man(pid, f"Player {pid}", "RB", team)


def _swap(
    start: str, sit: str | None, closes: datetime | None = None, out: bool = False
) -> Advised:
    return Advised(
        _man(start, "MIA"),
        None if sit is None else _man(sit),
        4.2,
        out,
        closes or KICKOFFS["BUF"],
    )


def _set(*starters: str) -> LineupWeek:
    return week(a_out(), list(starters))


def _seen(kept: KeptWeek | None, held: LineupWeek, *swaps: Advised, at: datetime = NOW) -> KeptWeek:
    found = seen_week(kept, held, swaps, KICKOFFS, at)
    assert found is not None
    return found


def _keys(kept: KeptWeek) -> list[tuple[str, str]]:
    return [swap.key for swap in kept.swaps]


def test_a_swap_not_made_stays_and_counts() -> None:
    kept = _seen(None, _set("A", "C"), _swap("B", "A"))
    after = _seen(kept, _set("A", "C"), at=LATER)  # both games over, still not made
    assert _keys(after) == [("B", "A")]


def test_a_swap_made_stays_though_the_advice_no_longer_says_it() -> None:
    kept = _seen(None, _set("A", "C"), _swap("B", "A"))
    after = _seen(kept, _set("B", "C"))  # made before kickoff
    assert _keys(after) == [("B", "A")]
    assert after.swaps[0].made(after.starters)
    assert after.starters == ("B", "C")


def test_a_swap_withdrawn_before_kickoff_is_forgotten() -> None:
    kept = _seen(None, _set("A", "C"), _swap("B", "A"))
    assert _keys(_seen(kept, _set("A", "C"))) == []


def test_a_made_swap_the_advice_takes_back_is_forgotten() -> None:
    kept = _seen(None, _set("A", "C"), _swap("B", "A"))
    again = _seen(kept, _set("B", "C"), _swap("A", "B"))
    assert _keys(again) == [("A", "B")]


def test_an_out_player_is_kept_apart() -> None:
    kept = _seen(None, _set("A", "C"), _swap("B", "A", out=True), _swap("D", "C"))
    assert [swap.out for swap in kept.swaps] == [True, False]


def test_both_on_a_bye_have_no_closing_time_and_stay_open() -> None:
    bye = Advised(_man("B", None), _man("A", None), 0.0, False, None)
    kept = _seen(None, _set("A"), bye)
    assert kept.swaps == (bye,)
    assert _seen(kept, _set("A"), at=LATER).swaps == ()


def test_a_week_first_seen_after_its_games_is_not_kept() -> None:
    assert seen_week(None, _set("A"), (), KICKOFFS, LATER) is None


def test_unknown_starters_change_nothing() -> None:
    held = _set("A")
    unknown = replace(held, mine=replace(held.mine, starters=None))
    assert seen_week(None, unknown, (), KICKOFFS, NOW) is None


def test_another_team_of_the_league_starts_over() -> None:
    kept = _seen(None, _set("A"), _swap("B", "A"))
    held = _set("A")
    other = replace(held, mine=replace(held.mine, team_id="2"))
    assert _seen(kept, other).swaps == ()


def test_at_most_thirty_swaps_a_week() -> None:
    many = [_swap(f"s{i}", f"o{i}") for i in range(MAX_SWAPS + 5)]
    assert len(_seen(None, _set("A"), *many).swaps) == MAX_SWAPS


def test_a_corrected_score_replaces_the_old_one() -> None:
    held = _set("A", "C")
    kept = _seen(None, replace(held, scored={"A": 3.0, "B": 9.0, "Z": 1.0}), _swap("B", "A"))
    assert kept.scored == {"A": 3.0, "B": 9.0}  # only the swaps' players
    after = _seen(kept, replace(held, scored={"A": 5.0}), at=LATER)
    assert after.scored == {"A": 5.0, "B": 9.0}


def test_a_locked_player_is_not_advice() -> None:
    held = _set("A", "C")
    said = advise(held)
    assert said.changes or said.holes
    open_games = {"BUF": LATER, "MIA": LATER, "SF": LATER, "DAL": LATER, "KC": LATER}
    assert advised(held, said, open_games, NOW)
    locked = replace(held, locked=frozenset(p for p in held.players))
    assert advised(locked, said, open_games, NOW) == ()
    assert advised(held, said, dict.fromkeys(open_games, NOW - timedelta(hours=1)), NOW) == ()


@pytest.mark.parametrize("key", [None, DataKey("k" * 32)], ids=["plain", "sealed"])
def test_it_survives_a_restart_and_keeps_leagues_and_people_apart(
    tmp_path: Path, key: DataKey | None
) -> None:
    path = tmp_path / RECORD_FILE
    held = _set("A", "C")
    records = RecordStore(path, key)
    records.keep("account:1", "sleeper", "9", held, (_swap("B", "A"),), KICKOFFS, NOW)
    records.keep("account:1", "espn", "9", held, (), KICKOFFS, NOW)
    records.keep("account:2", "sleeper", "9", held, (), KICKOFFS, NOW)
    records.close()
    again = RecordStore(path, key)
    kept = again.weeks("account:1", "sleeper", "9", 2027)
    assert kept[4].swaps == (_swap("B", "A"),)
    assert again.weeks("account:1", "espn", "9", 2027)[4].swaps == ()
    assert again.count("account:1") == 2
    assert again.delete_account("account:1") == 2
    assert again.weeks("account:1", "sleeper", "9", 2027) == {}
    assert again.count("account:2") == 1
    if key is not None:
        assert b"Player" not in path.read_bytes()
    again.close()


@pytest.fixture
def records() -> Iterator[RecordStore]:
    held = RecordStore()
    yield held
    held.close()


def test_two_devices_keep_one_row(records: RecordStore) -> None:
    for _ in range(2):
        records.keep("a", "sleeper", "9", _set("A"), (_swap("B", "A"),), KICKOFFS, NOW)
    assert records.count("a") == 1
    assert _keys(records.weeks("a", "sleeper", "9", 2027)[4]) == [("B", "A")]


def test_best_ball_and_knocked_out_keep_nothing(records: RecordStore) -> None:
    held = _set("A")
    records.keep("a", "sleeper", "9", replace(held, best_ball=True), (), KICKOFFS, NOW)
    records.keep("a", "sleeper", "9", replace(held, out=True), (), KICKOFFS, NOW)
    assert records.count("a") == 0


def _keep(records: RecordStore, season: int, at: datetime, league: str = "9") -> None:
    held = replace(_set("A"), season=season)
    records.keep("a", "sleeper", league, held, (), {"BUF": at + timedelta(hours=1)}, at)


def test_rows_are_kept_until_the_end_of_the_next_season(records: RecordStore) -> None:
    for years, season in enumerate((2027, 2028, 2029)):
        _keep(records, season, NOW.replace(year=NOW.year + years))
    assert records.weeks("a", "sleeper", "9", 2027) == {}
    assert records.weeks("a", "sleeper", "9", 2028)
    assert records.weeks("a", "sleeper", "9", 2029)


def test_a_season_far_from_the_servers_is_not_kept_and_drops_nothing(
    records: RecordStore,
) -> None:
    _keep(records, 2027, NOW)
    _keep(records, 2100, NOW)
    assert records.count("a") == 1
    assert records.weeks("a", "sleeper", "9", 2027)


@pytest.mark.parametrize("limit", ["MAX_BYTES_PER_ACCOUNT", "MAX_BYTES"])
def test_what_is_kept_has_a_limit_in_bytes(
    records: RecordStore, monkeypatch: pytest.MonkeyPatch, limit: str
) -> None:
    _keep(records, 2027, NOW)
    size = records._db.execute("SELECT size FROM weeks").fetchone()[0]
    monkeypatch.setattr(f"ontheclock.lineups.record_store.{limit}", size * 2)
    for league in ("1", "2", "3"):
        _keep(records, 2027, NOW, league)
    assert records.count("a") == 2
    _keep(records, 2027, NOW)  # an update that doesn't grow still goes in


def test_the_alerts_keep_what_they_work_out(store: PushStore, records: RecordStore) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    app = SimpleNamespace(state=SimpleNamespace(advice_record=records))
    world.loop.record = advice_record.alert_keeper(app)  # type: ignore[arg-type]
    held = week(a_out(), ["A", "C"])
    world.watch("L", Read(held))
    asyncio.run(world.loop.tick())
    kept = records.weeks("account:1", "sleeper", "L", 2027)
    assert kept[4].swaps
    assert kept[4].starters == ("A", "C")


def test_a_yahoo_league_is_not_kept(records: RecordStore) -> None:
    app = SimpleNamespace(state=SimpleNamespace(advice_record=records))
    held = _set("A", "C")
    keep = advice_record.alert_keeper(app)  # type: ignore[arg-type]
    keep(1, League("yahoo", "9"), held, advise(held), KICKOFFS, NOW)
    assert records.count("account:1") == 0


class Scheduled(Rested):
    async def week(self, season: int, week: int) -> Any:
        return WeekLines({"KC": Game(None, None, True, AT + timedelta(hours=3))}, AT)


@pytest.fixture
def api() -> Iterator[Any]:
    with _api() as client:
        client.app.state.game_lines = Scheduled()  # type: ignore[attr-defined]
        yield client


def test_the_espn_lineup_answer_is_kept_after_it_is_sent(api: Any) -> None:
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    snapshot = _espn()
    for player in snapshot["players"]:
        player["proTeamId"] = 12  # Kansas City
    assert api.post(f"{route}/waivers", content=json.dumps(snapshot)).status_code == 200
    body = api.get(f"{route}/lineup").json()
    records: RecordStore = api.app.state.advice_record
    (account,) = {row[0] for row in records._db.execute("SELECT account FROM weeks")}
    (kept,) = records.weeks(account, "espn", str(ESPN_LEAGUE), snapshot["season"]).values()
    said = [h["fix"] for h in body["holes"] if h["fix"]] + body["changes"]
    assert [(s.start.player_id, s.start.name) for s in kept.swaps] == [
        (w["start"]["playerId"], w["start"]["name"]) for w in said
    ]
    assert said
